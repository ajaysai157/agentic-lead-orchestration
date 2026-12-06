"""Idempotent inbound event registration and conservative cross-channel deduplication."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import InboundEvent, Lead, LeadIdentity, utcnow
from backend.schemas.ingestion import CanonicalLeadInput
from backend.services.audit import record_activity
from backend.services.normalizer import normalize_email, phone_match_key


@dataclass
class IdempotencyResult:
    is_duplicate_event: bool
    inbound_event: InboundEvent


@dataclass
class DeduplicationResult:
    lead: Lead
    merged_into_existing: bool
    matched_by: str | None = None


def register_inbound_event(db: Session, canonical: CanonicalLeadInput) -> IdempotencyResult:
    """Register inbound event atomically; returns existing event if (source, external_event_id) already exists."""
    existing = db.scalar(
        select(InboundEvent).where(
            InboundEvent.source == canonical.source,
            InboundEvent.external_event_id == canonical.external_event_id,
        )
    )
    if existing is not None:
        return IdempotencyResult(is_duplicate_event=True, inbound_event=existing)

    event = InboundEvent(
        source=canonical.source,
        channel_type=canonical.channel_type,
        external_event_id=canonical.external_event_id,
        payload_hash=canonical.payload_hash,
        raw_payload=canonical.raw_payload,
        normalized_payload=canonical.model_dump(mode="json", exclude={"raw_payload"}),
        processing_status="RECEIVED",
        received_at=canonical.received_at,
    )
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
        return IdempotencyResult(is_duplicate_event=False, inbound_event=event)
    except IntegrityError:
        existing_after_race = db.scalar(
            select(InboundEvent).where(
                InboundEvent.source == canonical.source,
                InboundEvent.external_event_id == canonical.external_event_id,
            )
        )
        assert existing_after_race is not None
        return IdempotencyResult(is_duplicate_event=True, inbound_event=existing_after_race)


def _extract_candidate_identities(canonical: CanonicalLeadInput) -> list[tuple[str, str]]:
    """Build ordered list of strong identity keys for conservative deduplication.

    IMPORTANT: Never use company or name alone for merging so two different people at
    the same company are never falsely merged.
    """
    keys: list[tuple[str, str]] = []
    if canonical.email:
        norm_em = normalize_email(canonical.email)
        if norm_em:
            keys.append(("email", norm_em))
    if canonical.phone:
        p_key = phone_match_key(canonical.phone)
        if p_key:
            keys.append(("phone", p_key))
    if canonical.instagram_user_id:
        keys.append(("instagram_user_id", canonical.instagram_user_id.strip()))
    if canonical.instagram_username:
        keys.append(("instagram_username", canonical.instagram_username.strip().lower()))
    return keys


def find_or_create_lead(
    db: Session,
    canonical: CanonicalLeadInput,
    inbound_event: InboundEvent,
) -> DeduplicationResult:
    """Resolve incoming lead to existing CRM lead via conservative matching, or create a new NEW lead."""
    identities = _extract_candidate_identities(canonical)
    matched_lead: Lead | None = None
    matched_by: str | None = None

    for id_type, id_val in identities:
        existing_ident = db.scalar(
            select(LeadIdentity).where(
                LeadIdentity.identity_type == id_type,
                LeadIdentity.identity_value == id_val,
            )
        )
        if existing_ident is not None:
            matched_lead = db.get(Lead, existing_ident.lead_id)
            if matched_lead is not None:
                matched_by = f"{id_type}"
                break

    if matched_lead is not None:
        # Merge missing profile fields conservatively without overwriting verified values
        updated_fields: list[str] = []
        if not matched_lead.name and canonical.name:
            matched_lead.name = canonical.name
            updated_fields.append("name")
        if not matched_lead.email and canonical.email:
            matched_lead.email = canonical.email
            updated_fields.append("email")
        if not matched_lead.phone and canonical.phone:
            matched_lead.phone = canonical.phone
            updated_fields.append("phone")
        if not matched_lead.company and canonical.company:
            matched_lead.company = canonical.company
            updated_fields.append("company")
        if not matched_lead.location and canonical.location:
            matched_lead.location = canonical.location
            updated_fields.append("location")

        matched_lead.updated_at = utcnow()
        _register_identities(db, matched_lead.id, identities, source=canonical.source)
        inbound_event.lead_id = matched_lead.id
        db.flush()

        record_activity(
            db,
            lead_id=matched_lead.id,
            event_type="LEAD_MERGED",
            summary=f"Duplicate/cross-channel enquiry merged via {matched_by} from {canonical.source}",
            details={
                "matched_by": matched_by,
                "source": canonical.source,
                "channel_type": canonical.channel_type,
                "updated_fields": updated_fields,
                "inbound_event_id": inbound_event.id,
            },
        )
        return DeduplicationResult(lead=matched_lead, merged_into_existing=True, matched_by=matched_by)

    # Create new lead in NEW status
    lead = Lead(
        primary_source=canonical.source,
        name=canonical.name,
        email=canonical.email,
        phone=canonical.phone,
        company=canonical.company,
        location=canonical.location,
        status="NEW",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(lead)
    db.flush()

    _register_identities(db, lead.id, identities, source=canonical.source)
    inbound_event.lead_id = lead.id
    db.flush()

    record_activity(
        db,
        lead_id=lead.id,
        event_type="LEAD_RECEIVED",
        summary=f"New lead created from {canonical.channel_type}",
        details={
            "source": canonical.source,
            "channel_type": canonical.channel_type,
            "external_event_id": canonical.external_event_id,
            "inbound_event_id": inbound_event.id,
        },
    )
    return DeduplicationResult(lead=lead, merged_into_existing=False, matched_by=None)


def _register_identities(
    db: Session,
    lead_id: str,
    identities: list[tuple[str, str]],
    *,
    source: str,
) -> None:
    """Persist new identity keys safely under concurrency."""
    for id_type, id_val in identities:
        exists = db.scalar(
            select(LeadIdentity).where(
                LeadIdentity.identity_type == id_type,
                LeadIdentity.identity_value == id_val,
            )
        )
        if exists is not None:
            continue
        try:
            with db.begin_nested():
                db.add(
                    LeadIdentity(
                        lead_id=lead_id,
                        identity_type=id_type,
                        identity_value=id_val,
                        verified=True,
                        source=source,
                        created_at=utcnow(),
                    )
                )
                db.flush()
        except IntegrityError:
            pass


def link_extracted_contact_identities(
    db: Session,
    lead: Lead,
    *,
    email: str | None,
    phone: str | None,
    source: str,
) -> None:
    """Persist contact identities extracted by the Qualification Agent."""
    identities: list[tuple[str, str]] = []
    if email:
        norm_em = normalize_email(email)
        if norm_em:
            if not lead.email:
                lead.email = norm_em
            identities.append(("email", norm_em))
    if phone:
        p_key = phone_match_key(phone)
        if p_key:
            if not lead.phone:
                lead.phone = phone
            identities.append(("phone", p_key))
    if identities:
        _register_identities(db, lead.id, identities, source=source)
