"""Human handover review queue endpoints (protected by admin API key)."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import get_db, verify_admin_api_key
from backend.core.exceptions import InvalidStateTransitionError
from backend.database import commit_with_retry
from backend.models import HumanReviewTask
from backend.schemas.handover import AssignTaskRequest, HumanReviewTaskOut, ReviewDecisionRequest
from backend.services.handover import assign_review_task, resolve_review_task

router = APIRouter(prefix="/review-tasks", tags=["human-review"])


@router.get("", response_model=list[HumanReviewTaskOut])
def list_review_tasks(
    db: Session = Depends(get_db),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[HumanReviewTaskOut]:
    stmt = select(HumanReviewTask).order_by(HumanReviewTask.created_at.desc()).limit(limit)
    if status_filter:
        stmt = select(HumanReviewTask).where(HumanReviewTask.status == status_filter).order_by(HumanReviewTask.created_at.desc()).limit(limit)
    tasks = db.scalars(stmt).all()
    return [HumanReviewTaskOut.model_validate(t, from_attributes=True) for t in tasks]


@router.patch("/{task_id}/assign", response_model=HumanReviewTaskOut)
def assign_task(
    task_id: str,
    body: AssignTaskRequest,
    db: Session = Depends(get_db),
    actor: str = Depends(verify_admin_api_key),
) -> HumanReviewTaskOut:
    task = db.get(HumanReviewTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review task not found.")
    updated = assign_review_task(db, task=task, owner=body.owner, actor=actor)
    commit_with_retry(db)
    return HumanReviewTaskOut.model_validate(updated, from_attributes=True)


@router.post("/{task_id}/decision", response_model=HumanReviewTaskOut)
def decide_review_task(
    task_id: str,
    body: ReviewDecisionRequest,
    db: Session = Depends(get_db),
    _: str = Depends(verify_admin_api_key),
) -> HumanReviewTaskOut:
    task = db.get(HumanReviewTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review task not found.")
    if task.status != "OPEN":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Review task is already {task.status}.")
    try:
        resolved = resolve_review_task(
            db,
            task=task,
            decision=body.decision,
            resolved_by=body.resolved_by,
            notes=body.notes,
            override_classification=body.override_classification,
        )
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    commit_with_retry(db)
    return HumanReviewTaskOut.model_validate(resolved, from_attributes=True)
