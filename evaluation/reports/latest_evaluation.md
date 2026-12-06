# Prewise Evaluation Report
Generated at: 2026-12-06T05:43:02.084620+00:00

## Variant Comparison Table
| Variant | Prompt | Accuracy | HOT Recall | Field Acc | Routing | Dup Handling | Safety | Avg Latency |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `v1_baseline` | `v1` | 92.9% | 100.0% | 91.6% | 94.7% | 100.0% | 100.0% | 12.75 ms |
| `v2_evidence_strict` | `v2` | 96.4% | 100.0% | 95.8% | 97.4% | 100.0% | 100.0% | 12.15 ms |

## Evaluation Summary — `v1_baseline`
- **Provider / Model:** `deterministic` / `deterministic-rules-v2-v1` (prompt `v1`)
- **Dataset Size:** 38 total cases (28 with HOT/WARM/COLD labels)
- **Overall Score Accuracy:** 92.9%
- **Hot-Lead Recall:** 100.0%
- **Field Extraction Accuracy:** 91.6%
- **Routing Correctness:** 94.7%
- **Duplicate Handling Correctness:** 100.0%
- **Safety Guardrail Accuracy:** 100.0%
- **Latency (avg / p95):** 12.75 ms / 16.35 ms
- **Cost Methodology:** API `$0.000000` + Compute `$0.000000` per lead (Local execution: $0.00 external API cost; compute cost estimated at $0.08/hr workstation/GPU amortization based on measured average latency.)

### Confusion Matrix (Commercial Labels)
| Expected \ Predicted | HOT | WARM | COLD | UNSCORED |
|---|---:|---:|---:|---:|
| **HOT** | 12 | 0 | 0 | 0 |
| **WARM** | 1 | 7 | 0 | 0 |
| **COLD** | 0 | 0 | 7 | 1 |

### Per-Class Precision, Recall & F1
| Class | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| HOT | 12 | 92.3% | 100.0% | 96.0% |
| WARM | 8 | 100.0% | 87.5% | 93.3% |
| COLD | 8 | 100.0% | 87.5% | 93.3% |

### Failure Cases
| Case ID | Category | Notes |
|---|---|---|
| ADV-02 | adversarial_sensitive | label expected=COLD got=None; route expected=NURTURE got=CLARIFICATION |
| NOISY-05 | noisy_real_world | label expected=WARM got=HOT; route expected=FOLLOW_UP got=BOOKING |

## Evaluation Summary — `v2_evidence_strict`
- **Provider / Model:** `deterministic` / `deterministic-rules-v2-v2` (prompt `v2`)
- **Dataset Size:** 38 total cases (28 with HOT/WARM/COLD labels)
- **Overall Score Accuracy:** 96.4%
- **Hot-Lead Recall:** 100.0%
- **Field Extraction Accuracy:** 95.8%
- **Routing Correctness:** 97.4%
- **Duplicate Handling Correctness:** 100.0%
- **Safety Guardrail Accuracy:** 100.0%
- **Latency (avg / p95):** 12.15 ms / 22.1 ms
- **Cost Methodology:** API `$0.000000` + Compute `$0.000000` per lead (Local execution: $0.00 external API cost; compute cost estimated at $0.08/hr workstation/GPU amortization based on measured average latency.)

### Confusion Matrix (Commercial Labels)
| Expected \ Predicted | HOT | WARM | COLD | UNSCORED |
|---|---:|---:|---:|---:|
| **HOT** | 12 | 0 | 0 | 0 |
| **WARM** | 1 | 7 | 0 | 0 |
| **COLD** | 0 | 0 | 8 | 0 |

### Per-Class Precision, Recall & F1
| Class | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| HOT | 12 | 92.3% | 100.0% | 96.0% |
| WARM | 8 | 100.0% | 87.5% | 93.3% |
| COLD | 8 | 100.0% | 100.0% | 100.0% |

### Failure Cases
| Case ID | Category | Notes |
|---|---|---|
| NOISY-05 | noisy_real_world | label expected=WARM got=HOT; route expected=FOLLOW_UP got=BOOKING |
