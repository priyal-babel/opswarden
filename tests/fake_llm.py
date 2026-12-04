"""Deterministic scripted LLM used by offline tests (no API key needed).

It answers each structured() purpose with a fixed, schema-valid response that
follows the gold path for scenario S04 (leak regression) so the offline test
exercises self-correction, RAG, HITL interrupt/resume and memory.
"""
from __future__ import annotations

from opswarden import llm


def make_fake(script):
    def fake_structured(purpose, system, user, schema):
        tr = llm.current_usage.get()
        if tr:
            tr.check()
            tr.calls.append({"purpose": purpose, "provider": "fake", "model": "fake", "latency_ms": 1,
                             "input_tokens": len(system + user) // 4, "output_tokens": 50, "ok": True})
        data = script(purpose, user)
        return schema.model_validate(data)
    return fake_structured
