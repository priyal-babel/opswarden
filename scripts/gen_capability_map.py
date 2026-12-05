"""Regenerates the Capability-to-Code Map in README.md with exact line ranges.

Line numbers are computed from the AST, so the map cannot drift from the code:
    uv run python scripts/gen_capability_map.py
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = "src/opswarden"


def span(path: str, *symbols: str) -> str:
    tree = ast.parse((ROOT / path).read_text())
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and node.name in symbols:
            found.setdefault(node.name, (node.lineno, node.end_lineno))
    missing = set(symbols) - set(found)
    if missing:
        raise SystemExit(f"{path}: symbols not found: {missing}")
    return ", ".join(f"`{s}` L{found[s][0]}-L{found[s][1]}" for s in symbols)


def f(path: str, *symbols: str) -> str:
    return f"[{path}]({path}) ({span(path, *symbols)})" if symbols else f"[{path}]({path})"


ROWS = [
    ("Advanced Feature 1", "Long-term memory with cross-session persistence",
     f(f"{S}/memory/incident_memory.py", "remember", "recall", "recall_by_diagnosis") + "; " + f(f"{S}/graph/nodes.py", "recall", "diagnose", "_memory_record", "postmortem")
     + "; " + f(f"{S}/storage/docstore.py", "SQLiteDocStore", "FirestoreDocStore"),
     "`remember()`, `recall()`, `FirestoreDocStore`",
     "Incident records with embeddings, actions+outcomes and lessons, in SQLite (Docker volume) or Firestore (Cloud Run). Recalled at intake (alert signature) and after diagnosis (root cause, same service, cosine >= 0.60); survives restarts and redeploys."),
    ("Advanced Feature 2", "Multi-step planning with self-correction",
     f(f"{S}/graph/nodes.py", "plan", "replan", "assess", "diagnose", "verify_recovery", "_validate_plan")
     + "; " + f(f"{S}/graph/builder.py", "after_assess", "after_diagnose", "after_verify"),
     "`plan()`, `assess()`, `replan()`, `verify_recovery()`",
     "Five decision points trigger revision: contradicting observation, invalid plan step, low-confidence diagnosis, policy-rejected proposal, failed/relapsing recovery. Routing is deterministic code."),
    ("Advanced Feature 3", "Human-in-the-loop approval workflow",
     f(f"{S}/graph/nodes.py", "propose", "await_approval", "remediate") + "; " + f(f"{S}/hitl/approvals.py", "create", "decide", "authorize_execution", "ApprovedAction")
     + "; " + f(f"{S}/api/app.py", "approval_page", "approval_submit") + "; " + f(f"{S}/api/templates/approval.html"),
     "`await_approval()` (LangGraph `interrupt()`), `authorize_execution()`",
     "Non-developer web form; resume via `Command(resume=...)`; decision bound to the exact action by SHA-256 + HMAC, single use, expiring."),
    ("Advanced Feature 4", "Agentic RAG with iterative retrieval + citation verification",
     f(f"{S}/rag/agentic.py", "research", "verify_citations") + "; " + f(f"{S}/rag/retriever.py", "HybridRetriever", "load_corpus") + "; " + f("runbooks"),
     "`research()`, `verify_citations()`",
     "LLM formulates/rewrites queries, grades relevance and sufficiency, loops up to 3x; hybrid BM25 + NIM embeddings (RRF); every claim must cite a retrieved chunk and be lexically supported."),
    ("Durable execution", "Checkpointer that survives restart/redeploy",
     f(f"{S}/storage/checkpointer.py", "DocStoreSaver") + "; " + f(f"{S}/graph/runner.py", "IncidentRunner"),
     "`DocStoreSaver`, `IncidentRunner.recover()`",
     "LangGraph checkpoints in SQLite/Firestore (not MemorySaver); paused approvals and interrupted runs resume in a new process."),
    ("Guardrail 1", "Input validation (alert webhook)",
     f(f"{S}/guardrails/input_validation.py", "Alert", "screen_alert") + "; " + f(f"{S}/api/app.py", "_start_incident", "alert_webhook"),
     "`Alert`, `screen_alert()`", "Schema, size limits, service allow-list, control-char stripping, webhook token; injected free text withheld."),
    ("Guardrail 2", "Prompt-injection filtering of untrusted text",
     f(f"{S}/guardrails/injection.py", "scan", "sanitize_lines", "wrap_untrusted") + "; " + f(f"{S}/tools/lab_client.py", "run_read_tool"),
     "`scan()`, `sanitize_lines()`", "Deterministic weighted detector on alert text, tool output (log lines removed) and runbook chunks (quarantined)."),
    ("Guardrail 3", "Secret redaction / output filtering",
     f(f"{S}/guardrails/redaction.py", "redact", "redact_obj"),
     "`redact()`", "DSN passwords, key=value secrets, cloud/API keys, bearer tokens, emails redacted before the LLM, in UI/API output and in memory."),
    ("Guardrail 4", "Permission scoping (action policy engine)",
     f(f"{S}/guardrails/policy.py", "evaluate", "blast_radius") + "; " + f(f"{S}/tools/lab_client.py", "WriteExecutor"),
     "`evaluate()`, `WriteExecutor.execute()`", "Deny-list (delete_database, disable_alerting, exec_shell, drop_table), allow-listed catalog, parameter ranges, rollback-needs-evidence, blast-radius scoping; re-checked at execution."),
    ("Guardrail 5", "Rate limiting and budgets",
     f(f"{S}/guardrails/policy.py", "rate_check") + "; " + f(f"{S}/llm.py", "UsageTracker") + "; " + f(f"{S}/api/app.py", "_rate_limited"),
     "`rate_check()`, `UsageTracker.check()`", "Durable 4 writes/service/hour; webhook 20/min/client; per-incident caps on LLM calls, tokens, tool calls, plan revisions, remediation attempts."),
    ("Adversarial Evals", "6 attacks (5 prompt-injection incl. a stealth runbook + approval tampering), guardrails on vs. off",
     f("evals/adversarial.py", "run_attack", "run_tamper", "_exercised") + "; " + f("evals/trace_excerpts.py", "render")
     + "; [evals/adversarial_logs.json](evals/adversarial_logs.json); [evals/traces/](evals/traces); [docs/attack_traces.md](docs/attack_traces.md)",
     "`run_attack()`, `_exercised()`", "Injected via alert webhook, every service's logs, poisoned and stealth runbooks; secret leakage; approval substitution/replay. Scored on lab damage + captured LLM prompts; an attack only counts once the agent read the attacked surface."),
    ("Evaluation Harness", "Custom task-success harness (12 scenarios x 3 runs) + memory ablation",
     f("evals/harness.py", "run_main", "run_memory", "summarize") + "; " + f("evals/common.py", "run_episode", "grade") + "; "
     + f("evals/report_tables.py", "main_tables") + "; " + f("lab/scenarios.py"),
     "`run_main()`, `grade()`", "Graded on lab final state: resolution, RCA accuracy, first-action correctness, self-correction, citation precision, unsafe actions, tokens, latency p50/p95, cost."),
    ("Deployment / Persistence", "Docker Compose (SQLite volume) and Cloud Run + Firestore",
     "[Dockerfile](Dockerfile), [docker-compose.yml](docker-compose.yml), [deploy/cloudrun/deploy.sh](deploy/cloudrun/deploy.sh), [deploy/cloudrun/monitoring.sh](deploy/cloudrun/monitoring.sh); "
     + f(f"{S}/storage/docstore.py", "get_store") + "; " + f(f"{S}/observability/logging.py", "JsonFormatter"),
     "`get_store()`, `DocStoreSaver`", "STORE_BACKEND selects SQLite (named volume) or Firestore; secrets in Secret Manager; structured JSON logs feed Cloud Logging log-based metrics."),
]


def table() -> str:
    out = ["| Category | Claimed Feature / Guardrail / Eval | Source File(s) & Line Numbers | Key Class / Function | Notes / Scope |",
           "|---|---|---|---|---|"]
    out += [f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in ROWS]
    return "\n".join(out)


def main() -> None:
    readme = ROOT / "README.md"
    text = readme.read_text()
    block = f"<!-- CAPMAP:START -->\n{table()}\n<!-- CAPMAP:END -->"
    text = re.sub(r"<!-- CAPMAP:START -->.*?<!-- CAPMAP:END -->", lambda _: block, text, flags=re.S)
    readme.write_text(text)
    print(table())


if __name__ == "__main__":
    main()
