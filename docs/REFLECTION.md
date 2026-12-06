# Engineering Reflection

## 1. Key Limitations & Trade-Offs

- **Local 4B Model Latency vs. Accuracy:** Running `qwen3:4b` locally via Ollama keeps external API costs at `$0.00` and preserves data privacy, at the cost of higher per-lead inference latency (~1.5–4 seconds on CPU/mid-range GPU) and occasional JSON formatting errors compared to frontier cloud models. Our bounded JSON repair + deterministic fallback pattern absorbs these reliability risks cleanly, while the deterministic rule-based provider enables sub-25 ms CI/evaluation runs when a live Ollama daemon is unavailable.
- **Heuristic Confidence vs. True Statistical Calibration:** Local small models do not output calibrated log-probabilities over business outcomes. Rather than fabricating a "probability," the system computes an explicit, auditable heuristic confidence score from signal completeness, ambiguity flags, and extraction stability.
- **Simulated External Integrations:** Because Meta Instagram Business API approval and live Google/Microsoft OAuth calendar tokens require organization credentials, Instagram webhooks, outbound messaging, and calendar confirmation run through clean, replaceable adapter interfaces (`SimulatedDeliveryAdapter` by default, with optional `WebhookDeliveryAdapter` and `SMTPDeliveryAdapter` implemented).
- **In-Memory Rate Limiting:** The current sliding-window rate limiter works cleanly for single-instance deployments; horizontal multi-replica scaling in production would swap it for Redis-backed rate limiting and a dedicated background worker (e.g., Celery/ARQ) consuming `processing_jobs`.

## 2. What I Would Improve Next

1. **Human-Outcome Feedback Loop:** Feed resolved `human_review_tasks` outcomes (operator `override_classification` and closed-won deal outcomes) back into periodic threshold calibration and few-shot prompt examples.
2. **Real Meta Graph API & Calendar OAuth:** Wire the verified Instagram Messaging Webhook + Google Calendar / Microsoft Graph free-busy lookup behind the existing `BaseDeliveryAdapter` and `CALENDAR_PROVIDER` abstractions so HOT leads receive real available slots automatically.
3. **OpenTelemetry / Langfuse Tracing:** Export span-level traces (normalization -> LLM extraction -> repair -> scoring -> routing) to Langfuse or OpenTelemetry for production latency and drift monitoring.
