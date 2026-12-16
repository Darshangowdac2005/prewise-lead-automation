"""Canonical input and qualification schemas."""
from __future__ import annotations

from enum import StrEnum
from typing import Any
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LeadSource(StrEnum):
    INSTAGRAM = "instagram"
    WEBSITE = "website"


class LeadStatus(StrEnum):
    NEW = "new"
    QUALIFYING = "qualifying"
    SCORED = "scored"
    FOLLOW_UP_SENT = "follow_up_sent"
    HANDED_OVER = "handed_over"
    PARKED = "parked"
    OPTED_OUT = "opted_out"
    CLOSED = "closed"


class LeadScore(StrEnum):
    HOT = "Hot"
    WARM = "Warm"
    COLD = "Cold"


class WebhookEnvelope(BaseModel):
    model_config = ConfigDict(extra="allow")
    event_id: str = Field(min_length=3, max_length=160)
    source: LeadSource
    payload: dict[str, Any]
    received_at: str | None = None


class NormalizedLead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str
    source: LeadSource
    external_id: str | None = None
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    handle: str | None = None
    company: str | None = None
    location: str | None = None
    message: str = Field(min_length=1, max_length=12000)
    consent_to_contact: bool = False
    received_at: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        value = value.strip().lower() if value else None
        return value or None

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if not value:
            return None
        digits = "".join(ch for ch in value if ch.isdigit())
        return digits or None


class Qualification(BaseModel):
    """Fields extracted from the lead. Unknown values remain null; never infer."""
    model_config = ConfigDict(extra="forbid")
    need: str | None = None
    budget_min: int | None = Field(default=None, ge=0)
    budget_max: int | None = Field(default=None, ge=0)
    budget_currency: str = "UNKNOWN"
    timeline_days: int | None = Field(default=None, ge=0, le=3650)
    is_decision_maker: bool | None = None
    company: str | None = None
    location: str | None = None
    service_fit: bool | None = None
    intent_summary: str = "Insufficient information provided."
    opt_out: bool = False
    requests_human: bool = False
    complaint_or_legal: bool = False
    missing_critical_fields: list[str] = Field(default_factory=list)
    injection_attempt: bool = False
    extraction_notes: list[str] = Field(default_factory=list)


class ScoreResult(BaseModel):
    label: LeadScore
    points: int = Field(ge=0, le=100)
    reason: str
    confidence: float = Field(ge=0.0, le=1.0)
    signals: dict[str, int | str | bool | None]
    requires_human: bool = False


class WorkflowResult(BaseModel):
    lead_id: str
    score: ScoreResult
    status: LeadStatus
    action: str
    message: str | None = None
    deduplicated: bool = False
    idempotent_replay: bool = False
    qualification: Qualification
