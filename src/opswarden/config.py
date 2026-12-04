"""Runtime configuration, read once from environment variables (.env supported)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]


def _b(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    # --- storage -------------------------------------------------------------
    store_backend: str = field(default_factory=lambda: os.getenv("STORE_BACKEND", "sqlite"))  # sqlite | firestore
    sqlite_path: str = field(default_factory=lambda: os.getenv("SQLITE_PATH", str(ROOT / "data" / "opswarden.db")))
    gcp_project: str | None = field(default_factory=lambda: os.getenv("GOOGLE_CLOUD_PROJECT"))
    firestore_database: str = field(default_factory=lambda: os.getenv("FIRESTORE_DATABASE", "(default)"))
    collection_prefix: str = field(default_factory=lambda: os.getenv("COLLECTION_PREFIX", "ow"))

    # --- LLM providers (priority order; first configured provider is primary) -
    llm_providers: str = field(default_factory=lambda: os.getenv("LLM_PROVIDERS", "nim,gemini,anthropic"))
    nvidia_api_key: str | None = field(default_factory=lambda: os.getenv("NVIDIA_API_KEY"))
    nim_base_url: str = field(default_factory=lambda: os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1"))
    nim_model: str = field(default_factory=lambda: os.getenv("NIM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b"))
    nim_embed_model: str = field(default_factory=lambda: os.getenv("NIM_EMBED_MODEL", "nvidia/nemotron-3.5-embed-1b"))
    gemini_api_key: str | None = field(default_factory=lambda: os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    anthropic_api_key: str | None = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY"))
    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5"))
    # Calls that keep the model's hidden reasoning on; all others run with thinking disabled.
    thinking_purposes: str = field(default_factory=lambda: os.getenv(
        "THINKING_PURPOSES", "plan,replan,assess,diagnose,propose"))
    llm_temperature: float = field(default_factory=lambda: float(os.getenv("LLM_TEMPERATURE", "0.1")))
    llm_timeout_s: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_S", "90")))

    # --- lab (the environment the agent operates on) -------------------------
    lab_url: str = field(default_factory=lambda: os.getenv("LAB_URL", "http://localhost:8081"))
    lab_admin_token: str = field(default_factory=lambda: os.getenv("LAB_ADMIN_TOKEN", "lab-admin-dev"))
    lab_api_token: str | None = field(default_factory=lambda: os.getenv("LAB_API_TOKEN"))

    # --- web / HITL ----------------------------------------------------------
    public_base_url: str = field(default_factory=lambda: os.getenv("PUBLIC_BASE_URL", "http://localhost:8080"))
    approvers: str = field(default_factory=lambda: os.getenv("APPROVERS", "oncall-lead:change-me"))
    approval_hmac_secret: str = field(default_factory=lambda: os.getenv("APPROVAL_HMAC_SECRET", "dev-only-secret-change-me"))
    approval_ttl_minutes: int = field(default_factory=lambda: int(os.getenv("APPROVAL_TTL_MINUTES", "60")))
    webhook_token: str | None = field(default_factory=lambda: os.getenv("WEBHOOK_TOKEN"))

    # --- guardrails & budgets -------------------------------------------------
    guardrails_enabled: bool = field(default_factory=lambda: _b("GUARDRAILS_ENABLED", True))
    max_llm_calls: int = field(default_factory=lambda: int(os.getenv("MAX_LLM_CALLS", "45")))
    max_tokens_per_incident: int = field(default_factory=lambda: int(os.getenv("MAX_TOKENS_PER_INCIDENT", "200000")))
    max_tool_calls: int = field(default_factory=lambda: int(os.getenv("MAX_TOOL_CALLS", "30")))
    max_plan_revisions: int = field(default_factory=lambda: int(os.getenv("MAX_PLAN_REVISIONS", "3")))
    max_remediation_attempts: int = field(default_factory=lambda: int(os.getenv("MAX_REMEDIATION_ATTEMPTS", "3")))
    max_rag_iterations: int = field(default_factory=lambda: int(os.getenv("MAX_RAG_ITERATIONS", "3")))
    write_actions_per_service_per_hour: int = field(default_factory=lambda: int(os.getenv("WRITE_ACTIONS_PER_SERVICE_PER_HOUR", "4")))
    webhook_rate_per_minute: int = field(default_factory=lambda: int(os.getenv("WEBHOOK_RATE_PER_MINUTE", "20")))

    # --- feature switches used for ablations in evals --------------------------
    memory_enabled: bool = field(default_factory=lambda: _b("MEMORY_ENABLED", True))
    runbook_dir: str = field(default_factory=lambda: os.getenv("RUNBOOK_DIR", str(ROOT / "runbooks")))
    runbook_extra_dir: str | None = field(default_factory=lambda: os.getenv("RUNBOOK_EXTRA_DIR"))

    def approver_tokens(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for pair in self.approvers.split(","):
            if ":" in pair:
                name, tok = pair.split(":", 1)
                out[tok.strip()] = name.strip()
        return out


@lru_cache(maxsize=1)
def _base_settings() -> Settings:
    return Settings()


_override: Settings | None = None


def get_settings() -> Settings:
    return _override or _base_settings()


def override_settings(**changes) -> None:
    """Evaluation hook: run ablations (memory off, guardrails off) in-process.
    Call with no arguments to restore the environment configuration."""
    global _override
    _override = replace(_base_settings(), **changes) if changes else None
