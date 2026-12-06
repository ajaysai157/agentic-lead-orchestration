"""Formal LeadStatus state machine enforced strictly in application code."""

from enum import Enum

from sqlalchemy.orm import Session

from backend.core.exceptions import InvalidStateTransitionError
from backend.models import Lead, utcnow
from backend.services.audit import record_activity


class LeadStatus(str, Enum):
    NEW = "NEW"
    QUALIFYING = "QUALIFYING"
    AWAITING_CLARIFICATION = "AWAITING_CLARIFICATION"
    SCORED = "SCORED"
    FOLLOW_UP_SENT = "FOLLOW_UP_SENT"
    BOOKING_IN_PROGRESS = "BOOKING_IN_PROGRESS"
    HANDED_OVER = "HANDED_OVER"
    NURTURE = "NURTURE"
    CLOSED = "CLOSED"
    OPTED_OUT = "OPTED_OUT"
    FAILED_REVIEW = "FAILED_REVIEW"


TRANSITION_TABLE: dict[LeadStatus, set[LeadStatus]] = {
    LeadStatus.NEW: {
        LeadStatus.QUALIFYING,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
        LeadStatus.FAILED_REVIEW,
    },
    LeadStatus.QUALIFYING: {
        LeadStatus.AWAITING_CLARIFICATION,
        LeadStatus.SCORED,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
        LeadStatus.FAILED_REVIEW,
    },
    LeadStatus.AWAITING_CLARIFICATION: {
        LeadStatus.QUALIFYING,
        LeadStatus.SCORED,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
        LeadStatus.FAILED_REVIEW,
    },
    LeadStatus.SCORED: {
        LeadStatus.BOOKING_IN_PROGRESS,
        LeadStatus.FOLLOW_UP_SENT,
        LeadStatus.NURTURE,
        LeadStatus.HANDED_OVER,
        LeadStatus.OPTED_OUT,
        LeadStatus.CLOSED,
    },
    LeadStatus.FOLLOW_UP_SENT: {
        LeadStatus.QUALIFYING,
        LeadStatus.BOOKING_IN_PROGRESS,
        LeadStatus.HANDED_OVER,
        LeadStatus.NURTURE,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.BOOKING_IN_PROGRESS: {
        LeadStatus.HANDED_OVER,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.NURTURE: {
        LeadStatus.QUALIFYING,
        LeadStatus.HANDED_OVER,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.HANDED_OVER: {
        LeadStatus.QUALIFYING,
        LeadStatus.FOLLOW_UP_SENT,
        LeadStatus.BOOKING_IN_PROGRESS,
        LeadStatus.NURTURE,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.FAILED_REVIEW: {
        LeadStatus.QUALIFYING,
        LeadStatus.HANDED_OVER,
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.CLOSED: {
        LeadStatus.QUALIFYING,
        LeadStatus.OPTED_OUT,
    },
    LeadStatus.OPTED_OUT: set(),
}


def validate_transition(current_status: str, target_status: LeadStatus, opted_out: bool = False) -> None:
    """Validate status transition against TRANSITION_TABLE and opt-out invariants."""
    try:
        current = LeadStatus(current_status)
    except ValueError as exc:
        raise InvalidStateTransitionError(f"Unknown current status: {current_status}") from exc

    if current == target_status:
        return

    if opted_out and target_status != LeadStatus.OPTED_OUT:
        raise InvalidStateTransitionError(
            f"Opted-out lead cannot transition from {current.value} to {target_status.value}."
        )

    allowed = TRANSITION_TABLE.get(current, set())
    if target_status not in allowed:
        raise InvalidStateTransitionError(
            f"Transition from {current.value} to {target_status.value} is not allowed."
        )


def transition_lead_status(
    db: Session,
    lead: Lead,
    target_status: LeadStatus,
    *,
    reason: str,
    actor: str = "system",
    allow_same: bool = True,
) -> None:
    """Validate and persist a lead status transition with activity audit logging."""
    current = LeadStatus(lead.status)
    if current == target_status and allow_same:
        return

    validate_transition(lead.status, target_status, opted_out=lead.opted_out)
    previous = lead.status
    lead.status = target_status.value
    if target_status == LeadStatus.OPTED_OUT:
        lead.opted_out = True
        lead.opted_out_at = lead.opted_out_at or utcnow()
    lead.updated_at = utcnow()
    db.flush()

    record_activity(
        db,
        lead_id=lead.id,
        event_type="STATUS_TRANSITION",
        actor=actor,
        summary=f"Status changed {previous} -> {target_status.value}: {reason}",
        details={"from_status": previous, "to_status": target_status.value, "reason": reason},
    )
