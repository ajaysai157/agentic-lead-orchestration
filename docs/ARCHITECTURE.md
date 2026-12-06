# Prewise Agentic AI Lead Automation — System Architecture

## 1. Overview & Design Philosophy

Prewise Lead Automation is an end-to-end, deterministic-core lead capture, qualification, scoring, routing, and human-handover platform for a technology-services business receiving enquiries from **Instagram** (DMs, comments, lead forms) and **Website enquiry forms**.

**Core Architectural Principle — Deterministic Control, Bounded AI:**
- The **LLM** is used strictly for natural-language understanding, structured field extraction, ambiguity/sensitive-intent detection, and constrained message drafting.
- **Application code** owns all state transitions, deduplication, idempotency, scoring math, confidence estimation, routing rules, follow-up limits, opt-out enforcement, and human handover gates.
- An LLM output can **never** directly change lead status, bypass safety rules, or alter scoring weights.

---

## 2. Logical Components

| Layer | Responsibility | Key Module(s) |
|---|---|---|
| **A. Lead Ingestion** | Webhook & web form endpoints, signature/secret checks, source validation, payload normalization into canonical schema | `backend/api/v1/ingestion.py`, `backend/services/normalizer.py` |
| **B. Idempotency & Deduplication** | Event-level idempotency via unique `(source, external_event_id)` constraints; conservative cross-channel identity matching (normalized email, phone, verified source handle) | `backend/services/deduplicator.py` |
| **C. Qualification Agent & Validation** | Structured LLM extraction (Ollama `qwen3:4b` primary, configurable fallback), Pydantic schema validation, bounded JSON repair + retry, prompt-injection & sensitive-intent checks, clarification round management | `backend/services/qualification.py`, `backend/services/llm_provider.py`, `backend/schemas/qualification.py` |
| **D. CRM Persistence** | 14-table normalized relational schema (PostgreSQL in production / Docker, SQLite for zero-config local dev & isolated testing) with Alembic migrations | `backend/models.py`, `backend/database.py`, `alembic/` |
| **E. Scoring Engine** | Deterministic 100-point services rubric (`HOT` 70–100, `WARM` 40–69, `COLD` 0–39), explicit signal breakdown, independent heuristic confidence score (`0.0–1.0`), conservative penalties | `backend/services/scoring.py` |
| **F. State Machine & Routing Engine** | Formal `LeadStatus` state machine with explicit `TRANSITION_TABLE`, deterministic routing rules, safety overrides (opt-out, sensitive, low-confidence) | `backend/core/state_machine.py`, `backend/services/routing.py` |
| **G. Communication & Booking** | Template-constrained message generation, simulated delivery adapter (default) + optional webhook/SMTP adapter, Teams/Google Meet booking conversation flow without inventing slots, pre-send safety gate | `backend/services/communication.py`, `backend/services/booking.py` |
| **H. Human Handover** | Review task creation with full context, owner assignment, approve / reject / close / reassign actions, auditable resolution | `backend/services/handover.py`, `backend/api/v1/handover.py` |
| **I. Reliability & Audit** | Exponential backoff + jitter retries, `processing_jobs` dead-letter/error queue, PII-masked structured logging, full `activity_logs` trail | `backend/services/error_queue.py`, `backend/services/audit.py`, `backend/core/pii.py` |
| **J. Evaluation Harness** | 36-case labelled synthetic dataset across 7 categories, repeatable CLI runner (`python -m evaluation.run`), prompt variant comparison, JSON + Markdown reporting | `evaluation/` |

---

## 3. Relational Data Model (14 Tables)

1. `leads` — Canonical CRM lead record (`id`, `primary_source`, `name`, `email`, `phone`, `company`, `location`, `status`, `owner`, `opted_out`, `opted_out_at`, `clarification_rounds`, `follow_up_count`, `last_contacted_at`, `created_at`, `updated_at`).
2. `lead_identities` — Verified channel/contact identities linked to a `lead_id` (`identity_type`: `email` | `phone` | `instagram_user_id` | `instagram_username`, `identity_value`, `verified`, `source`). Unique constraint on `(identity_type, identity_value)`.
3. `inbound_events` — Raw and normalized inbound payloads with `idempotency_key` / unique `(source, external_event_id)` for exact-once ingestion.
4. `qualifications` — Versioned structured extraction records (`need`, `service_category`, `budget_amount` Numeric(14,2), `budget_currency`, `timeline`, `decision_maker_role`, `is_decision_maker`, `intent`, `language`, `missing_fields`, `completeness_score`, `sensitive_flags`, `injection_detected`, `model_name`, `prompt_version`, `raw_output`).
5. `scoring_results` — Score (`0–100`), `classification` (`HOT` | `WARM` | `COLD`), `reason`, `signal_breakdown` (JSON), `confidence` (`0.0–1.0`), `evidence_refs`, `rubric_version`.
6. `conversations` — Channel conversation threads per lead (`channel`, `external_thread_id`, `state`, `pending_questions`, `clarification_deadline`).
7. `messages` — Inbound and outbound messages with `direction`, `template_id`, `content`, `delivery_status`, `idempotency_key` (unique), `provider`, `retry_count`, `error_detail`.
8. `activity_logs` — Immutable audit log (`lead_id`, `event_type`, `actor`, `details_json` with PII masked where logged, `model_version`, `prompt_version`, `created_at`).
9. `human_review_tasks` — Handover queue (`lead_id`, `reason`, `trigger_type`, `recommended_action`, `assigned_owner`, `status`: `OPEN` | `APPROVED` | `REJECTED` | `CLOSED`, `decision_notes`, `resolved_by`, `resolved_at`).
10. `processing_jobs` — Retryable job & dead-letter error queue (`job_type`, `lead_id`, `inbound_event_id`, `status`: `PENDING` | `RUNNING` | `COMPLETED` | `FAILED` | `DEAD_LETTER`, `attempts`, `max_attempts`, `next_retry_at`, `expires_at`, `last_error`).
11. `prompt_versions` — Registered prompt templates and schemas with active flags.
12. `model_configurations` — Configured LLM provider, model name, timeout, temperature, active fallback flag.
13. `evaluation_runs` — Evaluation run metadata (`variant_name`, `prompt_version`, `model_name`, `dataset_size`, `metrics_json`, `started_at`, `completed_at`).
14. `evaluation_results` — Per-test-case evaluation outputs (`run_id`, `case_id`, `category`, `expected_label`, `predicted_label`, `expected_route`, `predicted_route`, `field_accuracy`, `latency_ms`, `passed`, `notes`).

### Retention & Deletion Assumptions
- Operational PII (`email`, `phone`, `name`, raw message bodies) is stored only for active CRM workflow execution and masked in application logs (`core/pii.py`).
- Opted-out leads retain a minimal hashed/normalized suppression record and status `OPTED_OUT` to prevent re-contact while allowing operational deletion/anonymization of message bodies after 90 days (configurable retention policy).
- Evaluation datasets contain **100% synthetic data**; no real customer records are ever used in testing or evaluation.

---

## 4. Formal Lead Status State Machine

Allowed statuses (`LeadStatus`):
`NEW`, `QUALIFYING`, `AWAITING_CLARIFICATION`, `SCORED`, `FOLLOW_UP_SENT`, `BOOKING_IN_PROGRESS`, `HANDED_OVER`, `NURTURE`, `CLOSED`, `OPTED_OUT`, `FAILED_REVIEW`.

| From Status | Allowed Target Statuses | Guard / Trigger |
|---|---|---|
| `NEW` | `QUALIFYING`, `HANDED_OVER`, `OPTED_OUT`, `FAILED_REVIEW` | Ingestion starts qualification; immediate opt-out/sensitive or critical failure |
| `QUALIFYING` | `AWAITING_CLARIFICATION`, `SCORED`, `HANDED_OVER`, `OPTED_OUT`, `FAILED_REVIEW` | Missing critical info -> clarify; sufficient -> score; sensitive -> handover; LLM failure -> failed_review |
| `AWAITING_CLARIFICATION` | `QUALIFYING`, `SCORED`, `HANDED_OVER`, `OPTED_OUT`, `FAILED_REVIEW` | Customer reply -> `QUALIFYING`; timeout -> conservative `SCORED` or `HANDED_OVER` |
| `SCORED` | `BOOKING_IN_PROGRESS`, `FOLLOW_UP_SENT`, `NURTURE`, `HANDED_OVER`, `OPTED_OUT`, `CLOSED` | Deterministic routing policy based on score, confidence, and safety flags |
| `FOLLOW_UP_SENT` | `QUALIFYING`, `BOOKING_IN_PROGRESS`, `HANDED_OVER`, `NURTURE`, `CLOSED`, `OPTED_OUT` | Customer reply re-qualifies; follow-up limit reached -> `NURTURE`/`CLOSED`; sensitive -> `HANDED_OVER` |
| `BOOKING_IN_PROGRESS` | `HANDED_OVER`, `CLOSED`, `OPTED_OUT` | Meeting confirmed/completed -> `CLOSED`; unable to automate or human needed -> `HANDED_OVER` |
| `NURTURE` | `QUALIFYING`, `HANDED_OVER`, `CLOSED`, `OPTED_OUT` | New inbound reply re-opens qualification |
| `HANDED_OVER` | `QUALIFYING`, `FOLLOW_UP_SENT`, `BOOKING_IN_PROGRESS`, `NURTURE`, `CLOSED`, `OPTED_OUT` | Authorized human reviewer approves/resumes/closes |
| `FAILED_REVIEW` | `QUALIFYING`, `HANDED_OVER`, `CLOSED`, `OPTED_OUT` | Retry job succeeds or operator resolves |
| `CLOSED` | `QUALIFYING`, `OPTED_OUT` | Re-opened only on fresh inbound enquiry or opt-out |
| `OPTED_OUT` | *(terminal for outbound)* | No automated outbound transitions allowed; cannot transition back to active sales |

Every transition executes inside a database transaction, validates `(current_status, target_status) in TRANSITION_TABLE`, checks opt-out invariants, and appends an `activity_logs` entry.
