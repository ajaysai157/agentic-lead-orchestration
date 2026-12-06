"""Consultation booking conversation workflow for qualified HOT leads (Teams / Google Meet)."""

import re

from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.core.state_machine import LeadStatus, transition_lead_status
from backend.models import Conversation, Lead, utcnow
from backend.services.audit import record_activity
from backend.services.communication import DeliveryOutcome, send_outbound_message
from backend.services.handover import create_handover_task


def render_booking_initiation_message(*, name: str | None, need: str | None, language: str) -> tuple[str, str]:
    """Generate a consultation booking prompt without inventing calendar availability."""
    settings = get_settings()
    greeting = f"Hi {name}," if name else "Hi there,"
    scope_ref = need[:110] if need else "your project"

    calendar_note = ""
    if settings.calendar_provider != "none" and settings.calendar_booking_link:
        calendar_note = f" You can also pick an open slot directly here: {settings.calendar_booking_link}"

    if language == "hinglish":
        body = (
            f"{greeting}\n"
            f"Prewise mein aapki requirement ({scope_ref}) ke baare mein detail share karne ke liye thank you! "
            "Hum is par aage badhne ke liye aapke saath ek short consultation call (Microsoft Teams ya Google Meet par) schedule karna chahenge.\n"
            "Kripya apni preferred date, time (timezone ke saath), aur Teams/Google Meet preference share karein — humari team confirm karke invite bhej degi."
            f"{calendar_note}\n\n"
            "Reply STOP anytime to opt out."
        )
        return "booking_init_hinglish_v1", body

    body = (
        f"{greeting}\n"
        f"Thank you for sharing the details about {scope_ref}. We would love to set up a technical consultation call "
        "on Microsoft Teams or Google Meet to review scope and next steps.\n"
        "Could you share 1–2 preferred dates/times (with your timezone) and whether you prefer Teams or Google Meet? "
        "Our team will check availability and send a confirmed calendar invite."
        f"{calendar_note}\n\n"
        "Reply STOP anytime to opt out."
    )
    return "booking_init_en_v1", body


def initiate_consultation_booking(
    db: Session,
    *,
    lead: Lead,
    conversation: Conversation,
    need: str | None,
    language: str,
    idempotency_key: str,
    adapter_override: str | None = None,
) -> DeliveryOutcome:
    """Move HOT lead into BOOKING_IN_PROGRESS and ask for preferred date/time & Teams/Meet choice."""
    transition_lead_status(
        db,
        lead,
        LeadStatus.BOOKING_IN_PROGRESS,
        reason="Qualified HOT lead with sufficient confidence; starting consultation booking.",
    )
    conversation.state = "BOOKING_AWAITING_SLOT"
    conversation.booking_status = "REQUESTED_PREFERRED_TIME"
    conversation.updated_at = utcnow()
    db.flush()

    template_id, content = render_booking_initiation_message(
        name=lead.name,
        need=need,
        language=language,
    )
    record_activity(
        db,
        lead_id=lead.id,
        event_type="BOOKING_INITIATED",
        summary="Initiated Teams/Google Meet consultation booking conversation.",
        details={"conversation_id": conversation.id, "template_id": template_id},
    )
    return send_outbound_message(
        db,
        lead=lead,
        conversation=conversation,
        message_type="BOOKING",
        template_id=template_id,
        content=content,
        channel=conversation.channel,
        idempotency_key=idempotency_key,
        adapter_override=adapter_override,
    )


def handle_booking_reply(
    db: Session,
    *,
    lead: Lead,
    conversation: Conversation,
    reply_text: str,
    idempotency_key: str,
    adapter_override: str | None = None,
) -> str:
    """Capture preferred meeting slot/platform; never claim booking confirmed unless calendar confirms."""
    lower = reply_text.lower()
    platform = "Microsoft Teams" if "teams" in lower else ("Google Meet" if "meet" in lower else "Teams / Google Meet")
    has_time_hint = bool(
        re.search(r"\b(mon|tue|wed|thu|fri|sat|sun|tomorrow|today|next week|\d{1,2}\s*(?:am|pm|:\d{2}))\b", lower)
    )

    conversation.booking_platform = platform
    if has_time_hint:
        conversation.booking_preferred_slot = reply_text.strip()[:200]
        conversation.booking_status = "PENDING_HUMAN_CALENDAR_CONFIRM"
        conversation.state = "BOOKING_SLOT_RECEIVED"
        db.flush()

        record_activity(
            db,
            lead_id=lead.id,
            event_type="BOOKING_SLOT_CAPTURED",
            summary=f"Captured preferred consultation slot ({platform}); escalated for calendar confirmation.",
            details={"platform": platform, "preferred_slot": conversation.booking_preferred_slot},
        )
        # Hand over to coordinator to issue verified calendar invite (never claim auto-confirmed without real calendar API)
        transition_lead_status(
            db,
            lead,
            LeadStatus.HANDED_OVER,
            reason="Preferred consultation slot received; human/calendar confirmation required.",
        )
        create_handover_task(
            db,
            lead=lead,
            reason=f"HOT lead provided preferred consultation slot on {platform}: '{conversation.booking_preferred_slot}'.",
            trigger_type="BOOKING_CONFIRMATION",
            trigger_details={"platform": platform, "preferred_slot": conversation.booking_preferred_slot},
            recommended_action=f"Send confirmed {platform} invite for requested slot and close booking.",
        )
        ack = (
            f"Thank you{f', {lead.name}' if lead.name else ''}! We have noted your preference ({platform}: {conversation.booking_preferred_slot}). "
            "A Prewise specialist will confirm calendar availability and send your invite shortly — your slot is pending confirmation."
        )
        send_outbound_message(
            db,
            lead=lead,
            conversation=conversation,
            message_type="BOOKING",
            template_id="booking_pending_confirm_v1",
            content=ack,
            channel=conversation.channel,
            idempotency_key=idempotency_key,
            has_sensitive_flags=False,
            adapter_override=adapter_override,
        )
        return "BOOKING_PENDING_CONFIRMATION"

    # Cannot parse a date/time automatically -> hand over safely
    transition_lead_status(
        db,
        lead,
        LeadStatus.HANDED_OVER,
        reason="Booking reply lacked clear date/time; handed over to human coordinator.",
    )
    create_handover_task(
        db,
        lead=lead,
        reason="HOT lead replied to booking prompt without clear date/time.",
        trigger_type="BOOKING_ESCALATION",
        trigger_details={"reply": reply_text[:200]},
        recommended_action="Reach out manually to finalize Teams/Google Meet consultation slot.",
    )
    return "HANDED_OVER"
