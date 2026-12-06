"""Scoring and confidence schemas."""

from typing import Literal

from pydantic import BaseModel, Field


Classification = Literal["HOT", "WARM", "COLD"]


class SignalContribution(BaseModel):
    signal: str
    points: int
    max_points: int
    evidence: str | None = None
    note: str


class ScoreOutcome(BaseModel):
    score: int = Field(ge=0, le=100)
    classification: Classification
    reason: str
    signal_breakdown: list[SignalContribution]
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_type: str = "heuristic_evidence_score"
    insufficient_evidence: bool
    evidence_references: list[str]
    rubric_version: str = "v1.0"
