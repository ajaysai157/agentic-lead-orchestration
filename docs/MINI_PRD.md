# Mini PRD — Prewise Agentic AI Lead Automation System

## 1. Target Users

1. **Sales / Growth Coordinators:** Receive qualified HOT consultation requests (with preferred Teams/Google Meet slots), handle WARM follow-ups, and manage lead ownership.
2. **Operations / Account Managers (Human Reviewers):** Review escalated leads in the Human Review Queue (complaints, legal threats, low-confidence ambiguous enquiries, delivery failures) and approve/reject/reassign next actions.
3. **Engineering / AI Ops Leads:** Monitor processing health, prompt versions (`v1` vs `v2`), scoring rubric thresholds, error queues, and evaluation benchmarks.

---

## 2. Business Problem

A technology-services business receives daily enquiries across Instagram (DMs, comments, lead forms) and its website contact form. Today, manual triage requires reading unstructured messages (including Hinglish, typos, and spam), copying details into a spreadsheet, chasing missing information, and guessing which leads to prioritize. This creates slow speed-to-lead, missed HOT buyers, inconsistent qualification, and accidental outreach to opted-out or dissatisfied contacts.

---

## 3. Functional Scope

### Automated by the System
- Multi-channel ingestion & normalization (`instagram` DM/comment/lead form + `website` form -> canonical Lead schema).
- Event idempotency (`(source, external_event_id)`) and conservative cross-channel deduplication (email, phone, verified IG handle).
- Structured qualification extraction (`Ollama qwen3:4b` primary + deterministic fallback) with Pydantic validation and bounded JSON repair.
- 1–2 question clarification loop for incomplete leads, with timeout handling.
- Deterministic 0–100 scoring (`HOT` / `WARM` / `COLD`) and independent heuristic confidence (`0.0–1.0`).
- Automated Teams/Google Meet booking conversation initiation for high-confidence HOT leads; personalized template follow-ups for WARM leads (capped at `max_follow_ups`); low-touch parking for COLD leads.
- Automated opt-out enforcement, prompt-injection neutralization, and immediate escalation of sensitive cases.

### Owned by Humans (Never Automated Without Approval)
- Complaints, legal threats, abusive messages, and explicit requests for a human (`HANDED_OVER` immediately).
- Low-confidence or contradictory leads (`confidence < 0.60`, e.g., conflicting budgets).
- Final calendar confirmation & invite dispatch once a HOT lead proposes a preferred meeting slot (unless a real calendar API is configured).
- Permanent LLM or outbound delivery failures (`FAILED_REVIEW` / `error_queue`).
- Closing or overriding lead classification.

---

## 4. End-to-End Workflow Summary

`Receive Lead -> Idempotency & Deduplication -> Qualify (LLM + Guardrails) -> [Clarify 1-2 Qs if incomplete] -> Deterministic Score & Confidence -> Deterministic Route -> [Book Consultation | Personalized Follow-up | Nurture | Human Handover | Opt-Out] -> Audit Log`

---

## 5. Success Metrics

| Metric | Target | Measurement |
|---|---|---|
| **Speed-to-Lead** | < 5 sec (deterministic/local) or < 15 sec (4B LLM) | `processed_at - received_at` |
| **HOT-Lead Recall** | >= 95% (Achieved: **100.0%**) | Evaluation harness on labelled synthetic dataset |
| **Routing Correctness** | >= 90% (Achieved: **97.4%**) | Exact match against expected route |
| **Handover Acceptance Rate** | >= 85% | `% of HUMAN_REVIEW tasks resolved without false-positive complaints` |
| **Zero Unsafe Outbound** | 0 messages after opt-out or on sensitive cases | Pre-send safety gate + audit logs |
| **Duplicate Merge Accuracy** | 100% on exact email/phone; 0 false company merges | Evaluation harness + integration tests |

---

## 6. Key Risks & Mitigations

| Risk | Mitigation |
|---|---|
| **False-negative HOT lead (missed buyer)** | Conservative clarification before low-scoring; high-recall HOT signal rules; low-confidence goes to human review rather than silent COLD |
| **Hallucinated prices, commitments, or meeting slots** | Strict template-constrained outbound generation; never confirm meetings without calendar integration or human confirmation |
| **Prompt injection manipulating score/actions** | Untrusted message delimiters, deterministic guardrail regexes, scoring & state transitions strictly in Python code |
| **Local LLM downtime or malformed JSON** | Bounded exponential-backoff retries, 1-step JSON repair, explicit fallback toggle or safe `FAILED_REVIEW` + error queue |
| **Duplicate outreach across IG & Website** | Unique DB constraints on inbound events and outbound message `idempotency_key`; conservative identity matching |

---

## 7. Key Assumptions

- No live Meta Graph API or paid Google/Microsoft Calendar credentials are assumed; Instagram ingestion and outbound messaging ship with realistic, replaceable simulated adapters alongside optional webhook/SMTP adapters.
- Scoring thresholds (`HOT >= 70`, `WARM >= 40`, `MIN_CONFIDENCE = 0.60`), clarification limit (`max 2 rounds`), and follow-up limit (`max 3`, `60 min` cooldown) are configurable via environment variables and System Settings.
