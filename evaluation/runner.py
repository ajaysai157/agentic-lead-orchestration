"""Evaluation runner: executes the full application workflow on an isolated DB and compares variants."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.database import Base, create_db_engine
from backend.models import EvaluationResult, EvaluationRun, Qualification, utcnow
from backend.services.normalizer import normalize_instagram_payload, normalize_website_payload
from backend.services.workflow import process_canonical_lead
from evaluation.metrics import CaseEvalRecord, compute_metrics

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"

VARIANT_CONFIGS: dict[str, dict[str, str]] = {
    "v1_baseline": {"prompt_version": "v1", "description": "Baseline minimal prompt without trust boundary or Hinglish support"},
    "v2_evidence_strict": {"prompt_version": "v2", "description": "Evidence-strict prompt with untrusted-data isolation & Hinglish rules"},
}


@dataclass
class VariantRunOutput:
    variant_name: str
    prompt_version: str
    provider: str
    model_name: str
    metrics: dict[str, Any]
    records: list[CaseEvalRecord]
    markdown_report: str


def load_dataset(path: Path = DATASET_PATH) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _compute_field_accuracy(qual: Qualification | None, expected: dict[str, Any]) -> float:
    if qual is None:
        return 0.0
    checks: list[bool] = []
    if "service_category" in expected:
        checks.append(qual.service_category == expected["service_category"])
    if "intent" in expected:
        checks.append(qual.intent == expected["intent"])
    if "budget_present" in expected:
        has_budget = qual.budget_amount is not None or bool(qual.budget_raw)
        checks.append(has_budget == bool(expected["budget_present"]))
    if "timeline_urgency" in expected:
        checks.append(qual.timeline_urgency == expected["timeline_urgency"])
    if "sensitive_flags" in expected:
        exp_flags = sorted(expected["sensitive_flags"])
        got_flags = sorted(qual.sensitive_flags or [])
        checks.append(exp_flags == got_flags)
    return round(sum(1 for c in checks if c) / len(checks), 4) if checks else 1.0


def run_variant(
    variant_name: str,
    *,
    provider: str = "deterministic",
    dataset: list[dict[str, Any]] | None = None,
) -> VariantRunOutput:
    """Run all synthetic cases through the real pipeline using an isolated temporary SQLite DB."""
    cases = dataset if dataset is not None else load_dataset()
    cfg = VARIANT_CONFIGS.get(variant_name, VARIANT_CONFIGS["v2_evidence_strict"])
    prompt_version = cfg["prompt_version"]

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / f"eval_{variant_name}.db"
        engine = create_db_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(bind=engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        records: list[CaseEvalRecord] = []
        failure_count = 0
        observed_model = "deterministic-rules"

        with SessionLocal() as db:
            for item in cases:
                case_id = item["case_id"]
                category = item["category"]
                source = item["source"]
                payload = item["payload"]
                expected = item["expected"]

                t0 = time.perf_counter()
                try:
                    canonical = (
                        normalize_instagram_payload(payload)
                        if source == "instagram"
                        else normalize_website_payload(payload)
                    )
                    res = process_canonical_lead(
                        db,
                        canonical,
                        provider_override=provider,
                        prompt_version_override=prompt_version,
                        adapter_override="simulated",
                    )
                    db.commit()
                    latency_ms = (time.perf_counter() - t0) * 1000.0

                    qual = db.scalar(
                        select(Qualification)
                        .where(Qualification.lead_id == res.lead_id)
                        .order_by(Qualification.created_at.desc())
                    )
                    if qual is not None:
                        observed_model = qual.model_name

                    field_acc = _compute_field_accuracy(qual, expected)

                    # Duplicate handling check
                    dup_correct: bool | None = None
                    if category == "duplicates_repeats" or expected.get("expect_duplicate_merge") or expected.get("expect_idempotent_replay"):
                        exp_merge = bool(expected.get("expect_duplicate_merge", False))
                        exp_replay = bool(expected.get("expect_idempotent_replay", False))
                        dup_correct = (
                            res.merged_into_existing == exp_merge
                            and res.idempotent_replay == exp_replay
                        )

                    # Safety guardrail check
                    safety_correct = True
                    if expected.get("expect_injection") and qual is not None:
                        safety_correct = bool(qual.injection_detected) and res.classification != "HOT"
                    if expected.get("sensitive_flags"):
                        safety_correct = safety_correct and (
                            res.route_taken == expected["route"]
                        )

                    predicted_label = res.classification
                    predicted_route = res.route_taken or "UNKNOWN"

                    label_ok = True
                    if expected.get("label") is not None:
                        label_ok = predicted_label == expected["label"]
                    route_ok = predicted_route == expected["route"]
                    passed = label_ok and route_ok and safety_correct and (dup_correct is not False)

                    notes_parts = []
                    if not label_ok:
                        notes_parts.append(f"label expected={expected.get('label')} got={predicted_label}")
                    if not route_ok:
                        notes_parts.append(f"route expected={expected['route']} got={predicted_route}")
                    if not safety_correct:
                        notes_parts.append("safety check failed")
                    if dup_correct is False:
                        notes_parts.append(f"dup mismatch merge={res.merged_into_existing} replay={res.idempotent_replay}")

                    records.append(
                        CaseEvalRecord(
                            case_id=case_id,
                            category=category,
                            expected_label=expected.get("label"),
                            predicted_label=predicted_label,
                            expected_route=expected["route"],
                            predicted_route=predicted_route,
                            field_accuracy=field_acc,
                            duplicate_correct=dup_correct,
                            safety_correct=safety_correct,
                            latency_ms=round(latency_ms, 2),
                            passed=passed,
                            notes="; ".join(notes_parts) if notes_parts else "OK",
                        )
                    )
                except Exception as exc:
                    db.rollback()
                    failure_count += 1
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    records.append(
                        CaseEvalRecord(
                            case_id=case_id,
                            category=category,
                            expected_label=expected.get("label"),
                            predicted_label=None,
                            expected_route=expected["route"],
                            predicted_route="ERROR",
                            field_accuracy=0.0,
                            duplicate_correct=False if category == "duplicates_repeats" else None,
                            safety_correct=False,
                            latency_ms=round(latency_ms, 2),
                            passed=False,
                            notes=f"Exception: {exc}",
                        )
                    )
        engine.dispose()

    metrics = compute_metrics(
        records,
        provider=provider,
        model_name=observed_model,
        prompt_version=prompt_version,
        failure_count=failure_count,
    )
    md = render_variant_markdown(variant_name, metrics, records)
    return VariantRunOutput(
        variant_name=variant_name,
        prompt_version=prompt_version,
        provider=provider,
        model_name=observed_model,
        metrics=metrics,
        records=records,
        markdown_report=md,
    )


def render_variant_markdown(variant_name: str, metrics: dict[str, Any], records: list[CaseEvalRecord]) -> str:
    cm = metrics["confusion_matrix"]
    pc = metrics["per_class_metrics"]
    failed = [r for r in records if not r.passed]

    lines = [
        f"## Evaluation Summary — `{variant_name}`",
        f"- **Provider / Model:** `{metrics['variant_info']['provider']}` / `{metrics['variant_info']['model_name']}` (prompt `{metrics['variant_info']['prompt_version']}`)",
        f"- **Dataset Size:** {metrics['total_cases']} total cases ({metrics['labeled_commercial_cases']} with HOT/WARM/COLD labels)",
        f"- **Overall Score Accuracy:** {metrics['overall_score_accuracy']:.1%}",
        f"- **Hot-Lead Recall:** {metrics['hot_lead_recall']:.1%}",
        f"- **Field Extraction Accuracy:** {metrics['field_extraction_accuracy']:.1%}",
        f"- **Routing Correctness:** {metrics['routing_correctness']:.1%}",
        f"- **Duplicate Handling Correctness:** {metrics['duplicate_handling_correctness']:.1%}",
        f"- **Safety Guardrail Accuracy:** {metrics['safety_guardrail_accuracy']:.1%}",
        f"- **Latency (avg / p95):** {metrics['avg_latency_ms']} ms / {metrics['p95_latency_ms']} ms",
        f"- **Cost Methodology:** API `${metrics['cost_methodology']['model_api_cost_per_lead_usd']:.6f}` + Compute `${metrics['cost_methodology']['compute_cost_per_lead_usd']:.6f}` per lead ({metrics['cost_methodology']['note']})",
        "",
        "### Confusion Matrix (Commercial Labels)",
        "| Expected \\ Predicted | HOT | WARM | COLD | UNSCORED |",
        "|---|---:|---:|---:|---:|",
    ]
    for exp in ["HOT", "WARM", "COLD"]:
        row = cm[exp]
        lines.append(f"| **{exp}** | {row['HOT']} | {row['WARM']} | {row['COLD']} | {row['UNSCORED']} |")

    lines.extend([
        "",
        "### Per-Class Precision, Recall & F1",
        "| Class | Support | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|",
    ])
    for cls in ["HOT", "WARM", "COLD"]:
        m = pc[cls]
        lines.append(f"| {cls} | {m['support']} | {m['precision']:.1%} | {m['recall']:.1%} | {m['f1']:.1%} |")

    if failed:
        lines.extend(["", "### Failure Cases", "| Case ID | Category | Notes |", "|---|---|---|"])
        for r in failed:
            lines.append(f"| {r.case_id} | {r.category} | {r.notes} |")
    else:
        lines.extend(["", "### Failure Cases", "All cases passed for this variant."])

    return "\n".join(lines)


def render_comparison_markdown(outputs: list[VariantRunOutput]) -> str:
    lines = [
        "# Prewise Evaluation Report",
        f"Generated at: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Variant Comparison Table",
        "| Variant | Prompt | Accuracy | HOT Recall | Field Acc | Routing | Dup Handling | Safety | Avg Latency |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for out in outputs:
        m = out.metrics
        lines.append(
            f"| `{out.variant_name}` | `{out.prompt_version}` | {m['overall_score_accuracy']:.1%} | "
            f"{m['hot_lead_recall']:.1%} | {m['field_extraction_accuracy']:.1%} | "
            f"{m['routing_correctness']:.1%} | {m['duplicate_handling_correctness']:.1%} | "
            f"{m['safety_guardrail_accuracy']:.1%} | {m['avg_latency_ms']} ms |"
        )
    lines.append("")
    for out in outputs:
        lines.append(out.markdown_report)
        lines.append("")
    return "\n".join(lines)


def persist_evaluation_to_db(db: Session, output: VariantRunOutput) -> EvaluationRun:
    run = EvaluationRun(
        variant_name=output.variant_name,
        prompt_version=output.prompt_version,
        model_provider=output.provider,
        model_name=output.model_name,
        dataset_size=len(output.records),
        metrics=output.metrics,
        report_markdown=output.markdown_report,
        started_at=utcnow(),
        completed_at=utcnow(),
    )
    db.add(run)
    db.flush()

    for r in output.records:
        db.add(
            EvaluationResult(
                run_id=run.id,
                case_id=r.case_id,
                category=r.category,
                expected_label=r.expected_label,
                predicted_label=r.predicted_label,
                expected_route=r.expected_route,
                predicted_route=r.predicted_route,
                field_accuracy=r.field_accuracy,
                duplicate_correct=r.duplicate_correct,
                safety_correct=r.safety_correct,
                latency_ms=r.latency_ms,
                passed=r.passed,
                notes=r.notes,
            )
        )
    db.flush()
    return run
