"""Processing job and dead-letter error queue with safe bounded retry."""

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import ProcessingJob, utcnow
from backend.services.audit import record_activity


def enqueue_processing_job(
    db: Session,
    *,
    job_type: str,
    lead_id: str | None,
    inbound_event_id: str | None,
    payload: dict[str, Any],
    last_error: str,
    max_attempts: int = 3,
    status: str = "FAILED",
    expiry_hours: int = 48,
) -> ProcessingJob:
    """Persist a failed/retryable workflow job for bounded recovery."""
    now = utcnow()
    job = ProcessingJob(
        job_type=job_type,
        lead_id=lead_id,
        inbound_event_id=inbound_event_id,
        payload=payload,
        status=status,
        attempts=1,
        max_attempts=max_attempts,
        next_retry_at=now + timedelta(minutes=2),
        expires_at=now + timedelta(hours=expiry_hours),
        last_error=last_error[:1000],
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    db.flush()

    record_activity(
        db,
        lead_id=lead_id,
        event_type="ERROR_JOB_QUEUED",
        summary=f"Queued {job_type} ({status}): {last_error[:150]}",
        details={"job_id": job.id, "job_type": job_type, "status": status},
    )
    return job


def list_error_jobs(db: Session, limit: int = 50) -> list[ProcessingJob]:
    return list(
        db.scalars(
            select(ProcessingJob).order_by(ProcessingJob.created_at.desc()).limit(limit)
        ).all()
    )
