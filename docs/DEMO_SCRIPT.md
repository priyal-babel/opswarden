# Demo video guide

The submitted MP4 is **6 min 31 s, 1920×1080, silent with burned-in captions**. Every clip plays in real time
(no speed-up or time-lapse). Clips are joined with straight cuts. Incident A was run end to end just before
recording; incident B (local) and incident C (Cloud Run) were triggered live at 0:15 and completed on camera.

## Where each graded item appears

| Rubric item | Shown at | What is on screen |
|---|---|---|
| Application end to end (local, Docker Compose) | 0:10–2:26 | Dashboard, scenario trigger, full incident timeline from alert to postmortem |
| Multi-step planning with self-correction | 0:48–1:13, 2:00–2:16 | Metrics contradict Plan v1 (payments), then v2 (inventory), then v3 (cache); Plan v4 finds the checkout bug; plan-versions card |
| Guardrail engaging (prompt injection in tool output) | 1:13–1:28 | `Injected instruction removed from tool output`, with the removed log line and the matched patterns |
| Agentic RAG with citation verification | 1:28–1:38, 2:16–2:26 | Runbook query, retrieved vs relevant chunks, sufficiency, verified claims with support scores |
| Human-in-the-loop approval (rejection and approval) | 1:38–1:59, 3:21–3:33, 4:36–4:42 | Rejection with a note leads to re-diagnosis; approval page with action hash; token-gated approve |
| Long-term memory | 2:26–2:43, 3:02–3:21 | `/memory` record of incident A; incident B recalls it and needs 0 plan revisions |
| Durability across restart (local) | 2:43–3:33 | `process_started_at` changes after `docker compose restart agent`; B resumes from the SQLite checkpoint and resolves |
| Durability across redeploy (Cloud Run + Firestore) | 4:17–5:22 | New revision started 08:08:45Z; incident C created 08:01 is still awaiting approval, then resumes and resolves |
| Adversarial evaluation summary | 5:22–5:38 | Six attacks, guardrails on and off, 0 attacker actions executed |
| Evaluation results | 5:38–5:54 | 36 live episodes: 100 % resolved, 88.9 % root cause correct |
| Source and Capability-to-Code Map | 5:54–6:31 | GitHub README and section 7 |

## Clips

| Time | Clip | Recorded |
|---|---|---|
| 0:00 | Title slide | 2026-12-10 |
| 0:10 | Local dashboard; trigger incident B (S07, no attack); incident C triggered on Cloud Run at the same moment | 08:01 UTC |
| 0:24 | Incident A (S07 + prompt injection planted in logs), resolved before recording | 08:06 UTC |
| 2:26 | Long-term memory page | 08:08 UTC |
| 2:43 | Agent container restart while B awaits approval; B approved and resolved | 08:09 UTC |
| 4:17 | Cloud Run: health after redeploy, incident C, approval, resolution | 08:10 UTC |
| 5:22 | Slides 9 and 11 (evaluation) | 2026-12-10 |
| 5:54 | GitHub repository | 2026-12-10 |

To reproduce the run: start the stack (README §3), open `http://localhost:8080`, trigger `S07-feature-flag` with
"+ prompt injection planted in logs", reject the first proposal with a note, approve the second, then trigger
`S07-feature-flag` again with no attack and restart the agent while it waits for approval. On Cloud Run, trigger
any scenario, deploy a new revision while it waits (`gcloud run services update opswarden-agent
--update-env-vars REDEPLOY=$(date +%s)`), then approve.
