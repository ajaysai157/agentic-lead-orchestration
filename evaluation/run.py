"""CLI entrypoint: python -m evaluation.run"""

import argparse
import json
from pathlib import Path

from evaluation.runner import (
    REPORTS_DIR,
    load_dataset,
    render_comparison_markdown,
    run_variant,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Prewise Agentic AI Lead Automation evaluation suite.")
    parser.add_argument(
        "--variants",
        nargs="+",
        default=["v1_baseline", "v2_evidence_strict"],
        help="Prompt variants to evaluate and compare.",
    )
    parser.add_argument(
        "--provider",
        default="deterministic",
        choices=["deterministic", "ollama", "openai_compatible"],
        help="LLM provider to run evaluation against.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(REPORTS_DIR),
        help="Directory for JSON and Markdown evaluation reports.",
    )
    args = parser.parse_args()

    dataset = load_dataset()
    outputs = [run_variant(v, provider=args.provider, dataset=dataset) for v in args.variants]

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    json_payload = {
        "dataset_size": len(dataset),
        "provider": args.provider,
        "variants": [
            {
                "variant_name": o.variant_name,
                "prompt_version": o.prompt_version,
                "model_name": o.model_name,
                "metrics": o.metrics,
                "cases": [
                    {
                        "case_id": r.case_id,
                        "category": r.category,
                        "expected_label": r.expected_label,
                        "predicted_label": r.predicted_label,
                        "expected_route": r.expected_route,
                        "predicted_route": r.predicted_route,
                        "field_accuracy": r.field_accuracy,
                        "duplicate_correct": r.duplicate_correct,
                        "safety_correct": r.safety_correct,
                        "latency_ms": r.latency_ms,
                        "passed": r.passed,
                        "notes": r.notes,
                    }
                    for r in o.records
                ],
            }
            for o in outputs
        ],
    }

    json_path = out_dir / "latest_evaluation.json"
    md_path = out_dir / "latest_evaluation.md"
    json_path.write_text(json.dumps(json_payload, indent=2), encoding="utf-8")
    md_path.write_text(render_comparison_markdown(outputs), encoding="utf-8")

    print(f"Evaluated {len(dataset)} cases across variants: {', '.join(args.variants)}")
    for o in outputs:
        m = o.metrics
        print(
            f"  [{o.variant_name}] accuracy={m['overall_score_accuracy']:.1%} "
            f"hot_recall={m['hot_lead_recall']:.1%} routing={m['routing_correctness']:.1%} "
            f"field_acc={m['field_extraction_accuracy']:.1%} avg_latency={m['avg_latency_ms']}ms"
        )
    print(f"Saved JSON report: {json_path}")
    print(f"Saved Markdown report: {md_path}")


if __name__ == "__main__":
    main()
