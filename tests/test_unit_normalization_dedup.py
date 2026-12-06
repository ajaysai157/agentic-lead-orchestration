"""Unit tests for payload normalization, idempotency, and conservative deduplication."""

import pytest

from backend.core.exceptions import PayloadValidationError
from backend.services.deduplicator import find_or_create_lead, register_inbound_event
from backend.services.normalizer import (
    normalize_email,
    normalize_instagram_payload,
    normalize_phone,
    normalize_website_payload,
)


def test_normalize_instagram_dm_and_website_into_canonical_schema():
    ig = normalize_instagram_payload(
        {
            "event_id": "ig_1",
            "event_type": "dm",
            "sender": {"id": "u123", "username": "@Rohan_Dev", "name": "Rohan", "email": "Rohan@Test.COM"},
            "message": "Need a SaaS web app",
            "malicious_internal_status": "CLOSED",
        }
    )
    web = normalize_website_payload(
        {
            "submission_id": "web_1",
            "name": "Rohan",
            "email": "  rohan@test.com ",
            "phone": "+91 98765-43210",
            "message": "Need a SaaS web app",
            "score": 100,
        }
    )

    assert ig.source == "instagram"
    assert ig.channel_type == "instagram_dm"
    assert ig.instagram_username == "rohan_dev"
    assert ig.email == "rohan@test.com"

    assert web.source == "website"
    assert web.channel_type == "website_form"
    assert web.email == "rohan@test.com"
    assert web.phone == "+919876543210"


def test_invalid_instagram_event_type_rejected():
    with pytest.raises(PayloadValidationError):
        normalize_instagram_payload({"event_type": "invalid_channel", "message": "hello"})


def test_email_and_phone_normalization():
    assert normalize_email("  Alice@Example.COM ") == "alice@example.com"
    assert normalize_email("not-an-email") is None
    assert normalize_phone("+91 (98201) 122-33") == "+919820112233"
    assert normalize_phone("123") is None


def test_idempotent_event_registration(db_session):
    c1 = normalize_website_payload({"submission_id": "sub_100", "email": "a@b.example", "message": "hi"})
    r1 = register_inbound_event(db_session, c1)
    db_session.commit()
    assert r1.is_duplicate_event is False

    r2 = register_inbound_event(db_session, c1)
    assert r2.is_duplicate_event is True
    assert r2.inbound_event.id == r1.inbound_event.id


def test_conservative_deduplication_does_not_merge_shared_company_different_people(db_session):
    c1 = normalize_website_payload(
        {"submission_id": "s1", "name": "Alice", "email": "alice@acme.example", "company": "Acme Corp", "message": "Web app"}
    )
    e1 = register_inbound_event(db_session, c1).inbound_event
    d1 = find_or_create_lead(db_session, c1, e1)
    db_session.commit()

    c2 = normalize_website_payload(
        {"submission_id": "s2", "name": "Bob", "email": "bob@acme.example", "company": "Acme Corp", "message": "Mobile app"}
    )
    e2 = register_inbound_event(db_session, c2).inbound_event
    d2 = find_or_create_lead(db_session, c2, e2)
    db_session.commit()

    assert d2.merged_into_existing is False
    assert d1.lead.id != d2.lead.id


def test_cross_channel_merge_via_phone_different_formatting(db_session):
    c_ig = normalize_instagram_payload(
        {"event_id": "ig_ph_1", "sender": {"id": "u_ph", "phone": "+91 98201-55667"}, "message": "Need app"}
    )
    e1 = register_inbound_event(db_session, c_ig).inbound_event
    d1 = find_or_create_lead(db_session, c_ig, e1)
    db_session.commit()

    c_web = normalize_website_payload(
        {"submission_id": "web_ph_1", "name": "Same Person", "phone": "9820155667", "message": "Website form"}
    )
    e2 = register_inbound_event(db_session, c_web).inbound_event
    d2 = find_or_create_lead(db_session, c_web, e2)
    db_session.commit()

    assert d2.merged_into_existing is True
    assert d2.matched_by == "phone"
    assert d2.lead.id == d1.lead.id
