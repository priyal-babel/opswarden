# RB-005: Bad feature flag rollout
Services: checkout
Tags: feature flag, rollout, pricing, ZeroDivisionError, kill switch

## 1. Symptoms
Errors begin abruptly at a point in time with no deploy, in a code path guarded by a feature flag (for example PricingEngineV2). Logs mention the flag and the rollout percentage.

## 2. Diagnosis
Use get_config to read feature_flags and get_logs to correlate the exceptions with the flag's code path. Confirm that the running version did not change (get_deploy_history), which rules out a deploy.

## 3. Remediation
Turn the flag off with toggle_feature_flag(flag, false). Flags are kill switches; this is faster and safer than a rollback. Do not roll back the service for a flag-gated failure.

## 4. Verification
Error rate on the affected service under 2% within three checks after the flag is off.
