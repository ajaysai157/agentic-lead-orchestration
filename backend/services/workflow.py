"""End-to-end Lead Automation workflow orchestrator (Steps 1 through 9)."""

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.core.exceptions import LLMServiceError
from backend.core.state_machine import LeadStatus, transition_lead_status
from backend.models import Conversation, InboundEvent, Lead, Message, utcnow
from backend.schemas.ingestion import CanonicalLeadInput
from backend.schemas.lead import IngestionResponse
from backend.services.audit import record_activity
from backend.services.booking import handle_booking_reply
from backend.services.communication import render_clarification_message, send_outbound_message
from backend.services.deduplicator import find_or_create_lead, register_inbound_event
from backend.services.error_queue import enqueue_processing_job
from backend.services.handover import create_handover_task
from backend.services.qualification import (
    build_clarification_questions,
    needs_clarification,
    run_qualification,
)
from backend.services.routing import execute_routing
from backend.services.scoring import compute_score, persist_scoring_result


def _get_or_create_conversation(
    db: Session,
    *,
    lead: Lead,
    channel: str,
    external_thread_id: str | None,
) -> Conversation:
    conv = db.scalar(
        select(Conversation)
        .where(Conversation.lead_id == lead.id, Conversation.channel == channel)
        .order_by(Conversation.created_at.desc())
    )
    if conv is None:
        conv = Conversation(
            lead_id=lead.id,
            channel=channel,
            external_thread_id=external_thread_id,
            state="ACTIVE",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(conv)
        db.flush()
    return conv


def _record_inbound_message(
    db: Session,
    *,
    lead: Lead,
    conversation: Conversation,
    content: str,
    channel: str,
    event_id: str,
) -> None:
    idem_key = f"inbound_{event_id}"
    existing = db.scalar(select(Message).where(Message.idempotency_key == idem_key))
    if existing is not None:
        return
    msg = Message(
        lead_id=lead.id,
        conversation_id=conversation.id,
        direction="INBOUND",
        message_type="ENQUIRY",
        channel=channel,
        content=content or "[empty message]",
        delivery_status="RECEIVED",
        delivery_adapter=channel,
        idempotency_key=idem_key,
        created_at=utcnow(),
    )
    db.add(msg)
    db.flush()


def process_canonical_lead(
    db: Session,
    canonical: CanonicalLeadInput,
    *,
    provider_override: str | None = None,
    prompt_version_override: str | None = None,
    adapter_override: str | None = None,
) -> IngestionResponse:
    """Execute the full idempotent workflow for an Instagram or Website lead."""
    settings = get_settings()

    # STEP 2A: Idempotency check
    idem = register_inbound_event(db, canonical)
    event = idem.inbound_event
    if idem.is_duplicate_event:
        existing_lead = db.get(Lead, event.lead_id) if event.lead_id else None
        summary = event.result_summary or {}
        if existing_lead is not None:
            record_activity(
                db,
                lead_id=existing_lead.id,
                event_type="DUPLICATE_EVENT_IGNORED",
                summary=f"Idempotent replay of {canonical.source} event {canonical.external_event_id}",
                details={"inbound_event_id": event.id},
            )
        return IngestionResponse(
            status="idempotent_replay",
            idempotent_replay=True,
            merged_into_existing=bool(summary.get("merged_into_existing", False)),
            lead_id=existing_lead.id if existing_lead else (summary.get("lead_id") or ""),
            lead_status=existing_lead.status if existing_lead else (summary.get("lead_status") or "UNKNOWN"),
            inbound_event_id=event.id,
            classification=existing_lead.latest_classification if existing_lead else summary.get("classification"),
            score=existing_lead.latest_score if existing_lead else summary.get("score"),
            confidence=existing_lead.latest_confidence if existing_lead else summary.get("confidence"),
            route_taken=summary.get("route_taken"),
            outbound_message_preview=summary.get("outbound_message_preview"),
            handover_task_id=summary.get("handover_task_id"),
        )

    # STEP 2B: Conservative Deduplication
    dedup = find_or_create_lead(db, canonical, event)
    lead = dedup.lead
    conversation = _get_or_create_conversation(
        db,
        lead=lead,
        channel=canonical.channel_type,
        external_thread_id=canonical.external_thread_id,
    )
    _record_inbound_message(
        db,
        lead=lead,
        conversation=conversation,
        content=canonical.message_text,
        channel=canonical.channel_type,
        event_id=event.id,
    )

    # If already opted out, suppress everything immediately
    if lead.opted_out or lead.status == LeadStatus.OPTED_OUT.value:
        event.processing_status = "COMPLETED"
        event.processed_at = utcnow()
        summary = {
            "lead_id": lead.id,
            "lead_status": lead.status,
            "merged_into_existing": dedup.merged_into_existing,
            "route_taken": "OPTED_OUT",
        }
        event.result_summary = summary
        db.flush()
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=dedup.merged_into_existing,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=event.id,
            route_taken="OPTED_OUT",
        )

    # If lead already has an active consultation booking and submits a duplicate/cross-channel enquiry,
    # preserve the booking workflow instead of resetting or falsely escalating as a malformed slot reply.
    if dedup.merged_into_existing and lead.status == LeadStatus.BOOKING_IN_PROGRESS.value:
        record_activity(
            db,
            lead_id=lead.id,
            event_type="DUPLICATE_ENQUIRY_DURING_BOOKING",
            summary="Merged duplicate/cross-channel submission into existing BOOKING_IN_PROGRESS lead without duplicate booking outreach.",
            details={"source": canonical.source, "inbound_event_id": event.id},
        )
        event.processing_status = "COMPLETED"
        event.processed_at = utcnow()
        event.result_summary = {
            "lead_id": lead.id,
            "lead_status": lead.status,
            "merged_into_existing": True,
            "classification": lead.latest_classification,
            "score": lead.latest_score,
            "confidence": lead.latest_confidence,
            "route_taken": "BOOKING",
        }
        db.flush()
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=True,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=event.id,
            classification=lead.latest_classification,
            score=lead.latest_score,
            confidence=lead.latest_confidence,
            route_taken="BOOKING",
        )

    # If lead is awaiting a booking slot reply on the same thread, handle booking reply cleanly
    if lead.status == LeadStatus.BOOKING_IN_PROGRESS.value and conversation.state == "BOOKING_AWAITING_SLOT":
        route = handle_booking_reply(
            db,
            lead=lead,
            conversation=conversation,
            reply_text=canonical.message_text,
            idempotency_key=f"booking_reply_{event.id}",
            adapter_override=adapter_override,
        )
        event.processing_status = "COMPLETED"
        event.processed_at = utcnow()
        event.result_summary = {
            "lead_id": lead.id,
            "lead_status": lead.status,
            "merged_into_existing": dedup.merged_into_existing,
            "route_taken": route,
        }
        db.flush()
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=dedup.merged_into_existing,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=event.id,
            classification=lead.latest_classification,
            score=lead.latest_score,
            confidence=lead.latest_confidence,
            route_taken=route,
        )

    return _run_qualify_score_route(
        db,
        lead=lead,
        event=event,
        conversation=conversation,
        message_text=canonical.message_text,
        structured_hints=canonical.structured_hints,
        merged_into_existing=dedup.merged_into_existing,
        provider_override=provider_override,
        prompt_version_override=prompt_version_override,
        adapter_override=adapter_override,
        max_clarification_rounds=settings.max_clarification_rounds,
    )


def process_clarification_reply(
    db: Session,
    *,
    lead: Lead,
    reply_text: str,
    channel: str | None = None,
    external_event_id: str | None = None,
    provider_override: str | None = None,
    prompt_version_override: str | None = None,
    adapter_override: str | None = None,
) -> IngestionResponse:
    """Process a customer's reply to a pending clarification question and resume workflow."""
    settings = get_settings()
    chosen_channel = channel or lead.primary_source
    conversation = _get_or_create_conversation(
        db,
        lead=lead,
        channel=chosen_channel,
        external_thread_id=None,
    )
    msg_event_id = external_event_id or f"reply_{lead.id}_{utcnow().timestamp()}"
    _record_inbound_message(
        db,
        lead=lead,
        conversation=conversation,
        content=reply_text,
        channel=chosen_channel,
        event_id=msg_event_id,
    )
    record_activity(
        db,
        lead_id=lead.id,
        event_type="CLARIFICATION_RECEIVED",
        summary="Customer replied to clarification question.",
        details={"channel": chosen_channel},
    )

    if lead.opted_out or lead.status == LeadStatus.OPTED_OUT.value:
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=True,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=msg_event_id,
            route_taken="OPTED_OUT",
        )

    if lead.status == LeadStatus.BOOKING_IN_PROGRESS.value:
        route = handle_booking_reply(
            db,
            lead=lead,
            conversation=conversation,
            reply_text=reply_text,
            idempotency_key=f"booking_reply_{msg_event_id}",
            adapter_override=adapter_override,
        )
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=True,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=msg_event_id,
            classification=lead.latest_classification,
            score=lead.latest_score,
            confidence=lead.latest_confidence,
            route_taken=route,
        )

    return _run_qualify_score_route(
        db,
        lead=lead,
        event=None,
        conversation=conversation,
        message_text=reply_text,
        structured_hints={},
        merged_into_existing=True,
        provider_override=provider_override,
        prompt_version_override=prompt_version_override,
        adapter_override=adapter_override,
        max_clarification_rounds=settings.max_clarification_rounds,
    )


def handle_clarification_timeout(
    db: Session,
    *,
    lead: Lead,
    adapter_override: str | None = None,
) -> IngestionResponse:
    """Handle expired clarification deadline: score conservatively or hand over."""
    latest_qual = lead.qualifications[-1] if lead.qualifications else None
    if latest_qual is None:
        transition_lead_status(db, lead, LeadStatus.HANDED_OVER, reason="Clarification timed out without qualification.")
        task = create_handover_task(
            db,
            lead=lead,
            reason="Clarification timed out with no prior qualification.",
            trigger_type="CLARIFICATION_TIMEOUT",
        )
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=False,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=f"timeout_{lead.id}",
            route_taken="HUMAN_REVIEW",
            handover_task_id=task.id,
        )

    outcome = compute_score(lead, latest_qual, clarification_timed_out=True)
    transition_lead_status(
        db,
        lead,
        LeadStatus.SCORED,
        reason="Clarification timed out; applying conservative score.",
    )
    scoring_rec = persist_scoring_result(db, lead=lead, qual=latest_qual, outcome=outcome)
    conv = _get_or_create_conversation(db, lead=lead, channel=lead.primary_source, external_thread_id=None)
    routing = execute_routing(
        db,
        lead=lead,
        qual=latest_qual,
        scoring=scoring_rec,
        conversation=conv,
        event_key=f"timeout_{lead.id}_{utcnow().timestamp()}",
        adapter_override=adapter_override,
    )
    return IngestionResponse(
        status="processed",
        idempotent_replay=False,
        merged_into_existing=False,
        lead_id=lead.id,
        lead_status=lead.status,
        inbound_event_id=f"timeout_{lead.id}",
        classification=scoring_rec.classification,
        score=scoring_rec.score,
        confidence=scoring_rec.confidence,
        route_taken=routing.route,
        outbound_message_preview=routing.outbound_preview,
        handover_task_id=routing.handover_task_id,
    )


def _run_qualify_score_route(
    db: Session,
    *,
    lead: Lead,
    event: InboundEvent | None,
    conversation: Conversation,
    message_text: str,
    structured_hints: dict[str, Any],
    merged_into_existing: bool,
    provider_override: str | None,
    prompt_version_override: str | None,
    adapter_override: str | None,
    max_clarification_rounds: int,
) -> IngestionResponse:
    settings = get_settings()
    event_key = event.id if event else f"manual_{lead.id}_{int(utcnow().timestamp())}"

    # STEP 3: Move to QUALIFYING
    if lead.status != LeadStatus.QUALIFYING.value:
        transition_lead_status(db, lead, LeadStatus.QUALIFYING, reason="Starting AI lead qualification.")

    try:
        qual_outcome = run_qualification(
            db,
            lead=lead,
            inbound_event=event,
            message_text=message_text,
            structured_hints=structured_hints,
            provider_override=provider_override,
            prompt_version_override=prompt_version_override,
        )
    except LLMServiceError as exc:
        enqueue_processing_job(
            db,
            job_type="QUALIFICATION_RETRY",
            lead_id=lead.id,
            inbound_event_id=event.id if event else None,
            payload={"message_text": message_text[:500]},
            last_error=str(exc),
            status="FAILED",
        )
        transition_lead_status(
            db,
            lead,
            LeadStatus.FAILED_REVIEW,
            reason=f"LLM qualification failed safely: {str(exc)[:120]}",
        )
        task = create_handover_task(
            db,
            lead=lead,
            reason=f"Qualification failed safely (LLM unavailable or invalid schema): {exc}",
            trigger_type="LLM_FAILURE",
            trigger_details={"error": str(exc)},
            recommended_action="Retry qualification once LLM recovers or qualify lead manually.",
        )
        if event is not None:
            event.processing_status = "FAILED"
            event.processed_at = utcnow()
            event.result_summary = {"lead_id": lead.id, "lead_status": lead.status, "route_taken": "FAILED_REVIEW", "handover_task_id": task.id}
        db.flush()
        return IngestionResponse(
            status="failed_safe",
            idempotent_replay=False,
            merged_into_existing=merged_into_existing,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=event_key,
            route_taken="FAILED_REVIEW",
            handover_task_id=task.id,
        )

    qual = qual_outcome.qualification

    # Check immediate opt-out or sensitive flags BEFORE clarification
    if qual.opt_out_requested:
        transition_lead_status(db, lead, LeadStatus.OPTED_OUT, reason="Opt-out requested in message.")
        record_activity(db, lead_id=lead.id, event_type="OPT_OUT_RECORDED", summary="Customer opted out via inbound message.")
        if event is not None:
            event.processing_status = "COMPLETED"
            event.processed_at = utcnow()
            event.result_summary = {"lead_id": lead.id, "lead_status": lead.status, "route_taken": "OPTED_OUT", "merged_into_existing": merged_into_existing}
        db.flush()
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=merged_into_existing,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=event_key,
            route_taken="OPTED_OUT",
        )

    non_opt_sensitive = [f for f in (qual.sensitive_flags or []) if f != "opt_out"]
    if non_opt_sensitive:
        transition_lead_status(
            db,
            lead,
            LeadStatus.HANDED_OVER,
            reason=f"Immediate handover for sensitive flags: {', '.join(non_opt_sensitive)}",
        )
        task = create_handover_task(
            db,
            lead=lead,
            reason=f"Sensitive content detected ({', '.join(non_opt_sensitive)}). Automated sales suppressed.",
            trigger_type="SENSITIVE_INTENT",
            trigger_details={"sensitive_flags": non_opt_sensitive},
            recommended_action="Human specialist to review and handle customer directly.",
        )
        if event is not None:
            event.processing_status = "COMPLETED"
            event.processed_at = utcnow()
            event.result_summary = {"lead_id": lead.id, "lead_status": lead.status, "route_taken": "HUMAN_REVIEW", "handover_task_id": task.id, "merged_into_existing": merged_into_existing}
        db.flush()
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=merged_into_existing,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=event_key,
            route_taken="HUMAN_REVIEW",
            handover_task_id=task.id,
        )

    # STEP 4: Ask 1-2 clarifying questions if critical info missing and rounds < max
    if needs_clarification(lead, qual) and lead.clarification_rounds < max_clarification_rounds:
        questions = build_clarification_questions(lead, qual)
        transition_lead_status(
            db,
            lead,
            LeadStatus.AWAITING_CLARIFICATION,
            reason="Critical qualification info missing; asking clarifying questions.",
        )
        lead.clarification_rounds += 1
        conversation.state = "AWAITING_CLARIFICATION"
        conversation.pending_questions = questions
        conversation.clarification_deadline = utcnow() + timedelta(hours=settings.clarification_timeout_hours)
        conversation.updated_at = utcnow()
        db.flush()

        template_id, content = render_clarification_message(
            name=lead.name,
            questions=questions,
            language=qual.language,
        )
        record_activity(
            db,
            lead_id=lead.id,
            event_type="CLARIFICATION_SENT",
            summary=f"Sent clarification round {lead.clarification_rounds} ({len(questions)} question(s))",
            details={"questions": questions, "round": lead.clarification_rounds},
        )
        preview = None
        try:
            deliv = send_outbound_message(
                db,
                lead=lead,
                conversation=conversation,
                message_type="CLARIFICATION",
                template_id=template_id,
                content=content,
                channel=conversation.channel,
                idempotency_key=f"clarify_{lead.id}_{lead.clarification_rounds}_{event_key}",
                adapter_override=adapter_override,
            )
            preview = deliv.message.content
        except Exception:
            preview = content

        if event is not None:
            event.processing_status = "COMPLETED"
            event.processed_at = utcnow()
            event.result_summary = {
                "lead_id": lead.id,
                "lead_status": lead.status,
                "route_taken": "CLARIFICATION",
                "outbound_message_preview": preview,
                "merged_into_existing": merged_into_existing,
            }
        db.flush()
        return IngestionResponse(
            status="processed",
            idempotent_replay=False,
            merged_into_existing=merged_into_existing,
            lead_id=lead.id,
            lead_status=lead.status,
            inbound_event_id=event_key,
            route_taken="CLARIFICATION",
            outbound_message_preview=preview,
        )

    # STEP 5: Score lead deterministically
    outcome = compute_score(lead, qual)
    transition_lead_status(
        db,
        lead,
        LeadStatus.SCORED,
        reason=f"Scored {outcome.classification} ({outcome.score}/100, confidence={outcome.confidence:.2f})",
    )
    scoring_rec = persist_scoring_result(db, lead=lead, qual=qual, outcome=outcome)

    # STEP 6 & 7: Route and execute action
    routing = execute_routing(
        db,
        lead=lead,
        qual=qual,
        scoring=scoring_rec,
        conversation=conversation,
        event_key=event_key,
        adapter_override=adapter_override,
    )

    if event is not None:
        event.processing_status = "COMPLETED"
        event.processed_at = utcnow()
        event.result_summary = {
            "lead_id": lead.id,
            "lead_status": lead.status,
            "merged_into_existing": merged_into_existing,
            "classification": scoring_rec.classification,
            "score": scoring_rec.score,
            "confidence": scoring_rec.confidence,
            "route_taken": routing.route,
            "outbound_message_preview": routing.outbound_preview,
            "handover_task_id": routing.handover_task_id,
        }
    db.flush()

    return IngestionResponse(
        status="processed",
        idempotent_replay=False,
        merged_into_existing=merged_into_existing,
        lead_id=lead.id,
        lead_status=lead.status,
        inbound_event_id=event_key,
        classification=scoring_rec.classification,
        score=scoring_rec.score,
        confidence=scoring_rec.confidence,
        route_taken=routing.route,
        outbound_message_preview=routing.outbound_preview,
        handover_task_id=routing.handover_task_id,
    )
