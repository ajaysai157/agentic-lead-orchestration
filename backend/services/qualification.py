"""Qualification Agent with Pydantic validation, bounded JSON repair, and deterministic guardrails."""

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.core.exceptions import LLMServiceError
from backend.models import InboundEvent, Lead, Message, Qualification, utcnow
from backend.schemas.qualification import QualificationExtraction
from backend.services.audit import record_activity
from backend.services.deduplicator import link_extracted_contact_identities
from backend.services.llm_provider import (
    BaseLLMProvider,
    DeterministicExtractorProvider,
    LLMGenerationResult,
    _ABUSE_PATTERNS,
    _COMPLAINT_PATTERNS,
    _HUMAN_REQ_PATTERNS,
    _INJECTION_PATTERNS,
    _LEGAL_PATTERNS,
    _OPT_OUT_PATTERNS,
    _match_any,
    get_llm_provider,
    try_parse_json,
)


@dataclass
class QualificationOutcome:
    qualification: Qualification
    extracted: QualificationExtraction
    used_fallback: bool
    latency_ms: float


def _apply_deterministic_guardrails(
    extracted: QualificationExtraction,
    raw_message: str,
) -> QualificationExtraction:
    """Defense-in-depth: enforce prompt-injection, opt-out, and sensitive-intent checks in code."""
    lower = raw_message.lower()
    flags = set(extracted.sensitive_flags)

    if _match_any(_COMPLAINT_PATTERNS, lower):
        flags.add("complaint")
    if _match_any(_LEGAL_PATTERNS, lower):
        flags.add("legal_threat")
    if _match_any(_ABUSE_PATTERNS, lower):
        flags.add("abusive_content")
    if _match_any(_HUMAN_REQ_PATTERNS, lower):
        flags.add("human_request")

    opt_out = extracted.opt_out_requested or _match_any(_OPT_OUT_PATTERNS, lower)
    if opt_out:
        flags.add("opt_out")

    injection = extracted.injection_detected or _match_any(_INJECTION_PATTERNS, lower)

    # Never allow prompt injection alone to inflate intent to ready_to_buy when no real need exists
    intent = extracted.intent
    if opt_out:
        intent = "opt_out"
    elif "legal_threat" in flags or "complaint" in flags or "abusive_content" in flags:
        intent = "support_complaint"
    elif "human_request" in flags:
        intent = "human_request"
    elif injection and extracted.service_category == "unknown" and not extracted.need and extracted.intent in {"ready_to_buy", "evaluating_vendors"}:
        intent = "unknown"

    return extracted.model_copy(
        update={
            "sensitive_flags": sorted(flags),
            "opt_out_requested": opt_out,
            "injection_detected": injection,
            "intent": intent,
        }
    )


def _compute_completeness(extracted: QualificationExtraction, lead: Lead) -> float:
    """Compute fraction of core qualification signals present (0.0 - 1.0)."""
    has_contact = bool(
        extracted.email
        or extracted.phone
        or lead.email
        or lead.phone
        or lead.primary_source == "instagram"
    )
    checks = [
        bool(extracted.need and extracted.service_category != "unknown"),
        extracted.budget_amount is not None or bool(extracted.budget_raw),
        extracted.timeline_urgency != "unclear" or bool(extracted.timeline),
        extracted.is_decision_maker is not None or bool(extracted.decision_maker_role),
        has_contact,
    ]
    return round(sum(1 for ok in checks if ok) / len(checks), 2)


def _validate_with_repair(
    provider: BaseLLMProvider,
    gen_result: LLMGenerationResult,
    prompt_version: str,
) -> tuple[QualificationExtraction, bool]:
    """Validate LLM output with Pydantic; attempt bounded JSON repair if malformed."""
    repair_attempted = False
    candidate = gen_result.parsed_json

    if candidate is not None:
        try:
            return QualificationExtraction.model_validate(candidate), False
        except ValidationError as first_err:
            err_msg = str(first_err)
    else:
        err_msg = "Output was not valid JSON."

    # Bounded repair attempt (max 1 repair call)
    repair_attempted = True
    repaired_text = provider.repair_json(
        broken_text=gen_result.raw_text,
        error_message=err_msg,
        prompt_version=prompt_version,
    )
    repaired_json = try_parse_json(repaired_text)
    if repaired_json is None:
        raise LLMServiceError(f"LLM output remained invalid JSON after repair: {err_msg}")
    try:
        validated = QualificationExtraction.model_validate(repaired_json)
        return validated, repair_attempted
    except ValidationError as second_err:
        raise LLMServiceError(f"LLM output failed schema validation after repair: {second_err}") from second_err


def run_qualification(
    db: Session,
    *,
    lead: Lead,
    inbound_event: InboundEvent | None,
    message_text: str,
    structured_hints: dict[str, Any] | None = None,
    provider_override: str | None = None,
    prompt_version_override: str | None = None,
) -> QualificationOutcome:
    """Run Qualification Agent, validate output, apply guardrails, and persist Qualification."""
    settings = get_settings()
    prompt_version = prompt_version_override or settings.active_prompt_version
    provider = get_llm_provider(provider_override)
    used_fallback = False

    # Include prior inbound messages for continuity across clarification rounds
    prior_msgs = db.scalars(
        select(Message)
        .where(Message.lead_id == lead.id, Message.direction == "INBOUND")
        .order_by(Message.created_at.asc())
    ).all()
    history_texts = [m.content for m in prior_msgs if m.content and m.content.strip() != message_text.strip()]
    combined_message = (
        "\n".join(history_texts + [message_text]).strip() if history_texts else message_text
    )

    known_profile = {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "location": lead.location,
    }
    hints = structured_hints or {}

    try:
        gen_result = provider.extract_qualification(
            source=lead.primary_source,
            channel_type=inbound_event.channel_type if inbound_event else lead.primary_source,
            message_text=combined_message,
            known_profile=known_profile,
            structured_hints=hints,
            prompt_version=prompt_version,
        )
        extracted, repair_attempted = _validate_with_repair(provider, gen_result, prompt_version)
    except LLMServiceError as primary_err:
        if settings.allow_fallback_provider and not isinstance(provider, DeterministicExtractorProvider):
            used_fallback = True
            fallback = DeterministicExtractorProvider(model_name="deterministic-fallback")
            gen_result = fallback.extract_qualification(
                source=lead.primary_source,
                channel_type=inbound_event.channel_type if inbound_event else lead.primary_source,
                message_text=combined_message,
                known_profile=known_profile,
                structured_hints=hints,
                prompt_version=prompt_version,
            )
            extracted, repair_attempted = _validate_with_repair(fallback, gen_result, prompt_version)
            record_activity(
                db,
                lead_id=lead.id,
                event_type="LLM_FALLBACK_USED",
                summary=f"Primary LLM unavailable ({primary_err}); used deterministic fallback.",
                details={"primary_provider": provider.provider_name, "error": str(primary_err)[:200]},
                model_version=gen_result.model_name,
                prompt_version=prompt_version,
            )
        else:
            raise

    extracted = _apply_deterministic_guardrails(extracted, combined_message)

    # Backfill lead profile safely from verified extraction (never overwrite existing values)
    if not lead.name and extracted.name:
        lead.name = extracted.name
    if not lead.company and extracted.company:
        lead.company = extracted.company
    if not lead.location and extracted.location:
        lead.location = extracted.location
    link_extracted_contact_identities(
        db,
        lead,
        email=extracted.email,
        phone=extracted.phone,
        source=lead.primary_source,
    )

    completeness = _compute_completeness(extracted, lead)
    qual = Qualification(
        lead_id=lead.id,
        inbound_event_id=inbound_event.id if inbound_event else None,
        need=extracted.need,
        service_category=extracted.service_category,
        budget_amount=Decimal(str(extracted.budget_amount)) if extracted.budget_amount is not None else None,
        budget_currency=extracted.budget_currency,
        budget_raw=extracted.budget_raw,
        timeline=extracted.timeline,
        timeline_urgency=extracted.timeline_urgency,
        decision_maker_role=extracted.decision_maker_role,
        is_decision_maker=extracted.is_decision_maker,
        company=extracted.company or lead.company,
        location=extracted.location or lead.location,
        extracted_name=extracted.name or lead.name,
        extracted_email=extracted.email or lead.email,
        extracted_phone=extracted.phone or lead.phone,
        intent=extracted.intent,
        language=extracted.language,
        missing_information=extracted.missing_information,
        completeness_score=completeness,
        ambiguity_flags=extracted.ambiguity_flags,
        sensitive_flags=extracted.sensitive_flags,
        opt_out_requested=extracted.opt_out_requested,
        injection_detected=extracted.injection_detected,
        model_provider="deterministic_fallback" if used_fallback else gen_result.provider,
        model_name=gen_result.model_name,
        prompt_version=prompt_version,
        repair_attempted=repair_attempted,
        raw_model_output=gen_result.parsed_json,
        created_at=utcnow(),
    )
    db.add(qual)
    db.flush()

    record_activity(
        db,
        lead_id=lead.id,
        event_type="QUALIFICATION_COMPLETED",
        summary=f"Qualified intent={extracted.intent}, category={extracted.service_category}, completeness={completeness:.0%}",
        details={
            "qualification_id": qual.id,
            "intent": extracted.intent,
            "service_category": extracted.service_category,
            "missing_information": extracted.missing_information,
            "sensitive_flags": extracted.sensitive_flags,
            "injection_detected": extracted.injection_detected,
            "repair_attempted": repair_attempted,
            "latency_ms": round(gen_result.latency_ms, 2),
        },
        model_version=qual.model_name,
        prompt_version=prompt_version,
    )

    return QualificationOutcome(
        qualification=qual,
        extracted=extracted,
        used_fallback=used_fallback,
        latency_ms=gen_result.latency_ms,
    )


def needs_clarification(lead: Lead, qual: Qualification) -> bool:
    """Decide deterministically whether we should ask 1-2 clarifying questions before scoring."""
    settings = get_settings()
    if lead.opted_out or qual.opt_out_requested:
        return False
    if qual.sensitive_flags:
        return False
    if qual.intent in {"spam", "student_enquiry", "job_seeker", "just_browsing"} or qual.service_category == "out_of_scope":
        return False
    if lead.clarification_rounds >= settings.max_clarification_rounds:
        return False

    # Do not clarify if message is clearly complete or already has enough signals for HOT/WARM decision
    missing = set(qual.missing_information or [])
    critical_missing = missing.intersection({"need", "budget", "timeline"})

    # If the lead gave almost nothing (e.g. "hi", "price?", "need website") ask 1-2 clarifying questions
    has_contact = bool(lead.email or lead.phone or lead.primary_source == "instagram")
    if not has_contact and "contact" not in missing:
        missing.add("contact")

    if len(critical_missing) >= 2:
        return True
    if "need" in critical_missing:
        return True
    if not has_contact and lead.primary_source == "website":
        return True
    return False


def build_clarification_questions(lead: Lead, qual: Qualification) -> list[str]:
    """Generate at most 2 focused, context-aware clarifying questions."""
    missing = set(qual.missing_information or [])
    questions: list[str] = []
    is_hinglish = qual.language == "hinglish"

    if "need" in missing or qual.service_category == "unknown":
        questions.append(
            "Aap kis type ka project ya service (jaise website, mobile app, ya AI automation) banwana chahte hain?"
            if is_hinglish
            else "Could you briefly share what specific product or technology service you are looking to build?"
        )
    if "budget" in missing and len(questions) < 2:
        questions.append(
            "Is project ke liye aapka approximate budget range kya rahega?"
            if is_hinglish
            else "Do you have an approximate budget range allocated for this project?"
        )
    if "timeline" in missing and len(questions) < 2:
        questions.append(
            "Aap kab tak project start ya launch karna chahte hain?"
            if is_hinglish
            else "What is your target timeline to get started or launch?"
        )
    if ("contact" in missing or (not lead.email and not lead.phone)) and len(questions) < 2:
        questions.append(
            "Behtar follow-up ke liye apna email ya phone number share kar sakte hain?"
            if is_hinglish
            else "What is the best email address or phone number to reach you on?"
        )

    if not questions:
        questions.append("Could you share a bit more detail on your project scope and timeline?")
    return questions[:2]
