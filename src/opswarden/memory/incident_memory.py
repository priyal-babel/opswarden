"""Long-term incident memory with cross-session persistence.

What is remembered: one record per finished incident — alert signature,
observed symptoms, diagnosed root cause, every remediation attempted with its
outcome, and lessons (including negative ones such as "restart only gave
temporary relief; rollback fixed it").

How it is used: `recall()` runs at the start of every new incident and the
hits are injected into the planner and the remediation proposer, so a recurring
failure is diagnosed with fewer investigation steps and a fix that previously
failed is not retried blindly.

Persistence: records live in the DocStore ("memory_incidents"), i.e. SQLite on
a mounted Docker volume locally and Firestore on Cloud Run, so memory
survives process restarts, new sessions and redeploys. Embeddings are stored
alongside each record; similarity falls back to BM25 when embeddings are
unavailable.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi

from opswarden.config import get_settings
from opswarden.guardrails.redaction import redact_obj
from opswarden.llm import embed
from opswarden.rag.retriever import tokenize
from opswarden.storage.docstore import get_store

COL = "memory_incidents"


def signature(alert: dict[str, Any], symptoms: list[str] | None = None) -> str:
    parts = [alert.get("alert_name", ""), alert.get("service", ""), alert.get("summary", ""),
             alert.get("description", "")]
    parts += symptoms or []
    return " | ".join(p for p in parts if p)


def remember(record: dict[str, Any]) -> dict[str, Any]:
    """Persist an incident record (redacted) with an embedding of its signature."""
    rec, _ = redact_obj(record)
    rec.setdefault("created_at", datetime.now(timezone.utc).isoformat())
    text = rec["signature"] + " || " + rec.get("root_cause_summary", "")
    vec = embed([text], input_type="passage")
    rec["embedding"] = vec[0] if vec else None
    get_store().set(COL, rec["incident_id"], rec)
    return rec


def all_records(limit: int = 500) -> list[dict[str, Any]]:
    return [d for _, d in get_store().list(COL, descending=True, limit=limit)]


def recall(alert: dict[str, Any], k: int = 3, min_score: float = 0.55) -> list[dict[str, Any]]:
    """Intake recall: the only thing known yet is the alert. Finds recurrences of the same alert."""
    if not get_settings().memory_enabled:
        return []
    recs = [r for r in all_records() if r.get("incident_id") != alert.get("incident_id")]
    return _rank(signature(alert), recs, k, min_score, "alert")


# Measured on the lab scenarios (evals report §4): with an alert-only query, related incidents that alert on
# a different service score 0.38-0.60 while unrelated ones reach 0.74, so the alert cannot separate them.
# Querying with the diagnosis against stored records (alert + diagnosed summary), restricted to the same
# root-cause service: same cause 0.66-0.74, different cause on the same service up to 0.56.
DIAGNOSIS_MIN_SCORE = 0.60


def recall_by_diagnosis(diagnosis: dict[str, Any], incident_id: str, k: int = 3,
                        min_score: float = DIAGNOSIS_MIN_SCORE) -> list[dict[str, Any]]:
    """Second recall once the root cause is diagnosed: finds past incidents with the same cause even
    when they alerted on a different service. Only records with the same root-cause service are kept."""
    if not get_settings().memory_enabled:
        return []
    recs = [r for r in all_records() if r.get("incident_id") != incident_id
            and r.get("root_cause_service") == diagnosis.get("root_cause_service")]
    query = (f"root cause {diagnosis.get('root_cause_service')} {diagnosis.get('category')} "
             f"{diagnosis.get('summary', '')}")
    return _rank(query, recs, k, min_score, "diagnosis")


def _rank(query: str, recs: list[dict[str, Any]], k: int, min_score: float, matched_on: str) -> list[dict[str, Any]]:
    if not recs:
        return []
    scores: list[float] | None = None
    if all(r.get("embedding") for r in recs):
        qv = embed([query], input_type="query")
        if qv:
            q = np.array(qv[0], dtype=np.float32)
            q /= np.linalg.norm(q) + 1e-9
            m = np.array([r["embedding"] for r in recs], dtype=np.float32)
            m /= np.linalg.norm(m, axis=1, keepdims=True) + 1e-9
            scores = (m @ q).tolist()
    if scores is None:  # lexical fallback, normalised to 0..1
        bm = BM25Okapi([tokenize(r["signature"] + " " + r.get("root_cause_summary", "")) for r in recs])
        raw = bm.get_scores(tokenize(query))
        top = max(raw) or 1.0
        scores = [float(s) / top for s in raw]
        min_score = max(min_score, 0.6)
    ranked = sorted(zip(scores, recs), key=lambda x: -x[0])
    out = []
    for score, r in ranked[:k]:
        if score >= min_score:
            hit = {k2: v for k2, v in r.items() if k2 != "embedding"}
            hit["similarity"] = round(float(score), 3)
            hit["matched_on"] = matched_on
            out.append(hit)
    return out


def format_for_prompt(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return "No similar past incidents in long-term memory."
    lines = ["Similar past incidents from long-term memory (verify before relying on them):"]
    for h in hits:
        acts = "; ".join(f"{a['action']}({a.get('params')}) -> {a.get('outcome')}" for a in h.get("actions", []))
        lines.append(f"- {h['incident_id']} (similarity {h['similarity']}, {h.get('created_at', '')[:10]}): "
                     f"root cause {h.get('root_cause_service')}/{h.get('category')}: {h.get('root_cause_summary')}. "
                     f"Actions: {acts or 'none'}. Resolved: {h.get('resolved')}. "
                     f"Lessons: {' '.join(h.get('lessons', []))}")
    return "\n".join(lines)
