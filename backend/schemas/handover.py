"""Human review and handover schemas."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class HumanReviewTaskOut(BaseModel):
    id: str
    lead_id: str
    reason: str
    trigger_type: str
    trigger_details: dict[str, Any]
    qualification_summary: dict[str, Any]
    score_snapshot: int | None
    confidence_snapshot: float | None
    recommended_action: str
    assigned_owner: str | None
    status: str
    decision_notes: str | None
    resolved_by: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AssignTaskRequest(BaseModel):
    owner: str = Field(min_length=1, max_length=120)


class ReviewDecisionRequest(BaseModel):
    decision: Literal["APPROVE_BOOKING", "APPROVE_FOLLOW_UP", "REQUALIFY", "REJECT_CLOSE", "CLOSE"]
    resolved_by: str = Field(default="operator", min_length=1, max_length=120)
    notes: str = Field(default="", max_length=1000)
    override_classification: Literal["HOT", "WARM", "COLD"] | None = None
