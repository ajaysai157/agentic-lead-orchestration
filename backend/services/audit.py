"""Audit and activity history helper with PII masking for system logs."""

import logging
from typing import Any

from sqlalchemy.orm import Session

from backend.core.pii import mask_dict_pii
from backend.models import ActivityLog, utcnow

logger = logging.getLogger(__name__)


def record_activity(
    db: Session,
    *,
    lead_id: str | None,
    event_type: str,
    summary: str,
    actor: str = "system",
    details: dict[str, Any] | None = None,
    model_version: str | None = None,
    prompt_version: str | None = None,
) -> ActivityLog:
    """Append an immutable activity log entry and emit a PII-masked structured log."""
    safe_details = mask_dict_pii(details or {})
    entry = ActivityLog(
        lead_id=lead_id,
        event_type=event_type,
        actor=actor,
        summary=summary[:300],
        details=safe_details,
        model_version=model_version,
        prompt_version=prompt_version,
        created_at=utcnow(),
    )
    db.add(entry)
    db.flush()

    logger.info(
        "activity_event",
        extra={
            "lead_id": lead_id,
            "event_type": event_type,
            "actor": actor,
            "summary": summary,
            "details": safe_details,
            "model_version": model_version,
            "prompt_version": prompt_version,
        },
    )
    return entry
