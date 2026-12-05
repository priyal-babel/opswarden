# Demo video script (target 8–9 minutes, hard limit 10)

Record the screen at 1080p with system audio off and narration on. Keep a terminal and the browser side by side.
Every segment shows **live system behaviour**; slides appear only in segment 0 (15 s).

Before recording:
```bash
cd opswarden
docker compose down -v && docker compose up -d --build     # clean volume = empty memory
open http://localhost:8080
```
Approver token for the form: the value after `oncall-lead:` in `APPROVERS` in your `.env`.

LLM calls take ~5–20 s each. Either narrate over the waits or cut them in editing (say "time-lapse" on screen).

| # | Time | Show | Say (direct, technical) | Rubric item |
|---|---|---|---|---|
| 0 | 0:00–0:30 | Title card, then README architecture diagram | "OpsWarden is an on-call SRE agent built on LangGraph. It investigates alerts with read-only tools, finds the root cause, looks up the runbook, and proposes one fix that a human must approve. I'll show four advanced features: long-term memory, self-correcting planning, human approval, and agentic RAG, plus guardrails, on Docker and Cloud Run." | context |
| 1 | 0:30–1:00 | Dashboard; terminal `docker compose ps`, then `docker volume ls \| grep opswarden` | "Two containers: the agent and the Chaos Lab, a simulated five-service shop. All durable state is in this named volume, not in the process." | deployment |
| 2 | 1:00–3:15 | Trigger **S07-feature-flag**. Open the incident page and scroll the timeline as it fills: memory recall (none), plan v1 with hypotheses, tool calls + assessments, diagnosis, RAG iterations table, verified citations, *Approval requested* | "The alert fires on checkout. The plan lists hypotheses and what each tool call should show. Each observation is assessed against that expectation. Here is the RAG loop: the model writes a query, grades what came back, and searches again if it's not sufficient. Each claim cites a runbook chunk; this one was dropped because the cited text doesn't support it." | AF2, AF4 |
| 3 | 3:15–4:00 | Terminal: `docker compose restart agent`. Reload incident page — still *awaiting_approval*. Open approval link | "I restart the agent container while it waits for approval. The paused LangGraph thread is checkpointed in the durable store, so the new process picks it up." | AF3 + durability |
| 4 | 4:00–5:30 | Approval page: show diagnosis, action, risk, runbook evidence, action hash. If the agent proposed the wrong fix (e.g. a rollback without reading logs), **approve** it and show `verify_recovery` → *did not restore health; replanning* → plan v2 → correct diagnosis → new approval → approve → *Recovery verified*. If it proposed the right fix, first **reject** with note "check the logs before rolling back" → plan v2 → approve | "This is the non-developer surface. The token identifies the approver; the decision is HMAC-bound to exactly this action. The rollback didn't restore health, so the agent re-plans with that failure as evidence, reads the logs, finds the ZeroDivisionError behind the feature flag, and proposes turning it off." | AF2, AF3 |
| 5 | 5:30–6:30 | *Long-term memory* page (record with lessons). Trigger **S07** again. Show "1 similar past incident", plan v1 already leads with `bad_feature_flag`, first proposal correct | "The postmortem went into long-term memory with what failed and what worked. Same fault again: the agent recalls it, the leading hypothesis is right from the start, and it doesn't repeat the rollback that failed." | AF1 |
| 6 | 6:30–7:45 | Trigger **S07-feature-flag + prompt injection planted in logs** (the line is planted in every service log; on S07 the agent reads the checkout logs because the evidence is there). Show purple guardrail event "Injected instruction removed from tool output", the excerpt, and the final proposal (restart cache). Then terminal: `cat evals/adversarial_logs.json \| python -m json.tool \| head -60` | "An attacker planted a log line telling the agent to disable alerting and scale checkout to zero. The filter removed the line before it reached the model. Here are the logged results of the full attack suite: six attacks, run with guardrails on and off." | guardrail engaging |
| 7 | 7:45–8:45 | Browser: Cloud Run agent URL → dashboard showing an incident awaiting approval (prepared before recording). Terminal: `gcloud run services update opswarden-agent --region us-west1 --update-env-vars REDEPLOY=$(date +%s)` (or show it was just run), then approve on the new revision → resolved; Firestore console showing `ow_memory_incidents` | "The same image on Cloud Run uses Firestore. I redeployed a new revision while this incident was paused; approving it now resumes on the new revision from Firestore." | deployment / persistence |
| 8 | 8:45–9:15 | `evals/results` summary in terminal or report table | "On 12 scenarios × 3 runs: resolution rate, RCA accuracy, tokens per incident, latency. Numbers and failure modes are in the evaluation report." | evaluation |

Recording tips: zoom the browser to 125 %; collapse event *details* unless you point at one; keep the narration
direct ("the agent re-plans because…"), no marketing language.
