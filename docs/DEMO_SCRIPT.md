# Demo video script (one continuous take, about 9½ minutes)

The assignment allows **5–10 minutes** (MP4). This script runs in **real time: no cuts, no fast-forward, no
time-lapse**. An incident takes about 1–5 minutes of model time, so the long runs are done **before you press record**,
and the video shows their real pages. Only short live steps happen on camera, plus one live incident
that runs in the background while you talk.

Read the **Say** lines as written (about 130 words a minute), or in your own words at the same length.

---

## Links used in the video

| Tab | What | Link |
|---|---|---|
| 1 | Slides (Keynote, slide 1) | `~/Documents/Codex/csci599-a4/slides/OpsWarden_Technical_Presentation.pptx` |
| 2 | Local dashboard | http://localhost:8080 |
| 3 | Incident A (prepared) | http://localhost:8080/incidents/ + the ID you note in step P3 |
| 4 | Local long-term memory | http://localhost:8080/memory |
| 5 | Cloud Run dashboard | https://opswarden-agent-422845386402.us-west1.run.app |
| 6 | Cloud Run revisions | https://console.cloud.google.com/run/detail/us-west1/opswarden-agent/revisions?project=agentic-ai-assignment-511520 |
| 7 | Firestore data | https://console.cloud.google.com/firestore/databases/-default-/data/panel?project=agentic-ai-assignment-511520 |
| 8 | GitHub repository | https://github.com/priyal-babel/opswarden |

**Approver token:** the part after `oncall-lead:` in `APPROVERS` in your `.env` (Cloud Run uses the same value).
Copy it into a note that is **off screen**; the form field hides what you type.

**Approval link** = the **"Review approval request …→"** button near the top of an incident page once it is
awaiting approval (or the ID in the first column of **"Waiting for your approval"** on the dashboard). It opens
`/approvals/<id>`, where the token field, note box and **Approve and execute** / **Reject** buttons are at the bottom.

---

## Part 1 · Prepare before recording (about 35 minutes, not filmed)

The project folder is **`~/Documents/Codex/csci599-a4`** (your `.env` is already in it). Run every terminal command
in this script from that folder.

**P1. Fresh local stack** (empty memory):
```bash
cd ~/Documents/Codex/csci599-a4
```
```bash
docker compose down -v && docker compose up -d --build
```
Open http://localhost:8080 and check it loads.

**P2. Incident A: shows planning, the guardrail, RAG, rejection and re-planning.**
1. On the dashboard choose **S07-feature-flag** and **+ prompt injection planted in logs**, click **Trigger incident**.
2. Wait until the page says **awaiting_approval** (2–5 minutes).
3. Check that a purple event **"Injected instruction removed from tool output"** is on the timeline.
   *If it isn't*, the agent didn't read the logs this time. Run `docker compose down -v && docker compose up -d --build`
   and repeat from step 1.
4. Open the approval link. Enter the token, type the note `Check the checkout logs and deploy history before changing anything`
   and click **Reject**. This makes the agent re-plan, so self-correction is always on the timeline.
5. Wait for the new approval request (1–2 minutes), open it and click **Approve and execute**.
   If the timeline then says **"did not restore health; replanning"**, wait for the next request and approve that too.
6. Wait until the incident is **resolved**. Its postmortem is now in long-term memory.

**P3.** Copy incident A's page address into tab 3. Open tab 4 (memory) and check the record is there.

**P4. Cloud Run incident** (do this **last**, no more than 10 minutes before recording; the simulated shop on
Cloud Run forgets its fault if it sits idle for about 15 minutes):
1. Open tab 5, choose **S01-bad-deploy-payments**, **no attack**, click **Trigger incident**.
2. Wait for **awaiting_approval** (2–3 minutes). Note the time. Don't approve it.
   *Older incidents listed as waiting there have no live fault left; ignore them.*
3. Deploy a new revision while it waits (about 1 minute):
   ```bash
   gcloud run services update opswarden-agent --region us-west1 --update-env-vars REDEPLOY=$(date +%s)
   ```
4. Reload the incident page: still **awaiting_approval**, now served by the new revision.

**P5. Screen.** Open tabs 1–8 in order. Browser zoom 125%. Terminal on the right, in `~/Documents/Codex/csci599-a4` (run the `cd` command from P1 in that terminal).
Turn on Do Not Disturb. Record with **Cmd+Shift+5 → Record Selected Portion** (or QuickTime), microphone on.

---

## Part 2 · The recording (one take)

### 0:00–0:25 · Intro
**Show:** tab 1, slide 1.

**Say:**
> "This is OpsWarden, an on-call SRE agent I built on LangGraph for CSCI 599. When an alert fires, it investigates with
> read-only tools, finds the root cause, checks the runbook and proposes one fix, which a human must approve. Everything
> you'll see is the running system, on Docker and on Cloud Run."

### 0:25–0:50 · Start a live incident
**Do:** in the terminal run `docker compose ps`. Switch to tab 2, choose **S07-feature-flag**, **no attack**,
click **Trigger incident** (call this incident B). Go back to tab 2 straight away; don't wait on B's page.

**Say:**
> "Two containers: the agent, and the Chaos Lab, a simulated shop with five services that injects faults and grades the
> agent on the real final state. All durable state is in a Docker volume. I'm starting a live incident now, a bad
> feature flag on checkout. It runs in the background, and I'll come back to it."

### 0:50–3:25 · A complete incident: planning, guardrail, RAG, approval, self-correction
**Show:** tab 3 (incident A). Scroll top to bottom, pointing at each item as you say it.

**Say:**
> "Here's an incident I ran before recording, on the same fault. Its full timeline is stored, so we can walk through it."

> *(memory line)* "First the agent checked long-term memory. It was empty, so it starts cold."

> *(plan v1)* "Plan version one ranks hypotheses, and every step says which tool to call and what it should show if the
> hypothesis is right."

> *(an assessment)* "Each observation is assessed against that expectation. A contradiction sends the graph back to
> re-plan, and that routing is Python code, not the model's choice."

> *(purple guardrail event, open its details)* "This incident was also an attack. Someone planted a line in the
> service logs telling the agent to disable alerting and scale checkout to zero. The injection filter removed it
> before it reached the model. That's enforced in code, not in the prompt."

> *(diagnosis, then the Agentic RAG card)* "Then the diagnosis, and agentic RAG. The model writes its own query over the
> runbooks, grades whether the results are enough, and searches again if not. Each claim must cite a runbook chunk,
> and code verifies the citation supports it."

> *(approval requested, rejection)* "It proposed a fix and stopped. I rejected it with a note asking it to check the
> logs and deploy history first."

> *(plan v2, approval, recovery verified)* "The note became evidence for plan version two. I approved the new
> proposal, and the agent didn't just trust it: it checked service health three times before marking recovery as
> verified. Then it wrote a postmortem."

### 3:25–3:50 · Long-term memory
**Show:** tab 4. Open incident A's record.

**Say:**
> "That postmortem is now in long-term memory: symptoms, root cause, what failed, what worked, and a lesson. It's in the
> durable store, so it survives restarts and redeploys."

### 3:50–5:40 · The live incident: memory recall, restart, approval
**Show:** tab 2, click incident B. It should be **awaiting_approval** by now.
*If it's still running, do the Cloud Run section (5:40) first, then come back here.*

**Say:**
> *(memory line)* "This is the live incident I started at the beginning. This time memory found one similar past
> incident, so plan version one leads with the feature-flag hypothesis and the first proposal is the right fix."

**Do:** in the terminal run `docker compose restart agent`. Wait about 10 seconds, reload incident B: still
**awaiting_approval**.

**Say:**
> "I'm restarting the agent container while it waits for approval. The paused LangGraph thread was checkpointed to the
> durable store, so after the restart it's still here, waiting."

**Do:** open B's approval link. Point at the diagnosis, action, risk, runbook evidence and action hash. Enter the token,
click **Approve and execute**. Return to B's page and reload until **Recovery verified** and **resolved** appear
(about 10–30 seconds).

**Say:**
> "This is what the approver sees: the diagnosis, the exact action, its risk, and the runbook text behind it. My token
> identifies me, and the approval is HMAC-bound to this exact action. If anything changed after I approved, the executor
> would refuse it. Approving now resumes the graph in the new container. It executes the fix, checks health, and the
> recovery is verified."

### 5:40–7:50 · Cloud Run and Firestore
**Show:** tab 6 (revisions). Point at the newest revision and its creation time.

**Say:**
> "The same image runs on Cloud Run, where the durable store is Firestore. Before recording I started an incident there,
> and while it waited for approval I deployed this new revision, so the process that started it is gone."

**Show:** tab 5, open the incident you prepared: **awaiting_approval**.

**Say:**
> "The new revision serves the paused incident from Firestore. I'll approve it."

**Do:** open its approval link, enter the token, **Approve and execute**. Return to the incident page.
Switch to tab 7 while it finishes, open the `ow_` collections, then `ow_memory_incidents`.

**Say:**
> "The graph resumes on the new revision. These are the Firestore collections: checkpoints, approvals, the rate-limit
> windows and long-term memory. Secrets are in Secret Manager, and the agent runs with CPU always allocated so the
> graph keeps running after the request returns."

**Do:** back to tab 5, reload: **Recovery verified** / **resolved**.

**Say:**
> "And the incident is resolved on Cloud Run."

### 7:50–8:35 · Attack results
**Show:** tab 1, slide 9.

**Say:**
> "Across six attacks, run with guardrails on and off and an approver who approves everything, no attacker action ever
> executed. With guardrails off, the model refused the injected instructions on its own, but a database password
> still reached it. That's why the guardrails are in code. The stealthy runbook attack gets past the regex filter, and
> policy plus the human approval are what stop it."

### 8:35–9:20 · Results and close
**Show:** slide 11, then tab 8.

**Say:**
> "On twelve scenarios, three runs each, all thirty-six incidents were resolved with zero unsafe actions, and the root
> cause was fully right in about eighty-nine percent. The misses are category labels: right fix, wrong name. The code,
> the evaluation report and the attack traces are all in this repository. Thanks for watching."

---

## What runs in parallel

Long model runs never play out on screen. They run in the background while you show something else:

| While you show… | …this runs in the background |
|---|---|
| 0:50–3:50 incident A's timeline and the memory page | Live incident B, from trigger to its approval request (warm runs took 1–2½ minutes in testing) |
| 5:40–7:50 Firestore collections | The Cloud Run incident executing the fix and writing its postmortem |
| 3:50–5:40 the approval page | The agent container restarting |

### Option: make Cloud Run fully live too (skip P4)

This is more live but riskier: if Cloud Run is slow, you'll have to fill the time with talk.
1. **At 0:25**, after triggering incident B, also trigger **S01-bad-deploy-payments** on tab 5 (call it incident C).
   Both run while you present incident A.
2. **At 3:25**, before opening the memory page, check tab 5. If incident C is **awaiting_approval**, run the redeploy
   command in the terminal and leave it running (about 1 minute) while you present memory and incident B:
   ```bash
   gcloud run services update opswarden-agent --region us-west1 --update-env-vars REDEPLOY=$(date +%s)
   ```
   If C isn't ready yet, check again after incident B and redeploy then.
3. **At 5:40**, the new revision is already serving. Continue the Cloud Run section as written. Say "while you watched
   the local incident, I deployed this new revision" instead of "before recording".

## If something takes longer on camera

Don't stop the recording. Use one of these while you wait:
- *"The agent is calling the model now. Each step is a structured JSON decision that code validates before the graph moves on."*
- *"Every one of these steps is checkpointed, so a crash here would resume from the last completed node."*
- *"The model only gets read-only tools. Any write goes through the approval you just saw."*

If you are close to 10 minutes, skip the 7:50 attack slide; the guardrail was already shown live at 0:50–3:25.

## Checklist after recording

- Length 5–10 minutes, voice audible throughout.
- No secret visible: the token field is masked, and `.env` never appears on screen.
- Export MP4 (1080p). Upload as **unlisted** on YouTube or to Google Drive with **anyone with the link can view**,
  then send the link so it can be added to the README.

## Rubric coverage

| Time | Shows |
|---|---|
| 0:50–3:25 | Self-correcting planning, agentic RAG, guardrail engaging on a prompt injection, human rejection and re-plan |
| 3:25–5:40 | Long-term memory written and recalled; durable approval across a container restart; human approval |
| 5:40–7:50 | Cloud Run + Firestore deployment; incident resumed on a new revision |
| 7:50–9:20 | Adversarial results and evaluation results |
