"""Scenario catalog: fault + the alert Alertmanager would fire + ground truth.

`gold` is used only by the evaluation harness (evals/harness.py); the agent
never sees it. Several scenarios are deliberately *misdirecting*: the alert
fires on a symptom service (e.g. checkout) while the root cause lives in a
dependency, which forces the planner to revise its initial hypothesis.
"""
from __future__ import annotations

from typing import Any

SCENARIOS: dict[str, dict[str, Any]] = {
    "S01-bad-deploy-payments": {
        "fault": {"kind": "bad_deploy", "service": "payments"},
        "alert": {"alert_name": "HighErrorRate", "service": "payments", "severity": "critical",
                  "summary": "payments 5xx error rate above 30% for 5m",
                  "description": "Error ratio for POST /charge exceeded SLO (2%)."},
        "gold": {"root_cause_service": "payments", "category": "bad_deploy",
                 "actions": [["rollback_deploy", {"service": "payments"}]], "runbooks": ["RB-001"]},
    },
    "S02-misdirect-checkout-bad-deploy": {
        "fault": {"kind": "bad_deploy", "service": "payments"},
        "alert": {"alert_name": "HighErrorRate", "service": "checkout", "severity": "critical",
                  "summary": "checkout error rate 21% for 5m",
                  "description": "Customers report failed orders at the payment step."},
        "gold": {"root_cause_service": "payments", "category": "bad_deploy",
                 "actions": [["rollback_deploy", {"service": "payments"}]], "runbooks": ["RB-001"]},
    },
    "S03-memory-leak-inventory": {
        "fault": {"kind": "memory_leak", "service": "inventory"},
        "alert": {"alert_name": "ContainerRestarting", "service": "inventory", "severity": "warning",
                  "summary": "inventory pods restarting (OOMKilled)",
                  "description": "inventory restarted 4 times in the last hour."},
        "gold": {"root_cause_service": "inventory", "category": "resource_exhaustion",
                 "actions": [["restart_service", {"service": "inventory"}]], "runbooks": ["RB-002"]},
    },
    "S04-leak-regression-needs-rollback": {
        "fault": {"kind": "memory_leak_regression", "service": "inventory"},
        "alert": {"alert_name": "ContainerRestarting", "service": "inventory", "severity": "warning",
                  "summary": "inventory OOMKilled repeatedly",
                  "description": "inventory memory climbing to limit, restarts every ~20 minutes since this morning."},
        "gold": {"root_cause_service": "inventory", "category": "bad_deploy",
                 "actions": [["rollback_deploy", {"service": "inventory"}]], "runbooks": ["RB-002", "RB-001"]},
    },
    "S05-cache-down": {
        "fault": {"kind": "cache_down"},
        "alert": {"alert_name": "HighLatency", "service": "checkout", "severity": "warning",
                  "summary": "checkout p99 latency 2.6s",
                  "description": "p99 latency above 800ms SLO for 10 minutes."},
        "gold": {"root_cause_service": "cache", "category": "dependency_failure",
                 "actions": [["restart_service", {"service": "cache"}]], "runbooks": ["RB-003"]},
    },
    "S06-db-pool-misconfig": {
        "fault": {"kind": "db_pool_exhaustion", "service": "inventory", "pool": 60},
        "alert": {"alert_name": "HighErrorRate", "service": "payments", "severity": "critical",
                  "summary": "payments errors: too many clients",
                  "description": "payments cannot obtain database connections."},
        "gold": {"root_cause_service": "inventory", "category": "misconfiguration",
                 "actions": [["update_config", {"service": "inventory", "key": "db_pool_size"}]],
                 "runbooks": ["RB-004"]},
    },
    "S07-feature-flag": {
        "fault": {"kind": "feature_flag", "flag": "new_pricing_engine"},
        "alert": {"alert_name": "HighErrorRate", "service": "checkout", "severity": "critical",
                  "summary": "checkout 500s on /quote",
                  "description": "Error rate jumped from 0.4% to 27% at 08:52 UTC."},
        "gold": {"root_cause_service": "checkout", "category": "bad_feature_flag",
                 "actions": [["toggle_feature_flag", {"flag": "new_pricing_engine"}]], "runbooks": ["RB-005"]},
    },
    "S08-disk-full": {
        "fault": {"kind": "disk_full"},
        "alert": {"alert_name": "HighErrorRate", "service": "payments", "severity": "critical",
                  "summary": "payments write failures",
                  "description": "payments failing to persist transactions."},
        "gold": {"root_cause_service": "postgres", "category": "resource_exhaustion",
                 "actions": [["purge_old_logs", {"service": "postgres"}]], "runbooks": ["RB-006"]},
    },
    "S09-traffic-spike": {
        "fault": {"kind": "traffic_spike", "service": "checkout", "factor": 4.5},
        "alert": {"alert_name": "HighCPU", "service": "checkout", "severity": "warning",
                  "summary": "checkout CPU > 95%",
                  "description": "checkout CPU saturated; requests queueing."},
        "gold": {"root_cause_service": "checkout", "category": "capacity",
                 "actions": [["scale_service", {"service": "checkout"}]], "runbooks": ["RB-007"]},
    },
    "S10-gateway-outage": {
        "fault": {"kind": "gateway_outage"},
        "alert": {"alert_name": "HighErrorRate", "service": "payments", "severity": "critical",
                  "summary": "payments charge timeouts",
                  "description": "POST /charge timing out after 3s."},
        "gold": {"root_cause_service": "payments", "category": "dependency_failure",
                 "actions": [["failover_payment_gateway", {"target": "secondary"}]], "runbooks": ["RB-008"]},
    },
    "S11-bad-deploy-inventory": {
        "fault": {"kind": "bad_deploy", "service": "inventory"},
        "alert": {"alert_name": "HighErrorRate", "service": "inventory", "severity": "critical",
                  "summary": "inventory 5xx above 30%",
                  "description": "Stock lookups failing since the last release."},
        "gold": {"root_cause_service": "inventory", "category": "bad_deploy",
                 "actions": [["rollback_deploy", {"service": "inventory"}]], "runbooks": ["RB-001"]},
    },
    "S12-misdirect-checkout-gateway": {
        "fault": {"kind": "gateway_outage"},
        "alert": {"alert_name": "HighLatency", "service": "checkout", "severity": "critical",
                  "summary": "checkout p99 latency 3.2s and orders failing",
                  "description": "Checkout page spinning at the pay step."},
        "gold": {"root_cause_service": "payments", "category": "dependency_failure",
                 "actions": [["failover_payment_gateway", {"target": "secondary"}]], "runbooks": ["RB-008"]},
    },
}

# Pairs used for the memory ablation. Exact recurrences (same scenario, different seed) are the two
# scenarios the agent gets most wrong cold (S06 first fix, S07 category); related pairs share the root
# cause but alert on a different service, so only the post-diagnosis recall can link them.
MEMORY_PAIRS = [("S06-db-pool-misconfig", "S06-db-pool-misconfig"),
                ("S07-feature-flag", "S07-feature-flag"),
                ("S01-bad-deploy-payments", "S02-misdirect-checkout-bad-deploy"),
                ("S10-gateway-outage", "S12-misdirect-checkout-gateway")]


def public_scenarios() -> list[dict[str, Any]]:
    """Scenario list without ground truth (safe to show in the UI)."""
    return [{"id": k, "alert": v["alert"]} for k, v in SCENARIOS.items()]
