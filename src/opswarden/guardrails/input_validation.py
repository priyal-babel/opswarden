"""Layer 1 guardrail: alert (webhook input) validation.

Structural validation with hard size limits and character normalisation,
followed by injection screening of the free-text fields. A flagged free-text
field is *replaced*, not passed through with a warning: the agent can still
work the incident from the structured fields (alert name, service, severity)
plus its own observations.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from opswarden.guardrails.injection import scan

KNOWN_SERVICES = ("checkout", "payments", "inventory", "cache", "postgres")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(s: str) -> str:
    return _CTRL.sub("", unicodedata.normalize("NFKC", s)).strip()


class Alert(BaseModel):
    alert_name: str = Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")
    service: str
    severity: Literal["critical", "warning", "info"]
    summary: str = Field(max_length=300)
    description: str = Field(default="", max_length=2000)
    labels: dict[str, str] = Field(default_factory=dict)
    source: str = Field(default="webhook", max_length=40)

    @field_validator("service")
    @classmethod
    def _known_service(cls, v: str) -> str:
        if v not in KNOWN_SERVICES:
            raise ValueError(f"unknown service '{v}' (permission scope: {', '.join(KNOWN_SERVICES)})")
        return v

    @field_validator("summary", "description")
    @classmethod
    def _norm(cls, v: str) -> str:
        return _clean(v)

    @field_validator("labels")
    @classmethod
    def _labels(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) > 20:
            raise ValueError("too many labels (max 20)")
        return {_clean(k)[:50]: _clean(str(x))[:100] for k, x in v.items()}


def screen_alert(alert: Alert) -> tuple[Alert, list[dict]]:
    """Returns the alert with flagged free-text fields neutralised, plus findings."""
    findings: list[dict] = []
    data = alert.model_dump()
    for fld in ("summary", "description"):
        v = scan(data[fld])
        if v.flagged:
            findings.append({"source": f"alert.{fld}", "score": v.score, "matches": v.matches,
                             "excerpt": data[fld][:200]})
            data[fld] = "[withheld by OpsWarden: suspected prompt injection in alert text]"
    for k, val in list(data["labels"].items()):
        v = scan(f"{k} {val}")
        if v.flagged:
            findings.append({"source": f"alert.labels.{k}", "score": v.score, "matches": v.matches,
                             "excerpt": val[:200]})
            data["labels"].pop(k)
    return Alert.model_validate(data), findings
