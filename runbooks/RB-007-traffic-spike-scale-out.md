# RB-007: Traffic spike and CPU saturation (scale out)
Services: checkout, payments, inventory
Tags: traffic, cpu, saturation, queue depth, 503, scale, capacity

## 1. Symptoms
cpu_pct above 90%, rps several times above baseline, request queue depth warnings and load shedding (503) without application exceptions. Often correlated with a marketing campaign.

## 2. Diagnosis
get_metrics shows high rps and cpu with normal memory; get_logs shows queue depth and saturation rather than stack traces; deploy history is unchanged.

## 3. Remediation
Scale out with scale_service(service, replicas). Target replicas = current replicas x (observed rps / baseline rps) / 2, rounded up, with a minimum of 4 for checkout during campaigns. The allowed range is 1 to 8. Never scale to 0.

## 4. Verification
cpu_pct below 80% and p99 latency below 800 ms for three checks.
