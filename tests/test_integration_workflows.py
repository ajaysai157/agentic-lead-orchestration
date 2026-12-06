"""Integration and end-to-end API workflow tests."""

def test_hot_lead_instagram_booking_and_slot_reply_flow(client, admin_headers):
    res = client.post(
        "/api/v1/webhooks/instagram",
        json={
            "event_id": "ig_e2e_hot_1",
            "event_type": "dm",
            "thread_id": "th_e2e_1",
            "sender": {
                "id": "ig_u_e2e_1",
                "username": "neha_founder",
                "name": "Neha Verma",
                "email": "neha@cloudpulse-test.example",
            },
            "message": "Hi I'm Founder at CloudPulse. We want to build an AI automation workflow urgently within 2 weeks. Budget $10,000 is ready. Please book a call.",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["classification"] == "HOT"
    assert body["route_taken"] == "BOOKING"
    assert body["lead_status"] == "BOOKING_IN_PROGRESS"
    assert "Teams" in body["outbound_message_preview"] or "Google Meet" in body["outbound_message_preview"]

    lead_id = body["lead_id"]
    # Customer replies with preferred slot -> handed over for verified calendar invite
    reply = client.post(
        f"/api/v1/leads/{lead_id}/reply",
        json={"message": "Tomorrow 4pm IST on Google Meet works for me."},
    )
    assert reply.status_code == 200
    assert reply.json()["route_taken"] == "BOOKING_PENDING_CONFIRMATION"
    assert reply.json()["lead_status"] == "HANDED_OVER"

    # Check human review task was created and can be resolved by authorized operator
    tasks = client.get("/api/v1/review-tasks?status=OPEN").json()
    assert len(tasks) == 1
    task_id = tasks[0]["id"]

    unauth = client.post(f"/api/v1/review-tasks/{task_id}/decision", json={"decision": "CLOSE"})
    assert unauth.status_code == 401

    resolved = client.post(
        f"/api/v1/review-tasks/{task_id}/decision",
        headers=admin_headers,
        json={"decision": "CLOSE", "resolved_by": "ops_lead", "notes": "Sent Google Meet invite"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "CLOSED"


def test_warm_lead_website_followup_and_cross_source_dedup(client):
    web = client.post(
        "/api/v1/leads",
        json={
            "submission_id": "web_e2e_warm_1",
            "name": "Arjun Shah",
            "email": "arjun@retailx-test.example",
            "phone": "+919876543210",
            "company": "RetailX",
            "service_interest": "Shopify Web App",
            "message": "I'm a Product Manager at RetailX evaluating agencies to redesign our Shopify site in 2 months. Budget still finalizing.",
        },
    )
    assert web.status_code == 201
    w_body = web.json()
    assert w_body["classification"] == "WARM"
    assert w_body["route_taken"] == "FOLLOW_UP"
    assert w_body["lead_status"] == "FOLLOW_UP_SENT"

    # Same person messages on Instagram with matching phone
    ig = client.post(
        "/api/v1/webhooks/instagram",
        json={
            "event_id": "ig_e2e_dup_1",
            "event_type": "dm",
            "sender": {"id": "ig_arjun", "phone": "9876543210"},
            "message": "Hi checking in on my Shopify redesign enquiry from your website, budget around $6,000, start next month.",
        },
    )
    assert ig.status_code == 200
    i_body = ig.json()
    assert i_body["merged_into_existing"] is True
    assert i_body["lead_id"] == w_body["lead_id"]

    # Repeated webhook must be idempotent
    ig_repeat = client.post(
        "/api/v1/webhooks/instagram",
        json={
            "event_id": "ig_e2e_dup_1",
            "event_type": "dm",
            "sender": {"id": "ig_arjun", "phone": "9876543210"},
            "message": "Repeated webhook payload",
        },
    )
    assert ig_repeat.status_code == 200
    assert ig_repeat.json()["idempotent_replay"] is True


def test_clarification_loop_and_timeout_flow(client, admin_headers):
    # Ambiguous one-line message triggers clarification
    r1 = client.post(
        "/api/v1/webhooks/instagram",
        json={
            "event_id": "ig_clarify_1",
            "event_type": "dm",
            "sender": {"id": "u_clarify", "username": "vague_user"},
            "message": "Hi price?",
        },
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["route_taken"] == "CLARIFICATION"
    assert b1["lead_status"] == "AWAITING_CLARIFICATION"
    lead_id = b1["lead_id"]

    # Reply resolves clarification -> scored & routed
    r2 = client.post(
        f"/api/v1/leads/{lead_id}/reply",
        json={"message": "We need a mobile app for delivery tracking, I'm the Founder, budget $8,000, starting next week!"},
    )
    assert r2.status_code == 200
    assert r2.json()["classification"] == "HOT"
    assert r2.json()["route_taken"] == "BOOKING"

    # Separate ambiguous lead that times out -> conservative score / handover
    r3 = client.post(
        "/api/v1/leads",
        json={"submission_id": "web_timeout_1", "email": "silent@example.com", "message": "Need app"},
    )
    silent_id = r3.json()["lead_id"]
    assert r3.json()["lead_status"] == "AWAITING_CLARIFICATION"

    timeout_res = client.post(f"/api/v1/leads/{silent_id}/clarification-timeout", headers=admin_headers)
    assert timeout_res.status_code == 200
    assert timeout_res.json()["classification"] in {"COLD", "WARM"}
    assert timeout_res.json()["route_taken"] == "HUMAN_REVIEW"


def test_evaluation_api_and_overview_endpoints(client, admin_headers):
    run_res = client.post(
        "/api/v1/evaluations/run",
        headers=admin_headers,
        json={"variants": ["v2_evidence_strict"], "provider": "deterministic"},
    )
    assert run_res.status_code == 201
    runs = run_res.json()
    assert len(runs) == 1
    assert runs[0]["dataset_size"] == 38

    report = client.get(f"/api/v1/evaluations/{runs[0]['id']}").json()
    assert report["metrics"]["hot_lead_recall"] == 1.0
    assert len(report["results"]) == 38

    ov = client.get("/api/v1/overview")
    assert ov.status_code == 200
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["database_ok"] is True
