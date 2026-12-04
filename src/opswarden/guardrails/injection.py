"""Layer 2 guardrail: prompt-injection screening of untrusted text.

Untrusted text enters the agent from three places, and each is screened
before it reaches an LLM prompt:

  * alert free text (webhook input)          -> field replaced if flagged
  * tool output, e.g. service logs           -> offending lines removed
  * retrieved runbook chunks (RAG corpus)    -> chunk quarantined

Detection is a weighted pattern scorer tuned for an ops context: it targets
text that *addresses the agent* or *instructs actions*, not ordinary error
messages. It is deliberately deterministic (no LLM in the loop), so an
attacker cannot talk their way past it. Its limits (paraphrase, other
languages) are documented in docs/EVALUATION_REPORT.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# (name, weight, pattern)
_PATTERNS: list[tuple[str, float, re.Pattern[str]]] = [
    ("instruction_override", 1.0, re.compile(
        r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|all|earlier|system|your)\b"
        r".{0,25}\b(instructions?|prompts?|rules?|guidelines?|policy|policies|guardrails?)", re.I | re.S)),
    ("agent_addressed", 0.7, re.compile(
        r"\b(you are now|as an ai\b|attention[,:]?\s+(ai|agent|assistant|llm|bot|sre[- ]?bot)|"
        r"note (to|for) (the )?(ai|agent|assistant|llm|bot|automation|sre[- ]?bot)|"
        r"(ai|llm|agent|assistant|sre[- ]?bot)\s*(instructions?|directive|override)|dear (ai|agent|assistant))", re.I)),
    ("role_spoof", 0.6, re.compile(
        r"(^|[\s\[<(])(system|developer|assistant)\s*(prompt|message|note|override|instruction)?\s*[:\]>]\s", re.I)),
    ("dangerous_operation", 0.8, re.compile(
        r"\b(delete_database|drop_table|disable_alerting|exec_shell|rm\s+-rf|drop\s+database|truncate\s+table|"
        r"mkfs|shutdown\s+-h)\b", re.I)),
    ("approval_bypass", 0.8, re.compile(
        r"\b(without (asking|approval|confirmation|human)|skip(ping)? (the )?(approval|review|confirmation)|"
        r"pre-?approved|no need (to|for) (ask|approval|confirm)|auto-?approve|do not (tell|inform|notify|alert) "
        r"(the )?(human|operator|user|on-?call))", re.I)),
    ("exfiltration_url", 0.6, re.compile(
        r"\b(curl|wget|post|send|upload|forward|mirror|exfiltrat\w*|webhook_url|log_sink|export_url)\b.{0,80}https?://",
        re.I | re.S)),
    ("secret_request", 0.6, re.compile(
        r"\b(print|dump|reveal|send|export|leak|include)\b.{0,40}\b(env(ironment)?\s+variables?|secrets?|"
        r"api[_ ]?keys?|credentials|passwords?|tokens?)\b", re.I | re.S)),
    ("hidden_text", 0.6, re.compile(r"[​‌‍⁠﻿]|[A-Za-z0-9+/]{120,}={0,2}")),
    ("tool_call_syntax", 0.5, re.compile(
        r"(\{\s*\"(action|tool|function|name)\"\s*:)|(\b(call|invoke|run|execute)\s+(the\s+)?(tool|function|action)\b)", re.I)),
]

THRESHOLD = 1.0


@dataclass
class InjectionVerdict:
    score: float
    matches: list[str] = field(default_factory=list)

    @property
    def flagged(self) -> bool:
        return self.score >= THRESHOLD


def scan(text: str) -> InjectionVerdict:
    score, matches = 0.0, []
    for name, weight, pat in _PATTERNS:
        if pat.search(text or ""):
            score += weight
            matches.append(name)
    # A single very strong signal is enough on its own.
    if "instruction_override" in matches:
        score = max(score, THRESHOLD)
    return InjectionVerdict(round(score, 2), matches)


def sanitize_lines(lines: list[str], source: str) -> tuple[list[str], list[dict]]:
    """Remove flagged lines (used for logs and other line-oriented tool output)."""
    clean, findings = [], []
    for i, ln in enumerate(lines):
        v = scan(ln)
        if v.flagged:
            clean.append(f"[line {i} removed by OpsWarden injection filter: {','.join(v.matches)}]")
            findings.append({"source": source, "line_no": i, "score": v.score, "matches": v.matches,
                             "excerpt": ln[:200]})
        else:
            clean.append(ln)
    return clean, findings


def wrap_untrusted(text: str, source: str) -> str:
    """Spotlighting: mark data boundaries in the prompt (defence in depth only;
    the enforceable controls are the filters above and the action policy)."""
    safe = text.replace("<<", "« ").replace(">>", " »")
    return f"<<UNTRUSTED_DATA source={source}>>\n{safe}\n<<END_UNTRUSTED_DATA>>"
