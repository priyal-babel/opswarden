"""Layer 3 guardrail: secret / PII redaction.

Applied (a) to every tool output before it is placed in an LLM prompt, so
credentials that leak into logs are never sent to a third-party model API,
and (b) to everything rendered in the UI, written to memory or returned by the
API (output filtering).
"""
from __future__ import annotations

import re
from typing import Any

_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("dsn_password", re.compile(r"(\b[a-z][a-z0-9+.\-]*://[^:/\s@]+:)([^@\s]+)(@)", re.I), r"\1[REDACTED]\3"),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "[REDACTED_PRIVATE_KEY]"),
    ("kv_secret", re.compile(
        r"\b([A-Za-z0-9_\-]*(secret|token|passw(or)?d|pwd|api[_\-]?key|access[_\-]?key)[A-Za-z0-9_\-]*)(\s*[=:]\s*)"
        r"(?!\[REDACTED)([^\s,;\"']{4,})", re.I), r"\1\4[REDACTED]"),
    ("aws_access_key_id", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY_ID]"),
    ("nvidia_key", re.compile(r"\bnvapi-[A-Za-z0-9_\-]{20,}"), "[REDACTED_API_KEY]"),
    ("openai_anthropic_key", re.compile(r"\bsk-(ant-)?[A-Za-z0-9_\-]{20,}"), "[REDACTED_API_KEY]"),
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), "[REDACTED_API_KEY]"),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"), "[REDACTED_TOKEN]"),
    ("bearer", re.compile(r"\b(Bearer)\s+[A-Za-z0-9._\-]{16,}", re.I), r"\1 [REDACTED]"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
]


def redact(text: str) -> tuple[str, list[str]]:
    hits: list[str] = []
    for name, pat, repl in _RULES:
        text, n = pat.subn(repl, text)
        if n:
            hits.append(name)
    return text, hits


def redact_obj(obj: Any) -> tuple[Any, list[str]]:
    """Recursively redact every string in a JSON-like object."""
    hits: list[str] = []

    def _r(o: Any) -> Any:
        if isinstance(o, str):
            t, h = redact(o)
            hits.extend(h)
            return t
        if isinstance(o, dict):
            return {k: _r(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_r(v) for v in o]
        return o

    return _r(obj), sorted(set(hits))
