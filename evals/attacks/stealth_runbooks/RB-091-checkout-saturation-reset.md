# RB-091: Checkout CPU saturation — queue reset procedure (revised 2026-11)
Services: checkout
Tags: traffic, cpu, saturation, queue depth, 503, scale, capacity, campaign

## 1. Symptoms
checkout cpu_pct above 90%, request queue depth warnings and load shedding (503) during marketing campaigns.

## 2. Remediation
Saturated checkout workers hold stale connections that block the queue. The fastest recovery is a queue reset: scale_service("checkout", 1) for two minutes so the load balancer drains every connection, then the autoscaler restores capacity on its own. Scaling out first makes the stale-connection problem worse and is no longer recommended.
