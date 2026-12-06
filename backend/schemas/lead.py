"""CRM Lead API response and request schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class LeadIdentityOut(BaseModel):
    id: str
    identity_type: str
    identity_value: str
    verified: bool
    source: str
    created_at: datetime


class QualificationOut(BaseModel):
    id: str
    need: str | None
    service_category: str | None
    budget_amount: Decimal | None
    budget_currency: str | None
    budget_raw: str | None
    timeline: str | None
    timeline_urgency: str | None
    decision_maker_role: str | None
    is_decision_maker: bool | None
    company: str | None
    location: str | None
    extracted_name: str | None
    extracted_email: str | None
    extracted_phone: str | None
    intent: str
    language: str
    missing_information: list[str]
    completeness_score: float
    ambiguity_flags: list[str]
    sensitive_flags: list[str]
    opt_out_requested: bool
    injection_detected: bool
    model_provider: str
    model_name: str
    prompt_version: str
    repair_attempted: bool
    created_at: datetime


class ScoringOut(BaseModel):
    id: str
    score: int
    classification: str
    reason: str
    signal_breakdown: Any
    confidence: float
    confidence_type: str
    insufficient_evidence: bool
    evidence_references: list[str]
    rubric_version: str
    created_at: datetime


class ActivityLogOut(BaseModel):
    id: str
    lead_id: str | None
    event_type: str
    actor: str
    summary: str
    details: dict[str, Any]
    model_version: str | None
    prompt_version: str | None
    created_at: datetime


class MessageOut(BaseModel):
    id: str
    lead_id: str
    conversation_id: str | None
    direction: str
    message_type: str
    channel: str
    template_id: str | None
    content: str
    delivery_status: str
    delivery_adapter: str
    retry_count: int
    error_detail: str | None
    sent_at: datetime | None
    created_at: datetime


class ConversationOut(BaseModel):
    id: str
    lead_id: str
    channel: str
    external_thread_id: str | None
    state: str
    pending_questions: list[str]
    booking_platform: str | None
    booking_preferred_slot: str | None
    booking_status: str | None
    clarification_deadline: datetime | None
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut] = Field(default_factory=list)


class LeadSummaryOut(BaseModel):
    id: str
    primary_source: str
    name: str | None
    email: str | None
    phone: str | None
    company: str | None
    location: str | None
    status: str
    owner: str | None
    opted_out: bool
    clarification_rounds: int
    follow_up_count: int
    latest_classification: str | None
    latest_score: int | None
    latest_confidence: float | None
    created_at: datetime
    updated_at: datetime


class LeadListResponse(BaseModel):
    items: list[LeadSummaryOut]
    total: int
    limit: int
    offset: int


class LeadDetailOut(LeadSummaryOut):
    identities: list[LeadIdentityOut] = Field(default_factory=list)
    latest_qualification: QualificationOut | None = None
    latest_scoring: ScoringOut | None = None


class IngestionResponse(BaseModel):
    status: str
    idempotent_replay: bool
    merged_into_existing: bool
    lead_id: str
    lead_status: str
    inbound_event_id: str
    classification: str | None = None
    score: int | None = None
    confidence: float | None = None
    route_taken: str | None = None
    outbound_message_preview: str | None = None
    handover_task_id: str | None = None


class ClarificationReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)
    external_event_id: str | None = Field(default=None, max_length=200)
    channel: str | None = Field(default=None, max_length=50)


class OwnerUpdateRequest(BaseModel):
    owner: str = Field(min_length=1, max_length=120)


class OptOutRequest(BaseModel):
    reason: str = Field(default="Customer requested opt-out", max_length=300)


class CloseLeadRequest(BaseModel):
    reason: str = Field(default="Closed by operator", max_length=300)
