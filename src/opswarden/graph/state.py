"""Graph state and the structured-output schemas the LLM must satisfy."""
from __future__ import annotations

import operator
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, Field

from opswarden.observability.logging import get_logger

_log = get_logger(__name__)

SERVICES = Literal["checkout", "payments", "inventory", "cache", "postgres"]
CATEGORIES = Literal["bad_deploy", "resource_exhaustion", "dependency_failure", "misconfiguration",
                     "bad_feature_flag", "capacity", "unknown"]
TOOLS = Literal["get_metrics", "get_logs", "get_deploy_history", "get_config", "get_topology"]


class IncidentState(TypedDict, total=False):
    incident_id: str
    alert: dict[str, Any]
    status: str                    # running | escalating | awaiting_approval | resolved | escalated
    memory_hits: list[dict[str, Any]]
    plan: dict[str, Any]
    cursor: int
    revisions: int
    replan_reason: str
    tool_calls: int
    deploy_histories: dict[str, dict[str, Any]]
    observed_services: list[str]
    diagnosis: dict[str, Any] | None
    rag: dict[str, Any] | None
    proposal: dict[str, Any] | None
    proposal_attempts: int
    policy_feedback: list[str]
    approval: dict[str, Any] | None
    remediation_count: int
    outcome: dict[str, Any] | None
    escalation_reason: str
    # append-only channels
    events: Annotated[list[dict[str, Any]], operator.add]
    observations: Annotated[list[dict[str, Any]], operator.add]
    plan_history: Annotated[list[dict[str, Any]], operator.add]
    assessments: Annotated[list[dict[str, Any]], operator.add]
    remediation_attempts: Annotated[list[dict[str, Any]], operator.add]
    guardrail_events: Annotated[list[dict[str, Any]], operator.add]
    human_feedback: Annotated[list[dict[str, Any]], operator.add]


def ev(node: str, kind: str, title: str, detail: Any = None) -> dict[str, Any]:
    if kind == "guardrail":  # structured log line -> Cloud Logging metric opswarden_guardrail_events
        _log.warning("guardrail engaged", extra={"guardrail": title[:80], "node": node})
    return {"ts": datetime.now(timezone.utc).isoformat(), "node": node, "kind": kind, "title": title,
            "detail": detail}


# ----------------------------------------------------------------- LLM schemas
class Hypothesis(BaseModel):
    service: SERVICES
    category: CATEGORIES
    statement: str
    likelihood: float = Field(ge=0, le=1)


class PlanStep(BaseModel):
    id: str = Field(description="short id like s1, s2")
    tool: TOOLS
    args: dict[str, Any] = Field(default_factory=dict, description='e.g. {"service": "payments"}')
    purpose: str
    expect: str = Field(description="what you expect to observe if the leading hypothesis is right")


class Plan(BaseModel):
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=4)
    steps: list[PlanStep] = Field(min_length=1, max_length=5)
    rationale: str


class Assessment(BaseModel):
    matches_expectation: bool
    finding: str = Field(description="one or two sentences: what this observation shows")
    decision: Literal["continue", "revise_plan", "diagnose"] = Field(
        description="continue = keep executing the plan; revise_plan = evidence contradicts the plan's hypotheses, "
                    "a new plan is needed; diagnose = enough evidence to name the root cause now")
    reason: str


class Diagnosis(BaseModel):
    root_cause_service: SERVICES
    category: CATEGORIES
    summary: str
    confidence: float = Field(ge=0, le=1)
    evidence: list[str] = Field(description="observation step ids that support this diagnosis")


class Proposal(BaseModel):
    action: str
    params: dict[str, Any]
    rationale: str
    expected_outcome: str
    citations: list[str] = Field(default_factory=list, description="runbook chunk ids supporting this action")


class Postmortem(BaseModel):
    title: str
    root_cause: str
    resolution: str
    lessons: list[str] = Field(max_length=4)
