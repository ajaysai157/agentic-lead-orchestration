"""Human handover task management and auditable review decisions."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.state_machine import LeadStatus, transition_lead_status
from backend.models import HumanReviewTask, Lead, Qualification, ScoringResult, utcnow
from backend.services.audit import record_activity


def create_handover_task(
    db: Session,
    *,
    lead: Lead,
    reason: str,
    trigger_type: str,
    trigger_details: dict[str, Any] | None = None,
    recommended_action: str = "Review lead context and decide next action.",
    assigned_owner: str | None = None,
) -> HumanReviewTask:
    """Create a structured HumanReviewTask with qualification, score, and conversation snapshot."""
    latest_qual = db.scalar(
        select(Qualification)
        .where(Qualification.lead_id == lead.id)
        .order_by(Qualification.created_at.desc())
    )
    latest_score = db.scalar(
        select(ScoringResult)
        .where(ScoringResult.lead_id == lead.id)
        .order_by(ScoringResult.created_at.desc())
    )

    qual_summary: dict[str, Any] = {}
    if latest_qual is not None:
        qual_summary = {
            "need": latest_qual.need,
            "service_category": latest_qual.service_category,
            "budget_raw": latest_qual.budget_raw,
            "timeline": latest_qual.timeline,
            "intent": latest_qual.intent,
            "sensitive_flags": latest_qual.sensitive_flags,
            "injection_detected": latest_qual.injection_detected,
            "missing_information": latest_qual.missing_information,
        }

    task = HumanReviewTask(
        lead_id=lead.id,
        reason=reason,
        trigger_type=trigger_type,
        trigger_details=trigger_details or {},
        qualification_summary=qual_summary,
        score_snapshot=latest_score.score if latest_score else lead.latest_score,
        confidence_snapshot=latest_score.confidence if latest_score else lead.latest_confidence,
        recommended_action=recommended_action,
        assigned_owner=assigned_owner or lead.owner,
        status="OPEN",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(task)
    db.flush()

    record_activity(
        db,
        lead_id=lead.id,
        event_type="HUMAN_HANDOVER_CREATED",
        summary=f"Handover task created ({trigger_type}): {reason[:160]}",
        details={
            "task_id": task.id,
            "trigger_type": trigger_type,
            "recommended_action": recommended_action,
            "assigned_owner": task.assigned_owner,
        },
    )
    return task


def assign_review_task(
    db: Session,
    *,
    task: HumanReviewTask,
    owner: str,
    actor: str = "operator",
) -> HumanReviewTask:
    task.assigned_owner = owner
    task.updated_at = utcnow()
    lead = db.get(Lead, task.lead_id)
    if lead is not None:
        lead.owner = owner
        lead.updated_at = utcnow()
    db.flush()

    record_activity(
        db,
        lead_id=task.lead_id,
        event_type="HUMAN_TASK_ASSIGNED",
        actor=actor,
        summary=f"Review task assigned to {owner}",
        details={"task_id": task.id, "owner": owner},
    )
    return task


def resolve_review_task(
    db: Session,
    *,
    task: HumanReviewTask,
    decision: str,
    resolved_by: str,
    notes: str = "",
    override_classification: str | None = None,
) -> HumanReviewTask:
    """Apply an authorized human decision to a handover task and transition lead status safely."""
    lead = db.get(Lead, task.lead_id)
    if lead is None:
        raise ValueError(f"Lead {task.lead_id} not found for review task {task.id}")

    if override_classification:
        lead.latest_classification = override_classification

    if decision in {"APPROVE_BOOKING"}:
        task.status = "APPROVED"
        if lead.status != LeadStatus.OPTED_OUT.value:
            transition_lead_status(
                db,
                lead,
                LeadStatus.BOOKING_IN_PROGRESS,
                reason=f"Human approved consultation booking ({resolved_by})",
                actor=resolved_by,
            )
    elif decision in {"APPROVE_FOLLOW_UP"}:
        task.status = "APPROVED"
        if lead.status != LeadStatus.OPTED_OUT.value:
            transition_lead_status(
                db,
                lead,
                LeadStatus.FOLLOW_UP_SENT,
                reason=f"Human approved follow-up ({resolved_by})",
                actor=resolved_by,
            )
    elif decision == "REQUALIFY":
        task.status = "APPROVED"
        if lead.status != LeadStatus.OPTED_OUT.value:
            transition_lead_status(
                db,
                lead,
                LeadStatus.QUALIFYING,
                reason=f"Human sent lead back to qualification ({resolved_by})",
                actor=resolved_by,
            )
    elif decision == "REJECT_CLOSE":
        task.status = "REJECTED"
        if lead.status != LeadStatus.OPTED_OUT.value:
            transition_lead_status(
                db,
                lead,
                LeadStatus.CLOSED,
                reason=f"Human rejected and closed lead ({resolved_by})",
                actor=resolved_by,
            )
    elif decision == "CLOSE":
        task.status = "CLOSED"
        if lead.status != LeadStatus.OPTED_OUT.value:
            transition_lead_status(
                db,
                lead,
                LeadStatus.CLOSED,
                reason=f"Human closed review task ({resolved_by})",
                actor=resolved_by,
            )

    task.decision_notes = notes or None
    task.resolved_by = resolved_by
    task.resolved_at = utcnow()
    task.updated_at = utcnow()
    db.flush()

    record_activity(
        db,
        lead_id=lead.id,
        event_type="HUMAN_DECISION_RECORDED",
        actor=resolved_by,
        summary=f"Review task {task.id} resolved with decision={decision}",
        details={
            "task_id": task.id,
            "decision": decision,
            "notes": notes,
            "override_classification": override_classification,
        },
    )
    return task
