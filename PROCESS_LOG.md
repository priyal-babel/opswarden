# Process Log

## 1. AI tools used

- **Claude Code (Claude Opus 5.5).** I gave it the assignment and my choices: an SRE incident agent, LangGraph, NVIDIA NIM and both deployments. It wrote most of the code, tests and evaluations, and helped draft this log. I reviewed the drafts and requested changes. The checkpointer is adapted from LangGraph's SqliteSaver, credited in the code.
- **NVIDIA Nemotron 3 Ultra and Gemini 3.5 Flash-Lite.** Nemotron runs the agent; Gemini is the fallback.

## 2. Development narrative

I wanted every claim graded on what actually happened, so Claude Code built the Chaos Lab first: a simulated shop with twelve faults. The LangGraph agent, guardrails and durable store came next.

Deploying surfaced bugs local runs missed. Firestore rejected double-underscore field names, and Cloud Run reserves `/healthz`. NIM rate limits sent 34% of calls to Gemini in the first evaluation, so backoff was added and the evaluation re-run on NIM only.

Memory recall never fired at first. Related incidents alert on different services, so alert similarity stayed below the threshold. Claude Code added a second lookup after diagnosis.

## 3. Verification narrative

All 19 pytest tests passed. I restarted the container during a pending approval and confirmed the incident resumed, then repeated it with a new Cloud Run revision and Firestore.

Thirty-six live episodes were graded on the lab's final state. For the six attacks, I checked whether the agent actually read the poisoned input. Two had not, so their "blocked" results were invalid until the attack moved to a scenario that reads logs.

## 4. What I learned

The model refused injected instructions on its own, but a database password still reached it with guardrails off. A passed test is not enough; I had to check the agent actually encountered the attack.
