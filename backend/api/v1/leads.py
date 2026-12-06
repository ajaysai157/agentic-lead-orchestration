"""CRM Lead inspection, clarification reply, ownership, opt-out, and lifecycle endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from backend.api.deps import get_db, verify_admin_api_key
from backend.core.exceptions import InvalidStateTransitionError
from backend.core.state_machine import LeadStatus, transition_lead_status
from backend.database import commit_with_retry
from backend.models import ActivityLog, Conversation, Lead, Qualification, ScoringResult, utcnow
from backend.schemas.lead import (
    ActivityLogOut,
    ClarificationReplyRequest,
    CloseLeadRequest,
    ConversationOut,
    IngestionResponse,
    LeadDetailOut,
    LeadIdentityOut,
    LeadListResponse,
    LeadSummaryOut,
    MessageOut,
    OptOutRequest,
    OwnerUpdateRequest,
    QualificationOut,
    ScoringOut,
)
from backend.services.audit import record_activity
from backend.services.workflow import handle_clarification_timeout, process_clarification_reply

router = APIRouter(prefix="/leads", tags=["leads"])


def _get_lead_or_404(db: Session, lead_id: str) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found.")
    return lead


@router.get("", response_model=LeadListResponse)
def list_leads(
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, description="Search by name, email, company, or phone"),
    status_filter: str | None = Query(default=None, alias="status"),
    classification: str | None = Query(default=None),
    source: str | None = Query(default=None),
    sort_by: str = Query(default="updated_at", pattern="^(created_at|updated_at|latest_score|latest_confidence)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> LeadListResponse:
    stmt = select(Lead)
    count_stmt = select(func.count()).select_from(Lead)

    filters = []
    if q:
        like = f"%{q.strip()}%"
        filters.append(
            or_(
                Lead.name.ilike(like),
                Lead.email.ilike(like),
                Lead.company.ilike(like),
                Lead.phone.ilike(like),
            )
        )
    if status_filter:
        filters.append(Lead.status == status_filter)
    if classification:
        filters.append(Lead.latest_classification == classification)
    if source:
        filters.append(Lead.primary_source == source)

    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    sort_col = getattr(Lead, sort_by)
    stmt = stmt.order_by(asc(sort_col) if sort_dir == "asc" else desc(sort_col))
    stmt = stmt.limit(limit).offset(offset)

    total = db.scalar(count_stmt) or 0
    rows = db.scalars(stmt).all()
    items = [LeadSummaryOut.model_validate(r, from_attributes=True) for r in rows]
    return LeadListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/{lead_id}", response_model=LeadDetailOut)
def get_lead_detail(lead_id: str, db: Session = Depends(get_db)) -> LeadDetailOut:
    lead = _get_lead_or_404(db, lead_id)
    latest_qual = db.scalar(
        select(Qualification).where(Qualification.lead_id == lead.id).order_by(Qualification.created_at.desc())
    )
    latest_score = db.scalar(
        select(ScoringResult).where(ScoringResult.lead_id == lead.id).order_by(ScoringResult.created_at.desc())
    )
    base = LeadSummaryOut.model_validate(lead, from_attributes=True).model_dump()
    return LeadDetailOut(
        **base,
        identities=[LeadIdentityOut.model_validate(i, from_attributes=True) for i in lead.identities],
        latest_qualification=QualificationOut.model_validate(latest_qual, from_attributes=True) if latest_qual else None,
        latest_scoring=ScoringOut.model_validate(latest_score, from_attributes=True) if latest_score else None,
    )


@router.get("/{lead_id}/activity", response_model=list[ActivityLogOut])
def get_lead_activity(lead_id: str, db: Session = Depends(get_db)) -> list[ActivityLogOut]:
    _get_lead_or_404(db, lead_id)
    logs = db.scalars(
        select(ActivityLog).where(ActivityLog.lead_id == lead_id).order_by(ActivityLog.created_at.desc())
    ).all()
    return [ActivityLogOut.model_validate(item, from_attributes=True) for item in logs]


@router.get("/{lead_id}/qualification", response_model=list[QualificationOut])
def get_lead_qualifications(lead_id: str, db: Session = Depends(get_db)) -> list[QualificationOut]:
    _get_lead_or_404(db, lead_id)
    items = db.scalars(
        select(Qualification).where(Qualification.lead_id == lead_id).order_by(Qualification.created_at.desc())
    ).all()
    return [QualificationOut.model_validate(item, from_attributes=True) for item in items]


@router.get("/{lead_id}/scoring", response_model=list[ScoringOut])
def get_lead_scoring(lead_id: str, db: Session = Depends(get_db)) -> list[ScoringOut]:
    _get_lead_or_404(db, lead_id)
    items = db.scalars(
        select(ScoringResult).where(ScoringResult.lead_id == lead_id).order_by(ScoringResult.created_at.desc())
    ).all()
    return [ScoringOut.model_validate(item, from_attributes=True) for item in items]


@router.get("/{lead_id}/conversations", response_model=list[ConversationOut])
def get_lead_conversations(lead_id: str, db: Session = Depends(get_db)) -> list[ConversationOut]:
    _get_lead_or_404(db, lead_id)
    convs = db.scalars(
        select(Conversation).where(Conversation.lead_id == lead_id).order_by(Conversation.created_at.desc())
    ).all()
    out: list[ConversationOut] = []
    for c in convs:
        out.append(
            ConversationOut(
                id=c.id,
                lead_id=c.lead_id,
                channel=c.channel,
                external_thread_id=c.external_thread_id,
                state=c.state,
                pending_questions=c.pending_questions,
                booking_platform=c.booking_platform,
                booking_preferred_slot=c.booking_preferred_slot,
                booking_status=c.booking_status,
                clarification_deadline=c.clarification_deadline,
                created_at=c.created_at,
                updated_at=c.updated_at,
                messages=[
                    MessageOut.model_validate(m, from_attributes=True)
                    for m in sorted(c.messages, key=lambda x: x.created_at)
                ],
            )
        )
    return out


@router.post("/{lead_id}/reply", response_model=IngestionResponse)
def submit_clarification_or_booking_reply(
    lead_id: str,
    body: ClarificationReplyRequest,
    db: Session = Depends(get_db),
) -> IngestionResponse:
    lead = _get_lead_or_404(db, lead_id)
    result = process_clarification_reply(
        db,
        lead=lead,
        reply_text=body.message,
        channel=body.channel,
        external_event_id=body.external_event_id,
    )
    commit_with_retry(db)
    return result


@router.post("/{lead_id}/resume", response_model=IngestionResponse)
def resume_lead_workflow(
    lead_id: str,
    db: Session = Depends(get_db),
    _: str = Depends(verify_admin_api_key),
) -> IngestionResponse:
    lead = _get_lead_or_404(db, lead_id)
    if lead.opted_out or lead.status == LeadStatus.OPTED_OUT.value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot resume an opted-out lead.")
    latest_msg = next((m.content for m in reversed(lead.messages) if m.direction == "INBOUND"), "")
    result = process_clarification_reply(db, lead=lead, reply_text=latest_msg or "Operator resumed workflow.")
    commit_with_retry(db)
    return result


@router.post("/{lead_id}/clarification-timeout", response_model=IngestionResponse)
def trigger_clarification_timeout(
    lead_id: str,
    db: Session = Depends(get_db),
    _: str = Depends(verify_admin_api_key),
) -> IngestionResponse:
    lead = _get_lead_or_404(db, lead_id)
    if lead.status != LeadStatus.AWAITING_CLARIFICATION.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Lead status is {lead.status}, expected AWAITING_CLARIFICATION.",
        )
    result = handle_clarification_timeout(db, lead=lead)
    commit_with_retry(db)
    return result


@router.patch("/{lead_id}/owner", response_model=LeadSummaryOut)
def update_lead_owner(
    lead_id: str,
    body: OwnerUpdateRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_admin_api_key),
) -> LeadSummaryOut:
    lead = _get_lead_or_404(db, lead_id)
    lead.owner = body.owner
    lead.updated_at = utcnow()
    record_activity(
        db,
        lead_id=lead.id,
        event_type="OWNER_UPDATED",
        actor=actor,
        summary=f"Lead owner assigned to {body.owner}",
        details={"owner": body.owner},
    )
    commit_with_retry(db)
    return LeadSummaryOut.model_validate(lead, from_attributes=True)


@router.post("/{lead_id}/close", response_model=LeadSummaryOut)
def close_lead(
    lead_id: str,
    body: CloseLeadRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_admin_api_key),
) -> LeadSummaryOut:
    lead = _get_lead_or_404(db, lead_id)
    try:
        transition_lead_status(db, lead, LeadStatus.CLOSED, reason=body.reason, actor=actor)
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    commit_with_retry(db)
    return LeadSummaryOut.model_validate(lead, from_attributes=True)


@router.post("/{lead_id}/opt-out", response_model=LeadSummaryOut)
def opt_out_lead(
    lead_id: str,
    body: OptOutRequest,
    db: Session = Depends(get_db),
) -> LeadSummaryOut:
    lead = _get_lead_or_404(db, lead_id)
    lead.opted_out = True
    lead.opted_out_at = lead.opted_out_at or utcnow()
    if lead.status != LeadStatus.OPTED_OUT.value:
        transition_lead_status(db, lead, LeadStatus.OPTED_OUT, reason=body.reason, actor="customer_or_operator")
    record_activity(
        db,
        lead_id=lead.id,
        event_type="OPT_OUT_RECORDED",
        summary=f"Opt-out recorded: {body.reason}",
        details={"reason": body.reason},
    )
    commit_with_retry(db)
    return LeadSummaryOut.model_validate(lead, from_attributes=True)
