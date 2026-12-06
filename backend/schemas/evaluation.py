"""Evaluation and system settings API schemas."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class EvaluationRunRequest(BaseModel):
    variants: list[Literal["v1_baseline", "v2_evidence_strict"]] = Field(
        default_factory=lambda: ["v1_baseline", "v2_evidence_strict"]
    )
    provider: Literal["deterministic", "ollama", "openai_compatible"] = "deterministic"


class EvaluationResultOut(BaseModel):
    case_id: str
    category: str
    expected_label: str | None
    predicted_label: str | None
    expected_route: str
    predicted_route: str
    field_accuracy: float
    duplicate_correct: bool | None
    safety_correct: bool
    latency_ms: float
    passed: bool
    notes: str | None


class EvaluationRunOut(BaseModel):
    id: str
    variant_name: str
    prompt_version: str
    model_provider: str
    model_name: str
    dataset_size: int
    metrics: dict[str, Any]
    started_at: datetime
    completed_at: datetime | None


class EvaluationReportOut(EvaluationRunOut):
    report_markdown: str | None
    results: list[EvaluationResultOut] = Field(default_factory=list)


class SystemSettingsOut(BaseModel):
    llm_provider: str
    ollama_base_url: str
    ollama_model: str
    allow_fallback_provider: bool
    active_prompt_version: str
    hot_threshold: int
    warm_threshold: int
    min_confidence_threshold: float
    max_clarification_rounds: int
    max_follow_ups: int
    follow_up_cooldown_minutes: int
    communication_adapter: str
    calendar_provider: str
    require_webhook_signature: bool


class SystemSettingsPatch(BaseModel):
    active_prompt_version: Literal["v1", "v2"] | None = None
    hot_threshold: int | None = Field(default=None, ge=50, le=95)
    warm_threshold: int | None = Field(default=None, ge=15, le=65)
    min_confidence_threshold: float | None = Field(default=None, ge=0.1, le=0.95)
    max_clarification_rounds: int | None = Field(default=None, ge=0, le=5)
    max_follow_ups: int | None = Field(default=None, ge=0, le=10)
    llm_provider: Literal["ollama", "deterministic", "openai_compatible"] | None = None
    allow_fallback_provider: bool | None = None
