"""Strict Pydantic schema for Qualification Agent structured LLM output."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


ServiceCategory = Literal[
    "web_development",
    "mobile_app",
    "ai_automation",
    "cloud_devops",
    "ui_ux_design",
    "digital_marketing",
    "consulting_retainer",
    "general_software",
    "out_of_scope",
    "unknown",
]

TimelineUrgency = Literal["immediate", "near_term", "exploratory", "unclear"]

LeadIntent = Literal[
    "ready_to_buy",
    "evaluating_vendors",
    "early_research",
    "just_browsing",
    "student_enquiry",
    "job_seeker",
    "spam",
    "support_complaint",
    "human_request",
    "opt_out",
    "unknown",
]

SensitiveFlag = Literal[
    "complaint",
    "legal_threat",
    "abusive_content",
    "human_request",
    "opt_out",
]


class QualificationExtraction(BaseModel):
    """Validated structured extraction returned by the Qualification Layer."""

    model_config = ConfigDict(extra="forbid")

    need: str | None = Field(default=None, max_length=600)
    service_category: ServiceCategory = "unknown"
    budget_amount: Decimal | None = Field(default=None, ge=Decimal("0"), max_digits=14, decimal_places=2)
    budget_currency: str | None = Field(default=None, max_length=10)
    budget_raw: str | None = Field(default=None, max_length=120)
    timeline: str | None = Field(default=None, max_length=160)
    timeline_urgency: TimelineUrgency = "unclear"
    decision_maker_role: str | None = Field(default=None, max_length=120)
    is_decision_maker: bool | None = None
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    intent: LeadIntent = "unknown"
    language: str = Field(default="en", max_length=40)
    missing_information: list[str] = Field(default_factory=list)
    ambiguity_flags: list[str] = Field(default_factory=list)
    sensitive_flags: list[SensitiveFlag] = Field(default_factory=list)
    opt_out_requested: bool = False
    injection_detected: bool = False
    evidence_quotes: list[str] = Field(default_factory=list)

    @field_validator("budget_currency", mode="before")
    @classmethod
    def normalize_currency(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = str(v).strip().upper()
        if not cleaned or cleaned in {"NULL", "NONE", "N/A", "UNKNOWN"}:
            return None
        return cleaned[:10]

    @field_validator("need", "timeline", "decision_maker_role", "company", "location", "name", "email", "phone", "budget_raw", mode="before")
    @classmethod
    def blank_to_none(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        if not s or s.lower() in {"null", "none", "n/a", "unknown", "not specified", "not provided"}:
            return None
        return s

    @field_validator("missing_information", "ambiguity_flags", "evidence_quotes", mode="before")
    @classmethod
    def ensure_string_list(cls, v: object) -> list[str]:
        if v is None:
            return []
        if isinstance(v, list):
            return [str(item).strip() for item in v if item is not None and str(item).strip()]
        return [str(v).strip()] if str(v).strip() else []
