# Prewise — Agentic AI Lead Automation System

Production-oriented end-to-end **Agentic AI Lead Automation Platform** built for the Prewise AI Engineer Evaluation Assignment. Captures inbound enquiries from **Instagram** (DMs, comments, lead forms) and **Website enquiry forms**, normalizes and deduplicates identities, extracts structured requirements using an LLM with strict Pydantic validation and repair, scores leads deterministically (`HOT` / `WARM` / `COLD`) with independent heuristic confidence, executes safe automated actions (Teams/Google Meet booking initiation, personalized follow-ups, low-touch nurture), enforces opt-outs and prompt-injection guardrails, hands over sensitive/low-confidence cases to humans, and includes a full React operator console and reproducible evaluation harness.

---

## Business Problem

Small technology-services teams lose high-intent leads when staff manually read Instagram DMs and website emails, copy fields into spreadsheets, and guess who to chase. Manual triage is slow, inconsistent across channels, prone to duplicate outreach, and vulnerable to missing subtle signals in Hinglish or noisy enquiries. Prewise LeadOps automates capture-to-action in seconds while keeping humans strictly in control of sensitive, ambiguous, and calendar-confirmation decisions.

---

## Core Features

- **Multi-Channel Ingestion & Normalization:** `POST /api/v1/webhooks/instagram` (DM, comment, lead form) and `POST /api/v1/leads` (website form) normalize payloads into one canonical schema, stripping untrusted fields.
- **Idempotency & Conservative Deduplication:** Unique `(source, external_event_id)` constraints make webhook retries exact-once; cross-channel deduplication matches on normalized email, phone, and verified Instagram IDs/handles—never falsely merging different people at the same company.
- **Structured AI Qualification + Bounded Repair:** Primary support for local **Ollama (`qwen3:4b`)** plus configurable OpenAI-compatible and deterministic rule-based providers. Validates outputs with strict Pydantic (`extra="forbid"`), performs 1 bounded JSON repair on malformed output, preserves unknowns as `null`, and supports English + Hinglish + typos.
- **Clarification Loop:** Asks at most 1–2 context-aware questions when critical fields are missing, tracks rounds/deadlines, resumes on reply, and scores conservatively on timeout.
- **Deterministic Scoring & Heuristic Confidence:** Transparent 100-point services rubric (`HOT` 70–100, `WARM` 40–69, `COLD` 0–39) separate from a documented heuristic evidence-reliability confidence score (`0.0–1.0`).
- **Formal Code-Enforced State Machine:** All `LeadStatus` transitions (`NEW -> QUALIFYING -> AWAITING_CLARIFICATION -> SCORED -> BOOKING_IN_PROGRESS / FOLLOW_UP_SENT / NURTURE / HANDED_OVER / OPTED_OUT / CLOSED / FAILED_REVIEW`) are enforced transactionally in Python—never by LLM output.
- **Safety Guardrails & Defense-in-Depth:** Untrusted message delimiters, prompt-injection neutralization, immediate escalation of complaints/legal threats/abuse/human requests, pre-send safety gate re-checking opt-out status, follow-up caps, cooldowns, and delivery idempotency keys.
- **Human Handover Queue & Operator UI:** React (JavaScript) console with Overview, Lead CRM, Lead Detail Inspector, Website & Instagram Webhook Simulator, Human Review Queue, Evaluation Console, and System Settings.
- **Reproducible Evaluation Harness:** 38 labelled synthetic leads across all 7 required categories (`python -m evaluation.run`), comparing `v1_baseline` vs `v2_evidence_strict` with confusion matrix, per-class P/R/F1, HOT recall, extraction/routing/duplicate metrics, latency, honest cost methodology, and failure analysis.

---

## Architecture & Workflow

- **Architecture & 14-Table Schema:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **End-to-End Workflow Diagram (Mermaid):** [docs/WORKFLOW_DIAGRAM.md](docs/WORKFLOW_DIAGRAM.md)
- **One-Page Scoring Rubric & Confidence Spec:** [docs/SCORING_RUBRIC.md](docs/SCORING_RUBRIC.md)
- **Versioned Prompt Pack (`v1`, `v2`, Templates):** [docs/PROMPT_PACK.md](docs/PROMPT_PACK.md)
- **Evaluation Report & Failure Analysis:** [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md)
- **Mini PRD (1–2 Pages):** [docs/MINI_PRD.md](docs/MINI_PRD.md)
- **Engineering Reflection:** [docs/REFLECTION.md](docs/REFLECTION.md)
- **Demo Walkthrough Script (3–5 Min):** [docs/DEMO_VIDEO_PLAN.md](docs/DEMO_VIDEO_PLAN.md)

---

## Technology Choices & Justification

| Layer | Choice | Justification |
|---|---|---|
| **Backend API** | Python 3.12+ & FastAPI | Strong Pydantic v2 integration, auto-generated OpenAPI docs, clean dependency injection & async HTTP support |
| **LLM Primary** | Ollama (`qwen3:4b`) + Deterministic Fallback | Zero external API cost, local privacy, deterministic fallback ensures reliable CI/testing and safe degradation when Ollama is offline |
| **Database & Migrations** | SQLAlchemy 2.0 + Alembic (SQLite local / PostgreSQL prod) | Zero-config local startup via SQLite while keeping full relational constraints & PostgreSQL readiness via Docker Compose |
| **Frontend** | React + JavaScript + Vite | Fast, clean SPA without TypeScript build overhead, directly backed by live FastAPI endpoints |
| **Testing** | Pytest + FastAPI `TestClient` | Deterministic isolated DB testing across unit, integration, concurrency, and failure-injection paths |

---

## Prerequisites

- Python 3.11+ (tested on Python 3.13)
- Node.js 20+ and npm (tested on Node 22)
- Optional for live local LLM: [Ollama](https://ollama.com/) with `ollama pull qwen3:4b`
- Optional for containerized production mode: Docker & Docker Compose

---

## Quick Start (Local Development)

### 1. Environment Configuration
```bash
cp .env.example .env
```
By default, `.env.example` uses:
- `DATABASE_URL=sqlite:///./data/prewise.db` (zero external DB setup needed)
- `LLM_PROVIDER=ollama` with `ALLOW_FALLBACK_PROVIDER=true` (uses `qwen3:4b` if Ollama is running, or transparently falls back to the deterministic extractor if Ollama is offline; set `LLM_PROVIDER=deterministic` for pure offline speed).

### 2. Install & Run Backend
```bash
pip install -r requirements.txt
uvicorn backend.main:app --reload --port 8000
```
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/api/v1/health`

### 3. Install & Run Frontend
```bash
cd frontend
npm install
npm run dev
```
- Operator Console: `http://localhost:5173` (proxies `/api` to `http://127.0.0.1:8000`).

---

## Running Tests & Evaluation

### Automated Test Suite (29 tests)
```bash
python -m pytest
```

### Reproducible Evaluation Harness (38 synthetic leads)
```bash
python -m evaluation.run
```
Generates machine-readable JSON (`evaluation/reports/latest_evaluation.json`) and Markdown (`evaluation/reports/latest_evaluation.md`). To evaluate against a running local Ollama instance:
```bash
ollama pull qwen3:4b
python -m evaluation.run --provider ollama --variants v1_baseline v2_evidence_strict
```

---

## Docker Deployment (PostgreSQL + Backend + Nginx Frontend)

```bash
cp .env.example .env
# Update ADMIN_API_KEY, INSTAGRAM_WEBHOOK_SECRET, and POSTGRES_PASSWORD before deploying
docker compose up --build -d
```
- Frontend UI: `http://localhost:3000`
- Backend API & OpenAPI: `http://localhost:8000/docs`
- Optional local Ollama container: `docker compose --profile local-llm up -d`

### Ollama Hardware Requirements & Security
- `qwen3:4b` (4-bit quantized) requires ~4 GB RAM/VRAM and 4+ CPU cores for ~1.5–4s latency.
- **Never expose Ollama (`11434`) publicly** without reverse-proxy authentication; `docker-compose.yml` binds Ollama strictly to `127.0.0.1`.

### Database Backup & Recovery
- **PostgreSQL:** `pg_dump -U prewise -Fc prewise > backup_$(date +%F).dump` and restore with `pg_restore -d prewise backup.dump`.
- **SQLite (local dev):** Use `.backup` (`sqlite3 data/prewise.db ".backup 'data/backup.db'"`) rather than raw file copy while WAL mode is active.

---

## Key API Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/v1/webhooks/instagram` | Optional HMAC / Secret | Ingest Instagram DM, comment, or lead form |
| `POST` | `/api/v1/leads` | Public (Rate-limited) | Submit website enquiry form |
| `GET` | `/api/v1/leads` | Public | List/search/filter/sort leads with pagination |
| `GET` | `/api/v1/leads/{id}` | Public | Lead details, linked identities, latest qualification & score |
| `GET` | `/api/v1/leads/{id}/activity` | Public | Immutable audit & activity trail |
| `GET` | `/api/v1/leads/{id}/conversations` | Public | Full message history and booking status |
| `POST` | `/api/v1/leads/{id}/reply` | Public | Process clarification or booking slot reply |
| `POST` | `/api/v1/leads/{id}/opt-out` | Public | Record opt-out and suppress all outbound |
| `PATCH` | `/api/v1/leads/{id}/owner` | `X-API-Key` | Update lead owner |
| `POST` | `/api/v1/leads/{id}/close` | `X-API-Key` | Close lead |
| `GET` | `/api/v1/review-tasks` | Public | List human handover review tasks |
| `POST` | `/api/v1/review-tasks/{id}/decision` | `X-API-Key` | Approve booking/follow-up, requalify, or reject/close |
| `POST` | `/api/v1/evaluations/run` | `X-API-Key` | Run synthetic evaluation suite and persist report |
| `GET` | `/api/v1/evaluations/{run_id}` | Public | Retrieve confusion matrix, metrics, and case results |
| `GET/PATCH` | `/api/v1/settings` | `PATCH` requires `X-API-Key` | Inspect or update thresholds, prompt version, provider |
| `GET` | `/api/v1/health` | Public | Database, Ollama, adapter, and error-queue health |

---

## Assumptions, Simulated Integrations & Limitations

1. **Simulated vs. Real Integrations:**
   - **Simulated by default:** Instagram webhooks (via simulator/REST endpoint), outbound messaging (`COMMUNICATION_ADAPTER=simulated`), and calendar confirmation (`CALENDAR_PROVIDER=none`, which asks for preferred times and hands over to a human rather than inventing slots).
   - **Real & configurable:** PostgreSQL/SQLite persistence, Alembic migrations, Ollama `qwen3:4b` HTTP client, OpenAI-compatible client, HMAC-SHA256 webhook verification, optional `webhook` and `smtp` outbound delivery adapters.
2. **Scoring & Workflow Assumptions (Configurable):** `HOT >= 70`, `WARM >= 40`, `MIN_CONFIDENCE >= 0.60`, `MAX_CLARIFICATION_ROUNDS = 2`, `CLARIFICATION_TIMEOUT_HOURS = 24`, `MAX_FOLLOW_UPS = 3`, `FOLLOW_UP_COOLDOWN_MINUTES = 60`.
3. **Retention Assumption:** Operational PII is masked in logs (`backend/core/pii.py`); opted-out records retain minimal suppression status while inactive message bodies are assumed eligible for 90-day anonymization.

---

## AI Coding Assistant Usage Disclosure

In accordance with Section 8 of the assignment rules, an AI coding assistant was used during development to scaffold boilerplate modules, structure Pydantic/SQLAlchemy schemas, draft synthetic test/evaluation cases, and accelerate React UI implementation. Every architectural boundary, state transition rule, scoring rubric weight, guardrail check, and failure-analysis fix was verified directly via `pytest`, `vite build`, and live `evaluation.run` execution.
