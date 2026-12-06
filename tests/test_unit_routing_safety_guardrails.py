"""Unit tests for routing policy, follow-up limits, opt-out blocking, and safety gates."""

from backend.config import get_settings
from backend.models import Conversation, Lead, Message, Qualification, ScoringResult
from backend.services.communication import check_outbound_safety, send_outbound_message
from backend.services.routing import execute_routing


def test_opt_out_blocks_outbound_even_with_scheduled_followup(db_session):
    lead = Lead(primary_source="website", email="opt@example.com", status="SCORED", opted_out=False)
    db_session.add(lead)
    db_session.flush()
    conv = Conversation(lead_id=lead.id, channel="website_form", state="ACTIVE")
    db_session.add(conv)
    db_session.flush()

    # Lead opts out before send executes
    lead.opted_out = True
    lead.status = "OPTED_OUT"
    db_session.flush()

    outcome = send_outbound_message(
        db_session,
        lead=lead,
        conversation=conv,
        message_type="FOLLOW_UP",
        template_id="warm_followup_en_v1",
        content="Follow up message",
        channel="website_form",
        idempotency_key="key_opt_1",
    )
    assert outcome.delivered is False
    assert outcome.suppressed is True
    assert outcome.message.delivery_status == "SUPPRESSED"


def test_follow_up_limit_enforced(db_session, monkeypatch):
    monkeypatch.setenv("MAX_FOLLOW_UPS", "2")
    monkeypatch.setenv("FOLLOW_UP_COOLDOWN_MINUTES", "0")
    from backend.config import reset_settings_cache
    reset_settings_cache()

    lead = Lead(primary_source="website", email="fu@example.com", status="FOLLOW_UP_SENT", follow_up_count=2)
    db_session.add(lead)
    db_session.flush()

    reason = check_outbound_safety(
        db_session,
        lead=lead,
        message_type="FOLLOW_UP",
        idempotency_key="fu_3",
    )
    assert reason is not None
    assert "Follow-up limit reached" in reason


def test_low_confidence_prevents_hot_booking_and_hands_over(db_session):
    lead = Lead(primary_source="website", email="lowc@example.com", status="SCORED")
    db_session.add(lead)
    db_session.flush()
    qual = Qualification(
        lead_id=lead.id,
        need="SaaS app",
        service_category="web_development",
        intent="ready_to_buy",
        language="en",
        missing_information=[],
        completeness_score=0.4,
        ambiguity_flags=["contradictory_budget"],
        sensitive_flags=[],
        opt_out_requested=False,
        injection_detected=False,
        model_provider="deterministic",
        model_name="test",
        prompt_version="v2",
        repair_attempted=False,
    )
    db_session.add(qual)
    db_session.flush()
    scoring = ScoringResult(
        lead_id=lead.id,
        qualification_id=qual.id,
        score=75,
        classification="HOT",
        reason="Borderline",
        signal_breakdown=[],
        confidence=0.42,
        confidence_type="heuristic_evidence_score",
        insufficient_evidence=True,
        evidence_references=[],
        rubric_version="v1.0",
    )
    db_session.add(scoring)
    conv = Conversation(lead_id=lead.id, channel="website_form", state="ACTIVE")
    db_session.add(conv)
    db_session.flush()

    decision = execute_routing(
        db_session,
        lead=lead,
        qual=qual,
        scoring=scoring,
        conversation=conv,
        event_key="ev_low_c",
    )
    assert decision.route == "HUMAN_REVIEW"
    assert lead.status == "HANDED_OVER"
    assert decision.handover_task_id is not None
