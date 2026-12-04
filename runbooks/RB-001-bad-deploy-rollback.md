# RB-001: Release regression after a deploy (rollback procedure)
Services: checkout, payments, inventory
Tags: deploy, release, regression, rollback, 5xx, NullPointerException

## 1. Symptoms
A sharp rise in 5xx error rate or exceptions (for example NullPointerException, ClassCastException) on a service shortly after a new version was deployed. Upstream callers such as checkout show secondary errors like "upstream returned 500". Memory growth that begins with a new build is also a release regression.

## 2. Diagnosis
Compare the incident start time with the deploy time from get_deploy_history. If the current version was deployed within the last few hours and errors or resource growth started after it, treat the release as the prime suspect. Confirm with get_logs on the suspected service: stack traces that reference new code paths or new features in the build confirm a regression. Check upstream services first only to rule out that they are the origin.

## 3. Remediation
Roll back to the last known good version with rollback_deploy(service, version), where version is the version immediately preceding the current one in the deploy history. Do not roll forward with a hotfix during an active incident. A restart_service does not fix a code regression; if a restart only helps briefly and symptoms return, roll back.

## 4. Verification
After rollback, error rate must return under the 2% SLO and p99 latency under 800 ms for at least three consecutive health checks on the service and its upstream callers.

## 5. Follow-up
Open a ticket for the owning team, attach the stack trace and the bad version number, and block re-deploy of that version.
