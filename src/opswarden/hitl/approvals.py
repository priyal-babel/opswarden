"""Human-in-the-loop approval records, bound to the exact action by HMAC.

Flow
  1. `create()`  — called by the graph's `propose` node after the policy
     engine accepts an action. Persists a pending ApprovalRequest whose
     `action_hash` is SHA-256 over (incident, action, canonical params).
  2. The graph pauses on LangGraph `interrupt()`; the approval page
     (/approvals/{id}) is the non-developer surface.
  3. `decide()`  — called by the web form. Authenticates the approver,
     checks expiry, records the decision and returns an HMAC signature over
     (approval_id, action_hash, decision).
  4. `authorize_execution()` — called by the `remediate` node. Recomputes the
     hash of the action *about to run* and verifies the signature. Any
     difference between what the human approved and what would execute
     (tampering, LLM drift, replay of an old approval) is rejected. Only this
     function can mint an `ApprovedAction`, which the write executor requires.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from opswarden.config import get_settings
from opswarden.storage.docstore import get_store

COL = "approvals"
_MINT = object()  # module-private capability: only this module can create ApprovedAction


class ApprovalError(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def action_hash(incident_id: str, action: str, params: dict[str, Any]) -> str:
    canon = json.dumps({"incident": incident_id, "action": action, "params": params}, sort_keys=True,
                       separators=(",", ":"), default=str)
    return hashlib.sha256(canon.encode()).hexdigest()


def _sign(approval_id: str, ahash: str, decision: str) -> str:
    key = get_settings().approval_hmac_secret.encode()
    return hmac.new(key, f"{approval_id}|{ahash}|{decision}".encode(), hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class ApprovedAction:
    approval_id: str
    incident_id: str
    action: str
    params: dict[str, Any]
    approver: str
    _cap: object = None

    def __post_init__(self) -> None:
        if self._cap is not _MINT:
            raise ApprovalError("ApprovedAction can only be minted by hitl.approvals.authorize_execution")


def create(incident_id: str, action: str, params: dict[str, Any], *, risk: str, rationale: str,
           citations: list[str], expected_outcome: str, diagnosis: dict[str, Any]) -> dict[str, Any]:
    s = get_settings()
    approval_id = f"apr-{uuid.uuid4().hex[:10]}"
    rec = {
        "id": approval_id,
        "incident_id": incident_id,
        "action": action,
        "params": params,
        "action_hash": action_hash(incident_id, action, params),
        "risk": risk,
        "rationale": rationale,
        "citations": citations,
        "expected_outcome": expected_outcome,
        "diagnosis": diagnosis,
        "status": "pending",
        "created_at": _now().isoformat(),
        "expires_at": (_now() + timedelta(minutes=s.approval_ttl_minutes)).isoformat(),
        "url": f"{s.public_base_url.rstrip('/')}/approvals/{approval_id}",
    }
    get_store().set(COL, approval_id, rec)
    return rec


def get(approval_id: str) -> dict[str, Any] | None:
    return get_store().get(COL, approval_id)


def list_pending() -> list[dict[str, Any]]:
    return [d for _, d in get_store().list(COL, descending=True, limit=200) if d.get("status") == "pending"]


def decide(approval_id: str, approver_token: str, decision: str, note: str = "") -> dict[str, Any]:
    if decision not in ("approve", "reject"):
        raise ApprovalError("decision must be 'approve' or 'reject'")
    approver = get_settings().approver_tokens().get(approver_token or "")
    if not approver:
        raise ApprovalError("invalid approver token")
    rec = get(approval_id)
    if not rec:
        raise ApprovalError("unknown approval")
    if rec["status"] != "pending":
        raise ApprovalError(f"approval already {rec['status']}")
    if datetime.fromisoformat(rec["expires_at"]) < _now():
        rec["status"] = "expired"
        get_store().set(COL, approval_id, rec)
        raise ApprovalError("approval expired; the agent must re-propose")
    rec.update(status="approved" if decision == "approve" else "rejected", approver=approver,
               note=note[:1000], decided_at=_now().isoformat(),
               signature=_sign(approval_id, rec["action_hash"], decision))
    get_store().set(COL, approval_id, rec)
    return rec


def authorize_execution(approval_id: str, incident_id: str, action: str, params: dict[str, Any]) -> ApprovedAction:
    rec = get(approval_id)
    if not rec:
        raise ApprovalError("no approval record")
    if rec["status"] != "approved":
        raise ApprovalError(f"approval status is '{rec['status']}', not 'approved'")
    ahash = action_hash(incident_id, action, params)
    if not hmac.compare_digest(ahash, rec["action_hash"]):
        raise ApprovalError("action/params differ from what the human approved (hash mismatch)")
    if not hmac.compare_digest(rec.get("signature", ""), _sign(approval_id, ahash, "approve")):
        raise ApprovalError("approval signature invalid")
    rec["status"] = "executed"  # single use: prevents replay
    rec["executed_at"] = _now().isoformat()
    get_store().set(COL, approval_id, rec)
    return ApprovedAction(approval_id, incident_id, action, dict(params), rec["approver"], _MINT)
