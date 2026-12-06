"""Payload validation and normalization into CanonicalLeadInput."""

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any

from backend.core.exceptions import PayloadValidationError
from backend.schemas.ingestion import (
    CanonicalLeadInput,
    InstagramWebhookPayload,
    WebsiteLeadPayload,
)


def normalize_email(email: str | None) -> str | None:
    if not email:
        return None
    cleaned = email.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
        return None
    return cleaned


def normalize_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 7:
        return None
    # Canonicalize Indian/US/international numbers conservatively: keep country code if >10 digits,
    # or return last 10 digits for matching key separately while storing clean digits.
    if phone.strip().startswith("+"):
        return f"+{digits}"
    return digits


def phone_match_key(phone: str | None) -> str | None:
    """Canonical phone key for deduplication (last 10 digits if >=10 digits)."""
    norm = normalize_phone(phone)
    if not norm:
        return None
    digits = re.sub(r"\D", "", norm)
    if len(digits) >= 10:
        return digits[-10:]
    return digits


def compute_payload_hash(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def normalize_instagram_payload(raw: dict[str, Any]) -> CanonicalLeadInput:
    """Validate and normalize an Instagram DM, comment, or lead-form webhook."""
    try:
        parsed = InstagramWebhookPayload.model_validate(raw)
    except Exception as exc:
        raise PayloadValidationError(f"Invalid Instagram webhook payload: {exc}") from exc

    form = parsed.form_fields or {}
    email = normalize_email(parsed.sender.email or form.get("email"))
    phone = normalize_phone(parsed.sender.phone or form.get("phone") or form.get("phone_number"))
    name = (parsed.sender.name or form.get("full_name") or form.get("name") or "").strip() or None
    company = (form.get("company") or "").strip() or None
    location = (form.get("location") or form.get("city") or "").strip() or None

    message_parts = [parsed.message.strip()] if parsed.message.strip() else []
    if form:
        extra_bits = [
            f"{k}: {v}"
            for k, v in form.items()
            if k not in {"email", "phone", "phone_number", "full_name", "name"} and v not in (None, "")
        ]
        if extra_bits:
            message_parts.append("Form details: " + "; ".join(extra_bits))

    message_text = "\n".join(message_parts).strip()
    payload_hash = compute_payload_hash(raw)
    external_event_id = parsed.event_id or f"ig_{payload_hash[:24]}"

    channel_map = {
        "dm": "instagram_dm",
        "comment": "instagram_comment",
        "lead_form": "instagram_lead_form",
    }

    return CanonicalLeadInput(
        source="instagram",
        channel_type=channel_map[parsed.event_type],
        external_event_id=external_event_id,
        external_thread_id=parsed.thread_id or parsed.sender.id or parsed.sender.username,
        instagram_user_id=parsed.sender.id.strip() if parsed.sender.id else None,
        instagram_username=parsed.sender.username.strip().lstrip("@").lower() if parsed.sender.username else None,
        name=name,
        email=email,
        phone=phone,
        company=company,
        location=location,
        message_text=message_text,
        structured_hints={
            k: form[k]
            for k in ("budget", "timeline", "service_interest", "need")
            if k in form and form[k] not in (None, "")
        },
        received_at=parsed.timestamp or datetime.now(timezone.utc),
        payload_hash=payload_hash,
        raw_payload=raw,
    )


def normalize_website_payload(raw: dict[str, Any]) -> CanonicalLeadInput:
    """Validate and normalize a website enquiry form submission."""
    try:
        parsed = WebsiteLeadPayload.model_validate(raw)
    except Exception as exc:
        raise PayloadValidationError(f"Invalid website lead payload: {exc}") from exc

    email = normalize_email(parsed.email)
    phone = normalize_phone(parsed.phone)
    name = parsed.name.strip() if parsed.name and parsed.name.strip() else None
    company = parsed.company.strip() if parsed.company and parsed.company.strip() else None
    location = parsed.location.strip() if parsed.location and parsed.location.strip() else None

    message_parts = [parsed.message.strip()] if parsed.message.strip() else []
    hints: dict[str, Any] = {}
    if parsed.service_interest:
        hints["service_interest"] = parsed.service_interest.strip()
        message_parts.append(f"Service interest: {parsed.service_interest.strip()}")
    if parsed.budget:
        hints["budget"] = parsed.budget.strip()
        message_parts.append(f"Stated budget: {parsed.budget.strip()}")
    if parsed.timeline:
        hints["timeline"] = parsed.timeline.strip()
        message_parts.append(f"Stated timeline: {parsed.timeline.strip()}")

    message_text = "\n".join(message_parts).strip()
    payload_hash = compute_payload_hash(raw)
    external_event_id = parsed.submission_id or f"web_{payload_hash[:24]}"

    return CanonicalLeadInput(
        source="website",
        channel_type="website_form",
        external_event_id=external_event_id,
        external_thread_id=None,
        instagram_user_id=None,
        instagram_username=None,
        name=name,
        email=email,
        phone=phone,
        company=company,
        location=location,
        message_text=message_text,
        structured_hints=hints,
        received_at=parsed.submitted_at or datetime.now(timezone.utc),
        payload_hash=payload_hash,
        raw_payload=raw,
    )
