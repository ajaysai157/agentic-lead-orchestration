"""Template-constrained communication layer, safety gates, and replaceable delivery adapters."""

from dataclasses import dataclass
from datetime import timedelta
import random
import smtplib
from email.message import EmailMessage
import time

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.core.exceptions import DeliveryError, SafetyGateBlockedError
from backend.models import Conversation, Lead, Message, utcnow
from backend.services.audit import record_activity


@dataclass
class DeliveryOutcome:
    message: Message
    delivered: bool
    suppressed: bool
    blocked_reason: str | None = None


class BaseDeliveryAdapter:
    name: str

    def send(self, *, recipient_email: str | None, recipient_phone: str | None, channel: str, content: str, idempotency_key: str) -> None:
        raise NotImplementedError


class SimulatedDeliveryAdapter(BaseDeliveryAdapter):
    name = "simulated"

    def send(self, *, recipient_email: str | None, recipient_phone: str | None, channel: str, content: str, idempotency_key: str) -> None:
        # Simulated adapter logs/persists delivery cleanly without external credentials.
        return None


class WebhookDeliveryAdapter(BaseDeliveryAdapter):
    name = "webhook"

    def __init__(self, webhook_url: str, timeout: float = 10.0) -> None:
        self.webhook_url = webhook_url
        self.timeout = timeout

    def send(self, *, recipient_email: str | None, recipient_phone: str | None, channel: str, content: str, idempotency_key: str) -> None:
        if not self.webhook_url:
            raise DeliveryError("OUTBOUND_WEBHOOK_URL is not configured.")
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    self.webhook_url,
                    json={"channel": channel, "content": content, "idempotency_key": idempotency_key},
                )
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise DeliveryError(f"Webhook delivery failed: {exc}") from exc


class SMTPDeliveryAdapter(BaseDeliveryAdapter):
    name = "smtp"

    def send(self, *, recipient_email: str | None, recipient_phone: str | None, channel: str, content: str, idempotency_key: str) -> None:
        settings = get_settings()
        if not settings.smtp_host or not recipient_email:
            raise DeliveryError("SMTP host or recipient email missing.")
        msg = EmailMessage()
        msg["Subject"] = "Prewise — Follow-up on Your Project Enquiry"
        msg["From"] = settings.smtp_from_email or settings.smtp_user
        msg["To"] = recipient_email
        msg.set_content(content)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                server.starttls()
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        except Exception as exc:
            raise DeliveryError(f"SMTP delivery failed: {exc}") from exc


def get_delivery_adapter(adapter_override: str | None = None) -> BaseDeliveryAdapter:
    settings = get_settings()
    choice = (adapter_override or settings.communication_adapter).lower()
    if choice == "webhook":
        return WebhookDeliveryAdapter(settings.outbound_webhook_url)
    if choice == "smtp":
        return SMTPDeliveryAdapter()
    return SimulatedDeliveryAdapter()


def check_outbound_safety(
    db: Session,
    *,
    lead: Lead,
    message_type: str,
    idempotency_key: str,
    has_sensitive_flags: bool = False,
) -> str | None:
    """Final safety gate immediately before any outbound send. Returns block reason or None if safe."""
    db.refresh(lead)
    settings = get_settings()

    if lead.opted_out or lead.status == "OPTED_OUT":
        return "Lead has opted out; all outbound messages are permanently suppressed."

    if has_sensitive_flags or lead.status == "HANDED_OVER":
        if message_type != "HANDOVER_ACK":
            return "Lead is in sensitive/handed-over state; automated sales outbound suppressed."

    if message_type in {"FOLLOW_UP", "NURTURE"}:
        if lead.follow_up_count >= settings.max_follow_ups:
            return f"Follow-up limit reached ({lead.follow_up_count}/{settings.max_follow_ups})."
        if lead.last_contacted_at is not None and settings.follow_up_cooldown_minutes > 0:
            last_at = lead.last_contacted_at
            now = utcnow()
            if last_at.tzinfo is None:
                last_at = last_at.replace(tzinfo=now.tzinfo)
            if now - last_at < timedelta(minutes=settings.follow_up_cooldown_minutes):
                # Allow initial automated response if follow_up_count == 0
                if lead.follow_up_count > 0:
                    return f"Follow-up cooldown active ({settings.follow_up_cooldown_minutes} min)."

    existing = db.scalar(select(Message).where(Message.idempotency_key == idempotency_key))
    if existing is not None and existing.delivery_status in {"SENT", "DELIVERED"}:
        return f"Duplicate outbound suppressed via idempotency key {idempotency_key}."

    return None


def render_clarification_message(*, name: str | None, questions: list[str], language: str) -> tuple[str, str]:
    greeting = f"Hi {name}," if name else ("Namaste!" if language == "hinglish" else "Hi there,")
    q_lines = "\n".join(f"{idx}. {q}" for idx, q in enumerate(questions[:2], start=1))
    if language == "hinglish":
        body = (
            f"{greeting}\n"
            "Prewise se sampark karne ke liye dhanyavaad. Aapki requirement ko sahi tarah samajhne ke liye kripya yeh chhote sawal bata dein:\n"
            f"{q_lines}\n\n"
            "Reply STOP anytime to opt out of messages."
        )
        return "clarification_hinglish_v1", body
    body = (
        f"{greeting}\n"
        "Thank you for reaching out to Prewise. To help us scope your request accurately, could you share:\n"
        f"{q_lines}\n\n"
        "Reply STOP anytime to opt out."
    )
    return "clarification_en_v1", body


def render_warm_followup(*, name: str | None, need: str | None, missing_fields: list[str], language: str) -> tuple[str, str]:
    greeting = f"Hi {name}," if name else "Hi there,"
    topic = need[:120] if need else "your upcoming technology project"
    ask = ""
    if "budget" in missing_fields and "timeline" in missing_fields:
        ask = "When convenient, sharing your approximate budget range and target timeline will help us prepare a tailored proposal."
    elif "budget" in missing_fields:
        ask = "When convenient, could you share your approximate budget range so we can align the right technical approach?"
    elif "timeline" in missing_fields:
        ask = "When convenient, let us know your preferred target launch timeline so we can plan next steps."
    else:
        ask = "Let us know if you would like us to share relevant case studies or schedule an exploratory chat."

    if language == "hinglish":
        body = (
            f"{greeting}\n"
            f"Prewise mein aapki enquiry ({topic}) ke liye thank you. {ask}\n"
            "Koi bhi fixed pricing ya timeline commit karne se pehle humari engineering team aapki exact requirements review karegi.\n\n"
            "Reply STOP anytime to opt out."
        )
        return "warm_followup_hinglish_v1", body

    body = (
        f"{greeting}\n"
        f"Thank you for contacting Prewise regarding {topic}. {ask}\n"
        "Once we have those details, our engineering team can prepare an accurate scope without guesswork.\n\n"
        "Reply STOP anytime to opt out."
    )
    return "warm_followup_en_v1", body


def render_nurture_message(*, name: str | None, intent: str) -> tuple[str, str]:
    greeting = f"Hi {name}," if name else "Hi there,"
    if intent in {"student_enquiry", "job_seeker"}:
        body = (
            f"{greeting}\n"
            "Thank you for reaching out to Prewise. At the moment our consultation pipeline handles commercial project engagements, "
            "so we have parked your note for our general community updates.\n\n"
            "Reply STOP anytime to opt out."
        )
        return "nurture_non_commercial_v1", body
    body = (
        f"{greeting}\n"
        "Thank you for getting in touch with Prewise. We have saved your details and will keep you in mind whenever you are ready to explore a project.\n\n"
        "Reply STOP anytime to opt out."
    )
    return "nurture_cold_v1", body


def send_outbound_message(
    db: Session,
    *,
    lead: Lead,
    conversation: Conversation | None,
    message_type: str,
    template_id: str,
    content: str,
    channel: str,
    idempotency_key: str,
    has_sensitive_flags: bool = False,
    adapter_override: str | None = None,
    max_retries: int = 2,
) -> DeliveryOutcome:
    """Send an outbound message with pre-send safety gate, idempotency, and bounded retry."""
    block_reason = check_outbound_safety(
        db,
        lead=lead,
        message_type=message_type,
        idempotency_key=idempotency_key,
        has_sensitive_flags=has_sensitive_flags,
    )
    if block_reason is not None:
        # Check if it was simply an idempotent replay of an already delivered message
        existing = db.scalar(select(Message).where(Message.idempotency_key == idempotency_key))
        if existing is not None and existing.delivery_status in {"SENT", "DELIVERED"}:
            return DeliveryOutcome(message=existing, delivered=True, suppressed=True, blocked_reason=block_reason)

        suppressed_msg = Message(
            lead_id=lead.id,
            conversation_id=conversation.id if conversation else None,
            direction="OUTBOUND",
            message_type=message_type,
            channel=channel,
            template_id=template_id,
            content=content,
            delivery_status="SUPPRESSED",
            delivery_adapter="safety_gate",
            idempotency_key=None,
            error_detail=block_reason,
            created_at=utcnow(),
        )
        db.add(suppressed_msg)
        db.flush()
        record_activity(
            db,
            lead_id=lead.id,
            event_type="OUTBOUND_SUPPRESSED",
            summary=f"Outbound {message_type} suppressed: {block_reason}",
            details={"message_type": message_type, "reason": block_reason},
        )
        return DeliveryOutcome(message=suppressed_msg, delivered=False, suppressed=True, blocked_reason=block_reason)

    adapter = get_delivery_adapter(adapter_override)
    msg = Message(
        lead_id=lead.id,
        conversation_id=conversation.id if conversation else None,
        direction="OUTBOUND",
        message_type=message_type,
        channel=channel,
        template_id=template_id,
        content=content,
        delivery_status="PENDING",
        delivery_adapter=adapter.name,
        idempotency_key=idempotency_key,
        retry_count=0,
        created_at=utcnow(),
    )
    try:
        with db.begin_nested():
            db.add(msg)
            db.flush()
    except IntegrityError:
        existing = db.scalar(select(Message).where(Message.idempotency_key == idempotency_key))
        assert existing is not None
        return DeliveryOutcome(message=existing, delivered=True, suppressed=True, blocked_reason="Idempotent replay.")

    last_error: str | None = None
    for attempt in range(max_retries + 1):
        # Re-check opt-out immediately before every send/retry attempt!
        db.refresh(lead)
        if lead.opted_out or lead.status == "OPTED_OUT":
            msg.delivery_status = "SUPPRESSED"
            msg.error_detail = "Opted out prior to delivery attempt."
            db.flush()
            record_activity(
                db,
                lead_id=lead.id,
                event_type="OUTBOUND_SUPPRESSED",
                summary="Outbound cancelled during retry because lead opted out.",
                details={"message_id": msg.id},
            )
            return DeliveryOutcome(message=msg, delivered=False, suppressed=True, blocked_reason=msg.error_detail)

        try:
            adapter.send(
                recipient_email=lead.email,
                recipient_phone=lead.phone,
                channel=channel,
                content=content,
                idempotency_key=idempotency_key,
            )
            msg.delivery_status = "DELIVERED"
            msg.sent_at = utcnow()
            msg.retry_count = attempt
            if message_type in {"FOLLOW_UP", "NURTURE"}:
                lead.follow_up_count += 1
            lead.last_contacted_at = msg.sent_at
            lead.updated_at = utcnow()
            db.flush()

            record_activity(
                db,
                lead_id=lead.id,
                event_type="MESSAGE_DELIVERED",
                summary=f"Delivered {message_type} via {adapter.name} ({channel})",
                details={
                    "message_id": msg.id,
                    "message_type": message_type,
                    "template_id": template_id,
                    "adapter": adapter.name,
                    "retry_count": attempt,
                },
            )
            return DeliveryOutcome(message=msg, delivered=True, suppressed=False)
        except DeliveryError as exc:
            last_error = str(exc)
            msg.retry_count = attempt + 1
            if attempt < max_retries:
                time.sleep((0.15 * (2**attempt)) + random.uniform(0.01, 0.08))

    msg.delivery_status = "FAILED"
    msg.error_detail = last_error
    db.flush()
    record_activity(
        db,
        lead_id=lead.id,
        event_type="MESSAGE_DELIVERY_FAILED",
        summary=f"Failed delivering {message_type} after {max_retries + 1} attempts",
        details={"message_id": msg.id, "error": last_error},
    )
    raise DeliveryError(last_error or "Outbound delivery failed.")
