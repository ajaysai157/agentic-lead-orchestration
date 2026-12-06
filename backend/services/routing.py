"""Deterministic routing policy with safety and confidence overrides."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.core.exceptions import DeliveryError
from backend.core.state_machine import LeadStatus, transition_lead_status
from backend.models import Conversation, Lead, Qualification, ScoringResult
from backend.services.audit import record_activity
from backend.services.booking import initiate_consultation_booking
from backend.services.communication import (
    render_nurture_message,
    render_warm_followup,
    send_outbound_message,
)
from backend.services.error_queue import enqueue_processing_job
from backend.services.handover import create_handover_task


@dataclass
class RoutingDecision:
    route: str  # BOOKING | FOLLOW_UP | NURTURE | HUMAN_REVIEW | OPTED_OUT | DELIVERY_FAILED
    outbound_preview: str | None = None
    handover_task_id: str | None = None


def execute_routing(
    db: Session,
    *,
    lead: Lead,
    qual: Qualification,
    scoring: ScoringResult,
    conversation: Conversation,
    event_key: str,
    adapter_override: str | None = None,
) -> RoutingDecision:
    """Apply deterministic routing rules after scoring, enforcing safety overrides first."""
    settings = get_settings()
    sensitive_flags = [f for f in (qual.sensitive_flags or []) if f != "opt_out"]

    # 1. Opt-out check (highest precedence)
    if lead.opted_out or qual.opt_out_requested or "opt_out" in (qual.sensitive_flags or []):
        transition_lead_status(db, lead, LeadStatus.OPTED_OUT, reason="Lead requested opt-out.")
        record_activity(
            db,
            lead_id=lead.id,
            event_type="OPT_OUT_RECORDED",
            summary="Lead opted out; all automated outbound permanently suppressed.",
            details={"source": lead.primary_source},
        )
        return RoutingDecision(route="OPTED_OUT")

    # 2. Sensitive intent override (complaint, legal_threat, abusive_content, human_request)
    if sensitive_flags:
        transition_lead_status(
            db,
            lead,
            LeadStatus.HANDED_OVER,
            reason=f"Sensitive intent detected: {', '.join(sensitive_flags)}",
        )
        task = create_handover_task(
            db,
            lead=lead,
            reason=f"Immediate human handover required due to sensitive flags: {', '.join(sensitive_flags)}.",
            trigger_type="SENSITIVE_INTENT",
            trigger_details={"sensitive_flags": sensitive_flags, "intent": qual.intent},
            recommended_action="Review conversation urgently and respond personally; automated sales suppressed.",
        )
        record_activity(
            db,
            lead_id=lead.id,
            event_type="ROUTING_DECISION",
            summary=f"Routed to HUMAN_REVIEW (sensitive_flags={sensitive_flags})",
            details={"route": "HUMAN_REVIEW", "task_id": task.id},
        )
        return RoutingDecision(route="HUMAN_REVIEW", handover_task_id=task.id)

    # 3. Low-confidence or insufficient-evidence gate (blocks automated HOT/WARM actions)
    low_confidence = scoring.confidence < settings.min_confidence_threshold
    if low_confidence or (scoring.classification == "HOT" and scoring.insufficient_evidence):
        transition_lead_status(
            db,
            lead,
            LeadStatus.HANDED_OVER,
            reason=f"Low confidence ({scoring.confidence:.2f} < {settings.min_confidence_threshold:.2f}) or insufficient evidence.",
        )
        task = create_handover_task(
            db,
            lead=lead,
            reason=f"Confidence {scoring.confidence:.2f} below threshold {settings.min_confidence_threshold:.2f}; automated {scoring.classification} action prevented.",
            trigger_type="LOW_CONFIDENCE",
            trigger_details={
                "confidence": scoring.confidence,
                "threshold": settings.min_confidence_threshold,
                "ambiguity_flags": qual.ambiguity_flags,
                "missing_information": qual.missing_information,
            },
            recommended_action=f"Verify scope/budget manually before proceeding with {scoring.classification} workflow.",
        )
        record_activity(
            db,
            lead_id=lead.id,
            event_type="ROUTING_DECISION",
            summary=f"Routed to HUMAN_REVIEW due to low confidence ({scoring.confidence:.2f})",
            details={"route": "HUMAN_REVIEW", "task_id": task.id},
        )
        return RoutingDecision(route="HUMAN_REVIEW", handover_task_id=task.id)

    # 4. Standard score-based routing
    if scoring.classification == "HOT":
        record_activity(
            db,
            lead_id=lead.id,
            event_type="ROUTING_DECISION",
            summary="Routed HOT lead to consultation booking.",
            details={"route": "BOOKING", "score": scoring.score, "confidence": scoring.confidence},
        )
        try:
            outcome = initiate_consultation_booking(
                db,
                lead=lead,
                conversation=conversation,
                need=qual.need,
                language=qual.language,
                idempotency_key=f"booking_{lead.id}_{event_key}",
                adapter_override=adapter_override,
            )
            return RoutingDecision(route="BOOKING", outbound_preview=outcome.message.content)
        except DeliveryError as exc:
            return _handle_delivery_failure(db, lead=lead, error=str(exc), route_attempted="BOOKING")

    if scoring.classification == "WARM":
        transition_lead_status(
            db,
            lead,
            LeadStatus.FOLLOW_UP_SENT,
            reason=f"WARM lead ({scoring.score}/100) routed to personalized follow-up.",
        )
        record_activity(
            db,
            lead_id=lead.id,
            event_type="ROUTING_DECISION",
            summary="Routed WARM lead to personalized follow-up.",
            details={"route": "FOLLOW_UP", "score": scoring.score, "confidence": scoring.confidence},
        )
        template_id, body = render_warm_followup(
            name=lead.name,
            need=qual.need,
            missing_fields=qual.missing_information or [],
            language=qual.language,
        )
        try:
            outcome = send_outbound_message(
                db,
                lead=lead,
                conversation=conversation,
                message_type="FOLLOW_UP",
                template_id=template_id,
                content=body,
                channel=conversation.channel,
                idempotency_key=f"followup_{lead.id}_{event_key}",
                adapter_override=adapter_override,
            )
            return RoutingDecision(route="FOLLOW_UP", outbound_preview=outcome.message.content)
        except DeliveryError as exc:
            return _handle_delivery_failure(db, lead=lead, error=str(exc), route_attempted="FOLLOW_UP")

    # COLD -> Park in NURTURE without aggressive follow-up
    transition_lead_status(
        db,
        lead,
        LeadStatus.NURTURE,
        reason=f"COLD lead ({scoring.score}/100) parked in low-touch nurture.",
    )
    record_activity(
        db,
        lead_id=lead.id,
        event_type="ROUTING_DECISION",
        summary="Routed COLD lead to low-touch nurture/park.",
        details={"route": "NURTURE", "score": scoring.score, "intent": qual.intent},
    )
    # Never send sales nurture to spam; park silently
    if qual.intent == "spam":
        return RoutingDecision(route="NURTURE", outbound_preview=None)

    template_id, body = render_nurture_message(name=lead.name, intent=qual.intent)
    try:
        outcome = send_outbound_message(
            db,
            lead=lead,
            conversation=conversation,
            message_type="NURTURE",
            template_id=template_id,
            content=body,
            channel=conversation.channel,
            idempotency_key=f"nurture_{lead.id}_{event_key}",
            adapter_override=adapter_override,
        )
        return RoutingDecision(route="NURTURE", outbound_preview=outcome.message.content)
    except DeliveryError as exc:
        return _handle_delivery_failure(db, lead=lead, error=str(exc), route_attempted="NURTURE")


def _handle_delivery_failure(
    db: Session,
    *,
    lead: Lead,
    error: str,
    route_attempted: str,
) -> RoutingDecision:
    """Escalate permanent delivery failure to error queue and human review."""
    enqueue_processing_job(
        db,
        job_type="OUTBOUND_RETRY",
        lead_id=lead.id,
        inbound_event_id=None,
        payload={"route_attempted": route_attempted},
        last_error=error,
        status="DEAD_LETTER",
    )
    transition_lead_status(
        db,
        lead,
        LeadStatus.HANDED_OVER,
        reason=f"Outbound delivery failed for {route_attempted}: {error[:120]}",
    )
    task = create_handover_task(
        db,
        lead=lead,
        reason=f"Automated delivery failed permanently for {route_attempted}: {error}",
        trigger_type="DELIVERY_FAILURE",
        trigger_details={"route_attempted": route_attempted, "error": error},
        recommended_action="Send message manually through CRM channel or check delivery provider.",
    )
    return RoutingDecision(route="DELIVERY_FAILED", handover_task_id=task.id)
