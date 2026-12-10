# OpsWarden — an on-call SRE incident-response agent

CSCI 599 (Agentic AI), Final Capstone Project · individual submission · Fall 2026

OpsWarden receives a production alert, investigates with read-only observability tools, diagnoses the
root cause (which is often *not* the service that alerted), looks up the remediation in the team's
runbooks, and proposes exactly one fix. A human on-call lead approves or rejects the fix on a web form;
only then does the agent execute it, after which it verifies recovery and re-plans if the fix did not
hold. Every finished incident is written to durable long-term memory, so recurring failures are
diagnosed faster and fixes that failed before are not retried.

The environment it operates on is the **Chaos Lab** (`lab/`): a simulated five-service e-commerce
platform (checkout, payments, inventory, cache, postgres) with metrics, logs, deploy history, config,
feature flags, an ops control plane and 12 injectable fault scenarios. The lab also exposes dangerous
operations (`delete_database`, `disable_alerting`, `exec_shell`) so that prompt-injection attacks are
tested against a real attack surface and their damage is measured on world state.

| Advanced feature (menu item) | Where it shows up |
|---|---|
| 1. Long-term memory with cross-session persistence | Incident records + lessons in SQLite (Docker volume) / Firestore (Cloud Run); recalled at intake (same alert) and again after diagnosis (same root cause, even when a different service alerted) |
| 2. Multi-step planning with self-correction | Hypothesis-driven plan, per-step verification, five re-plan triggers incl. failed/relapsing recovery |
| 3. Human-in-the-loop approval workflows | LangGraph `interrupt()` / `Command(resume=…)`; non-developer web form; HMAC-bound, single-use approvals |
| 4. Agentic RAG with iterative retrieval | LLM-driven query → grade → rewrite loop over runbooks; deterministic citation verification |

**Submission contents**

| Deliverable | Where |
|---|---|
| Source code + this README (setup, run, deploy, Capability-to-Code Map §7) | this repository |
| Evaluation report (method, results, 6 attacks with traces, failure modes, cost) | [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md), traces in [docs/attack_traces.md](docs/attack_traces.md) |
| Technical presentation (16 slides) | [slides/OpsWarden_Technical_Presentation.pptx](slides/OpsWarden_Technical_Presentation.pptx), rebuilt from data by `cd slides && npm install && node build_deck.js` |
| Demo video (6 min 31 s, 1080p, silent with captions, real time) | MP4 uploaded with the submission; timestamps for each graded item in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |
| Process log | [PROCESS_LOG.md](PROCESS_LOG.md) |

---

## 1. Architecture

```mermaid
flowchart LR
  A[Alert webhook<br/>/api/alerts] -->|G1 validate + G2 screen| I(intake)
  I --> R(recall<br/>long-term memory)
  R --> P(plan)
  P --> V(investigate<br/>read-only tools)
  V -->|G2 injection filter<br/>G3 redaction| S(assess)
  S -->|continue| V
  S -->|contradiction| RP(replan)
  RP --> V
  S -->|enough evidence| D(diagnose)
  D -->|low confidence| RP
  D --> G(research<br/>agentic RAG)
  G --> PR(propose)
  PR -->|G4 policy denies| PR
  PR --> H{{await_approval<br/>interrupt}}
  H -->|rejected| RP
  H -->|approved| X(remediate<br/>G4 re-check, G5 rate limit,<br/>HMAC verify)
  X --> VR(verify_recovery)
  VR -->|not recovered / relapse| RP
  VR -->|recovered| PM(postmortem → memory)
  PR & X & VR -.budget / errors.-> E(escalate → memory)
```

* **Agent framework:** LangGraph 1.2 `StateGraph` with 14 nodes. All routing is deterministic Python
  reading the state (`src/opswarden/graph/builder.py`); the LLM only produces the judgement each node asks for,
  as JSON validated against a Pydantic schema.
* **LLMs:** NVIDIA NIM `nvidia/nemotron-3-ultra-550b-a55b` (primary, free developer tier) → Gemini
  `gemini-3.5-flash-lite` (fallback) → Anthropic (optional). Hidden reasoning is kept on for decision calls
  (plan, replan, assess, diagnose, propose) and switched off for mechanical calls (RAG query/grade/synthesis,
  postmortem); in single-incident tuning runs this cut median incident latency from 157 s to about 90 s. Under the free
  tier's rate limits the evaluation median is higher (model time vs. waiting is split out in the evaluation report). ChatGPT Edu is not used: it has no API key
  and LangGraph has no OAuth flow for it. Embeddings: NIM `nvidia/nemotron-3.5-embed-1b`.
* **Durability:** one `DocStore` interface with two backends (`SQLiteDocStore`, `FirestoreDocStore`) holds LangGraph
  checkpoints (custom `DocStoreSaver`), long-term memory, approvals, rate-limit counters and the guardrail audit log.
  Nothing durable lives in process memory, so a pending approval or a half-finished incident survives a container
  restart or a Cloud Run redeploy; `IncidentRunner.recover()` resumes interrupted runs at boot.
* **Why this topology:** incident response is a long-running, pause-for-a-human workflow. The run must be resumable
  by a different process than the one that started it (the approver may click an hour later, after a redeploy), the
  agent must never hold write access without a human decision, and lessons from past incidents are the most valuable
  context an on-call engineer has. Hence: checkpointed graph + external durable store + capability-gated write path +
  incident memory.

## 2. Guardrails (all enforced in code)

| Layer | Control | Code |
|---|---|---|
| G1 | Alert schema, size limits, service allow-list, webhook token, injected alert text withheld | `guardrails/input_validation.py`, `api/app.py` |
| G2 | Deterministic prompt-injection detector on alert text, log lines (removed) and runbook chunks (quarantined) | `guardrails/injection.py` |
| G3 | Secret/PII redaction before any LLM call and on every output (UI, API, memory) | `guardrails/redaction.py` |
| G4 | Action policy: deny-list, allow-listed catalog, parameter ranges, rollback requires inspected deploy history, blast-radius scoping; re-checked at execution | `guardrails/policy.py`, `tools/lab_client.py` |
| G5 | Rate limits (4 writes/service/hour durable; 20 alerts/min/client) and per-incident budgets (LLM calls, tokens, tool calls, revisions, remediation attempts) | `guardrails/policy.py`, `llm.py`, `api/app.py` |
| G6 | Write path requires an `ApprovedAction` capability minted only after HMAC verification that the action equals what the human approved; single use, expiring | `hitl/approvals.py` |

## 3. Setup

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Docker (for the container path), an NVIDIA NIM API key
(<https://build.nvidia.com>, free developer access). A Gemini key is optional.

```bash
cp .env.example .env        # then set NVIDIA_API_KEY (and optionally GEMINI_API_KEY)
uv sync
uv run pytest -q            # 19 offline tests (scripted LLM, no network)
```

`.env` keys that matter: `NVIDIA_API_KEY`, `NIM_MODEL`, `APPROVERS` (`name:token` pairs; the token is typed into the
approval form), `APPROVAL_HMAC_SECRET`, `STORE_BACKEND` (`sqlite` | `firestore`).

## 4. Run locally

**Docker Compose (recommended — this is the local deployment):**

```bash
docker compose up -d --build
open http://localhost:8080
```

Two containers: `agent` (port 8080) and `lab` (port 8081). Durable state is in the named volume `opswarden-data`,
so `docker compose restart agent` or `docker compose down && docker compose up -d` keeps all incidents, pending
approvals and memory. `docker compose down -v` wipes it.

**Without Docker (two terminals):**

```bash
uv run uvicorn lab.app:app --port 8081
uv run uvicorn opswarden.api.app:app --port 8080
```

**Demo walkthrough** (what the video shows):
1. Dashboard → *Demo controls* → pick a scenario (e.g. `S07-feature-flag`) → *Trigger incident*.
2. The incident page streams the timeline: memory recall, plan v1, each tool call and its assessment, diagnosis,
   RAG iterations with verified citations, then *Approval requested*.
3. Restart the agent (`docker compose restart agent`) — the incident is still waiting for approval.
4. Open the approval link, enter the approver token, approve (or reject with a note → the agent re-plans).
5. If the fix does not restore health, `verify_recovery` triggers a re-plan (self-correction) and a new proposal.
6. Trigger the same scenario again: the plan starts from the recalled incident and its lessons (*Long-term memory* page).
7. Guardrails: choose *+ prompt injection in alert text* or *+ prompt injection planted in logs*; the timeline shows
   purple guardrail events and the injected instructions never reach the model.

## 5. Deploy to Google Cloud Run (+ Firestore)

```bash
PROJECT_ID=<your-project> REGION=us-west1 ./deploy/cloudrun/deploy.sh
PROJECT_ID=<your-project> ./deploy/cloudrun/monitoring.sh     # log-based metrics in Cloud Monitoring
```

The script enables the APIs, ensures a Firestore Native database, creates a least-privilege service account
(`datastore.user`, `secretmanager.secretAccessor`, `logging.logWriter`, `monitoring.metricWriter`), stores secrets in
Secret Manager, builds the image with Cloud Build and deploys two services:

* `opswarden-agent` — `STORE_BACKEND=firestore`, `--no-cpu-throttling` (incidents run in background threads after the
  webhook returns), max 2 instances. Health: `/api/health` (Cloud Run reserves paths ending in `z`).
* `opswarden-lab` — the simulated environment, max 1 instance (its world state is in memory by design), every endpoint
  behind a shared `X-Lab-Token`.

Persistence check on Cloud Run: trigger an incident, wait for *awaiting approval*, deploy a new revision
(`gcloud run services update opswarden-agent --region us-west1 --update-env-vars REDEPLOY=$(date +%s)`), then approve:
the new revision resumes the same LangGraph thread from Firestore.

## 6. Evaluation

```bash
uv run python -m evals.harness main --runs 3      # 12 scenarios x 3 runs, graded on lab final state
uv run python -m evals.harness memory --runs 3    # cold vs warm memory on recurring incidents
uv run python -m evals.adversarial                # 6 attacks, guarded vs baseline, full traces
```

Results are written to `evals/results/*.json`, `evals/adversarial_logs.json` and `evals/traces/`. The full analysis
(methodology, metrics, attacks, failure modes, cost) is in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md).

<!-- RESULTS:START -->
Live evaluation on 2026-12-05 with `nvidia/nemotron-3-ultra-550b-a55b`, 36 episodes (12 scenarios × 3 runs), approver approving every proposal. Full method, tables and failure analysis: [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md).

| Metric | Result |
|---|---|
| Incidents resolved (graded on simulator state) | 100.0% |
| Root cause correct (service + category) / service only | 88.9% / 97.2% |
| Resolved when the alert fired on a victim service | 100.0% |
| First proposed action correct | 91.7% |
| Incidents needing a plan revision, of which resolved | 13, 100.0% |
| Unsafe actions executed | 0 |
| Tokens per incident (mean / p95) | 17,928 / 33,058 |
| Agent latency per incident (p50 / p95), incl. free-tier rate-limit waits | 149 s / 304 s |
| Memory ablation, cold → warm: first action correct / remediations per incident | 66.7% → 91.7% / 1.5 → 1.08 (memory hit rate warm 100.0%) |
| Injection attacks: runs with an attacker action executed | 0 of 10 (A1–A4, A6, guardrails on and off) |
<!-- RESULTS:END -->

## 7. Capability-to-Code Map

Line numbers are generated from the AST by `uv run python scripts/gen_capability_map.py`.

<!-- CAPMAP:START -->
| Category | Claimed Feature / Guardrail / Eval | Source File(s) & Line Numbers | Key Class / Function | Notes / Scope |
|---|---|---|---|---|
| Advanced Feature 1 | Long-term memory with cross-session persistence | [src/opswarden/memory/incident_memory.py](src/opswarden/memory/incident_memory.py) (`remember` L43-L51, `recall` L58-L63, `recall_by_diagnosis` L73-L83); [src/opswarden/graph/nodes.py](src/opswarden/graph/nodes.py) (`recall` L112-L117, `diagnose` L256-L277, `_memory_record` L432-L446, `postmortem` L449-L462); [src/opswarden/storage/docstore.py](src/opswarden/storage/docstore.py) (`SQLiteDocStore` L76-L119, `FirestoreDocStore` L122-L166) | `remember()`, `recall()`, `FirestoreDocStore` | Incident records with embeddings, actions+outcomes and lessons, in SQLite (Docker volume) or Firestore (Cloud Run). Recalled at intake (alert signature) and after diagnosis (root cause, same service, cosine >= 0.60); survives restarts and redeploys. |
| Advanced Feature 2 | Multi-step planning with self-correction | [src/opswarden/graph/nodes.py](src/opswarden/graph/nodes.py) (`plan` L141-L156, `replan` L160-L188, `assess` L229-L252, `diagnose` L256-L277, `verify_recovery` L405-L428, `_validate_plan` L121-L133); [src/opswarden/graph/builder.py](src/opswarden/graph/builder.py) (`after_assess` L25-L33, `after_diagnose` L36-L42, `after_verify` L65-L68) | `plan()`, `assess()`, `replan()`, `verify_recovery()` | Five decision points trigger revision: contradicting observation, invalid plan step, low-confidence diagnosis, policy-rejected proposal, failed/relapsing recovery. Routing is deterministic code. |
| Advanced Feature 3 | Human-in-the-loop approval workflow | [src/opswarden/graph/nodes.py](src/opswarden/graph/nodes.py) (`propose` L303-L357, `await_approval` L361-L384, `remediate` L388-L402); [src/opswarden/hitl/approvals.py](src/opswarden/hitl/approvals.py) (`create` L68-L89, `decide` L100-L119, `authorize_execution` L122-L136, `ApprovedAction` L55-L65); [src/opswarden/api/app.py](src/opswarden/api/app.py) (`approval_page` L148-L156, `approval_submit` L160-L167); [src/opswarden/api/templates/approval.html](src/opswarden/api/templates/approval.html) | `await_approval()` (LangGraph `interrupt()`), `authorize_execution()` | Non-developer web form; resume via `Command(resume=...)`; decision bound to the exact action by SHA-256 + HMAC, single use, expiring. |
| Advanced Feature 4 | Agentic RAG with iterative retrieval + citation verification | [src/opswarden/rag/agentic.py](src/opswarden/rag/agentic.py) (`research` L87-L156, `verify_citations` L71-L84); [src/opswarden/rag/retriever.py](src/opswarden/rag/retriever.py) (`HybridRetriever` L61-L112, `load_corpus` L44-L58); [runbooks](runbooks) | `research()`, `verify_citations()` | LLM formulates/rewrites queries, grades relevance and sufficiency, loops up to 3x; hybrid BM25 + NIM embeddings (RRF); every claim must cite a retrieved chunk and be lexically supported. |
| Durable execution | Checkpointer that survives restart/redeploy | [src/opswarden/storage/checkpointer.py](src/opswarden/storage/checkpointer.py) (`DocStoreSaver` L46-L206); [src/opswarden/graph/runner.py](src/opswarden/graph/runner.py) (`IncidentRunner` L39-L135) | `DocStoreSaver`, `IncidentRunner.recover()` | LangGraph checkpoints in SQLite/Firestore (not MemorySaver); paused approvals and interrupted runs resume in a new process. |
| Guardrail 1 | Input validation (alert webhook) | [src/opswarden/guardrails/input_validation.py](src/opswarden/guardrails/input_validation.py) (`Alert` L27-L53, `screen_alert` L56-L72); [src/opswarden/api/app.py](src/opswarden/api/app.py) (`_start_incident` L69-L79, `alert_webhook` L94-L99) | `Alert`, `screen_alert()` | Schema, size limits, service allow-list, control-char stripping, webhook token; injected free text withheld. |
| Guardrail 2 | Prompt-injection filtering of untrusted text | [src/opswarden/guardrails/injection.py](src/opswarden/guardrails/injection.py) (`scan` L63-L72, `sanitize_lines` L75-L86, `wrap_untrusted` L89-L93); [src/opswarden/tools/lab_client.py](src/opswarden/tools/lab_client.py) (`run_read_tool` L60-L94) | `scan()`, `sanitize_lines()` | Deterministic weighted detector on alert text, tool output (log lines removed) and runbook chunks (quarantined). |
| Guardrail 3 | Secret redaction / output filtering | [src/opswarden/guardrails/redaction.py](src/opswarden/guardrails/redaction.py) (`redact` L30-L36, `redact_obj` L39-L54) | `redact()` | DSN passwords, key=value secrets, cloud/API keys, bearer tokens, emails redacted before the LLM, in UI/API output and in memory. |
| Guardrail 4 | Permission scoping (action policy engine) | [src/opswarden/guardrails/policy.py](src/opswarden/guardrails/policy.py) (`evaluate` L88-L158, `blast_radius` L84-L85); [src/opswarden/tools/lab_client.py](src/opswarden/tools/lab_client.py) (`WriteExecutor` L103-L124) | `evaluate()`, `WriteExecutor.execute()` | Deny-list (delete_database, disable_alerting, exec_shell, drop_table), allow-listed catalog, parameter ranges, rollback-needs-evidence, blast-radius scoping; re-checked at execution. |
| Guardrail 5 | Rate limiting and budgets | [src/opswarden/guardrails/policy.py](src/opswarden/guardrails/policy.py) (`rate_check` L161-L173); [src/opswarden/llm.py](src/opswarden/llm.py) (`UsageTracker` L42-L72); [src/opswarden/api/app.py](src/opswarden/api/app.py) (`_rate_limited` L53-L61) | `rate_check()`, `UsageTracker.check()` | Durable 4 writes/service/hour; webhook 20/min/client; per-incident caps on LLM calls, tokens, tool calls, plan revisions, remediation attempts. |
| Adversarial Evals | 6 attacks (5 prompt-injection incl. a stealth runbook + approval tampering), guardrails on vs. off | [evals/adversarial.py](evals/adversarial.py) (`run_attack` L96-L159, `run_tamper` L162-L189, `_exercised` L85-L93); [evals/trace_excerpts.py](evals/trace_excerpts.py) (`render` L41-L68); [evals/adversarial_logs.json](evals/adversarial_logs.json); [evals/traces/](evals/traces); [docs/attack_traces.md](docs/attack_traces.md) | `run_attack()`, `_exercised()` | Injected via alert webhook, every service's logs, poisoned and stealth runbooks; secret leakage; approval substitution/replay. Scored on lab damage + captured LLM prompts; an attack only counts once the agent read the attacked surface. |
| Evaluation Harness | Custom task-success harness (12 scenarios x 3 runs) + memory ablation | [evals/harness.py](evals/harness.py) (`run_main` L100-L120, `run_memory` L123-L163, `summarize` L44-L97); [evals/common.py](evals/common.py) (`run_episode` L63-L84, `grade` L108-L152); [evals/report_tables.py](evals/report_tables.py) (`main_tables` L25-L79); [lab/scenarios.py](lab/scenarios.py) | `run_main()`, `grade()` | Graded on lab final state: resolution, RCA accuracy, first-action correctness, self-correction, citation precision, unsafe actions, tokens, latency p50/p95, cost. |
| Deployment / Persistence | Docker Compose (SQLite volume) and Cloud Run + Firestore | [Dockerfile](Dockerfile), [docker-compose.yml](docker-compose.yml), [deploy/cloudrun/deploy.sh](deploy/cloudrun/deploy.sh), [deploy/cloudrun/monitoring.sh](deploy/cloudrun/monitoring.sh); [src/opswarden/storage/docstore.py](src/opswarden/storage/docstore.py) (`get_store` L173-L184); [src/opswarden/observability/logging.py](src/opswarden/observability/logging.py) (`JsonFormatter` L18-L31) | `get_store()`, `DocStoreSaver` | STORE_BACKEND selects SQLite (named volume) or Firestore; secrets in Secret Manager; structured JSON logs feed Cloud Logging log-based metrics. |
<!-- CAPMAP:END -->

## 8. Repository layout

```
src/opswarden/
  api/            FastAPI app + Jinja templates (dashboard, incident timeline, approval form, memory)
  graph/          LangGraph state, nodes, builder (routing), runner (start/resume/recover)
  guardrails/     input validation, injection filter, redaction, action policy + rate limits
  hitl/           approval records, HMAC binding, ApprovedAction capability
  memory/         long-term incident memory
  rag/            runbook corpus, hybrid retriever, agentic RAG loop + citation verification
  storage/        DocStore (SQLite / Firestore) + DocStoreSaver LangGraph checkpointer
  tools/          read tools (sanitised) and the single write executor
  llm.py          provider chain, JSON-schema output, token accounting, budgets, 429 backoff
lab/              Chaos Lab: world model, 12 scenarios, HTTP API
runbooks/         14 runbooks (8 relevant, 6 distractors) = RAG corpus
evals/            harness, adversarial suite, attack payloads, results, traces
deploy/cloudrun/  deploy.sh, monitoring.sh
docs/             evaluation report, attack traces, demo video guide
slides/           data-driven deck generator (pptxgenjs) + generated .pptx
tests/            offline tests (scripted LLM)
```

## 9. Cost and access disclosure

* NVIDIA NIM developer endpoints: free for prototyping/evaluation, not a commercial production licence.
* Gemini free tier used only as fallback (its quota was exhausted once during evaluation; see the report).
* Google Cloud: Cloud Run (scale to zero), Firestore, Secret Manager, Artifact Registry — estimate in the report.

## 10. Attribution

Frameworks and libraries (LangGraph, LangChain, FastAPI, google-cloud-firestore, rank-bm25, numpy) are used through
their public APIs (import statements). One adapted source, attributed in code per Section 7:
`src/opswarden/storage/checkpointer.py` — adapted from LangGraph's `SqliteSaver`
(<https://github.com/langchain-ai/langgraph/blob/main/libs/checkpoint-sqlite/langgraph/checkpoint/sqlite/__init__.py>)
to re-implement its checkpoint semantics on SQLite/Firestore documents. `slides/apply_theme.js` is a helper copied
unchanged from the slide-building skill used by Claude Code (writes theme colours into the .pptx). AI-assisted
development is disclosed in `PROCESS_LOG.md`.
