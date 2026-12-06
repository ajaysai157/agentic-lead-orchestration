"""Pytest fixtures: isolated temporary database and FastAPI TestClient."""

from pathlib import Path
from typing import Generator

from fastapi.testclient import TestClient
import pytest

from backend.config import get_settings, reset_settings_cache
from backend.core.security import rate_limiter
from backend.database import get_session_factory, init_db
from backend.main import create_app


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    db_file = tmp_path / "test_prewise.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("LLM_PROVIDER", "deterministic")
    monkeypatch.setenv("ALLOW_FALLBACK_PROVIDER", "true")
    monkeypatch.setenv("ACTIVE_PROMPT_VERSION", "v2")
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    monkeypatch.setenv("INSTAGRAM_WEBHOOK_SECRET", "test-ig-secret")
    monkeypatch.setenv("REQUIRE_WEBHOOK_SIGNATURE", "false")
    monkeypatch.setenv("COMMUNICATION_ADAPTER", "simulated")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "200")
    reset_settings_cache()
    rate_limiter.reset()
    init_db(f"sqlite:///{db_file}")
    yield db_file
    reset_settings_cache()


@pytest.fixture()
def client(isolated_env: Path) -> Generator[TestClient, None, None]:
    app = create_app()
    with TestClient(app) as tc:
        yield tc


@pytest.fixture()
def db_session(isolated_env: Path):
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    return {"X-API-Key": get_settings().admin_api_key}
