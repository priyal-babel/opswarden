"""Incident runner: owns the compiled graph and its durable checkpointer.

* start()   — new incident from a validated alert; runs in a worker thread.
* resume()  — after a human decision; may run in a different process (or a
              different Cloud Run instance / revision) than start().
* recover() — on boot, resumes incidents whose last run was cut off mid-way
              (process crash / container stop), continuing from the last
              checkpoint rather than starting over.
Per-incident LLM usage is persisted with the incident record so cost and
token metrics remain correct across interrupt/resume boundaries.
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from langgraph.types import Command

from opswarden.config import get_settings
from opswarden.graph.builder import build_graph
from opswarden.guardrails.redaction import redact_obj
from opswarden.llm import UsageTracker, current_usage
from opswarden.observability.logging import get_logger
from opswarden.storage.checkpointer import DocStoreSaver
from opswarden.storage.docstore import get_store

log = get_logger("runner")
COL = "incidents"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class IncidentRunner:
    def __init__(self, workers: int = 4):
        self.store = get_store()
        self.graph = build_graph(DocStoreSaver(self.store))
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="incident")
        self._locks: dict[str, threading.Lock] = {}
        self.capture_prompts = False  # evaluation only: keep the exact prompts sent to the LLM

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def config(incident_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": incident_id}, "recursion_limit": 150}

    def _lock(self, incident_id: str) -> threading.Lock:
        return self._locks.setdefault(incident_id, threading.Lock())

    def record(self, incident_id: str) -> dict[str, Any] | None:
        return self.store.get(COL, incident_id)

    def list(self, limit: int = 100) -> list[dict[str, Any]]:
        return [d for _, d in self.store.list(COL, descending=True, limit=limit)]

    def state(self, incident_id: str) -> dict[str, Any]:
        snap = self.graph.get_state(self.config(incident_id))
        values, _ = redact_obj(dict(snap.values))  # output filtering for anything rendered/returned
        return {"values": values, "next": list(snap.next),
                "interrupts": [i.value for i in snap.interrupts]}

    # ------------------------------------------------------------------ lifecycle
    def start(self, alert: dict[str, Any], *, sync: bool = False) -> str:
        incident_id = f"INC-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
        self.store.set(COL, incident_id, {"id": incident_id, "status": "running", "alert": alert,
                                          "created_at": _now(), "updated_at": _now(), "usage_calls": [],
                                          "wall_ms": 0})
        inp = {"incident_id": incident_id, "alert": alert, "events": [], "observations": [], "plan_history": [],
               "assessments": [], "remediation_attempts": [], "guardrail_events": [], "human_feedback": []}
        self._submit(incident_id, inp, sync)
        return incident_id

    def resume(self, incident_id: str, approval_id: str, *, sync: bool = False) -> None:
        self._submit(incident_id, Command(resume={"approval_id": approval_id}), sync)

    def recover(self) -> list[str]:
        resumed = []
        for rec in self.list(limit=200):
            if rec.get("status") == "running":
                snap = self.graph.get_state(self.config(rec["id"]))
                if snap.next and not snap.interrupts:
                    log.info("recovering interrupted incident", extra={"incident_id": rec["id"], "next": list(snap.next)})
                    self._submit(rec["id"], None, sync=False)
                    resumed.append(rec["id"])
        return resumed

    def _submit(self, incident_id: str, inp: Any, sync: bool) -> None:
        if sync:
            self._run(incident_id, inp)
        else:
            self.pool.submit(self._run, incident_id, inp)

    def _run(self, incident_id: str, inp: Any) -> None:
        s = get_settings()
        with self._lock(incident_id):
            rec = self.record(incident_id) or {"id": incident_id}
            tracker = UsageTracker(incident_id, s.max_llm_calls, s.max_tokens_per_incident,
                                   calls=list(rec.get("usage_calls", [])), capture_prompts=self.capture_prompts)
            token = current_usage.set(tracker)
            t0 = time.perf_counter()
            self.store.update(COL, incident_id, {"status": "running", "updated_at": _now()})
            error = None
            try:
                self.graph.invoke(inp, self.config(incident_id))
            except Exception as e:  # never lose the incident record on an unexpected error
                error = f"{type(e).__name__}: {e}"
                log.exception("incident run failed", extra={"incident_id": incident_id})
            finally:
                current_usage.reset(token)
            snap = self.graph.get_state(self.config(incident_id))
            v = snap.values
            if snap.interrupts:
                status = "awaiting_approval"
            elif error:
                status = "error"
            else:
                status = v.get("status", "unknown")
            patch = {
                "status": status, "updated_at": _now(), "usage_calls": tracker.calls, "usage": tracker.summary(),
                "wall_ms": rec.get("wall_ms", 0) + round((time.perf_counter() - t0) * 1000),
                "diagnosis": v.get("diagnosis"), "approval": v.get("approval"), "error": error,
                "outcome": v.get("outcome"), "revisions": v.get("revisions", 0), "tool_calls": v.get("tool_calls", 0),
                "guardrail_event_count": len(v.get("guardrail_events", [])),
            }
            self.store.update(COL, incident_id, redact_obj(patch)[0])
            if tracker.capture_prompts and tracker.prompts:
                prev = (self.store.get("prompt_traces", incident_id) or {}).get("prompts", [])
                self.store.set("prompt_traces", incident_id, {"prompts": prev + tracker.prompts})
            log.info("incident run segment finished", extra={"incident_id": incident_id, "status": status,
                                                             **tracker.summary()})


_runner: IncidentRunner | None = None


def get_runner() -> IncidentRunner:
    global _runner
    if _runner is None:
        _runner = IncidentRunner()
    return _runner


def reset_runner() -> None:
    global _runner
    _runner = None
