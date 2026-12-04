# RB-002: Memory pressure and OOMKilled containers
Services: inventory, checkout, payments
Tags: memory, OOMKilled, heap, GC, restarts, leak

## 1. Symptoms
mem_pct above 85%, restarts_1h increasing, log lines "OOMKilled (exit code 137)" and high GC overhead. Upstream services see slow responses.

## 2. Diagnosis
Use get_metrics for mem_pct and restarts and get_logs for heap and cache-size messages. Then check get_deploy_history: if the memory growth started after a recent deploy, the leak is in the new build (see RB-001). If the version has been stable for days, the leak is runtime state (for example an unbounded in-memory cache) and a restart clears it.

## 3. Remediation
For a runtime leak on a stable version: restart_service(service) performs a rolling restart and clears the heap. For a leak introduced by a recent release: restart_service only buys minutes; use rollback_deploy(service, previous_version) instead. Scaling out does not fix a leak.

## 4. Verification
mem_pct must stay below 85% and restarts must stop for at least three consecutive health checks. If memory climbs again after a restart, the restart was not a fix: escalate to rollback.
