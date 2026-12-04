"""Graph assembly. All routing is deterministic code reading the state."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from opswarden.config import get_settings
from opswarden.graph import nodes as n
from opswarden.graph.state import IncidentState


def _esc(state: IncidentState) -> bool:
    return state.get("status") == "escalating"


def after_plan(state: IncidentState) -> str:
    if _esc(state):
        return "escalate"
    return "investigate" if state["plan"].get("steps") else "diagnose"


def after_investigate(state: IncidentState) -> str:
    return "escalate" if _esc(state) else "assess"


def after_assess(state: IncidentState) -> str:
    if _esc(state):
        return "escalate"
    decision = state["assessments"][-1]["decision"]
    if decision == "revise_plan":
        return "replan"
    if decision == "diagnose":
        return "diagnose"
    return "investigate" if state["cursor"] < len(state["plan"]["steps"]) else "diagnose"


def after_diagnose(state: IncidentState) -> str:
    if _esc(state):
        return "escalate"
    d = state["diagnosis"]
    if d["confidence"] < 0.6 and state.get("revisions", 0) < get_settings().max_plan_revisions:
        return "replan"
    return "research"


def after_research(state: IncidentState) -> str:
    return "escalate" if _esc(state) else "propose"


def after_propose(state: IncidentState) -> str:
    if _esc(state):
        return "escalate"
    return "await_approval" if state.get("proposal") else "propose"


def after_approval(state: IncidentState) -> str:
    if _esc(state):
        return "escalate"
    return "remediate" if state["approval"]["status"] == "approved" else "replan"


def after_remediate(state: IncidentState) -> str:
    return "escalate" if _esc(state) else "verify_recovery"


def after_verify(state: IncidentState) -> str:
    if state["remediation_attempts"][-1]["outcome"] == "recovered":
        return "postmortem"
    return "escalate" if _esc(state) else "replan"


def build_graph(checkpointer):
    g = StateGraph(IncidentState)
    for name in ("intake", "recall", "plan", "replan", "investigate", "assess", "diagnose", "research", "propose",
                 "await_approval", "remediate", "verify_recovery", "postmortem", "escalate"):
        g.add_node(name, getattr(n, name))
    g.add_edge(START, "intake")
    g.add_edge("intake", "recall")
    g.add_edge("recall", "plan")
    g.add_conditional_edges("plan", after_plan, ["investigate", "diagnose", "escalate"])
    g.add_conditional_edges("replan", after_plan, ["investigate", "diagnose", "escalate"])
    g.add_conditional_edges("investigate", after_investigate, ["assess", "escalate"])
    g.add_conditional_edges("assess", after_assess, ["investigate", "replan", "diagnose", "escalate"])
    g.add_conditional_edges("diagnose", after_diagnose, ["replan", "research", "escalate"])
    g.add_conditional_edges("research", after_research, ["propose", "escalate"])
    g.add_conditional_edges("propose", after_propose, ["await_approval", "propose", "escalate"])
    g.add_conditional_edges("await_approval", after_approval, ["remediate", "replan", "escalate"])
    g.add_conditional_edges("remediate", after_remediate, ["verify_recovery", "escalate"])
    g.add_conditional_edges("verify_recovery", after_verify, ["postmortem", "replan", "escalate"])
    g.add_edge("postmortem", END)
    g.add_edge("escalate", END)
    return g.compile(checkpointer=checkpointer)
