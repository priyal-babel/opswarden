"""LLM access layer: provider fallback chain, schema-validated JSON output,
per-incident token/latency accounting and budget enforcement.

Providers follow the course priority order where an API exists:
NVIDIA NIM (free developer endpoints, OpenAI-compatible) -> Gemini -> Anthropic.
ChatGPT Edu has no API key and LangGraph has no OAuth flow for it, so it is
not used at runtime (documented in README).

Every call is attributed to the current incident through a ContextVar so the
evaluation harness can report tokens/latency per session, and the per-incident
budget (guardrail: runaway-loop / cost control) is enforced *before* a call is
made.
"""
from __future__ import annotations

import contextvars
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from opswarden.config import get_settings
from opswarden.observability.logging import get_logger

log = get_logger("llm")
T = TypeVar("T", bound=BaseModel)


class BudgetExceeded(RuntimeError):
    """Raised when an incident exceeds its LLM-call or token budget."""


class LLMUnavailable(RuntimeError):
    """Raised when every configured provider failed."""


@dataclass
class UsageTracker:
    incident_id: str
    max_calls: int
    max_tokens: int
    calls: list[dict[str, Any]] = field(default_factory=list)
    capture_prompts: bool = False
    prompts: list[dict[str, str]] = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return sum(c["input_tokens"] + c["output_tokens"] for c in self.calls)

    def _billable(self) -> list[dict[str, Any]]:
        # Calls that consumed tokens; rate-limited/failed requests cost nothing.
        return [c for c in self.calls if c["ok"] or c["input_tokens"] or c["output_tokens"]]

    def check(self) -> None:
        if len(self._billable()) >= self.max_calls:
            raise BudgetExceeded(f"LLM call budget exhausted ({self.max_calls})")
        if self.tokens >= self.max_tokens:
            raise BudgetExceeded(f"token budget exhausted ({self.tokens}/{self.max_tokens})")

    def summary(self) -> dict[str, Any]:
        return {
            "llm_calls": len(self._billable()),
            "failed_calls": len(self.calls) - len(self._billable()),
            "input_tokens": sum(c["input_tokens"] for c in self.calls),
            "output_tokens": sum(c["output_tokens"] for c in self.calls),
            "llm_latency_ms": round(sum(c["latency_ms"] for c in self.calls)),
            "providers": sorted({c["provider"] for c in self.calls}),
        }


current_usage: contextvars.ContextVar[UsageTracker | None] = contextvars.ContextVar("current_usage", default=None)


# --------------------------------------------------------------------------- providers
_models: dict[str, Any] = {}


def _provider_model(name: str, thinking: bool = True):
    """`thinking=False` disables hidden reasoning on NIM reasoning models for
    mechanical calls (query writing, relevance grading, extraction); decision
    calls keep it. See THINKING_PURPOSES in config."""
    s = get_settings()
    key = f"{name}:{'think' if thinking or name != 'nim' else 'fast'}"
    if key in _models:
        return _models[key]
    m = None
    if name == "nim" and s.nvidia_api_key:
        from langchain_openai import ChatOpenAI

        m = ChatOpenAI(model=s.nim_model, base_url=s.nim_base_url, api_key=s.nvidia_api_key,
                       temperature=s.llm_temperature, timeout=s.llm_timeout_s, max_retries=2,
                       max_tokens=4096 if thinking else 2048,
                       extra_body=None if thinking else {"chat_template_kwargs": {"enable_thinking": False}})
    elif name == "gemini" and s.gemini_api_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        m = ChatGoogleGenerativeAI(model=s.gemini_model, google_api_key=s.gemini_api_key,
                                   temperature=s.llm_temperature, timeout=s.llm_timeout_s, max_retries=2)
    elif name == "anthropic" and s.anthropic_api_key:
        from langchain_anthropic import ChatAnthropic

        m = ChatAnthropic(model=s.anthropic_model, api_key=s.anthropic_api_key, temperature=s.llm_temperature,
                          timeout=s.llm_timeout_s, max_retries=2, max_tokens=2048)
    _models[key] = m
    return m


_BACKOFF_S = (5, 10, 20, 40)


def _is_rate_limit(e: Exception) -> bool:
    txt = f"{type(e).__name__} {e}"
    return "429" in txt or "RateLimit" in txt or "RESOURCE_EXHAUSTED" in txt


def configured_providers() -> list[str]:
    return [p.strip() for p in get_settings().llm_providers.split(",") if _provider_model(p.strip()) is not None]


def _model_name(provider: str) -> str:
    s = get_settings()
    return {"nim": s.nim_model, "gemini": s.gemini_model, "anthropic": s.anthropic_model}[provider]


# --------------------------------------------------------------------------- JSON parsing
_THINK = re.compile(r"<think>.*?</think>", re.S)


def extract_json(text: str) -> Any:
    text = _THINK.sub("", text).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("no JSON object in model output")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unterminated JSON in model output")


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # Anthropic/Gemini content blocks
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


# --------------------------------------------------------------------------- public API
def structured(purpose: str, system: str, user: str, schema: type[T]) -> T:
    """Ask the LLM for a JSON object validated against `schema`.

    Tries each configured provider in order; within a provider, one repair
    retry is made if the output fails schema validation.
    """
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    tracker = current_usage.get()
    if tracker and tracker.capture_prompts:
        tracker.prompts.append({"purpose": purpose, "user": user})
    schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
    sys_msg = (f"{system}\n\nRespond with ONE JSON object only (no prose, no markdown) that validates "
               f"against this JSON Schema:\n{schema_json}")
    providers = configured_providers()
    if not providers:
        raise LLMUnavailable("no LLM provider configured: set NVIDIA_API_KEY (or GEMINI_API_KEY / ANTHROPIC_API_KEY)")
    last_err: Exception | None = None
    thinking = purpose in get_settings().thinking_purposes.split(",")
    for provider in providers:
        model = _provider_model(provider, thinking)
        messages: list[Any] = [SystemMessage(sys_msg), HumanMessage(user)]
        backoffs, attempt = 0, 0
        while attempt < 2:
            attempt += 1
            if tracker:
                tracker.check()
            t0 = time.perf_counter()
            ok = False
            usage = {"input_tokens": 0, "output_tokens": 0}
            try:
                resp = model.invoke(messages)
                usage = dict(getattr(resp, "usage_metadata", None) or usage)
                text = _content_text(resp.content)
                obj = schema.model_validate(extract_json(text))
                ok = True
                return obj
            except (ValidationError, ValueError, json.JSONDecodeError) as e:
                last_err = e
                messages += [AIMessage(text if "text" in locals() else ""),
                             HumanMessage(f"Your output was invalid: {str(e)[:600]}. Return only the corrected JSON object.")]
            except Exception as e:  # provider/network error
                last_err = e
                log.warning("llm provider error", extra={"provider": provider, "purpose": purpose, "error": str(e)[:300]})
                if _is_rate_limit(e) and backoffs < len(_BACKOFF_S):
                    # Free-tier quotas are shared: wait and retry the same provider
                    # before degrading to the next one.
                    time.sleep(_BACKOFF_S[backoffs])
                    backoffs += 1
                    attempt -= 1
                    continue
                break
            finally:
                rec = {"purpose": purpose, "provider": provider, "model": _model_name(provider), "thinking": thinking,
                       "latency_ms": (time.perf_counter() - t0) * 1000,
                       "input_tokens": int(usage.get("input_tokens", 0) or 0),
                       "output_tokens": int(usage.get("output_tokens", 0) or 0), "ok": ok}
                if not ok and last_err is not None:
                    rec["error"] = f"{type(last_err).__name__}: {str(last_err)[:120]}"
                if tracker:
                    tracker.calls.append(rec)
                log.info("llm call", extra=rec)
    raise LLMUnavailable(f"all providers failed for '{purpose}': {last_err}")


def embed(texts: list[str], input_type: str = "passage") -> list[list[float]] | None:
    """NIM embeddings; returns None (caller falls back to BM25) if unavailable."""
    s = get_settings()
    if not s.nvidia_api_key or not texts:
        return None
    try:
        out: list[list[float]] = []
        for i in range(0, len(texts), 32):
            r = httpx.post(f"{s.nim_base_url}/embeddings", timeout=60,
                           headers={"Authorization": f"Bearer {s.nvidia_api_key}"},
                           json={"input": [t[:2000] for t in texts[i:i + 32]], "model": s.nim_embed_model,
                                 "input_type": input_type, "encoding_format": "float", "truncate": "END"})
            r.raise_for_status()
            out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
        return out
    except Exception as e:
        log.warning("embedding unavailable, falling back to lexical retrieval", extra={"error": str(e)[:200]})
        return None
