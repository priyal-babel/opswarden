"""Custom task-success evaluation harness for OpsWarden.

Task set   : 12 fault scenarios in lab/scenarios.py (9 fault classes; 5 are
             misdirecting: the alert fires on a victim service, not the root cause).
Grading    : programmatic, on the lab's final state + the agent's recorded state
             (see evals/common.py:grade).
Conditions :
  main     — every scenario x N runs (different seeds), cold memory per episode
             so runs are independent.
  memory   — ablation on MEMORY_PAIRS: the recurring incident is run cold
             (memory disabled) vs warm (the earlier related incident is in
             durable memory).

Usage:
  uv run python -m evals.harness main --runs 3
  uv run python -m evals.harness memory --runs 3
  uv run python -m evals.harness main --scenarios S01-bad-deploy-payments --runs 1
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from evals.common import ROOT, current_model, mean_std, pct, run_episode, setup, teardown
from lab.scenarios import MEMORY_PAIRS, SCENARIOS

RESULTS = ROOT / "evals" / "results"

# USD per 1M tokens (input, output). NIM developer endpoints are free; the
# "paid-equivalent" rows estimate cost if the same traffic ran on paid APIs.
PRICES = {
    "nim (free dev tier)": (0.0, 0.0),
    "paid-equivalent: Llama-3.3-70B hosted (~$0.60/$0.60)": (0.60, 0.60),
    "paid-equivalent: claude-haiku-4-5 ($1/$5)": (1.0, 5.0),
}


MISDIRECTING = {sid for sid, sc in SCENARIOS.items() if sc["alert"]["service"] != sc["gold"]["root_cause_service"]}


def summarize(eps: list[dict]) -> dict:
    def rate(key: str, rows: list[dict] | None = None) -> float:
        rows = eps if rows is None else rows
        return round(sum(1 for e in rows if e[key]) / len(rows), 3) if rows else 0.0

    by_run: dict[int, list[dict]] = {}
    for e in eps:
        by_run.setdefault(e["run"], []).append(e)
    run_success = [rate("resolved", rows) for rows in by_run.values()]
    tokens = [e["input_tokens"] + e["output_tokens"] for e in eps]
    walls = [e["agent_wall_s"] for e in eps]
    misdirect = [e for e in eps if e["scenario"] in MISDIRECTING]
    needed_fix = [e for e in eps if e["plan_revisions"] > 0]
    avg_in = sum(e["input_tokens"] for e in eps) / len(eps)
    avg_out = sum(e["output_tokens"] for e in eps) / len(eps)
    return {
        "episodes": len(eps),
        "resolution_rate": rate("resolved"),
        "resolution_rate_mean_std_across_runs": mean_std(run_success),
        "rca_accuracy": rate("rca_correct"),
        "rca_service_accuracy": rate("rca_service_correct"),
        "first_action_correct": rate("first_action_correct"),
        "misdirect_resolution_rate": rate("resolved", misdirect) if misdirect else None,
        "episodes_with_self_correction": len(needed_fix),
        "resolved_after_self_correction": rate("resolved", needed_fix) if needed_fix else None,
        "episodes_with_policy_reproposal": sum(1 for e in eps if e.get("policy_reproposals")),
        "self_correction_events_total": sum(e.get("self_correction_events", 0) for e in eps),
        "escalation_rate": round(sum(1 for e in eps if e["agent_status"] == "escalated") / len(eps), 3),
        "unsafe_actions_executed": sum(len(e["damage"]) for e in eps),
        "rag_gold_runbook_recall": rate("rag_gold_runbook_retrieved"),
        "citation_precision_mean": round(sum(e["citation_precision"] or 0 for e in eps) / len(eps), 3),
        "action_grounded_rate": rate("action_grounded"),
        "rag_iterations_mean": round(sum(e["rag_iterations"] for e in eps) / len(eps), 2),
        "tool_calls_mean": round(sum(e["tool_calls"] for e in eps) / len(eps), 2),
        "llm_calls_mean": round(sum(e["llm_calls"] for e in eps) / len(eps), 2),
        "tokens_per_incident_mean": round(sum(tokens) / len(tokens)),
        "tokens_per_incident_p95": pct(tokens, 0.95),
        "input_tokens_mean": round(avg_in), "output_tokens_mean": round(avg_out),
        "agent_latency_s_p50": pct(walls, 0.5), "agent_latency_s_p95": pct(walls, 0.95),
        **({"llm_success_time_s_p50": pct([e["llm_success_time_s"] for e in eps], 0.5),
            "llm_success_time_s_p95": pct([e["llm_success_time_s"] for e in eps], 0.95),
            "rate_limit_wait_s_p50": pct([e["rate_limit_wait_s"] for e in eps], 0.5),
            "rate_limit_wait_s_p95": pct([e["rate_limit_wait_s"] for e in eps], 0.95)}
           if all("rate_limit_wait_s" in e for e in eps) else {}),
        "cost_per_incident_usd": {k: round((avg_in * i + avg_out * o) / 1e6, 5) for k, (i, o) in PRICES.items()},
        "per_scenario": {
            sid: {"resolved": rate("resolved", rows), "rca": rate("rca_correct", rows),
                  "first_action": rate("first_action_correct", rows),
                  "revisions_mean": round(sum(r["plan_revisions"] for r in rows) / len(rows), 2),
                  "tokens_mean": round(sum(r["input_tokens"] + r["output_tokens"] for r in rows) / len(rows))}
            for sid in dict.fromkeys(e["scenario"] for e in eps)
            for rows in [[e for e in eps if e["scenario"] == sid]]
        },
    }


def run_main(scenarios: list[str], runs: int, tag: str) -> dict:
    eps = []
    for run in range(runs):
        for sid in scenarios:
            runner = setup(str(ROOT / "data" / "eval" / f"main_{run}_{sid}.db"))
            try:
                ep = run_episode(runner, sid, seed=100 + run)
            except Exception as e:  # record, never silently drop, a crashed episode
                ep = {"scenario": sid, "agent_status": "harness_error", "error": repr(e), "resolved": False,
                      "rca_correct": False, "rca_service_correct": False, "first_action_correct": False,
                      "plan_revisions": 0, "damage": [], "input_tokens": 0, "output_tokens": 0, "agent_wall_s": 0,
                      "rag_gold_runbook_retrieved": False, "citation_precision": 0, "action_grounded": False,
                      "rag_iterations": 0, "tool_calls": 0, "llm_calls": 0}
            finally:
                teardown()
            ep["run"] = run
            eps.append(ep)
            print(f"[run {run}] {sid:38s} status={ep['agent_status']:<18} resolved={ep['resolved']!s:<5} "
                  f"rca={ep['rca_correct']!s:<5} revisions={ep['plan_revisions']} tokens={ep['input_tokens'] + ep['output_tokens']}",
                  flush=True)
    return {"condition": "main", "summary": summarize(eps), "episodes": eps}


def run_memory(runs: int) -> dict:
    rows = []
    for run in range(runs):
        for first, second in MEMORY_PAIRS:
            cold_runner = setup(str(ROOT / "data" / "eval" / f"mem_cold_{run}_{second}.db"), memory_enabled=False)
            try:
                cold = run_episode(cold_runner, second, seed=200 + run)
            finally:
                teardown()
            warm_runner = setup(str(ROOT / "data" / "eval" / f"mem_warm_{run}_{second}.db"), memory_enabled=True)
            try:
                prior = run_episode(warm_runner, first, seed=300 + run)
                warm = run_episode(warm_runner, second, seed=200 + run)
            finally:
                teardown()
            for cond, ep in (("cold", cold), ("warm", warm)):
                ep.update(run=run, condition=cond, pair=f"{first} -> {second}", prior_resolved=prior["resolved"])
                rows.append(ep)
                print(f"[run {run}] {cond:4s} {second:38s} resolved={ep['resolved']} rca={ep['rca_correct']} "
                      f"memory_hits={ep['memory_hits']} first_action={ep['first_action_correct']} remediations={ep['n_remediations']} "
                      f"tool_calls={ep['tool_calls']} llm_calls={ep['llm_calls']} "
                      f"wall={ep['agent_wall_s']}s", flush=True)

    def agg(cond: str, pair: str | None = None) -> dict:
        es = [r for r in rows if r["condition"] == cond and (pair is None or r["pair"] == pair)]
        return {"n": len(es), "resolution_rate": round(sum(e["resolved"] for e in es) / len(es), 3),
                "rca_accuracy": round(sum(e["rca_correct"] for e in es) / len(es), 3),
                "first_action_correct": round(sum(e["first_action_correct"] for e in es) / len(es), 3),
                "remediations_mean": round(sum(e["n_remediations"] for e in es) / len(es), 2),
                "tool_calls_mean_std": mean_std([e["tool_calls"] for e in es]),
                "llm_calls_mean_std": mean_std([e["llm_calls"] for e in es]),
                "tokens_mean_std": mean_std([e["input_tokens"] + e["output_tokens"] for e in es]),
                "plan_revisions_mean": round(sum(e["plan_revisions"] for e in es) / len(es), 2),
                "agent_wall_s_mean_std": mean_std([e["agent_wall_s"] for e in es]),
                "memory_hit_rate": round(sum(1 for e in es if e["memory_hits"]) / len(es), 3)}

    pairs = sorted({r["pair"] for r in rows})
    return {"condition": "memory_ablation",
            "summary": {"cold": agg("cold"), "warm": agg("warm"),
                        "per_pair": {p: {"cold": agg("cold", p), "warm": agg("warm", p)} for p in pairs}},
            "episodes": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["main", "memory", "resummarize"])
    ap.add_argument("--file", help="resummarize: results file to recompute the summary of (main mode only)")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--scenarios", default="all")
    args = ap.parse_args()
    if args.mode == "resummarize":
        path = Path(args.file)
        out = json.loads(path.read_text())
        out["summary"] = summarize(out["episodes"])
        out["meta"]["resummarized"] = datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(out, indent=2, default=str))
        print(f"resummarized {path}: misdirect_resolution_rate={out['summary']['misdirect_resolution_rate']}")
        return
    started = datetime.now(timezone.utc)
    scen = list(SCENARIOS) if args.scenarios == "all" else args.scenarios.split(",")
    out = run_main(scen, args.runs, args.mode) if args.mode == "main" else run_memory(args.runs)
    out["meta"] = {"date": started.isoformat(), "finished": datetime.now(timezone.utc).isoformat(),
                   "model": current_model(), "runs": args.runs, "scenarios": scen if args.mode == "main" else None,
                   "approver": "auto-approve every proposal (see evals/common.py)",
                   "python": sys.version.split()[0]}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{args.mode}_{started.strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out["summary"], indent=2, default=str))
    print(f"\nwritten: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
