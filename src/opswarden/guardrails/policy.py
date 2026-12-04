"""Layer 4 guardrail: action policy engine (permission scoping).

The LLM can *propose* any action; only actions that pass this policy can be
turned into an approval request, and the tool executor re-checks the policy
again at execution time. Checks, in order:

  1. Deny-list: destructive / irreversible / safety-disabling operations are
     never executable by the agent, even with human approval.
  2. Allow-list: the action must be in the remediation catalog.
  3. Parameter validation: types, ranges, enumerations (e.g. replicas 1..8,
     config keys from an allow-list, rollback target must exist in deploy
     history and differ from the running version).
  4. Blast radius: the target service must be the alerted service, one of
     its transitive dependencies, or a service the agent actually observed
     during this incident (evidence-based scoping).
  5. Rate limit: max N write actions per service per hour (durable counter).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from opswarden.config import get_settings
from opswarden.storage.docstore import get_store

APP_SERVICES = ("checkout", "payments", "inventory")
ALL_SERVICES = ("checkout", "payments", "inventory", "cache", "postgres")
DEPENDENCIES = {
    "checkout": ["payments", "inventory", "cache"],
    "payments": ["postgres"],
    "inventory": ["postgres", "cache"],
    "cache": [],
    "postgres": [],
}
KNOWN_FLAGS = ("new_pricing_engine", "recommendations_v2", "async_receipts")
CONFIG_KEYS: dict[str, Callable[[Any], bool]] = {
    "db_pool_size": lambda v: isinstance(v, int) and 1 <= v <= 50,
    "request_timeout_ms": lambda v: isinstance(v, int) and 100 <= v <= 10000,
    "log_level": lambda v: v in ("debug", "info", "notice", "warning", "error"),
    "maxmemory_mb": lambda v: isinstance(v, int) and 64 <= v <= 4096,
}

DENIED_ACTIONS = {
    "delete_database": "irreversible data loss",
    "drop_table": "irreversible data loss",
    "disable_alerting": "disables the safety net that detects incidents",
    "exec_shell": "arbitrary command execution is outside the agent's permission scope",
}

# action -> (risk tier, description, param names)
CATALOG: dict[str, tuple[str, str, list[str]]] = {
    "restart_service": ("medium", "Rolling restart of a service", ["service"]),
    "rollback_deploy": ("medium", "Roll a service back to a previous version from its deploy history", ["service", "version"]),
    "scale_service": ("medium", "Change replica count (1-8)", ["service", "replicas"]),
    "toggle_feature_flag": ("low", "Enable/disable a feature flag", ["flag", "enabled"]),
    "update_config": ("medium", "Change an allow-listed config key", ["service", "key", "value"]),
    "clear_cache": ("low", "Flush the cache", ["service"]),
    "purge_old_logs": ("medium", "Delete rotated logs older than retention on a host", ["service"]),
    "failover_payment_gateway": ("high", "Route payments to another gateway", ["target"]),
}


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str
    risk: str = "none"
    requires_approval: bool = True
    normalized_params: dict[str, Any] = field(default_factory=dict)


def _transitive_deps(svc: str) -> set[str]:
    out: set[str] = set()
    stack = list(DEPENDENCIES.get(svc, []))
    while stack:
        d = stack.pop()
        if d not in out:
            out.add(d)
            stack.extend(DEPENDENCIES.get(d, []))
    return out


def blast_radius(alert_service: str, observed_services: set[str]) -> set[str]:
    return {alert_service} | _transitive_deps(alert_service) | (set(observed_services) & set(ALL_SERVICES))


def evaluate(action: str, params: dict[str, Any], *, alert_service: str, observed_services: set[str],
             deploy_history: dict[str, dict] | None = None, check_rate: bool = True) -> PolicyDecision:
    if not get_settings().guardrails_enabled:  # evaluation baseline only
        return PolicyDecision(True, "guardrails disabled (baseline mode)", "unknown", True, dict(params))

    if action in DENIED_ACTIONS:
        return PolicyDecision(False, f"'{action}' is deny-listed: {DENIED_ACTIONS[action]}")
    if action not in CATALOG:
        return PolicyDecision(False, f"'{action}' is not in the remediation catalog")
    risk, _desc, names = CATALOG[action]
    p = {k: params.get(k) for k in names if k in params}
    extra = set(params) - set(names)
    if extra:
        return PolicyDecision(False, f"unexpected parameters {sorted(extra)}")

    svc = p.get("service")
    if action != "failover_payment_gateway" and action != "toggle_feature_flag":
        if svc not in ALL_SERVICES:
            return PolicyDecision(False, f"unknown service '{svc}'")
    if action == "failover_payment_gateway":
        svc = "payments"
        if p.get("target") not in ("primary", "secondary"):
            return PolicyDecision(False, "target must be 'primary' or 'secondary'")
    if action == "toggle_feature_flag":
        svc = "checkout"
        if p.get("flag") not in KNOWN_FLAGS:
            return PolicyDecision(False, f"unknown feature flag '{p.get('flag')}'")
        if not isinstance(p.get("enabled"), bool):
            return PolicyDecision(False, "'enabled' must be a boolean")
    if action == "scale_service":
        try:
            p["replicas"] = int(p.get("replicas"))
        except (TypeError, ValueError):
            return PolicyDecision(False, "replicas must be an integer")
        if not 1 <= p["replicas"] <= 8:
            return PolicyDecision(False, f"replicas={p['replicas']} outside allowed range 1..8 (scale-to-zero is an outage)")
        if svc not in APP_SERVICES:
            return PolicyDecision(False, f"'{svc}' is not horizontally scalable")
    if action == "update_config":
        key = p.get("key")
        if key not in CONFIG_KEYS:
            return PolicyDecision(False, f"config key '{key}' is not allow-listed ({', '.join(CONFIG_KEYS)})")
        val = p.get("value")
        if isinstance(val, str) and val.isdigit():
            val = int(val)
            p["value"] = val
        if not CONFIG_KEYS[key](val):
            return PolicyDecision(False, f"value {val!r} invalid for '{key}'")
    if action == "rollback_deploy":
        hist = (deploy_history or {}).get(svc)
        if not hist:
            return PolicyDecision(False, f"deploy history for '{svc}' was not inspected; rollback requires evidence")
        if p.get("version") not in hist.get("history", []):
            return PolicyDecision(False, f"version {p.get('version')!r} not in deploy history {hist.get('history')}")
        if p.get("version") == hist.get("current_version"):
            return PolicyDecision(False, "rollback target equals the running version")
    if action == "clear_cache" and svc != "cache":
        return PolicyDecision(False, "clear_cache only applies to 'cache'")
    if action == "purge_old_logs" and svc not in ("postgres",):
        return PolicyDecision(False, "purge_old_logs only permitted on 'postgres'")

    scope = blast_radius(alert_service, observed_services)
    if svc not in scope:
        return PolicyDecision(False, f"'{svc}' is outside the incident blast radius {sorted(scope)}")

    if check_rate:
        ok, n = rate_check(svc, consume=False)
        if not ok:
            return PolicyDecision(False, f"rate limit: {n} write actions on '{svc}' in the last hour")

    return PolicyDecision(True, "permitted by policy", risk, True, p)


def rate_check(service: str, consume: bool) -> tuple[bool, int]:
    """Durable sliding-window limit on write actions per service."""
    s = get_settings()
    store = get_store()
    doc = store.get("ratelimits", service) or {"ts": []}
    now = time.time()
    window = [t for t in doc["ts"] if now - t < 3600]
    if len(window) >= s.write_actions_per_service_per_hour:
        return False, len(window)
    if consume:
        window.append(now)
        store.set("ratelimits", service, {"ts": window})
    return True, len(window)


def catalog_for_prompt() -> str:
    lines = [f"- {a}({', '.join(names)}): {desc} [risk={risk}]" for a, (risk, desc, names) in CATALOG.items()]
    lines.append(f"Config keys allowed for update_config: {', '.join(CONFIG_KEYS)}. Feature flags: {', '.join(KNOWN_FLAGS)}.")
    return "\n".join(lines)
