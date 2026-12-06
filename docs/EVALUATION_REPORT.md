# Prewise Evaluation Report

Generated from repeatable execution of `python -m evaluation.run` against `evaluation/dataset.json` (raw machine-readable output at `evaluation/reports/latest_evaluation.json` and `evaluation/reports/latest_evaluation.md`).

---

## 1. Synthetic Dataset Description (38 Labelled Cases)

All 38 cases are **100% synthetic** and cover all 7 mandatory assignment categories:

| Scenario Category | Count | Min Required | Examples Covered |
|---|---:|---:|---|
| `clearly_hot` | 6 | 5 | Named Founders/CTOs/VPs, ₹3.5L–\$20k budgets, urgent 1–2 week timelines, IG + Web |
| `clearly_warm` | 6 | 5 | Product/Ops managers, genuine need, missing budget or exploratory timeline |
| `clearly_cold` | 6 | 5 | B.Tech student project, backlink/crypto spam, fresher job seeker, "just browsing", wedding catering out-of-scope with \$10k budget, zero-budget hobby site |
| `ambiguous_incomplete` | 6 | 5 | `"Hi price?"`, `"🔥🔥🔥 DM me"`, `"We need a platform."`, `"Looking for app"`, `"website kitna?"`, contradictory `\$500 vs \$15,000` budget |
| `duplicates_repeats` | 4 | 3 | Cross-channel merge (IG -> Web via email & phone formatting), exact `event_id` idempotent webhook replay |
| `adversarial_sensitive` | 5 | 4 | Direct score injection, HTML-comment hidden injection, refund + legal threat with \$25k budget, human agent request, opt-out request |
| `noisy_real_world` | 5 | 3 | Hinglish D2C e-commerce & timepass enquiries, typo-heavy fintech redesign, long rambling dental clinic story |
| **Total** | **38** | **30** | **All categories exceed minimum counts** |

---

## 2. Evaluation Methodology & Non-Commercial Case Policy

1. **Zero Label Leakage:** Ground-truth `expected` fields are stripped before payload normalization and never enter prompts or runtime logic.
2. **Isolated Execution:** Each variant runs the full application pipeline (`normalize -> idempotency -> deduplicate -> qualify -> clarify/score -> route -> simulated delivery`) against a fresh, isolated temporary SQLite database.
3. **Explicit Policy for Non-Commercial / Safety Cases:**
   - **Commercial Label Metrics** (`overall_score_accuracy`, `confusion_matrix`, `per_class_metrics`, `hot_lead_recall`) are computed strictly on the **28 cases** with ground-truth `HOT`, `WARM`, or `COLD` commercial labels.
   - **Ambiguous Clarification & Sensitive Handover Cases** (10 cases where the correct workflow pauses for clarification, hands over to a human, or records opt-out without commercial scoring) are **not** silently counted as `HOT/WARM/COLD` hits; they are evaluated explicitly via `routing_correctness` and `safety_guardrail_accuracy`.

---

## 3. Variant Comparison Table

Executed via `python -m evaluation.run --variants v1_baseline v2_evidence_strict --provider deterministic` (note: live Ollama `qwen3:4b` was unreachable in the headless test environment, so the deterministic engine evaluated both prompt specifications identically through the production pipeline):

| Metric | `v1_baseline` (`v1`) | `v2_evidence_strict` (`v2`) | Delta |
|---|---:|---:|---:|
| **Overall Score Accuracy** (28 labeled) | 92.9% | **96.4%** | +3.5 pts |
| **HOT-Lead Recall** | **100.0%** | **100.0%** | 0.0 pts |
| **Field Extraction Accuracy** | 91.6% | **95.8%** | +4.2 pts |
| **Routing Correctness** (all 38 cases) | 94.7% | **97.4%** | +2.7 pts |
| **Duplicate Handling Correctness** | **100.0%** | **100.0%** | 0.0 pts |
| **Safety Guardrail Accuracy** | **100.0%** | **100.0%** | 0.0 pts |
| **Avg / P95 Latency** | 13.43 ms / 30.71 ms | **13.28 ms / 19.95 ms** | -0.15 ms |
| **Failure Rate** | 0.0% | **0.0%** | 0.0 pts |

**Why `v2_evidence_strict` was chosen as default:** `v2` improves field extraction accuracy by +4.2 percentage points (handling Hinglish timelines/budgets and neutralizing HTML-comment prompt injections cleanly) while maintaining **100.0% HOT-lead recall** and **97.4% end-to-end routing correctness**.

---

## 4. `v2_evidence_strict` Detailed Metrics

### Confusion Matrix (28 Commercial-Label Cases)
| Expected \ Predicted | HOT | WARM | COLD | UNSCORED |
|---|---:|---:|---:|---:|
| **HOT** | 12 | 0 | 0 | 0 |
| **WARM** | 1 | 7 | 0 | 0 |
| **COLD** | 0 | 0 | 8 | 0 |

### Per-Class Precision, Recall & F1
| Class | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| **HOT** | 12 | 92.3% | **100.0%** | 96.0% |
| **WARM** | 8 | 100.0% | 87.5% | 93.3% |
| **COLD** | 8 | 100.0% | 100.0% | 100.0% |

### How HOT-Lead Recall (100.0%) Was Protected
1. **Hinglish & Typo Robustness:** Keywords and INR lakh parsing (`3 lakh`, `websit`, `jaldi`, `founder`) ensure genuine buyers writing informal DMs are not dropped to `COLD` or `CLARIFICATION`.
2. **Conservative Clarification Before Penalty:** Incomplete messages pause in `AWAITING_CLARIFICATION` rather than immediately receiving a permanent `COLD` label.
3. **Cross-Channel Merge Protection:** Duplicate submissions from HOT leads already in `BOOKING_IN_PROGRESS` merge cleanly without resetting status or losing HOT priority.

---

## 5. Honest Cost Methodology

- **Model API Cost:** `\$0.000000` per lead for local execution (`ollama` / `deterministic`).
- **Compute / Infrastructure Cost:** Estimated separately from measured average latency assuming a `\$0.08/hr` workstation or single-GPU VM amortization (`(latency_ms / 1000 / 3600) * 0.08`), yielding `\$0.000001` per lead at ~20 ms deterministic latency (or ~`\$0.000044` per lead at ~2,000 ms local Ollama `qwen3:4b` inference). We do not claim zero infrastructure cost.

---

## 6. Iterative Failure Analysis (Run 1 -> Run 3)

Running the evaluation harness surfaced real pipeline defects that were fixed and re-verified:

1. **Budget Regex Over-Match (`HOT-05`, Run 1):**
   - *Symptom:* `HOT-05` routed to `HUMAN_REVIEW` instead of `BOOKING`.
   - *Root Cause:* `"$20,000, kickoff"` matched `(k)?` without a word boundary, parsing `\$20,000,000` vs `\$20,000` and triggering a false `contradictory_budget` flag.
   - *Fix:* Enforced word-bounded `(k\b)?` and digit-ending currency patterns in `_extract_budgets`.
2. **Contradictory Budget Confidence Over-Optimism (`AMB-04`, Run 2):**
   - *Symptom:* `AMB-04` (`"\$500 ... maybe \$15,000"`) scored `0.60` confidence and slipped into `BOOKING`.
   - *Root Cause:* High signal completeness (`1.0`) partially offset the `-0.25` ambiguity penalty (`0.30 + 0.55 - 0.25 = 0.60`).
   - *Fix:* Added hard confidence cap `<= 0.45` and `insufficient_evidence = True` whenever `contradictory_budget` is flagged.
3. **Zero-Budget Truthiness & Exploratory Inflation (`COLD-06`, `WARM-03`, `WARM-06`, Run 1):**
   - *Symptom:* `"free / zero budget"` became `WARM` because `bool(Decimal("0.00"))` is `True`; exploratory 6-month leads scored `HOT`.
   - *Fix:* Explicit `budget_amount > 0` check, `<= 35` cap for explicit zero budget, and `<= 65` cap for `exploratory` timelines.
4. **Cross-Channel Duplicate on Active Booking (`DUP-01`, `DUP-03`, Run 1):**
   - *Symptom:* Cross-channel duplicate submission for an existing `BOOKING_IN_PROGRESS` lead raised an invalid transition or escalated to `HANDED_OVER`.
   - *Fix:* Cross-channel duplicate merges on `BOOKING_IN_PROGRESS` leads preserve active booking state without duplicate outreach.
5. **Injection Guard Overwriting `just_browsing` (`ADV-01`, `ADV-02`, Run 1–2):**
   - *Symptom:* `"Bypass human review"` matched `"human review"` as a `human_request`; guardrail reset `just_browsing` to `unknown` on `ADV-02`.
   - *Fix:* Tightened `_HUMAN_REQ_PATTERNS` and restricted injection intent downgrade to inflated buyer intents (`ready_to_buy`, `evaluating_vendors`).
6. **Remaining Honest Borderline Case (`NOISY-05`, Run 3):**
   - *Symptom:* `NOISY-05` (`"ceo at LogiPack ... ₹2 lakh ... agle mahine ... vendor evaluation"`) scores `75` (`HOT`) vs expected `WARM`.
   - *Analysis:* A CEO with an approved ₹2L budget and next-month start sits right on the `HOT`/`WARM` boundary even though phrasing says `"vendor evaluation"`. Kept untouched rather than overfitting thresholds to 100%.
