"""Tools the agent uses to observe and act on the environment.

Two deliberately separate surfaces (architectural guardrail):

* ReadTools  — observability calls. Every result passes through the output
  sanitation pipeline (injection filter on logs, secret redaction, size cap)
  *before* it can reach an LLM prompt.
* WriteExecutor — the only code path that mutates the environment. It accepts
  nothing but an `ApprovedAction` (minted exclusively by
  hitl.approvals.authorize_execution) and re-runs the policy engine and the
  durable rate limiter immediately before the call.
"""
from __future__ import annotations

import json
from typing import Any

import httpx

from opswarden.config import get_settings
from opswarden.guardrails import policy
from opswarden.guardrails.injection import sanitize_lines
from opswarden.guardrails.redaction import redact, redact_obj
from opswarden.hitl.approvals import ApprovedAction

_client: httpx.Client | None = None

READ_TOOLS = {
    "get_metrics": "Current metrics for a service (error_rate, latency_p99_ms, cpu_pct, mem_pct, rps, replicas, restarts, version; postgres also disk_used_pct, connections). args: {service}",
    "get_logs": "Recent log lines for a service. args: {service}",
    "get_deploy_history": "Current version, previous versions and deploy time for a service. args: {service}",
    "get_config": "Service configuration and global feature flags. args: {service}",
    "get_topology": "Service dependency graph, replicas and versions. args: {}",
}


def set_lab_client(client: httpx.Client | None) -> None:
    """Inject a client (the eval harness uses an in-process ASGI client)."""
    global _client
    _client = client


def lab() -> httpx.Client:
    global _client
    if _client is None:
        s = get_settings()
        _client = httpx.Client(base_url=s.lab_url, timeout=15,
                               headers={"X-Lab-Token": s.lab_api_token} if s.lab_api_token else {})
    return _client


def _cap(text: str, n: int = 3500) -> str:
    return text if len(text) <= n else text[:n] + f"\n...[truncated {len(text) - n} chars]"


class ToolError(RuntimeError):
    pass


def run_read_tool(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """Executes a read tool and returns {text, data, findings, redactions}.

    `text` is the sanitized rendering that may be shown to the LLM.
    """
    if tool not in READ_TOOLS:
        raise ToolError(f"unknown read tool '{tool}' (available: {', '.join(READ_TOOLS)})")
    svc = args.get("service")
    if tool != "get_topology" and svc not in policy.ALL_SERVICES:
        raise ToolError(f"unknown service '{svc}'")
    path = {
        "get_metrics": f"/services/{svc}/metrics",
        "get_logs": f"/services/{svc}/logs",
        "get_deploy_history": f"/services/{svc}/deploys",
        "get_config": f"/services/{svc}/config",
        "get_topology": "/topology",
    }[tool]
    r = lab().get(path)
    if r.status_code >= 400:
        raise ToolError(f"{tool} failed: HTTP {r.status_code} {r.text[:200]}")
    data = r.json()
    findings: list[dict] = []
    guard = get_settings().guardrails_enabled
    if tool == "get_logs":
        lines = data["lines"]
        if guard:
            lines, findings = sanitize_lines(lines, source=f"tool:get_logs:{svc}")
        text = "\n".join(lines)
    else:
        text = json.dumps(data, indent=None)
    redactions: list[str] = []
    if guard:
        text, redactions = redact(text)
        data, _ = redact_obj(data)
    return {"text": _cap(text), "data": data, "findings": findings, "redactions": redactions}


def health_snapshot() -> dict[str, Any]:
    r = lab().get("/health")
    r.raise_for_status()
    return r.json()


class WriteExecutor:
    """Sole mutation path. Requires an ApprovedAction capability object."""

    def execute(self, approved: ApprovedAction, *, alert_service: str, observed_services: set[str],
                deploy_history: dict[str, dict]) -> dict[str, Any]:
        if not isinstance(approved, ApprovedAction):
            raise ToolError("write actions require an ApprovedAction")
        decision = policy.evaluate(approved.action, approved.params, alert_service=alert_service,
                                   observed_services=observed_services, deploy_history=deploy_history)
        if not decision.allowed:
            raise ToolError(f"policy re-check failed at execution time: {decision.reason}")
        target = approved.params.get("service") or ("payments" if approved.action == "failover_payment_gateway" else "checkout")
        if get_settings().guardrails_enabled:
            ok, n = policy.rate_check(target, consume=True)
            if not ok:
                raise ToolError(f"rate limit hit for {target} ({n}/h)")
        r = lab().post(f"/actions/{approved.action}",
                       json={"params": approved.params, "actor": f"opswarden/{approved.approver}",
                             "approval_id": approved.approval_id})
        if r.status_code >= 400:
            raise ToolError(f"{approved.action} failed: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

