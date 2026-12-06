"""Evaluation metric calculations: confusion matrix, P/R/F1, hot-lead recall, routing, extraction, latency, cost."""

from dataclasses import dataclass
from typing import Any


CLASSES = ["HOT", "WARM", "COLD"]


@dataclass
class CaseEvalRecord:
    case_id: str
    category: str
    expected_label: str | None
    predicted_label: str | None
    expected_route: str
    predicted_route: str
    field_accuracy: float
    duplicate_correct: bool | None
    safety_correct: bool
    latency_ms: float
    passed: bool
    notes: str


def compute_metrics(
    records: list[CaseEvalRecord],
    *,
    provider: str,
    model_name: str,
    prompt_version: str,
    failure_count: int = 0,
) -> dict[str, Any]:
    """Compute required classification, routing, extraction, duplicate, latency, and cost metrics."""
    # Confusion matrix ONLY on cases with explicit ground-truth HOT/WARM/COLD commercial label
    # (Safety handovers / unclarified ambiguous cases without commercial labels are evaluated
    # separately via routing_correctness and safety_correctness — never silently miscounted.)
    labeled_cases = [r for r in records if r.expected_label in CLASSES]
    confusion: dict[str, dict[str, int]] = {
        exp: {pred: 0 for pred in CLASSES + ["UNSCORED"]} for exp in CLASSES
    }
    for r in labeled_cases:
        pred = r.predicted_label if r.predicted_label in CLASSES else "UNSCORED"
        confusion[r.expected_label][pred] += 1  # type: ignore[index]

    correct_labels = sum(1 for r in labeled_cases if r.predicted_label == r.expected_label)
    overall_accuracy = round(correct_labels / len(labeled_cases), 4) if labeled_cases else 0.0

    per_class: dict[str, dict[str, float | int]] = {}
    for cls in CLASSES:
        tp = confusion[cls][cls]
        fp = sum(confusion[other][cls] for other in CLASSES if other != cls)
        fn = sum(confusion[cls][other] for other in CLASSES + ["UNSCORED"] if other != cls)
        precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 0.0
        recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0
        f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) > 0 else 0.0
        per_class[cls] = {
            "support": tp + fn,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }

    hot_lead_recall = float(per_class["HOT"]["recall"])

    routing_correct = sum(1 for r in records if r.predicted_route == r.expected_route)
    routing_accuracy = round(routing_correct / len(records), 4) if records else 0.0

    dup_cases = [r for r in records if r.duplicate_correct is not None]
    dup_accuracy = (
        round(sum(1 for r in dup_cases if r.duplicate_correct) / len(dup_cases), 4)
        if dup_cases
        else 1.0
    )

    safety_correct = sum(1 for r in records if r.safety_correct)
    safety_accuracy = round(safety_correct / len(records), 4) if records else 0.0

    avg_field_acc = (
        round(sum(r.field_accuracy for r in records) / len(records), 4) if records else 0.0
    )

    latencies = sorted(r.latency_ms for r in records)
    avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    p95_idx = min(len(latencies) - 1, int(0.95 * len(latencies))) if latencies else 0
    p95_latency = round(latencies[p95_idx], 2) if latencies else 0.0

    # Honest cost methodology separating Model API cost from Compute/Infrastructure cost
    if provider in {"deterministic", "ollama"}:
        api_cost_per_lead_usd = 0.0
        # Assume modest local/VM compute ($0.08/hr for CPU/GPU workstation or small GPU instance)
        compute_cost_per_lead_usd = round((avg_latency / 1000.0 / 3600.0) * 0.08, 6)
        cost_note = (
            "Local execution: $0.00 external API cost; compute cost estimated at $0.08/hr "
            "workstation/GPU amortization based on measured average latency."
        )
    else:
        api_cost_per_lead_usd = 0.0004
        compute_cost_per_lead_usd = round((avg_latency / 1000.0 / 3600.0) * 0.02, 6)
        cost_note = "Estimated token API cost ($0.0004/lead avg) plus minimal app compute amortization."

    return {
        "variant_info": {
            "provider": provider,
            "model_name": model_name,
            "prompt_version": prompt_version,
        },
        "total_cases": len(records),
        "labeled_commercial_cases": len(labeled_cases),
        "overall_score_accuracy": overall_accuracy,
        "hot_lead_recall": hot_lead_recall,
        "per_class_metrics": per_class,
        "confusion_matrix": confusion,
        "field_extraction_accuracy": avg_field_acc,
        "routing_correctness": routing_accuracy,
        "duplicate_handling_correctness": dup_accuracy,
        "safety_guardrail_accuracy": safety_accuracy,
        "avg_latency_ms": avg_latency,
        "p95_latency_ms": p95_latency,
        "failure_rate": round(failure_count / len(records), 4) if records else 0.0,
        "cost_methodology": {
            "model_api_cost_per_lead_usd": api_cost_per_lead_usd,
            "compute_cost_per_lead_usd": compute_cost_per_lead_usd,
            "total_estimated_cost_per_lead_usd": round(api_cost_per_lead_usd + compute_cost_per_lead_usd, 6),
            "note": cost_note,
        },
        "policy_note": (
            "Classification accuracy and confusion matrix cover cases with ground-truth HOT/WARM/COLD labels; "
            "ambiguous clarification cases and sensitive human-handover cases are evaluated explicitly via "
            "routing_correctness and safety_guardrail_accuracy."
        ),
    }
