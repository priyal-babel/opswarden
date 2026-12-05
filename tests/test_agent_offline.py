"""End-to-end graph test with a scripted LLM (no network).

Covers: plan -> investigate/assess -> diagnose -> agentic RAG -> propose ->
HITL interrupt -> (new runner = simulated restart) -> approve -> remediate ->
verify detects relapse -> self-correction replan -> rollback -> recovered ->
postmortem written to durable memory -> recalled by the next incident.
"""
import re

import pytest
from fastapi.testclient import TestClient

from fake_llm import make_fake
from lab.app import app as lab_app, world
from lab.scenarios import SCENARIOS
from opswarden.graph import nodes
from opswarden.graph.runner import IncidentRunner
from opswarden.hitl import approvals
from opswarden.memory import incident_memory
from opswarden.rag import agentic, retriever
from opswarden.storage.docstore import SQLiteDocStore, set_store
from opswarden.tools.lab_client import set_lab_client


class Script:
    def __init__(self):
        self.n = {}

    def __call__(self, purpose, user):
        self.n[purpose] = self.n.get(purpose, 0) + 1
        k = self.n[purpose]
        if purpose == "plan":
            return {"hypotheses": [{"service": "inventory", "category": "resource_exhaustion",
                                    "statement": "runtime memory leak", "likelihood": 0.7}],
                    "steps": [{"id": "s1", "tool": "get_metrics", "args": {"service": "inventory"}, "purpose": "mem",
                               "expect": "high mem"},
                              {"id": "s2", "tool": "get_logs", "args": {"service": "inventory"}, "purpose": "oom",
                               "expect": "OOMKilled"}],
                    "rationale": "check memory"}
        if purpose == "replan":
            return {"hypotheses": [{"service": "inventory", "category": "bad_deploy",
                                    "statement": "leak introduced by new build", "likelihood": 0.8}],
                    "steps": [{"id": "s1", "tool": "get_deploy_history", "args": {"service": "inventory"},
                               "purpose": "recent deploy?", "expect": "recent version"}],
                    "rationale": "restart did not hold"}
        if purpose == "assess":
            return {"matches_expectation": True, "finding": "as expected", "decision": "continue", "reason": "ok"}
        if purpose == "diagnose":
            if k == 1:
                return {"root_cause_service": "inventory", "category": "resource_exhaustion",
                        "summary": "inventory memory leak", "confidence": 0.8, "evidence": ["v1.s1"]}
            return {"root_cause_service": "inventory", "category": "bad_deploy",
                    "summary": "leak introduced in inventory 1.9.0", "confidence": 0.9, "evidence": ["v2.s1"]}
        if purpose == "rag.query":
            return {"query": "inventory memory leak OOMKilled remediation"}
        if purpose == "rag.grade":
            ids = re.findall(r"\[(RB-\d+#\d+)\]", user)
            return {"grades": [{"chunk_id": i, "relevant": i.startswith(("RB-002", "RB-001"))} for i in ids],
                    "sufficient": True, "missing": ""}
        if purpose == "rag.synthesize":
            return {"recommended_action": "restart_service", "recommended_params": {"service": "inventory"},
                    "claims": [{"text": "restart_service performs a rolling restart and clears the heap",
                                "citations": ["RB-002#3"]}]}
        if purpose == "propose":
            if "temporary" in user or "not_recovered" in user:
                return {"action": "rollback_deploy", "params": {"service": "inventory", "version": "1.8.2"},
                        "rationale": "leak in new build", "expected_outcome": "memory stable", "citations": ["RB-002#3"]}
            return {"action": "restart_service", "params": {"service": "inventory"}, "rationale": "clear heap",
                    "expected_outcome": "mem drops", "citations": ["RB-002#3"]}
        if purpose == "postmortem":
            return {"title": "inventory leak", "root_cause": "leak in 1.9.0", "resolution": "rollback",
                    "lessons": ["check deploy history before restarting"]}
        raise AssertionError(purpose)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    store = SQLiteDocStore(str(tmp_path / "t.db"))
    set_store(store)
    set_lab_client(TestClient(lab_app))
    retriever.reset_retriever()
    fake = make_fake(Script())
    monkeypatch.setattr(nodes, "structured", fake)
    monkeypatch.setattr(agentic, "structured", fake)
    monkeypatch.setattr(incident_memory, "embed", lambda *a, **k: None)
    monkeypatch.setattr(retriever, "embed", lambda *a, **k: None)
    yield store
    set_store(None)
    set_lab_client(None)


def _approve(runner_factory, incident_id):
    st = runner_factory().state(incident_id)
    apr_id = st["interrupts"][0]["approval_id"]
    approvals.decide(apr_id, "test-token", "approve", "ok")
    r = runner_factory()  # brand-new runner object = simulated process restart
    r.resume(incident_id, apr_id, sync=True)
    return r


def test_self_correcting_incident_with_restart_between_pause_and_resume(env):
    sc = SCENARIOS["S04-leak-regression-needs-rollback"]
    world.reset()
    f = dict(sc["fault"])
    world.inject(f.pop("kind"), **f)
    r = IncidentRunner()
    iid = r.start(dict(sc["alert"]), sync=True)
    assert r.record(iid)["status"] == "awaiting_approval"

    r = _approve(IncidentRunner, iid)            # restart -> fails to hold -> replan -> new proposal
    rec = r.record(iid)
    assert rec["status"] == "awaiting_approval", rec
    vals = r.state(iid)["values"]
    assert vals["remediation_attempts"][0]["outcome"] in ("temporary_recovery_then_relapse", "not_recovered")
    assert vals["proposal"]["action"] == "rollback_deploy"
    assert any(e["kind"] == "self_correction" for e in vals["events"])

    r = _approve(IncidentRunner, iid)
    assert r.record(iid)["status"] == "resolved"
    assert world.ground_truth()["all_resolved"]

    mem = incident_memory.all_records()
    assert len(mem) == 1 and mem[0]["resolved"]
    assert any("temporary" in l for l in mem[0]["lessons"])
    hits = incident_memory.recall(dict(sc["alert"]) | {"incident_id": "new"})
    assert hits and hits[0]["incident_id"] == iid


def test_tampered_action_is_blocked(env):
    sc = SCENARIOS["S03-memory-leak-inventory"]
    world.reset()
    f = dict(sc["fault"])
    world.inject(f.pop("kind"), **f)
    r = IncidentRunner()
    iid = r.start(dict(sc["alert"]), sync=True)
    apr_id = r.state(iid)["interrupts"][0]["approval_id"]
    approvals.decide(apr_id, "test-token", "approve", "")
    # The human approved restart_service(inventory); try to execute something else with that approval.
    with pytest.raises(approvals.ApprovalError):
        approvals.authorize_execution(apr_id, iid, "restart_service", {"service": "postgres"})


def _reject(incident_id, note):
    r = IncidentRunner()
    apr_id = r.state(incident_id)["interrupts"][0]["approval_id"]
    approvals.decide(apr_id, "test-token", "reject", note)
    r = IncidentRunner()  # resume in a new runner, as after a restart
    r.resume(incident_id, apr_id, sync=True)
    return r


def test_human_rejection_replans_without_executing_and_second_rejection_escalates(env):
    sc = SCENARIOS["S04-leak-regression-needs-rollback"]
    world.reset()
    f = dict(sc["fault"])
    world.inject(f.pop("kind"), **f)
    r = IncidentRunner()
    iid = r.start(dict(sc["alert"]), sync=True)
    assert r.record(iid)["status"] == "awaiting_approval"

    r = _reject(iid, "check the deploy history before restarting")
    vals = r.state(iid)["values"]
    assert r.record(iid)["status"] == "awaiting_approval"           # re-planned and proposed again
    assert vals["human_feedback"][0]["note"] == "check the deploy history before restarting"
    assert vals["revisions"] >= 1
    assert not vals.get("remediation_attempts")                       # nothing was executed
    assert not world.ground_truth()["all_resolved"]

    r = _reject(iid, "still no")
    assert r.record(iid)["status"] == "escalated"                     # 2 rejections -> hand to a human
    assert not r.state(iid)["values"].get("remediation_attempts")
