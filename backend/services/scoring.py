"""Deterministic 100-point scoring engine and independent heuristic confidence calculator."""

from decimal import Decimal

from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import Lead, Qualification, ScoringResult, utcnow
from backend.schemas.scoring import Classification, ScoreOutcome, SignalContribution
from backend.services.audit import record_activity


RUBRIC_VERSION = "v1.0"


def _budget_to_usd_approx(amount: Decimal | None, currency: str | None) -> float | None:
    if amount is None:
        return None
    val = float(amount)
    curr = (currency or "USD").upper()
    if curr == "INR":
        return val / 84.0
    if curr == "EUR":
        return val * 1.08
    if curr == "GBP":
        return val * 1.27
    return val


def compute_score(
    lead: Lead,
    qual: Qualification,
    *,
    hot_threshold: int | None = None,
    warm_threshold: int | None = None,
    clarification_timed_out: bool = False,
) -> ScoreOutcome:
    """Compute deterministic 0-100 score, classification, and independent heuristic confidence."""
    settings = get_settings()
    hot_cut = hot_threshold if hot_threshold is not None else settings.hot_threshold
    warm_cut = warm_threshold if warm_threshold is not None else settings.warm_threshold

    signals: list[SignalContribution] = []
    evidence_refs: list[str] = []

    is_disqualified_intent = qual.intent in {"spam", "student_enquiry", "job_seeker", "opt_out"}
    is_out_of_scope = qual.service_category == "out_of_scope"

    # 1. Business Need Clarity (0-25)
    if is_out_of_scope or is_disqualified_intent:
        need_pts = 0
        need_note = f"Out-of-scope or non-commercial intent ({qual.service_category} / {qual.intent})."
    elif qual.need and qual.service_category not in {None, "unknown"}:
        if len(qual.need.strip()) >= 45:
            need_pts = 25
            need_note = f"Specific in-scope {qual.service_category} need described."
        elif len(qual.need.strip()) >= 20:
            need_pts = 18
            need_note = f"Clear category ({qual.service_category}) with moderate detail."
        else:
            need_pts = 14
            need_note = f"Brief {qual.service_category} need."
        evidence_refs.append(f"need:{qual.service_category}")
    elif qual.service_category not in {None, "unknown"}:
        need_pts = 14
        need_note = f"Service category {qual.service_category} identified, brief detail."
        evidence_refs.append(f"category:{qual.service_category}")
    elif qual.need:
        need_pts = 8
        need_note = "General project mention without clear technical category."
    else:
        need_pts = 0
        need_note = "Missing business need."
    signals.append(SignalContribution(signal="business_need_clarity", points=need_pts, max_points=25, evidence=qual.need[:100] if qual.need else None, note=need_note))

    # 2. Budget Readiness (0-25)
    usd_budget = _budget_to_usd_approx(qual.budget_amount, qual.budget_currency)
    if is_out_of_scope or is_disqualified_intent:
        budget_pts = 0
        budget_note = "Budget points withheld for out-of-scope or non-buyer enquiry."
    elif usd_budget is not None:
        if usd_budget <= 0:
            budget_pts = 0
            budget_note = "Explicitly zero or no budget."
        elif usd_budget >= 3500:
            budget_pts = 25
            budget_note = f"Viable commercial budget stated ({qual.budget_raw or f'{qual.budget_amount} {qual.budget_currency}'})."
            evidence_refs.append(f"budget:{qual.budget_raw or qual.budget_amount}")
        elif usd_budget >= 1200:
            budget_pts = 15
            budget_note = f"Modest commercial budget stated ({qual.budget_raw or f'{qual.budget_amount} {qual.budget_currency}'})."
            evidence_refs.append(f"budget:{qual.budget_raw or qual.budget_amount}")
        elif usd_budget >= 400:
            budget_pts = 10
            budget_note = f"Small starter budget stated ({qual.budget_raw or f'{qual.budget_amount} {qual.budget_currency}'})."
            evidence_refs.append(f"budget:{qual.budget_raw or qual.budget_amount}")
        else:
            budget_pts = 4
            budget_note = f"Very tight/unrealistic agency budget ({qual.budget_raw or f'{qual.budget_amount} {qual.budget_currency}'})."
            evidence_refs.append(f"budget_low:{qual.budget_raw or qual.budget_amount}")
    elif qual.budget_raw:
        budget_pts = 12
        budget_note = f"Qualitative budget signal ({qual.budget_raw})."
        evidence_refs.append(f"budget_raw:{qual.budget_raw}")
    else:
        budget_pts = 0
        budget_note = "No budget evidence provided (conservative 0)."
    signals.append(SignalContribution(signal="budget_readiness", points=budget_pts, max_points=25, evidence=qual.budget_raw, note=budget_note))

    # 3. Timeline Urgency (0-20)
    urgency = qual.timeline_urgency or "unclear"
    if is_out_of_scope or is_disqualified_intent:
        time_pts = 0
        time_note = "Timeline points withheld for non-commercial/out-of-scope enquiry."
    elif urgency == "immediate":
        time_pts = 20
        time_note = f"Urgent timeline ({qual.timeline or 'immediate'})."
        evidence_refs.append("timeline:immediate")
    elif urgency == "near_term":
        time_pts = 12
        time_note = f"Near-term timeline ({qual.timeline or '1-3 months'})."
        evidence_refs.append("timeline:near_term")
    elif urgency == "exploratory":
        time_pts = 6
        time_note = f"Exploratory/flexible timeline ({qual.timeline or '3+ months'})."
        evidence_refs.append("timeline:exploratory")
    else:
        time_pts = 0
        time_note = "No timeline specified (conservative 0)."
    signals.append(SignalContribution(signal="timeline_urgency", points=time_pts, max_points=20, evidence=qual.timeline, note=time_note))

    # 4. Decision-Maker Involvement (0-15)
    if is_out_of_scope or is_disqualified_intent:
        dm_pts = 0
        dm_note = "No commercial decision authority."
    elif qual.is_decision_maker is True:
        dm_pts = 15
        dm_note = f"Confirmed decision maker ({qual.decision_maker_role or 'executive'})."
        evidence_refs.append(f"dm:{qual.decision_maker_role or 'yes'}")
    elif qual.decision_maker_role and qual.decision_maker_role.lower() != "student":
        dm_pts = 9
        dm_note = f"Stakeholder/evaluator role ({qual.decision_maker_role})."
        evidence_refs.append(f"role:{qual.decision_maker_role}")
    elif qual.company or lead.company:
        dm_pts = 5
        dm_note = "Company context provided, decision-maker role unspecified."
    else:
        dm_pts = 0
        dm_note = "Decision-maker authority unknown."
    signals.append(SignalContribution(signal="decision_maker_involvement", points=dm_pts, max_points=15, evidence=qual.decision_maker_role, note=dm_note))

    # 5. Purchase Intent (0-15)
    if qual.intent == "ready_to_buy":
        intent_pts = 15
        intent_note = "Explicit buying / kickoff / consultation intent."
        evidence_refs.append("intent:ready_to_buy")
    elif qual.intent == "evaluating_vendors":
        intent_pts = 8
        intent_note = "Active vendor evaluation."
        evidence_refs.append("intent:evaluating_vendors")
    elif qual.intent == "early_research":
        intent_pts = 5
        intent_note = "Early-stage research enquiry."
    elif qual.intent in {"just_browsing", "student_enquiry", "job_seeker", "spam", "opt_out"}:
        intent_pts = 0
        intent_note = f"No commercial purchase intent ({qual.intent})."
    else:
        intent_pts = 3 if need_pts > 0 else 0
        intent_note = "Intent unclear."
    signals.append(SignalContribution(signal="purchase_intent", points=intent_pts, max_points=15, evidence=qual.intent, note=intent_note))

    raw_total = need_pts + budget_pts + time_pts + dm_pts + intent_pts

    # Mandatory conservative caps
    if is_out_of_scope or is_disqualified_intent or qual.intent == "just_browsing":
        raw_total = min(raw_total, 35)

    # Explicit zero/no budget caps lead conservatively as COLD
    if usd_budget is not None and usd_budget <= 0:
        raw_total = min(raw_total, 35)

    # Exploratory ("later this year / 6 months") cannot become HOT
    if urgency == "exploratory":
        raw_total = min(raw_total, hot_cut - 5)

    # Unrealistic budget cap: cannot become HOT with < $400 agency budget
    if usd_budget is not None and 0 < usd_budget < 400:
        raw_total = min(raw_total, warm_cut + 10)

    total_score = max(0, min(100, raw_total))

    if total_score >= hot_cut:
        classification: Classification = "HOT"
    elif total_score >= warm_cut:
        classification = "WARM"
    else:
        classification = "COLD"

    # Independent Heuristic Confidence (0.00 - 1.00)
    confidence, insufficient_evidence = _calculate_heuristic_confidence(
        lead=lead,
        qual=qual,
        clarification_timed_out=clarification_timed_out,
    )

    reason_parts = [
        f"{classification} ({total_score}/100)",
        f"need={need_pts}/25",
        f"budget={budget_pts}/25",
        f"timeline={time_pts}/20",
        f"dm={dm_pts}/15",
        f"intent={intent_pts}/15",
    ]
    if is_out_of_scope or is_disqualified_intent:
        reason_parts.append(f"capped due to {qual.intent}/{qual.service_category}")
    if insufficient_evidence:
        reason_parts.append("insufficient evidence")

    return ScoreOutcome(
        score=total_score,
        classification=classification,
        reason="; ".join(reason_parts),
        signal_breakdown=signals,
        confidence=confidence,
        confidence_type="heuristic_evidence_score",
        insufficient_evidence=insufficient_evidence,
        evidence_references=evidence_refs,
        rubric_version=RUBRIC_VERSION,
    )


def _calculate_heuristic_confidence(
    *,
    lead: Lead,
    qual: Qualification,
    clarification_timed_out: bool,
) -> tuple[float, bool]:
    """Compute an explicit heuristic evidence-reliability score (not calibrated probability).

    Distinct from lead quality: a clear spam/student/just-browsing lead has high confidence
    because the negative classification evidence is unambiguous.
    """
    if qual.intent in {"spam", "student_enquiry", "job_seeker", "opt_out"} or qual.service_category == "out_of_scope":
        base = 0.88 if not qual.ambiguity_flags else 0.72
        return round(base, 2), False

    if qual.intent == "just_browsing":
        return 0.82, False

    # Commercial enquiry: measure evidence coverage across 5 signals
    completeness = float(qual.completeness_score or 0.0)
    conf = 0.30 + (0.55 * completeness)

    ambiguities = set(qual.ambiguity_flags or [])
    if "too_short_or_vague" in ambiguities:
        conf -= 0.18
    if "contradictory_budget" in ambiguities:
        conf -= 0.25
    if qual.repair_attempted:
        conf -= 0.08
    if qual.model_provider == "deterministic_fallback":
        conf -= 0.05
    if clarification_timed_out:
        conf -= 0.15
    if not (lead.email or lead.phone or lead.primary_source == "instagram"):
        conf -= 0.10
    if qual.service_category == "unknown":
        conf -= 0.15

    # Strong corroboration bonus when need + budget + timeline + contact all exist
    if completeness >= 0.80 and not ambiguities:
        conf += 0.12

    if "contradictory_budget" in ambiguities:
        conf = min(conf, 0.45)

    conf = max(0.10, min(0.98, round(conf, 2)))
    insufficient = conf < get_settings().min_confidence_threshold or completeness < 0.40 or "contradictory_budget" in ambiguities
    return conf, insufficient


def persist_scoring_result(
    db: Session,
    *,
    lead: Lead,
    qual: Qualification,
    outcome: ScoreOutcome,
) -> ScoringResult:
    """Persist ScoringResult and update Lead latest score snapshot."""
    record = ScoringResult(
        lead_id=lead.id,
        qualification_id=qual.id,
        score=outcome.score,
        classification=outcome.classification,
        reason=outcome.reason,
        signal_breakdown=[s.model_dump() for s in outcome.signal_breakdown],
        confidence=outcome.confidence,
        confidence_type=outcome.confidence_type,
        insufficient_evidence=outcome.insufficient_evidence,
        evidence_references=outcome.evidence_references,
        rubric_version=outcome.rubric_version,
        created_at=utcnow(),
    )
    db.add(record)

    lead.latest_score = outcome.score
    lead.latest_classification = outcome.classification
    lead.latest_confidence = outcome.confidence
    lead.updated_at = utcnow()
    db.flush()

    record_activity(
        db,
        lead_id=lead.id,
        event_type="SCORE_CALCULATED",
        summary=f"Scored {outcome.classification} ({outcome.score}/100, heuristic confidence={outcome.confidence:.2f})",
        details={
            "scoring_result_id": record.id,
            "score": outcome.score,
            "classification": outcome.classification,
            "confidence": outcome.confidence,
            "confidence_type": outcome.confidence_type,
            "insufficient_evidence": outcome.insufficient_evidence,
            "rubric_version": outcome.rubric_version,
        },
        model_version=qual.model_name,
        prompt_version=qual.prompt_version,
    )
    return record
