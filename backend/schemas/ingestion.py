"""Inbound payload schemas and CanonicalLeadPayload."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InstagramSender(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = Field(default=None, max_length=120)
    username: str | None = Field(default=None, max_length=120)
    name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=40)


class InstagramWebhookPayload(BaseModel):
    """Representative Instagram-style webhook payload (DM, comment, or lead form)."""

    model_config = ConfigDict(extra="ignore")

    event_id: str | None = Field(default=None, min_length=1, max_length=200)
    event_type: Literal["dm", "comment", "lead_form"] = "dm"
    thread_id: str | None = Field(default=None, max_length=200)
    sender: InstagramSender = Field(default_factory=InstagramSender)
    message: str = Field(default="", max_length=10000)
    form_fields: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime | None = None

    @field_validator("message", mode="before")
    @classmethod
    def coerce_message(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v)


class WebsiteLeadPayload(BaseModel):
    """Website enquiry form submission payload."""

    model_config = ConfigDict(extra="ignore")

    submission_id: str | None = Field(default=None, min_length=1, max_length=200)
    name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    service_interest: str | None = Field(default=None, max_length=200)
    budget: str | None = Field(default=None, max_length=120)
    timeline: str | None = Field(default=None, max_length=120)
    message: str = Field(default="", max_length=10000)
    page_url: str | None = Field(default=None, max_length=500)
    submitted_at: datetime | None = None

    @field_validator("message", mode="before")
    @classmethod
    def coerce_message(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v)


class CanonicalLeadInput(BaseModel):
    """Normalized canonical lead payload produced by the Normalizer."""

    source: Literal["instagram", "website"]
    channel_type: Literal["instagram_dm", "instagram_comment", "instagram_lead_form", "website_form"]
    external_event_id: str
    external_thread_id: str | None = None
    instagram_user_id: str | None = None
    instagram_username: str | None = None
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    location: str | None = None
    message_text: str
    structured_hints: dict[str, Any] = Field(default_factory=dict)
    received_at: datetime
    payload_hash: str
    raw_payload: dict[str, Any]
