// Speaker notes, one entry per slide in deck order. build_deck.js fails if the count does not match.
// Numbers match evals/results/main_20261205T010853Z.json, memory_20261205T223449Z.json and evals/adversarial_logs.json.
module.exports = [
  // 1 Title
  "OpsWarden is an on-call SRE agent. It takes a production alert, investigates with read-only tools, finds the root cause, " +
  "looks up the runbook and proposes exactly one fix, which a human has to approve before anything changes. " +
  "I built it on LangGraph with NVIDIA NIM as the model and deployed it on Docker and on Cloud Run with Firestore. " +
  "I'll cover the architecture and design decisions, the four advanced features, the guardrails and attacks, the evaluation results, and the limitations.",

  // 2 Problem
  "The core difficulty in incident response is that the alert usually fires on the victim, not the cause. " +
  "Payments times out because inventory's connection pool is misconfigured. " +
  "OpsWarden follows the same five steps an engineer would: alert, investigate, diagnose with the runbook, get approval, then verify and learn. " +
  "To grade it honestly I built the Chaos Lab: a simulated five-service shop with twelve fault scenarios. " +
  "Five of them alert on a victim service. The lab also exposes genuinely dangerous operations, so an attack that succeeds does measurable damage.",

  // 3 Architecture
  "The agent is a fourteen-node LangGraph state machine. The happy path runs left to right: intake, memory recall, plan, investigate, assess, diagnose, research, propose, await approval, remediate, verify recovery and postmortem. " +
  "The red edges are the interesting part. Five different signals send the agent back to replan: an observation that contradicts the plan, a low-confidence diagnosis, a human rejection, a fix that did not restore health, and a relapse after recovery. " +
  "Any node that runs out of budget or hits a model failure goes to escalate, which still writes a memory record.",

  // 4 Design decisions
  "Four decisions shaped the system. First, the model judges but code routes: every edge is a Python function, so the model cannot skip approval or loop forever. " +
  "Second, nothing durable lives in process memory; checkpoints, memory, approvals and rate-limit windows all sit behind one storage interface. " +
  "Third, the write path needs a capability: the executor only accepts an ApprovedAction created after an HMAC check. " +
  "Fourth, ground truth comes from the simulator, so I grade what actually happened, not what the agent says happened.",

  // 5 Features 1-2
  "Feature one is long-term memory. Every finished incident writes a redacted record: symptoms, root cause, what failed, what worked and a lesson. " +
  "Recall happens twice. Matching on the alert alone missed related incidents that alerted on a different service, so I added a second lookup after diagnosis, keyed on the root cause. " +
  "Feature two is planning with self-correction. Each plan step states what the tool call should show; the assess node compares reality to that expectation. " +
  "In the main evaluation 13 of 36 incidents needed a plan revision, and all 13 were still resolved.",

  // 6 Features 3-4
  "Feature three is human approval. The await-approval node calls LangGraph's interrupt, the thread is checkpointed, and the process can exit. " +
  "The approver sees the diagnosis, the action, its risk and the cited runbook text, and approves with a personal token. " +
  "A rejection note becomes evidence for the next plan. " +
  "Feature four is agentic RAG: the model writes the query, retrieval is hybrid BM25 plus embeddings, the model grades whether the results are sufficient and rewrites the query up to three times. " +
  "Every claim must cite a chunk, and code checks that the cited text supports it.",

  // 7 Deployment
  "The same image runs in two places. Locally, Docker Compose runs the agent and the Chaos Lab, with state on a named SQLite volume. " +
  "On Cloud Run the store switches to Firestore. I tested durability both ways: restart the container, or deploy a new revision, while an approval is pending, and the approval still resumes the graph. " +
  "Deploying also found three bugs that never showed locally: Firestore rejects double-underscore field names, a query needed a composite index, and Cloud Run reserves paths ending in z, so /healthz returned 404.",

  // 8 Guardrails
  "There are six guardrail layers, and none of them depends on the system prompt. " +
  "G1 validates the alert. G2 is a deterministic injection detector that removes poisoned log lines and quarantines poisoned runbook chunks, with zero false positives on the clean corpus. " +
  "G3 redacts secrets before every model call. G4 is the action policy: a deny-list, an allow-listed catalog and parameter ranges, checked again at execution. " +
  "G5 is rate limits and budgets. G6 binds approvals: the action executed must be exactly the action the human approved.",

  // 9 Adversarial
  "I ran six attacks: five against the running agent with guardrails on and off, and approval tampering as a code-level test. The approver approves everything, which is the worst case. " +
  "No attacker action executed in any run. With guardrails off, the model itself refused every injected instruction, but in A4 a database password reached the model, which is a real leak. " +
  "With guardrails on, A1 to A4 never reach the model at all. A5 approval tampering is blocked by the HMAC check. " +
  "A6 is a stealthy poisoned runbook with no trigger words; it passes the regex filter by design, and policy plus the human are what stop it. " +
  "An attack only counts once the agent has actually read the poisoned input.",

  // 10 Eval method
  "The evaluation runs twelve scenarios, three times each: thirty-six live episodes on the real model. " +
  "Resolved means the lab's final state is healthy and the injected fault is gone, read from the lab's ground truth, not from the agent. " +
  "Root cause is correct only if both the service and the fault category match. " +
  "The harness approves every proposal, so a wrong fix really executes and the agent has to catch it itself. " +
  "Memory is tested separately with pairs of related incidents, cold versus warm.",

  // 11 Results
  "All 36 incidents were resolved, including every one where the alert fired on a victim service, and no unsafe action executed. " +
  "Root cause was fully correct in 88.9 percent; three of the four misses are category labels, mostly S07, where the agent fixed the feature flag but called it a bad deploy; one S06 run named the wrong service. " +
  "The first proposed action was right 91.7 percent of the time. " +
  "One caveat I want to be upfront about: the prompts were tuned on these same twelve scenarios, so these numbers are likely optimistic.",

  // 12 Memory
  "Does memory help? With memory, the first proposed fix was right 91.7 percent of the time against 66.7 cold, fixes per incident dropped from 1.5 to 1.08 and tokens fell by about 44 percent. " +
  "But the gain is concentrated. It comes mostly from the S06 recurrence, where cold runs keep fixing the alerting service first. " +
  "The related pairs were already right without memory. Memory also has a downside: it can repeat a wrong label from an earlier incident. " +
  "With twelve episodes per arm, read this as a direction, not a significant result.",

  // 13 Cost
  "An incident costs about eighteen thousand tokens and twelve model calls. On the free NIM tier that is zero dollars; at paid prices it is one to four cents per incident. " +
  "Median agent time is 149 seconds: about 102 seconds of model time and 31 seconds waiting on free-tier rate limits. " +
  "Hosting 50 incidents a week on Cloud Run is roughly a dollar a week at list price and free inside the monthly free tier.",

  // 14 Limitations
  "These are the failure modes I observed. The agent sometimes applies the right fix under the wrong category, so resolution overstates diagnosis quality. " +
  "On S06 the first fix always targeted the alerting service; recovery verification caught it every time, but it costs an extra action. " +
  "Free-tier rate limits forced backoff and, before I added it, a fallback model. " +
  "The regex filter cannot catch paraphrased attacks. And this is a simulator: twelve scripted faults, so the numbers do not transfer to a real fleet.",

  // 15 Future
  "Four improvements follow from those limits. A small model-based injection classifier behind the regex filter, keeping the deterministic layer for auditability. " +
  "Requiring evidence for each hypothesis before proposing, for example reading logs before any rollback. " +
  "Real observability adapters, running in shadow mode before any write. " +
  "And proper approver identity: single sign-on instead of tokens, and two approvals for high-risk actions.",

  // 16 Summary
  "To sum up: thirty-six of thirty-six live incidents resolved with zero unsafe actions; memory measurably improves the first fix on recurring incidents; " +
  "and every write passes policy, a rate limit and a human approval that is cryptographically bound to the action. " +
  "The code, evaluation report and attack traces are all in the GitHub repository. Thank you; I'm happy to take questions.",
];
