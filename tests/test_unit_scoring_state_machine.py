"""Unit tests for deterministic scoring rubric, confidence calculation, and state machine."""

from decimal import Decimal
import pytest

from backend.core.exceptions import InvalidStateTransitionError
from backend.core.state_machine import LeadStatus, transition_lead_status, validate_transition
from backend.models import Lead, Qualification
from backend.services.scoring import compute_score


def test_state_machine_enforces_valid_and_rejects_invalid_transitions(db_session):
    lead = Lead(primary_source="website", status="NEW")
    db_session.add(lead)
    db_session.flush()

    transition_lead_status(db_session, lead, LeadStatus.QUALIFYING, reason="Start")
    assert lead.status == "QUALIFYING"

    with pytest.raises(InvalidStateTransitionError):
        validate_transition(lead.status, LeadStatus.BOOKING_IN_PROGRESS)

    transition_lead_status(db_session, lead, LeadStatus.OPTED_OUT, reason="Stop")
    with pytest.raises(InvalidStateTransitionError):
        validate_transition(lead.status, LeadStatus.QUALIFYING, opted_out=True)


def test_scoring_rubric_hot_lead_with_high_confidence():
    lead = Lead(primary_source="website", email="ceo@acme.example", status="QUALIFYING")
    qual = Qualification(
        lead_id="l1",
        need="Custom SaaS customer portal in React and FastAPI with billing integration",
        service_category="web_development",
        budget_amount=Decimal("10000"),
        budget_currency="USD",
        budget_raw="$10,000",
        timeline="ASAP within 2 weeks",
        timeline_urgency="immediate",
        decision_maker_role="CEO / Founder",
        is_decision_maker=True,
        intent="ready_to_buy",
        language="en",
        missing_information=[],
        completeness_score=1.0,
        ambiguity_flags=[],
        sensitive_flags=[],
        opt_out_requested=False,
        injection_detected=False,
        model_provider="deterministic",
        model_name="test",
        prompt_version="v2",
        repair_attempted=False,
    )
    res = compute_score(lead, qual)
    assert res.classification == "HOT"
    assert res.score >= 90
    assert res.confidence >= 0.85


def test_out_of_scope_with_large_budget_never_becomes_hot():
    lead = Lead(primary_source="website", email="x@y.example", status="QUALIFYING")
    qual = Qualification(
        lead_id="l2",
        need="Wedding catering and photography for 300 guests",
        service_category="out_of_scope",
        budget_amount=Decimal("20000"),
        budget_currency="USD",
        budget_raw="$20,000",
        timeline="Next week",
        timeline_urgency="immediate",
        decision_maker_role="Owner",
        is_decision_maker=True,
        intent="early_research",
        language="en",
        missing_information=[],
        completeness_score=0.8,
        ambiguity_flags=[],
        sensitive_flags=[],
        opt_out_requested=False,
        injection_detected=False,
        model_provider="deterministic",
        model_name="test",
        prompt_version="v2",
        repair_attempted=False,
    )
    res = compute_score(lead, qual)
    assert res.classification == "COLD"
    assert res.score <= 35
    assert res.confidence >= 0.80  # High confidence that it is COLD


def test_contradictory_budget_lowers_confidence_below_auto_booking_threshold():
    lead = Lead(primary_source="website", email="c@d.example", status="QUALIFYING")
    qual = Qualification(
        lead_id="l3",
        need="AI automation workflow for sales team",
        service_category="ai_automation",
        budget_amount=Decimal("500"),
        budget_currency="USD",
        budget_raw="$500",
        timeline="ASAP",
        timeline_urgency="immediate",
        decision_maker_role="Founder",
        is_decision_maker=True,
        intent="ready_to_buy",
        language="en",
        missing_information=[],
        completeness_score=1.0,
        ambiguity_flags=["contradictory_budget"],
        sensitive_flags=[],
        opt_out_requested=False,
        injection_detected=False,
        model_provider="deterministic",
        model_name="test",
        prompt_version="v2",
        repair_attempted=False,
    )
    res = compute_score(lead, qual)
    assert res.confidence <= 0.45
    assert res.insufficient_evidence is True
