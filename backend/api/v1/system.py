"""System health, overview dashboard metrics, settings, and error queue endpoints."""

from typing import Any

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.api.deps import get_db, verify_admin_api_key
from backend.config import get_settings
from backend.database import check_db_health
from backend.models import ActivityLog, HumanReviewTask, Lead, ProcessingJob
from backend.schemas.evaluation import SystemSettingsOut, SystemSettingsPatch
from backend.schemas.lead import ActivityLogOut
from backend.services.error_queue import list_error_jobs

router = APIRouter(tags=["system"])


def _check_ollama_status(base_url: str) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=2.0) as client:
            resp = client.get(f"{base_url.rstrip('/')}/api/tags")
            if resp.status_code == 200:
                models = [m.get("name") for m in resp.json().get("models", [])]
                return {"reachable": True, "models": models}
    except Exception:
        pass
    return {"reachable": False, "models": []}


@router.get("/health")
def system_health(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    db_ok = check_db_health()
    ollama = _check_ollama_status(settings.ollama_base_url)
    open_errors = db.scalar(
        select(func.count()).select_from(ProcessingJob).where(ProcessingJob.status.in_(["FAILED", "DEAD_LETTER"]))
    ) or 0
    return {
        "status": "healthy" if db_ok else "degraded",
        "database_ok": db_ok,
        "llm_provider": settings.llm_provider,
        "ollama_reachable": ollama["reachable"],
        "ollama_models": ollama["models"],
        "fallback_enabled": settings.allow_fallback_provider,
        "communication_adapter": settings.communication_adapter,
        "open_error_jobs": open_errors,
    }


@router.get("/overview")
def system_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    total_leads = db.scalar(select(func.count()).select_from(Lead)) or 0
    class_rows = db.execute(
        select(Lead.latest_classification, func.count()).group_by(Lead.latest_classification)
    ).all()
    source_rows = db.execute(select(Lead.primary_source, func.count()).group_by(Lead.primary_source)).all()
    status_rows = db.execute(select(Lead.status, func.count()).group_by(Lead.status)).all()
    open_reviews = db.scalar(
        select(func.count()).select_from(HumanReviewTask).where(HumanReviewTask.status == "OPEN")
    ) or 0
    recent_logs = db.scalars(
        select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(15)
    ).all()

    return {
        "total_leads": total_leads,
        "classification_distribution": {k or "UNSCORED": v for k, v in class_rows},
        "source_distribution": {k: v for k, v in source_rows},
        "status_distribution": {k: v for k, v in status_rows},
        "open_human_reviews": open_reviews,
        "recent_activity": [ActivityLogOut.model_validate(a, from_attributes=True).model_dump() for a in recent_logs],
    }


@router.get("/settings", response_model=SystemSettingsOut)
def get_system_settings() -> SystemSettingsOut:
    s = get_settings()
    return SystemSettingsOut(
        llm_provider=s.llm_provider,
        ollama_base_url=s.ollama_base_url,
        ollama_model=s.ollama_model,
        allow_fallback_provider=s.allow_fallback_provider,
        active_prompt_version=s.active_prompt_version,
        hot_threshold=s.hot_threshold,
        warm_threshold=s.warm_threshold,
        min_confidence_threshold=s.min_confidence_threshold,
        max_clarification_rounds=s.max_clarification_rounds,
        max_follow_ups=s.max_follow_ups,
        follow_up_cooldown_minutes=s.follow_up_cooldown_minutes,
        communication_adapter=s.communication_adapter,
        calendar_provider=s.calendar_provider,
        require_webhook_signature=s.require_webhook_signature,
    )


@router.patch("/settings", response_model=SystemSettingsOut)
def update_system_settings(
    patch: SystemSettingsPatch,
    _: str = Depends(verify_admin_api_key),
) -> SystemSettingsOut:
    s = get_settings()
    for field, val in patch.model_dump(exclude_none=True).items():
        setattr(s, field, val)
    return get_system_settings()


@router.get("/error-queue")
def get_error_queue(
    db: Session = Depends(get_db),
    _: str = Depends(verify_admin_api_key),
) -> list[dict[str, Any]]:
    jobs = list_error_jobs(db)
    return [
        {
            "id": j.id,
            "job_type": j.job_type,
            "lead_id": j.lead_id,
            "status": j.status,
            "attempts": j.attempts,
            "max_attempts": j.max_attempts,
            "last_error": j.last_error,
            "created_at": j.created_at,
        }
        for j in jobs
    ]
