"""Evaluation API endpoints to run, list, and inspect evaluation reports."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import get_db, verify_admin_api_key
from backend.database import commit_with_retry
from backend.models import EvaluationResult, EvaluationRun
from backend.schemas.evaluation import (
    EvaluationReportOut,
    EvaluationResultOut,
    EvaluationRunOut,
    EvaluationRunRequest,
)
from evaluation.runner import load_dataset, persist_evaluation_to_db, run_variant

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


@router.get("", response_model=list[EvaluationRunOut])
def list_evaluation_runs(db: Session = Depends(get_db)) -> list[EvaluationRunOut]:
    runs = db.scalars(select(EvaluationRun).order_by(EvaluationRun.started_at.desc()).limit(30)).all()
    return [EvaluationRunOut.model_validate(r, from_attributes=True) for r in runs]


@router.post("/run", response_model=list[EvaluationRunOut], status_code=status.HTTP_201_CREATED)
def trigger_evaluation_run(
    body: EvaluationRunRequest,
    db: Session = Depends(get_db),
    _: str = Depends(verify_admin_api_key),
) -> list[EvaluationRunOut]:
    dataset = load_dataset()
    created: list[EvaluationRunOut] = []
    for variant in body.variants:
        out = run_variant(variant, provider=body.provider, dataset=dataset)
        run_row = persist_evaluation_to_db(db, out)
        commit_with_retry(db)
        created.append(EvaluationRunOut.model_validate(run_row, from_attributes=True))
    return created


@router.get("/{run_id}", response_model=EvaluationReportOut)
def get_evaluation_report(run_id: str, db: Session = Depends(get_db)) -> EvaluationReportOut:
    run = db.get(EvaluationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found.")
    results = db.scalars(
        select(EvaluationResult).where(EvaluationResult.run_id == run_id).order_by(EvaluationResult.case_id.asc())
    ).all()
    base = EvaluationRunOut.model_validate(run, from_attributes=True).model_dump()
    return EvaluationReportOut(
        **base,
        report_markdown=run.report_markdown,
        results=[EvaluationResultOut.model_validate(r, from_attributes=True) for r in results],
    )
