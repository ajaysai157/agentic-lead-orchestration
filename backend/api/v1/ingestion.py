"""Inbound lead ingestion endpoints (Instagram webhook + Website enquiry)."""

import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.api.deps import enforce_rate_limit, get_db
from backend.core.exceptions import PayloadValidationError
from backend.core.security import verify_instagram_signature
from backend.database import commit_with_retry
from backend.schemas.lead import IngestionResponse
from backend.services.normalizer import normalize_instagram_payload, normalize_website_payload
from backend.services.workflow import process_canonical_lead

router = APIRouter(tags=["ingestion"])


@router.post("/webhooks/instagram", response_model=IngestionResponse, status_code=status.HTTP_200_OK)
async def ingest_instagram_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    _: None = Depends(enforce_rate_limit),
) -> IngestionResponse:
    """Ingest Instagram DM, comment, or lead-form webhook payload."""
    raw_body = await request.body()
    verify_instagram_signature(raw_body, x_hub_signature_256, x_webhook_secret)

    try:
        raw_payload: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
        if not isinstance(raw_payload, dict):
            raise ValueError("Payload must be a JSON object.")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed JSON payload: {exc}",
        ) from exc

    try:
        canonical = normalize_instagram_payload(raw_payload)
    except PayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    result = process_canonical_lead(db, canonical)
    commit_with_retry(db)
    return result


@router.post("/leads", response_model=IngestionResponse, status_code=status.HTTP_201_CREATED)
async def submit_website_lead(
    request: Request,
    db: Session = Depends(get_db),
    _: None = Depends(enforce_rate_limit),
) -> IngestionResponse:
    """Ingest a website enquiry form submission."""
    raw_body = await request.body()
    try:
        raw_payload: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
        if not isinstance(raw_payload, dict):
            raise ValueError("Payload must be a JSON object.")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed JSON payload: {exc}",
        ) from exc

    try:
        canonical = normalize_website_payload(raw_payload)
    except PayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    result = process_canonical_lead(db, canonical)
    commit_with_retry(db)
    return result
