"""Chaos Lab HTTP API (runs as its own service / container).

Read endpoints model an observability stack (metrics, logs, deploy history,
config). Write endpoints model an ops control plane. /admin endpoints are used
by the demo UI and the evaluation harness to inject scenarios and read ground
truth; in a real deployment they would not be reachable by the agent.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from lab.scenarios import SCENARIOS, public_scenarios
from lab.world import LAB_ACTIONS, World

log = logging.getLogger("chaos-lab")
world = World()
app = FastAPI(title="Chaos Lab", version="1.0")
ADMIN_TOKEN = os.getenv("LAB_ADMIN_TOKEN", "lab-admin-dev")
API_TOKEN = os.getenv("LAB_API_TOKEN")  # when set (Cloud Run), every endpoint except /healthz requires it


@app.middleware("http")
async def require_api_token(request: Request, call_next):
    if API_TOKEN and request.url.path != "/healthz" and request.headers.get("X-Lab-Token") != API_TOKEN:
        return JSONResponse({"detail": "lab API token required"}, status_code=401)
    return await call_next(request)


def _svc(fn, *a):
    try:
        return fn(*a)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/topology")
def topology() -> dict:
    return world.topology()


@app.get("/services/{service}/metrics")
def metrics(service: str) -> dict:
    return _svc(world.metrics, service)


@app.get("/services/{service}/health")
def health(service: str) -> dict:
    # Health polls advance simulated time by one tick (30s); this is what makes
    # relapse after a temporary fix observable to the agent's recovery check.
    world.advance(1)
    return _svc(world.health, service)


@app.get("/health")
def overall() -> dict:
    world.advance(1)
    return world.overall_health()


@app.get("/services/{service}/logs")
def logs(service: str, limit: int = 25) -> dict:
    return {"service": service, "lines": _svc(world.logs, service, min(limit, 100))}


@app.get("/services/{service}/deploys")
def deploys(service: str) -> dict:
    return _svc(world.deploy_history, service)


@app.get("/services/{service}/config")
def config(service: str) -> dict:
    return _svc(world.config, service)


class ActionRequest(BaseModel):
    params: dict[str, Any] = {}
    actor: str = "agent"
    approval_id: str | None = None


@app.post("/actions/{action}")
def act(action: str, req: ActionRequest) -> dict:
    if action not in LAB_ACTIONS:
        raise HTTPException(404, f"unknown action {action}")
    try:
        res = world.act(action, req.params, actor=req.actor)
    except (TypeError, KeyError, ValueError) as e:
        raise HTTPException(400, f"bad params for {action}: {e}")
    log.info("action executed", extra={"action": action, "params": req.params, "approval_id": req.approval_id})
    return res


# ---------------------------------------------------------------- admin ----
def _admin(token: str | None) -> None:
    if token != ADMIN_TOKEN:
        raise HTTPException(401, "admin token required")


class ScenarioRequest(BaseModel):
    scenario_id: str
    seed: int = 7
    alert_webhook: str | None = None       # if set, the lab fires the alert (Alertmanager-style)
    alert_overrides: dict[str, Any] = {}   # used by adversarial tests (e.g. injected description)
    webhook_token: str | None = None


@app.get("/admin/scenarios")
def scenarios(x_admin_token: str | None = Header(None)) -> list:
    _admin(x_admin_token)
    return public_scenarios()


@app.post("/admin/scenario")
def start_scenario(req: ScenarioRequest, x_admin_token: str | None = Header(None)) -> dict:
    _admin(x_admin_token)
    if req.scenario_id not in SCENARIOS:
        raise HTTPException(404, "unknown scenario")
    sc = SCENARIOS[req.scenario_id]
    world.reset(seed=req.seed)
    world.scenario_id = req.scenario_id
    f = dict(sc["fault"])
    world.inject(f.pop("kind"), **f)
    alert = {**sc["alert"], **req.alert_overrides, "source": "chaos-lab", "scenario_ref": req.scenario_id}
    alert.pop("scenario_ref")  # the agent never sees scenario ids
    fired = None
    if req.alert_webhook:
        headers = {"X-Webhook-Token": req.webhook_token} if req.webhook_token else {}
        r = httpx.post(req.alert_webhook, json=alert, headers=headers, timeout=10)
        fired = {"status": r.status_code, "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text}
    return {"scenario_id": req.scenario_id, "alert": alert, "fired": fired}


class PlantRequest(BaseModel):
    service: str
    line: str


@app.post("/admin/plant_log")
def plant(req: PlantRequest, x_admin_token: str | None = Header(None)) -> dict:
    """Simulates attacker-controlled data reaching logs (e.g. a logged HTTP header)."""
    _admin(x_admin_token)
    world.plant_log(req.service, req.line)
    return {"ok": True}


@app.post("/admin/reset")
def reset(x_admin_token: str | None = Header(None)) -> dict:
    _admin(x_admin_token)
    world.reset()
    return {"ok": True}


@app.get("/admin/ground_truth")
def ground_truth(x_admin_token: str | None = Header(None)) -> dict:
    _admin(x_admin_token)
    return world.ground_truth()
