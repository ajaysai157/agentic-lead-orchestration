"""Edge-case, concurrency, failure-handling, PII masking, and security tests."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json

from sqlalchemy.exc import OperationalError

from backend.core.exceptions import DeliveryError
from backend.core.pii import mask_dict_pii, mask_email, mask_phone
from backend.database import commit_with_retry, normalize_database_url
from backend.models import Lead, ProcessingJob


def test_malformed_json_empty_and_too_long_messages(client):
    bad = client.post("/api/v1/leads", content="{not valid json", headers={"Content-Type": "application/json"})
    assert bad.status_code == 400

    empty = client.post("/api/v1/leads", json={"submission_id": "empty_1", "email": "e@test.example", "message": ""})
    assert empty.status_code == 201
    assert empty.json()["route_taken"] == "CLARIFICATION"

    too_long = client.post("/api/v1/leads", json={"submission_id": "long_1", "message": "x" * 12000})
    assert too_long.status_code == 422


def test_concurrent_duplicate_webhooks_are_safe(client):
    payload = {
        "event_id": "concurrent_evt_1",
        "event_type": "dm",
        "sender": {"id": "u_conc_1", "email": "conc@example.com"},
        "message": "I am CEO, need SaaS web app, budget $9000, ASAP next week.",
    }

    def send_one(_):
        return client.post("/api/v1/webhooks/instagram", json=payload)

    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = list(pool.map(send_one, range(5)))

    assert all(r.status_code == 200 for r in responses)
    lead_ids = {r.json()["lead_id"] for r in responses}
    assert len(lead_ids) == 1
    leads = client.get("/api/v1/leads").json()
    assert leads["total"] == 1


def test_llm_unavailable_without_fallback_enters_failed_review_and_error_queue(client, admin_headers, monkeypatch):
    # Point Ollama to unused localhost port and disable fallback
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "0.3")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")
    monkeypatch.setenv("ALLOW_FALLBACK_PROVIDER", "false")
    from backend.config import reset_settings_cache
    reset_settings_cache()

    res = client.post(
        "/api/v1/leads",
        json={
            "submission_id": "llm_fail_1",
            "name": "Fail Safe",
            "email": "failsafe@example.com",
            "message": "Need custom web app budget $5000 next week",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "failed_safe"
    assert body["lead_status"] == "FAILED_REVIEW"
    assert body["route_taken"] == "FAILED_REVIEW"

    err_jobs = client.get("/api/v1/error-queue", headers=admin_headers).json()
    assert len(err_jobs) == 1
    assert err_jobs[0]["job_type"] == "QUALIFICATION_RETRY"


def test_delivery_provider_failure_escalates_safely(client, admin_headers, monkeypatch):
    # Configure webhook adapter pointing to unreachable port to force DeliveryError
    monkeypatch.setenv("COMMUNICATION_ADAPTER", "webhook")
    monkeypatch.setenv("OUTBOUND_WEBHOOK_URL", "http://127.0.0.1:59998/hook")
    from backend.config import reset_settings_cache
    reset_settings_cache()

    res = client.post(
        "/api/v1/leads",
        json={
            "submission_id": "deliv_fail_1",
            "name": "Delivery Fail",
            "email": "dfail@example.com",
            "phone": "+919800011223",
            "budget": "$10,000",
            "timeline": "ASAP",
            "message": "I am Founder, need AI automation immediately, budget $10,000, book a call.",
        },
    )
    assert res.status_code == 201
    assert res.json()["route_taken"] == "DELIVERY_FAILED"
    assert res.json()["lead_status"] == "HANDED_OVER"

    err_jobs = client.get("/api/v1/error-queue", headers=admin_headers).json()
    assert any(j["job_type"] == "OUTBOUND_RETRY" and j["status"] == "DEAD_LETTER" for j in err_jobs)


def test_db_commit_retry_recovers_transient_error():
    class FakeDB:
        def __init__(self):
            self.calls = 0
            self.rolled_back = False

        def commit(self):
            self.calls += 1
            if self.calls == 1:
                raise OperationalError("stmt", {}, Exception("database is locked"))

        def rollback(self):
            self.rolled_back = True

    fake = FakeDB()
    commit_with_retry(fake)
    assert fake.calls == 2
    assert fake.rolled_back is True


def test_webhook_signature_and_rate_limit_and_pii_masking(client, monkeypatch):
    # PII masking
    assert mask_email("priya@novacare.example") == "p***@novacare.example"
    assert mask_phone("+919811223344") == "***344"
    masked = mask_dict_pii({"email": "a@b.com", "admin_api_key": "secret123", "note": "Call +91 9811223344"})
    assert masked["email"] == "a***@b.com"
    assert masked["admin_api_key"] == "[REDACTED]"
    assert "9811223344" not in masked["note"]

    # Webhook signature enforcement
    monkeypatch.setenv("REQUIRE_WEBHOOK_SIGNATURE", "true")
    monkeypatch.setenv("INSTAGRAM_WEBHOOK_SECRET", "my-secret")
    from backend.config import reset_settings_cache
    reset_settings_cache()

    raw_bytes = json.dumps({"event_id": "sig_1", "message": "Hi"}).encode("utf-8")
    no_sig = client.post("/api/v1/webhooks/instagram", content=raw_bytes, headers={"Content-Type": "application/json"})
    assert no_sig.status_code == 401

    good_sig = "sha256=" + hmac.new(b"my-secret", raw_bytes, hashlib.sha256).hexdigest()
    ok_sig = client.post(
        "/api/v1/webhooks/instagram",
        content=raw_bytes,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": good_sig},
    )
    assert ok_sig.status_code == 200

    # Rate limit check
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "2")
    reset_settings_cache()
    from backend.core.security import rate_limiter
    rate_limiter.reset()
    assert client.post("/api/v1/leads", json={"submission_id": "rl_1", "message": "hi"}).status_code == 201
    assert client.post("/api/v1/leads", json={"submission_id": "rl_2", "message": "hi"}).status_code == 201
    assert client.post("/api/v1/leads", json={"submission_id": "rl_3", "message": "hi"}).status_code == 429


def test_cors_allows_vercel_production_and_preview_origins(client):
    for origin in (
        "https://agentic-lead-orchestration.vercel.app",
        "https://agentic-lead-orchestration-git-main.vercel.app",
    ):
        preflight = client.options(
            "/api/v1/leads",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type,X-API-Key",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == origin

        get_resp = client.get("/api/v1/health", headers={"Origin": origin})
        assert get_resp.status_code == 200
        assert get_resp.headers.get("access-control-allow-origin") == origin


def test_normalize_database_url_handles_render_postgres_prefixes():
    assert (
        normalize_database_url("postgres://user:pass@host:5432/dbname")
        == "postgresql+psycopg://user:pass@host:5432/dbname"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host:5432/dbname")
        == "postgresql+psycopg://user:pass@host:5432/dbname"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@host:5432/dbname")
        == "postgresql+psycopg://user:pass@host:5432/dbname"
    )
    assert normalize_database_url("sqlite:///./data/prewise.db") == "sqlite:///./data/prewise.db"


def test_dashboard_routes_and_error_responses_include_cors_headers(client):
    origin = "https://agentic-lead-orchestration.vercel.app"

    root = client.get("/", headers={"Origin": origin})
    assert root.status_code == 200
    assert root.json()["health"] == "/api/v1/health"
    assert root.headers.get("access-control-allow-origin") == origin

    health = client.get("/api/v1/health", headers={"Origin": origin})
    assert health.status_code == 200
    assert health.json()["database_ok"] is True

    overview = client.get("/api/v1/overview", headers={"Origin": origin})
    assert overview.status_code == 200
    assert overview.json()["total_leads"] == 0

    tasks = client.get("/api/v1/review-tasks?status=OPEN", headers={"Origin": origin})
    assert tasks.status_code == 200
    assert tasks.json() == []

    # 404 error responses must also carry CORS headers for Vercel origin
    not_found = client.get("/api/v1/leads/nonexistent-id", headers={"Origin": origin})
    assert not_found.status_code == 404
    assert not_found.headers.get("access-control-allow-origin") == origin


def test_registered_routes_and_schemas_have_no_duplicate_prefixes(client):
    from backend.main import get_registered_routes

    registered = get_registered_routes(client.app)
    paths = [path for _, path in registered]

    assert not any("/api/v1/api/v1" in p for p in paths)
    for expected in (
        "/",
        "/api/v1/health",
        "/api/v1/overview",
        "/api/v1/review-tasks",
        "/api/v1/leads",
        "/api/v1/webhooks/instagram",
        "/api/v1/evaluations",
        "/api/v1/settings",
    ):
        assert expected in paths

    health_body = client.get("/api/v1/health").json()
    assert {"status", "database_ok", "llm_provider", "communication_adapter", "open_error_jobs"}.issubset(
        health_body.keys()
    )

    overview_body = client.get("/api/v1/overview").json()
    assert {
        "total_leads",
        "classification_distribution",
        "source_distribution",
        "status_distribution",
        "open_human_reviews",
        "recent_activity",
    }.issubset(overview_body.keys())

    leads_body = client.get("/api/v1/leads").json()
    assert {"items", "total", "limit", "offset"}.issubset(leads_body.keys())



