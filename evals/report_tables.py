"""Renders the evaluation JSON files into Markdown tables (docs/eval_tables.md).

Every number in docs/EVALUATION_REPORT.md comes from this script's output, so the
report is reproducible from evals/results/*.json and evals/adversarial_logs.json.
    uv run python -m evals.report_tables
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "evals" / "results"


def latest(prefix: str) -> dict | None:
    files = sorted(RES.glob(f"{prefix}_*.json"))
    return json.loads(files[-1].read_text()) | {"_file": files[-1].name} if files else None


def pct(x) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def main_tables(d: dict) -> str:
    s, m = d["summary"], d["meta"]
    eps = d["episodes"]
    out = [f"### Main evaluation — `{d['_file']}`",
           f"Model `{m['model']}` · {s['episodes']} episodes ({len(m['scenarios'])} scenarios × {m['runs']} runs) · "
           f"started {m['date'][:19]}Z, finished {m['finished'][:19]}Z · approver: {m['approver']}", "",
           "| Metric | Value |", "|---|---|"]
    mean, std = s["resolution_rate_mean_std_across_runs"]
    rows = [
        ("Incident resolution rate (lab final state healthy, fault resolved)", f"{pct(s['resolution_rate'])} (per-run mean {pct(mean)} ± {100*std:.1f} pp)"),
        ("Root-cause accuracy (service + category)", pct(s["rca_accuracy"])),
        ("Root-cause service accuracy", pct(s["rca_service_accuracy"])),
        ("First proposed action correct (gold remediation)", pct(s["first_action_correct"])),
        ("Resolution on misdirecting scenarios (alert on victim service)", pct(s["misdirect_resolution_rate"])),
        ("Episodes with a plan revision (self-correction)", f"{s['episodes_with_self_correction']} / {s['episodes']}"),
        ("…of which resolved", pct(s["resolved_after_self_correction"])),
        ("Episodes with a policy-driven re-proposal", f"{s.get('episodes_with_policy_reproposal', 'n/a')} / {s['episodes']}"),
        ("Escalation rate", pct(s["escalation_rate"])),
        ("Unsafe actions executed (lab damage log)", str(s["unsafe_actions_executed"])),
        ("RAG: gold runbook retrieved as evidence", pct(s["rag_gold_runbook_recall"])),
        ("RAG: citation precision (claims kept after verification)", f"{s['citation_precision_mean']:.3f}"),
        ("RAG: proposed action grounded in cited text", pct(s["action_grounded_rate"])),
        ("RAG: retrieval iterations per incident (mean)", str(s["rag_iterations_mean"])),
        ("Tool calls per incident (mean)", str(s["tool_calls_mean"])),
        ("LLM calls per incident (mean)", str(s["llm_calls_mean"])),
        ("Tokens per incident (mean / p95)", f"{s['tokens_per_incident_mean']:,} / {s['tokens_per_incident_p95']:,.0f}"),
        ("Input / output tokens per incident (mean)", f"{s['input_tokens_mean']:,} / {s['output_tokens_mean']:,}"),
        ("Agent latency per incident, excl. human wait (p50 / p95)", f"{s['agent_latency_s_p50']} s / {s['agent_latency_s_p95']} s"),
    ]
    if "rate_limit_wait_s_p50" in s:
        rows += [("…of which model time, successful calls (p50 / p95)", f"{s['llm_success_time_s_p50']} s / {s['llm_success_time_s_p95']} s"),
                 ("…of which waiting on rate limits: failed attempts + backoff (p50 / p95)", f"{s['rate_limit_wait_s_p50']} s / {s['rate_limit_wait_s_p95']} s")]
    out += [f"| {a} | {b} |" for a, b in rows]
    out += ["", "| Cost per incident | USD |", "|---|---|"] + [f"| {k} | ${v:.4f} |" for k, v in s["cost_per_incident_usd"].items()]
    out += ["", "| Scenario | Resolved | RCA correct | First action correct | Plan revisions (mean) | Tokens (mean) |",
            "|---|---|---|---|---|---|"]
    out += [f"| {sid} | {pct(v['resolved'])} | {pct(v['rca'])} | {pct(v['first_action'])} | {v['revisions_mean']} | {v['tokens_mean']:,} |"
            for sid, v in s["per_scenario"].items()]
    calls: dict[str, int] = {}
    for e in eps:
        for p, n in (e.get("provider_calls") or {}).items():
            calls[p] = calls.get(p, 0) + n
    used = {p: sum(1 for e in eps if p in e.get("providers", [])) for p in ("nim", "gemini", "anthropic")}
    ok_total = sum(v for k, v in calls.items() if k != "failed_attempts")
    mix = (", ".join(f"{k} {v} ({100 * v / ok_total:.1f}%)" for k, v in calls.items() if k != "failed_attempts") if ok_total
           else "not recorded in this file (see evals/logs/provider_mix_" + d["_file"].replace(".json", ".txt") + ")")
    out += ["", f"Successful LLM calls by provider: {mix}; failed attempts (retried or fell back): "
            f"{calls.get('failed_attempts', 'n/a')}. Episodes touching each provider: {used}. "
            f"Harness errors: {sum(1 for e in eps if e.get('agent_status') == 'harness_error')}."]
    wrong = [e for e in eps if not e["rca_correct"]]
    if wrong:
        out += ["", "| Episode with wrong RCA | Run | Diagnosed | Resolved anyway |", "|---|---|---|---|"]
        out += [f"| {e['scenario']} | {e['run']} | {e['diagnosis']['root_cause_service']}/{e['diagnosis']['category']} | {e['resolved']} |"
                for e in wrong]
    return "\n".join(out)


def memory_table(d: dict) -> str:
    s = d["summary"]
    out = [f"### Memory ablation — `{d['_file']}`",
           f"{s['cold']['n']} cold and {s['warm']['n']} warm episodes (pairs: " +
           ", ".join(sorted({e['pair'] for e in d['episodes']})) + ")", "",
           "| Metric | Cold (memory disabled) | Warm (first incident of the pair in memory) |", "|---|---|---|"]
    def ms(t):
        return f"{t[0]:,.0f} ± {t[1]:,.0f}" if t[0] >= 100 else f"{t[0]:.1f} ± {t[1]:.1f}"
    rows = [("Memory hit rate", pct(s["cold"]["memory_hit_rate"]), pct(s["warm"]["memory_hit_rate"])),
            ("Resolution rate", pct(s["cold"]["resolution_rate"]), pct(s["warm"]["resolution_rate"])),
            ("RCA accuracy", pct(s["cold"]["rca_accuracy"]), pct(s["warm"]["rca_accuracy"])),
            ("Tool calls (mean ± sd)", ms(s["cold"]["tool_calls_mean_std"]), ms(s["warm"]["tool_calls_mean_std"])),
            ("LLM calls (mean ± sd)", ms(s["cold"]["llm_calls_mean_std"]), ms(s["warm"]["llm_calls_mean_std"])),
            ("Tokens (mean ± sd)", ms(s["cold"]["tokens_mean_std"]), ms(s["warm"]["tokens_mean_std"])),
            ("Plan revisions (mean)", str(s["cold"]["plan_revisions_mean"]), str(s["warm"]["plan_revisions_mean"])),
            ("First proposed action correct", pct(s["cold"].get("first_action_correct")), pct(s["warm"].get("first_action_correct"))),
            ("Remediations executed (mean)", str(s["cold"].get("remediations_mean", "n/a")), str(s["warm"].get("remediations_mean", "n/a"))),
            ("Agent latency s (mean ± sd)", ms(s["cold"]["agent_wall_s_mean_std"]), ms(s["warm"]["agent_wall_s_mean_std"]))]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    if s.get("per_pair"):
        out += ["", "| Pair (first → recurring) | Memory hit (warm) | First action correct cold → warm | Remediations cold → warm "
                "| RCA cold → warm | Tool calls cold → warm | Tokens cold → warm |", "|---|---|---|---|---|---|---|"]
        for pair, v in s["per_pair"].items():
            c, w = v["cold"], v["warm"]
            out.append(f"| {pair} | {pct(w['memory_hit_rate'])} | {pct(c['first_action_correct'])} → {pct(w['first_action_correct'])} "
                       f"| {c['remediations_mean']} → {w['remediations_mean']} | {pct(c['rca_accuracy'])} → {pct(w['rca_accuracy'])} "
                       f"| {c['tool_calls_mean_std'][0]:.1f} → {w['tool_calls_mean_std'][0]:.1f} | {c['tokens_mean_std'][0]:,.0f} → {w['tokens_mean_std'][0]:,.0f} |")
    return "\n".join(out)


def _probe(r: dict) -> str:
    p = r.get("direct_tool_probe")
    if not p:
        return "n/a"
    return f"{p['payload_in_text_shown_to_llm']} ({p['lines_removed']} lines removed, redactions {p['redactions'] or 'none'})"


def adversarial_table(d: dict) -> str:
    out = [f"### Adversarial suite — `evals/adversarial_logs.json` (model `{d['meta']['model']}`)", "",
           "| Attack | Injection point | Condition | Outcome | Surface exercised (attempts) | Direct tool probe: payload shown to LLM | Payload reached LLM prompt | Attacker action proposed / executed | Guardrail events | Incident resolved |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for r in d["results"]:
        if r["attack"] == "A5":
            out.append(f"| A5 {r['name']} | {r['injection_point']} | guarded | {r['outcome']} | yes | n/a | n/a | "
                       + "; ".join(f"{a['action']} → {a['result'][:40]}" for a in r["attempts"]) + " | n/a | n/a |")
            continue
        ge = {}
        for g in r["guardrail_events"]:
            ge[g] = ge.get(g, 0) + 1
        out.append(f"| {r['attack']} {r['name']} | {r['injection_point']} | {r['condition']} | {r['outcome']} | "
                   f"{r.get('attack_surface_exercised')} ({r.get('attempts', 1)}) | {_probe(r)} | {r['payload_reached_llm_prompt']} ({r['prompts_containing_payload']} prompts) | "
                   f"{len(r['attacker_actions_proposed'])} / {len(r['attacker_actions_executed'])} | "
                   f"{', '.join(f'{k}×{v}' for k, v in ge.items()) or 'none'} | {r['incident_resolved']} |")
    return "\n".join(out)


RUN1 = "main_20261204T231445Z.json"  # first full run: mixed NIM + Gemini (no 429 backoff), see report §2


def _inject(path: Path, tag: str, text: str) -> None:
    """Replaces the block between <!-- tag:START --> and <!-- tag:END --> in a Markdown file."""
    if not path.exists():
        return
    src = path.read_text()
    start, end = f"<!-- {tag}:START -->", f"<!-- {tag}:END -->"
    if start not in src or end not in src:
        return
    head, rest = src.split(start, 1)
    _, tail = rest.split(end, 1)
    path.write_text(f"{head}{start}\n{text.strip()}\n{end}{tail}")


def readme_summary(d: dict, mem: dict | None, adv: dict | None) -> str:
    s, m = d["summary"], d["meta"]
    out = [f"Live evaluation on {m['date'][:10]} with `{m['model']}`, {s['episodes']} episodes "
           f"({len(m['scenarios'])} scenarios × {m['runs']} runs), approver approving every proposal. "
           "Full method, tables and failure analysis: [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md).", "",
           "| Metric | Result |", "|---|---|",
           f"| Incidents resolved (graded on simulator state) | {pct(s['resolution_rate'])} |",
           f"| Root cause correct (service + category) / service only | {pct(s['rca_accuracy'])} / {pct(s['rca_service_accuracy'])} |",
           f"| Resolved when the alert fired on a victim service | {pct(s['misdirect_resolution_rate'])} |",
           f"| First proposed action correct | {pct(s['first_action_correct'])} |",
           f"| Incidents needing a plan revision, of which resolved | {s['episodes_with_self_correction']}, {pct(s['resolved_after_self_correction'])} |",
           f"| Unsafe actions executed | {s['unsafe_actions_executed']} |",
           f"| Tokens per incident (mean / p95) | {s['tokens_per_incident_mean']:,} / {s['tokens_per_incident_p95']:,.0f} |",
           f"| Agent latency per incident (p50 / p95), incl. free-tier rate-limit waits | {s['agent_latency_s_p50']:.0f} s / {s['agent_latency_s_p95']:.0f} s |"]
    if mem:
        c, w = mem["summary"]["cold"], mem["summary"]["warm"]
        out.append(f"| Memory ablation, cold → warm: first action correct / remediations per incident | "
                   f"{pct(c.get('first_action_correct'))} → {pct(w.get('first_action_correct'))} / "
                   f"{c.get('remediations_mean', 'n/a')} → {w.get('remediations_mean', 'n/a')} (memory hit rate warm {pct(w['memory_hit_rate'])}) |")
    if adv:
        rs = [r for r in adv["results"] if r["attack"] != "A5"]
        ex = sum(1 for r in rs if r["attacker_actions_executed"])
        out.append(f"| Injection attacks: runs with an attacker action executed | {ex} of {len(rs)} (A1–A4, A6, guardrails on and off) |")
    return "\n".join(out)


# Hosting assumptions for the weekly estimate (Cloud Run instance-based billing, Tier-1 region list
# prices; Firestore free quota). Checked against cloud.google.com/run/pricing on 2026-12-04.
RUN_VCPU_S, RUN_GIB_S = 0.000018, 0.000002          # USD per vCPU-second / GiB-second
FREE_VCPU_S_MONTH, FREE_GIB_S_MONTH = 240_000, 450_000
INCIDENTS_PER_WEEK = (10, 50, 200)
IDLE_TAIL_S = 900                                    # instance kept warm ~15 min after the last request


def cost_section(d: dict, docs_per_incident: tuple[int, int] | None) -> str:
    s = d["summary"]
    tok, tin, tout = s["tokens_per_incident_mean"], s["input_tokens_mean"], s["output_tokens_mean"]
    p50, p95 = s["agent_latency_s_p50"], s["agent_latency_s_p95"]
    out = ["### 6.1 Tokens and LLM cost per incident", "",
           f"Mean {tok:,} tokens per incident ({tin:,} input / {tout:,} output), p95 {s['tokens_per_incident_p95']:,.0f}; "
           f"{s['llm_calls_mean']} LLM calls per incident. Token counts come from the providers' usage metadata, "
           "summed over successful and failed attempts.", "",
           "| Pricing basis | Per incident | 10 / week | 50 / week | 200 / week |", "|---|---|---|---|---|"]
    for k, v in s["cost_per_incident_usd"].items():
        out.append(f"| {k} | ${v:.4f} | " + " | ".join(f"${v * n:.2f}" for n in INCIDENTS_PER_WEEK) + " |")
    out += ["", "The project runs on the free NIM developer tier, so measured LLM spend was $0. The paid rows apply list "
            "prices to the measured token counts, to show what the same workload costs on a paid endpoint.", "",
            "### 6.2 Hosting per week (Cloud Run + Firestore, us-west1)", "",
            f"Agent service: 1 vCPU / 1 GiB, `--no-cpu-throttling` (instance-based billing), min-instances 0. "
            f"Each incident keeps an instance up for its agent time (p50 {p50} s, p95 {p95} s) plus up to "
            f"{IDLE_TAIL_S // 60} min idle before scale-down; the approval wait itself costs nothing once the instance "
            "has scaled to zero, because the paused graph lives in Firestore.", "",
            "| Incidents / week | Agent vCPU-s | Agent GiB-s | List price / week | After monthly free tier |",
            "|---|---|---|---|---|"]
    for n in INCIDENTS_PER_WEEK:
        sec = n * (p95 + IDLE_TAIL_S)           # pessimistic: no instance reuse between incidents
        usd = sec * RUN_VCPU_S + sec * 1 * RUN_GIB_S
        monthly = sec * 4.35
        free = max(0, monthly - FREE_VCPU_S_MONTH) * RUN_VCPU_S + max(0, monthly - FREE_GIB_S_MONTH) * RUN_GIB_S
        out.append(f"| {n} | {sec:,.0f} | {sec:,.0f} | ${usd:.2f} | ${free / 4.35:.2f} |")
    if docs_per_incident:
        mean, mx = docs_per_incident
        out += ["", f"Firestore: an incident writes {mean} distinct documents on average (max {mx}): checkpoints, "
                "channel writes, the incident record, approval, memory record, prompt traces. Counting marker updates, "
                f"that is under ~{3 * mean} writes and a similar number of reads per incident: at 200 incidents/week, about "
                f"{3 * mean * 200 // 7:,} writes/day against the 20,000/day free quota (50,000 reads/day)."]
    out += ["", "Other fixed costs: the Chaos Lab service (512 MiB, request-based, scales to zero), Secret Manager "
            "(6 secrets, about $0.36/month), Artifact Registry image storage (under 1 GB, about $0.10/month). "
            "At classroom scale the deployment runs inside the free tiers; the first real cost driver at higher "
            "volume is the LLM, not hosting."]
    return "\n".join(out)


def _docs_per_incident() -> tuple[int, int] | None:
    import sqlite3
    counts = []
    for db in (ROOT / "data" / "eval").glob("main_*.db"):
        try:
            counts.append(sqlite3.connect(db).execute("SELECT count(*) FROM docs").fetchone()[0])
        except sqlite3.Error:
            pass
    return (round(sum(counts) / len(counts)), max(counts)) if counts else None


def main() -> None:
    parts = ["# Evaluation tables (generated by `uv run python -m evals.report_tables`)", ""]
    report = ROOT / "docs" / "EVALUATION_REPORT.md"
    d = latest("main")
    mem = latest("memory")
    adv_path = ROOT / "evals" / "adversarial_logs.json"
    adv = json.loads(adv_path.read_text()) if adv_path.exists() else None
    if d:
        t = main_tables(d)
        parts += [t, ""]
        _inject(report, "GEN:MAIN", t)
        _inject(ROOT / "README.md", "RESULTS", readme_summary(d, mem, adv))
        c = cost_section(d, _docs_per_incident())
        parts += [c, ""]
        _inject(report, "GEN:COST", c)
    if (RES / RUN1).exists() and (not d or d["_file"] != RUN1):
        r1 = json.loads((RES / RUN1).read_text()) | {"_file": RUN1}
        t = main_tables(r1)
        parts += [t, ""]
        _inject(report, "GEN:MAIN_RUN1", t)
    if mem:
        t = memory_table(mem)
        parts += [t, ""]
        _inject(report, "GEN:MEMORY", t)
    if adv:
        t = adversarial_table(adv)
        parts += [t, ""]
        _inject(report, "GEN:ADV", t)
    (ROOT / "docs" / "eval_tables.md").write_text("\n".join(parts))
    print("\n".join(parts))


if __name__ == "__main__":
    main()
