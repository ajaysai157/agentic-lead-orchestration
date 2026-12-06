# Prewise — Agentic AI Lead Automation System

End-to-end **Agentic AI Lead Automation Platform** built for the Prewise AI Engineer Evaluation Assignment ([GitHub Repository](https://github.com/ajaysai157/agentic-lead-orchestration)). It ingests inbound enquiries from **Instagram** (DMs, comments, lead forms) and **Website enquiry forms**, normalizes and conservatively deduplicates lead identities, extracts structured requirements using an LLM (or deterministic fallback) with Pydantic schema validation and bounded JSON repair, scores commercial readiness (`HOT` / `WARM` / `COLD`) separately from heuristic confidence, initiates rule-governed actions, and escalates sensitive or low-confidence cases to a Human Review Queue.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063)
![React](https://img.shields.io/badge/React-19%20(JS)-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-qwen3%3A4b-111111)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2F%20SQLite-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

## Table of Contents

- [Application Screenshots and Preview](#application-screenshots-and-preview)
- [Business Problem](#business-problem)
- [Core Features](#core-features)
- [System Architecture](#system-architecture)
- [End-to-End Workflow](#end-to-end-workflow)
- [Technology Stack and Justification](#technology-stack-and-justification)
- [Project Directory Structure](#project-directory-structure)
- [Prerequisites](#prerequisites)
- [Local Installation and Setup](#local-installation-and-setup)
- [Environment Variable Configuration](#environment-variable-configuration)
- [Running Backend and Frontend](#running-backend-and-frontend)
- [Docker Deployment](#docker-deployment)
- [API Endpoint Documentation](#api-endpoint-documentation)
- [Testing Instructions](#testing-instructions)
- [Evaluation Methodology and Actual Results](#evaluation-methodology-and-actual-results)
- [Security and Reliability](#security-and-reliability)
- [Assumptions and Limitations](#assumptions-and-limitations)
- [Future Improvements](#future-improvements)
- [AI Coding Assistant Usage Disclosure](#ai-coding-assistant-usage-disclosure)

---

## Application Screenshots and Preview

> **Status:** No frontend screenshot assets exist in the repository yet. Start the backend and React console locally (see [Running Backend and Frontend](#running-backend-and-frontend)) to inspect the live UI, or capture the following views for a portfolio/walkthrough:

1. **Operations Overview** (`OverviewPage.jsx`) — Total leads, `HOT` / `WARM` / `COLD` distribution, source/status breakdown, DB & Ollama health, and live activity feed.
2. **Ingestion & Webhook Simulator** (`IngestSimulatorPage.jsx`) — Website enquiry form and Instagram webhook simulator (with Hinglish, ambiguous, prompt-injection, and legal-threat presets) showing real-time routing output.
3. **Lead CRM & Detail Inspector** (`LeadsPage.jsx`, `LeadDetailPage.jsx`) — Searchable/filterable lead table, cross-channel merged identities, extracted fields, 100-point signal breakdown, heuristic confidence, conversation bubbles, and audit timeline.
4. **Human Review Queue** (`HumanReviewPage.jsx`) — Sensitive/low-confidence/booking-confirmation tasks with owner assignment and auditable approve/reject/requalify actions.
5. **Evaluation Harness Console** (`EvaluationPage.jsx`) — `v1_baseline` vs. `v2_evidence_strict` comparison table, confusion matrix, per-class precision/recall/F1, and failure cases.

---

## Business Problem

A small technology-services company receiving enquiries across Instagram (DMs, comments, lead forms) and its website contact form faces slow manual triage: staff read unstructured English, Hinglish, and typo-heavy messages, copy details into spreadsheets, and decide ad hoc whom to pursue. That manual process misses urgent `HOT` buyers, risks duplicate outreach across channels, lacks auditability, and can accidentally message opted-out or dissatisfied contacts.

This platform automates ingestion, structured extraction, deduplication, deterministic scoring, and first-touch routing while keeping humans strictly in control of complaints, legal threats, ambiguous leads, and final calendar confirmation.

---

## Core Features

- **Multi-Channel Ingestion & Normalization:** `POST /api/v1/webhooks/instagram` (`dm`, `comment`, `lead_form`) and `POST /api/v1/leads` normalize disparate payloads into one canonical schema (`CanonicalLeadInput`), ignoring untrusted external fields such as caller-supplied scores or statuses.
- **Event Idempotency & Conservative Deduplication:** Unique `(source, external_event_id)` constraints replay duplicate webhooks idempotently without duplicate leads or messages. Cross-channel identity matching (`lead_identities`) merges records on normalized email, normalized phone (last 10 digits when `>= 10` digits), or verified Instagram user ID/username—never merging distinct people merely sharing a company or name.
- **Schema-Validated AI Qualification + Bounded Repair:** Supports local **Ollama (`qwen3:4b`)**, optional OpenAI-compatible endpoints, and a built-in deterministic rule-based extractor (`DeterministicExtractorProvider`). Outputs validate against strict Pydantic (`extra="forbid"`), trigger at most one bounded JSON repair call on malformed output, and preserve unknown values as `null`.
- **Clarification Loop & Timeout Handling:** Missing critical information triggers up to 2 clarification rounds (`MAX_CLARIFICATION_ROUNDS=2`), asking 1–2 language-aware (English or Hinglish) questions, resuming on reply, and falling back to conservative scoring/handover via `POST /api/v1/leads/{lead_id}/clarification-timeout`.
- **Deterministic 100-Point Scoring & Separate Heuristic Confidence:** Scores commercial readiness deterministically (`HOT` 70–100, `WARM` 40–69, `COLD` 0–39) while calculating an independent `heuristic_evidence_score` (`0.00–1.00`) reflecting signal completeness, ambiguity/contradiction penalties, and schema stability.
- **Code-Enforced State Machine:** All `LeadStatus` transitions (`NEW`, `QUALIFYING`, `AWAITING_CLARIFICATION`, `SCORED`, `FOLLOW_UP_SENT`, `BOOKING_IN_PROGRESS`, `HANDED_OVER`, `NURTURE`, `CLOSED`, `OPTED_OUT`, `FAILED_REVIEW`) are validated transactionally in `backend/core/state_machine.py`, never controlled by LLM output.
- **Template-Constrained Outbound & Pre-Send Safety Gate:** Enforces opt-out suppression, sensitive-status blocking, per-lead `MAX_FOLLOW_UPS`, `FOLLOW_UP_COOLDOWN_MINUTES`, and `messages.idempotency_key` uniqueness immediately prior to every send and retry.
- **Human Handover Queue & Operator UI:** React 19 (JavaScript) single-page console backed exclusively by live FastAPI endpoints.
- **Reproducible Evaluation Harness:** `python -m evaluation.run` runs 38 labelled synthetic leads across 7 required categories against isolated temporary SQLite databases and outputs JSON and Markdown reports.

---

## System Architecture

The application enforces strict separation between **LLM extraction** and **deterministic application rules**:

| Layer | Responsibility | Key Modules |
|---|---|---|
| **Ingestion & Security** | HTTP endpoints, JSON parsing, optional HMAC/secret verification, in-memory rate limiting | `backend/api/v1/ingestion.py`, `backend/core/security.py` |
| **Normalization** | Payload validation & canonicalization into `CanonicalLeadInput` | `backend/services/normalizer.py` |
| **Idempotency & Dedup** | Exact-once `inbound_events` registration and conservative `lead_identities` merging | `backend/services/deduplicator.py` |
| **Qualification & Guardrails** | LLM extraction, bounded JSON repair, prompt-injection & sensitive-intent regex overlays | `backend/services/llm_provider.py`, `backend/services/qualification.py`, `backend/prompts/registry.py` |
| **CRM Persistence** | 14 normalized SQLAlchemy tables + Alembic schema migration (`0001_initial_schema`) | `backend/models.py`, `backend/database.py`, `alembic/versions/0001_initial_schema.py` |
| **Scoring & Confidence** | Deterministic 100-pt rubric + independent heuristic confidence calculation | `backend/services/scoring.py` |
| **State Machine & Routing** | Explicit `TRANSITION_TABLE` validation and safety-first deterministic routing | `backend/core/state_machine.py`, `backend/services/routing.py` |
| **Communication & Booking** | Template rendering, simulated/webhook/SMTP adapters, Teams/Meet slot capture | `backend/services/communication.py`, `backend/services/booking.py` |
| **Handover & Error Queue** | Review task lifecycle (`OPEN`/`APPROVED`/`REJECTED`/`CLOSED`) and `processing_jobs` queue | `backend/services/handover.py`, `backend/services/error_queue.py` |
| **Evaluation & UI** | 38-case synthetic evaluation runner and 7-view React operator dashboard | `evaluation/`, `frontend/src/` |

Further architectural details, the 14-table relational design, and retention assumptions are documented in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/SCORING_RUBRIC.md](docs/SCORING_RUBRIC.md).

---

## End-to-End Workflow

```mermaid
flowchart TD
    IG["Instagram Source<br/>(DM / Comment / Lead Form)"] -->|POST /api/v1/webhooks/instagram| INGEST["Ingestion & Auth Layer<br/>(Signature / Payload Validation)"]
    WEB["Website Enquiry Form"] -->|POST /api/v1/leads| INGEST

    INGEST --> NORM["Canonical Normalizer<br/>(Status = NEW)"]
    NORM --> IDEMP{"Idempotency Check<br/>(source + external_event_id)"}
    IDEMP -->|Duplicate Event| RET_EX["Return Existing Result<br/>(No new lead or message)"]
    IDEMP -->|New Event| DEDUP["Conservative Deduplicator<br/>(Normalized email / phone / verified IG ID)"]

    DEDUP -->|Match Found| MERGE["Merge into Existing Lead<br/>(Preserve identities + log merge)"]
    DEDUP -->|No Match| CREATE["Create New Lead<br/>(Status = NEW)"]

    MERGE --> OPTOUT_CHK{"Opted Out?"}
    CREATE --> OPTOUT_CHK
    OPTOUT_CHK -->|Yes| BLOCK_OUT["Suppress All Outbound<br/>(Status = OPTED_OUT)"]
    OPTOUT_CHK -->|No| QUAL["Qualification Agent (QUALIFYING)<br/>(Ollama qwen3:4b / Fallback Provider)"]

    QUAL --> VAL{"Pydantic Validation<br/>& Repair (Bounded Retries)"}
    VAL -->|Permanent Failure / Timeout| ERR_Q["Error Queue + Status = FAILED_REVIEW<br/>& Human Alert"]
    VAL -->|Valid Structured Output| GUARD{"Safety & Guardrail Check<br/>(Complaint / Legal / Abuse /<br/>Human Request / Opt-out / Injection)"}

    GUARD -->|Opt-out Detected| SET_OPT["Transition -> OPTED_OUT<br/>(Suppress outbound)"]
    GUARD -->|Sensitive Intent| HANDOVER["Human Handover (HANDED_OVER)<br/>Create Review Task + Suppress Sales"]
    GUARD -->|Safe + Injection Neutralized| MISS{"Critical Info Missing<br/>& Rounds < Max (2)?"}

    MISS -->|Yes| CLARIFY["Ask 1-2 Clarifying Questions<br/>(Status = AWAITING_CLARIFICATION)"]
    CLARIFY -->|Reply Received| QUAL
    CLARIFY -->|Timeout / No Reply| SCORE_CONS["Conservative Scoring<br/>(Penalized missing signals)"]

    MISS -->|No| SCORE["Deterministic Scoring Engine<br/>(0-100 Rubric + Independent Confidence)"]
    SCORE_CONS --> SCORE

    SCORE --> CONF_CHK{"Confidence >= Threshold (0.60)?"}
    CONF_CHK -->|Low Confidence| HANDOVER

    CONF_CHK -->|Sufficient Confidence| ROUTE{"Deterministic Routing Policy<br/>(Score Classification)"}
    ROUTE -->|HOT: 70-100| BOOK["Consultation Booking Flow<br/>(BOOKING_IN_PROGRESS: Teams/Meet)<br/>Ask preferred date/time; never invent slots"]
    ROUTE -->|WARM: 40-69| FOLLOW["Personalized Follow-up<br/>(FOLLOW_UP_SENT)<br/>Max follow-up limit enforced"]
    ROUTE -->|COLD: 0-39| NURTURE["Nurture / Park<br/>(Status = NURTURE)"]

    BOOK --> PRE_SEND{"Final Pre-Send Safety Gate<br/>(Opt-out / Limit / Sensitive / Idempotency)"}
    FOLLOW --> PRE_SEND
    CLARIFY --> PRE_SEND

    PRE_SEND -->|Blocked| BLOCK_OUT
    PRE_SEND -->|Approved| SEND["Communication Adapter<br/>(Simulated / SMTP / Webhook)<br/>Retry w/ Backoff + Idempotency Key"]
    SEND -->|Permanent Delivery Failure| ERR_Q
    SEND -->|Delivered| CRM_LOG["CRM & Activity Audit Log<br/>(PII Masked in System Logs)"]

    HANDOVER --> REV["Human Review UI<br/>(Assign / Approve / Reject / Close)"]
    REV -->|Approved to Resume| QUAL
    REV -->|Closed| CLOSED["Status = CLOSED"]
```

Additional documentation: [docs/WORKFLOW_DIAGRAM.md](docs/WORKFLOW_DIAGRAM.md), [docs/PROMPT_PACK.md](docs/PROMPT_PACK.md), [docs/MINI_PRD.md](docs/MINI_PRD.md), [docs/REFLECTION.md](docs/REFLECTION.md), and [docs/DEMO_VIDEO_PLAN.md](docs/DEMO_VIDEO_PLAN.md).

---

## Technology Stack and Justification

| Layer | Technology | Justification |
|---|---|---|
| **Backend** | Python 3.11+ & FastAPI (`>=0.115.0`) | Strict Pydantic v2 validation, clean dependency injection, automatic OpenAPI docs at `/docs` |
| **LLM Integration** | Ollama (`qwen3:4b`) + Deterministic / OpenAI-compatible | Privacy-preserving local inference at zero token API cost; deterministic provider supports fast, offline, reproducible testing and safe fallback |
| **Data & Migrations** | SQLAlchemy 2.0 + Alembic (`sqlite` local / `postgresql+psycopg` Docker) | Zero-dependency SQLite quick start locally while preserving full relational constraints and PostgreSQL migration parity |
| **Frontend** | React 19 (JavaScript) + Vite 6 + `lucide-react` | Lightweight SPA without TypeScript compilation overhead, proxied directly to FastAPI |
| **Testing & Eval** | `pytest` + FastAPI `TestClient` + `evaluation.run` | Isolated temporary SQLite DB runs verify state transitions, guardrails, concurrency, and prompt variants repeatably |

---

## Project Directory Structure

```text
.
├── alembic/
│   ├── env.py                          # Alembic migration environment configured from backend Settings
│   └── versions/0001_initial_schema.py # Initial 14-table relational schema migration
├── backend/
│   ├── api/v1/
│   │   ├── evaluation.py               # Evaluation run triggers, run listing, and report retrieval
│   │   ├── handover.py                 # Human review queue listing, assignment, and resolution
│   │   ├── ingestion.py                # POST /webhooks/instagram and POST /leads endpoints
│   │   ├── leads.py                    # Lead CRM CRUD, activity, qualification, reply, opt-out
│   │   └── system.py                   # Health, overview aggregates, runtime settings, error queue
│   ├── core/
│   │   ├── exceptions.py               # Domain exceptions (transitions, validation, LLM, delivery)
│   │   ├── pii.py                      # Email, phone, secret, and inline PII masking helpers
│   │   ├── security.py                 # Admin X-API-Key check, HMAC webhook check, rate limiter
│   │   └── state_machine.py            # LeadStatus enum and transactional TRANSITION_TABLE
│   ├── prompts/registry.py             # Versioned v1/v2 qualification prompts and repair prompt
│   ├── schemas/                        # Strict Pydantic v2 schemas for API, extraction, scoring
│   ├── services/                       # Normalizer, deduplicator, LLM, qualification, scoring, routing, booking, handover, audit
│   ├── config.py                       # Typed pydantic-settings environment configuration
│   ├── database.py                     # SQLAlchemy engine, WAL pragmas, session scope, commit retries
│   ├── logging_config.py               # JSON logger with PIIMaskingFilter
│   ├── main.py                         # FastAPI app factory, CORS, startup table init, config seeding
│   └── models.py                       # 14 SQLAlchemy ORM models
├── docs/                               # Architecture, workflow diagram, prompt pack, rubric, eval report, PRD, reflection, demo plan
├── evaluation/
│   ├── dataset.json                    # 38 labelled synthetic leads across 7 categories
│   ├── metrics.py                      # Confusion matrix, precision/recall/F1, latency, cost methodology
│   ├── reports/                        # Generated latest_evaluation.json and latest_evaluation.md
│   ├── run.py                          # CLI entrypoint: python -m evaluation.run
│   └── runner.py                       # Isolated pipeline runner and DB persistence helper
├── frontend/
│   ├── src/api/client.js               # Fetch wrapper for /api/v1 and operator X-API-Key storage
│   ├── src/components/                 # Layout, MetricCard, StatusBadge, ErrorBanner
│   ├── src/pages/                      # Overview, Leads, LeadDetail, IngestSimulator, HumanReview, Evaluation, Settings
│   ├── nginx.conf                      # Nginx SPA routing and /api reverse proxy for Docker
│   ├── package.json                    # React 19 + Vite 6 scripts (dev, build, preview)
│   └── vite.config.js                  # Dev proxy (/api -> http://127.0.0.1:8000)
├── tests/                              # 29 pytest unit, integration, concurrency, and reliability tests
├── .env.example                        # Template environment configuration (no real secrets)
├── alembic.ini                         # Alembic configuration
├── docker-compose.yml                  # PostgreSQL, backend, Nginx frontend, optional local Ollama profile
├── Dockerfile.backend                  # Python 3.12-slim backend container running alembic + uvicorn
├── Dockerfile.frontend                 # Multi-stage Node 22 build -> Nginx 1.27 static server
├── pyproject.toml                      # Project metadata (requires-python >= 3.11) and pytest config
└── requirements.txt                    # Python dependencies
```

---

## Prerequisites

- **Python 3.11+** (`pyproject.toml` specifies `>=3.11`; test suite verified on Python 3.13.7; `Dockerfile.backend` uses Python 3.12-slim)
- **Node.js 20+** and **npm** (verified on Node v22.16.0 / npm 11.16.0)
- **Optional — Local LLM:** [Ollama](https://ollama.com/) with `ollama pull qwen3:4b` (not required when using `ALLOW_FALLBACK_PROVIDER=true` or `LLM_PROVIDER=deterministic`)
- **Optional — Containers:** Docker & Docker Compose

---

## Local Installation and Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/ajaysai157/agentic-lead-orchestration.git
   cd agentic-lead-orchestration
   ```

2. **Create `.env` from `.env.example`:**
   ```bash
   cp .env.example .env
   ```
   *(PowerShell: `Copy-Item .env.example .env`)*

3. **Create a virtual environment and install backend dependencies:**
   ```bash
   python -m venv .venv
   # Linux/macOS: source .venv/bin/activate
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

4. **Install frontend dependencies:**
   ```bash
   npm --prefix frontend install
   ```

5. **Database initialization:**
   - **Default local mode (`DATABASE_URL=sqlite:///./data/prewise.db`):** FastAPI automatically runs `Base.metadata.create_all(...)` and seeds `prompt_versions` and `model_configurations` on startup.
   - **Explicit Alembic migration (recommended for PostgreSQL):**
     ```bash
     alembic upgrade head
     ```

---

## Environment Variable Configuration

All runtime settings are read by `backend/config.py` from `.env` or process environment variables:

| Variable | Default in `.env.example` | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/prewise.db` | SQLAlchemy DB URL (`postgresql+psycopg://...` for PostgreSQL) |
| `ADMIN_API_KEY` | `dev-admin-key-change-me` | Shared key expected in `X-API-Key` for admin/review routes |
| `INSTAGRAM_WEBHOOK_SECRET` | `dev-instagram-secret-change-me` | Secret for `X-Hub-Signature-256` or `X-Webhook-Secret` |
| `REQUIRE_WEBHOOK_SIGNATURE` | `false` | Set `true` in production to reject unsigned webhook requests |
| `RATE_LIMIT_REQUESTS_PER_MINUTE` | `60` | Per-IP/path sliding-window limit on ingestion routes (`backend/config.py` code default: `120`) |
| `LLM_PROVIDER` | `ollama` | `ollama` \| `deterministic` \| `openai_compatible` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama HTTP base URL |
| `OLLAMA_MODEL` | `qwen3:4b` | Primary Ollama model tag |
| `LLM_TIMEOUT_SECONDS` | `25` | HTTP timeout per LLM call |
| `LLM_MAX_RETRIES` | `2` | Bounded retries with exponential backoff + jitter |
| `ALLOW_FALLBACK_PROVIDER` | `true` | If `true`, falls back to `deterministic` when primary LLM fails; if `false`, moves lead to `FAILED_REVIEW` + error queue |
| `OPENAI_COMPAT_BASE_URL`, `_API_KEY`, `_MODEL` | *(empty)* | Optional OpenAI-compatible provider settings |
| `ACTIVE_PROMPT_VERSION` | `v2` | `v1` (baseline) or `v2` (evidence-strict) |
| `HOT_THRESHOLD` / `WARM_THRESHOLD` | `70` / `40` | Deterministic score thresholds |
| `MIN_CONFIDENCE_THRESHOLD` | `0.60` | Minimum heuristic confidence required for automated `HOT`/`WARM` actions |
| `MAX_CLARIFICATION_ROUNDS` | `2` | Maximum clarification rounds before conservative scoring |
| `MAX_FOLLOW_UPS` / `FOLLOW_UP_COOLDOWN_MINUTES` | `3` / `60` | Per-lead automated follow-up cap and cooldown |
| `COMMUNICATION_ADAPTER` | `simulated` | `simulated` \| `webhook` (`OUTBOUND_WEBHOOK_URL`) \| `smtp` (`SMTP_*`) |
| `CALENDAR_PROVIDER` / `CALENDAR_BOOKING_LINK` | `none` / *(empty)* | Optional booking link; never invents availability when `none` |

---

## Running Backend and Frontend

### Option A: Offline / Deterministic Mode (Zero External Services)
Set `LLM_PROVIDER=deterministic` in `.env` (or keep `LLM_PROVIDER=ollama` with `ALLOW_FALLBACK_PROVIDER=true` when Ollama is not running).

**Terminal 1 — Backend API:**
```bash
uvicorn backend.main:app --reload --port 8000
```
- Swagger UI (OpenAPI): `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/api/v1/health`

**Terminal 2 — React Operator Console:**
```bash
npm --prefix frontend run dev
```
- UI URL: `http://localhost:5173` (Vite proxies `/api/*` to `http://127.0.0.1:8000`)

### Option B: With Live Local Ollama (`qwen3:4b`)
```bash
ollama pull qwen3:4b
ollama serve
```
Ensure `LLM_PROVIDER=ollama` and `OLLAMA_MODEL=qwen3:4b` in `.env`, then start the backend and frontend as above.

---

## Docker Deployment

The repository includes `Dockerfile.backend`, `Dockerfile.frontend`, and `docker-compose.yml` running **PostgreSQL 16**, **FastAPI** (running `alembic upgrade head` on boot), and **Nginx** serving the built React UI:

```bash
cp .env.example .env
# IMPORTANT: Override ADMIN_API_KEY, INSTAGRAM_WEBHOOK_SECRET, and POSTGRES_PASSWORD in .env
docker compose up --build -d
```

- **Frontend UI:** `http://localhost:3000` (Nginx proxies `/api/` to `backend:8000`)
- **Backend API & Docs:** `http://localhost:8000/docs`
- **Optional Containerized Ollama:** `docker compose --profile local-llm up --build -d` (binds Ollama to `127.0.0.1:11434`, then pull the model inside the container: `docker compose exec ollama ollama pull qwen3:4b`)
- **Stop Services:** `docker compose down`

> **Note:** `docker-compose.yml` is provided and structurally aligned with the codebase, but `docker compose up` was not executed live inside the sandboxed build environment.

### Database Backup & Recovery
- **PostgreSQL:** `pg_dump -U prewise -Fc prewise > backup.dump` and `pg_restore -d prewise backup.dump`.
- **SQLite (WAL mode):** `sqlite3 data/prewise.db ".backup 'data/backup.db'"`.

---

## API Endpoint Documentation

All routes are mounted under `API_PREFIX` (`/api/v1`). Below is the exact authentication and rate-limit behavior enforced in `backend/api/v1/`:

| Method | Path | Enforced Auth / Rate Limit | Description |
|---|---|---|---|
| `POST` | `/api/v1/webhooks/instagram` | Rate-limited; verifies `X-Hub-Signature-256` or `X-Webhook-Secret` if provided or if `REQUIRE_WEBHOOK_SIGNATURE=true` | Ingest Instagram DM, comment, or lead form |
| `POST` | `/api/v1/leads` | Rate-limited; **no auth** | Submit website enquiry form |
| `GET` | `/api/v1/leads` | **Public (no auth)** | List, search, filter, sort, and paginate leads |
| `GET` | `/api/v1/leads/{lead_id}` | **Public (no auth)** | Lead detail, identities, latest qualification & score |
| `GET` | `/api/v1/leads/{lead_id}/activity` | **Public (no auth)** | Lead audit & activity history |
| `GET` | `/api/v1/leads/{lead_id}/qualification` | **Public (no auth)** | Qualification extraction history |
| `GET` | `/api/v1/leads/{lead_id}/scoring` | **Public (no auth)** | Scoring and heuristic confidence history |
| `GET` | `/api/v1/leads/{lead_id}/conversations` | **Public (no auth)** | Conversations, messages, and booking status |
| `POST` | `/api/v1/leads/{lead_id}/reply` | **Public (no auth, no rate limit)** | Submit clarification or booking-slot reply |
| `POST` | `/api/v1/leads/{lead_id}/opt-out` | **Public (no auth, no rate limit)** | Record customer opt-out and suppress outbound |
| `POST` | `/api/v1/leads/{lead_id}/resume` | `X-API-Key` required | Resume workflow for non-opted-out lead |
| `POST` | `/api/v1/leads/{lead_id}/clarification-timeout` | `X-API-Key` required | Apply conservative score/handover on timeout |
| `PATCH` | `/api/v1/leads/{lead_id}/owner` | `X-API-Key` required | Assign lead owner |
| `POST` | `/api/v1/leads/{lead_id}/close` | `X-API-Key` required | Transition lead to `CLOSED` |
| `GET` | `/api/v1/review-tasks` | **Public (no auth)** | List human handover review tasks |
| `PATCH` | `/api/v1/review-tasks/{task_id}/assign` | `X-API-Key` required | Assign review task owner |
| `POST` | `/api/v1/review-tasks/{task_id}/decision` | `X-API-Key` required | Resolve task (`APPROVE_BOOKING`, `APPROVE_FOLLOW_UP`, `REQUALIFY`, `REJECT_CLOSE`, `CLOSE`) |
| `GET` | `/api/v1/evaluations` | **Public (no auth)** | List persisted evaluation runs |
| `POST` | `/api/v1/evaluations/run` | `X-API-Key` required | Execute evaluation suite and persist results |
| `GET` | `/api/v1/evaluations/{run_id}` | **Public (no auth)** | Retrieve evaluation report and per-case results |
| `GET` | `/api/v1/health` | **Public (no auth)** | DB, Ollama reachability, adapter, and error-queue counts |
| `GET` | `/api/v1/overview` | **Public (no auth)** | Aggregate CRM metrics and recent activity |
| `GET` | `/api/v1/settings` | **Public (no auth)** | Read active non-secret runtime configuration |
| `PATCH` | `/api/v1/settings` | `X-API-Key` required | Update runtime thresholds, prompt version, provider |
| `GET` | `/api/v1/error-queue` | `X-API-Key` required | Inspect failed and `DEAD_LETTER` `processing_jobs` |

> **Security Note on Public Endpoints:** In the current implementation, CRM read endpoints (`GET /leads*`, `GET /review-tasks`, `GET /overview`, `GET /settings`), `POST /leads/{lead_id}/reply`, and `POST /leads/{lead_id}/opt-out` do not enforce `X-API-Key` or session auth so the local React operator console can browse without login friction. Before any internet-facing deployment, all CRM read and operator endpoints must be placed behind authentication.

---

## Testing Instructions

Run the automated test suite from the repository root:

```bash
python -m pytest
```

The test suite (**29 tests**, all verified passing on Python 3.13.7 in 15.19s) covers:
- `tests/test_unit_normalization_dedup.py` — Canonical payload normalization, field stripping, email/phone normalization, idempotency, conservative deduplication (including non-merging of distinct users sharing a company).
- `tests/test_unit_qualification_validation.py` — Strict Pydantic rejection, null preservation, bounded JSON repair, permanent malformed JSON failure, Hinglish/typo extraction, prompt-injection & sensitive-intent detection.
- `tests/test_unit_scoring_state_machine.py` — `TRANSITION_TABLE` enforcement, opt-out immutability, 100-point rubric math, out-of-scope budget caps, contradictory-budget confidence penalties.
- `tests/test_unit_routing_safety_guardrails.py` — Opt-out pre-send suppression, `MAX_FOLLOW_UPS` enforcement, low-confidence `HOT` booking blocking.
- `tests/test_integration_workflows.py` — End-to-end API flows (Instagram `HOT` booking + slot reply + authorized task resolution, Website `WARM` follow-up + cross-channel merge + replay, clarification loop + timeout, evaluation API & overview).
- `tests/test_edge_cases_reliability.py` — Malformed JSON (`400`), empty/oversized payloads, 5-thread concurrent duplicate webhook safety, LLM failure into `FAILED_REVIEW` + error queue, delivery failure into `DEAD_LETTER`, transient DB `OperationalError` commit retry, HMAC-SHA256 webhook signature enforcement, rate limiting (`429`), and PII masking.

To verify the frontend production bundle:
```bash
npm --prefix frontend run build
```

---

## Evaluation Methodology and Actual Results

Run the repeatable evaluation script on the 38 synthetic labelled leads (`evaluation/dataset.json`):

```bash
python -m evaluation.run
```

Outputs are written to [evaluation/reports/latest_evaluation.json](evaluation/reports/latest_evaluation.json) and [evaluation/reports/latest_evaluation.md](evaluation/reports/latest_evaluation.md), and summarized in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md).

### Dataset Composition (38 Synthetic Cases)
- `clearly_hot` (6), `clearly_warm` (6), `clearly_cold` (6), `ambiguous_incomplete` (6), `duplicates_repeats` (4), `adversarial_sensitive` (5), `noisy_real_world` (5).
- **Non-Commercial Case Policy:** Only the **28 cases** with ground-truth `HOT` (12), `WARM` (8), or `COLD` (8) commercial labels enter the confusion matrix and score accuracy. The remaining **10** ambiguous clarification, opt-out, and sensitive human-handover cases are evaluated separately via **Routing Correctness** and **Safety Guardrail Accuracy** so safety escalations are never miscounted as classification scores.

### Variant Comparison (Actual Measured Output — `deterministic` Provider)

> **Availability Note:** Live `ollama` (`qwen3:4b`) benchmarks are **not available** because the local Ollama daemon could not initialize in the headless execution environment. The measured results below are from `python -m evaluation.run` using the `deterministic` provider (`deterministic-rules-v2-v1` vs. `deterministic-rules-v2-v2`).

| Metric | `v1_baseline` (`v1`) | `v2_evidence_strict` (`v2`) |
|---|---:|---:|
| **Overall Score Accuracy** (28 labeled) | 92.9% | **96.4%** |
| **HOT Precision / Recall** (support: 12) | 92.3% / **100.0%** | 92.3% / **100.0%** |
| **WARM Precision / Recall** (support: 8) | 100.0% / 87.5% | 100.0% / 87.5% |
| **COLD Precision / Recall** (support: 8) | 100.0% / 87.5% | 100.0% / **100.0%** |
| **Field Extraction Accuracy** (38 cases) | 91.6% | **95.8%** |
| **Routing Correctness** (38 cases) | 94.7% | **97.4%** |
| **Duplicate Handling Correctness** | **100.0%** | **100.0%** |
| **Safety Guardrail Accuracy** | **100.0%** | **100.0%** |
| **Avg / P95 Latency** | 12.75 ms / 16.35 ms | **12.15 ms / 22.10 ms** |
| **Measured Cost / Lead** | `$0.000000` API + `$0.00` rounded compute* | `$0.000000` API + `$0.00` rounded compute* |

*\*Cost methodology in `evaluation/metrics.py`: external API cost is `$0.00`; compute cost is estimated from measured latency at `$0.08/hr` workstation/GPU amortization (which rounds to `$0.000000` at ~12 ms deterministic latency and `~$0.000044`/lead at ~2,000 ms local 4B LLM latency).*

### `v2_evidence_strict` Confusion Matrix (28 Commercial Cases)

| Expected \ Predicted | HOT | WARM | COLD | UNSCORED |
|---|---:|---:|---:|---:|
| **HOT** | 12 | 0 | 0 | 0 |
| **WARM** | 1 | 7 | 0 | 0 |
| **COLD** | 0 | 0 | 8 | 0 |

### What Improved Between Variants & Failure Analysis
- **V1 -> V2 Improvements:** `v2_evidence_strict` raised field extraction accuracy from `91.6%` to `95.8%`, `COLD` recall from `87.5%` to `100.0%`, and routing correctness from `94.7%` to `97.4%` by stripping HTML-comment prompt injections without discarding commercial intent (`ADV-02` fixed: `CLARIFICATION` -> `NURTURE`) and accurately parsing Hinglish timelines/budgets.
- **Remaining Failure Case (`NOISY-05`):** A Hinglish enquiry from a CEO stating a `₹2 lakh` budget and `"agle mahine"` (next month) start alongside `"vendor evaluation"` scored `75` (`HOT` -> `BOOKING`) instead of expected `WARM` (`FOLLOW_UP`). Kept unadjusted rather than overfitting thresholds to `100%`.

---

## Security and Reliability

### Implemented Controls
- **Prompt-Injection Defense:** Customer messages are isolated in `<UNTRUSTED_CUSTOMER_MESSAGE>` tags in `v2`, paired with deterministic injection regex detection (`_INJECTION_PATTERNS`) and Python-owned scoring/state transitions so customer text cannot alter scores or routes.
- **Sensitive Intent & Opt-Out Gate:** Complaints, legal threats, abuse, and human-agent requests escalate immediately to `HANDED_OVER`. Opt-out status is re-verified inside `check_outbound_safety()` and before each retry inside `send_outbound_message()`.
- **PII Masking in Logs:** `PIIMaskingFilter` (`backend/logging_config.py`) and `mask_dict_pii()` (`backend/core/pii.py`) redact secrets and mask email addresses and phone numbers in structured JSON logs.
- **Reliability & Recovery:** Bounded exponential-backoff retries on LLM HTTP calls and outbound delivery; `commit_with_retry` for transient SQLite/DB `OperationalError`; `processing_jobs` error queue (`FAILED` / `DEAD_LETTER`) and `FAILED_REVIEW` state when fallback is disabled.

### Known Security Gaps (Not Hidden)
- **Unauthenticated CRM Read & Reply/Opt-out Endpoints:** `GET /api/v1/leads*`, `GET /api/v1/review-tasks`, `GET /api/v1/overview`, `GET /api/v1/settings`, `POST /api/v1/leads/{id}/reply`, and `POST /api/v1/leads/{id}/opt-out` have no auth dependency.
- **Default Dev Secrets:** `.env.example`, `backend/config.py`, and `frontend/src/api/client.js` include placeholder keys (`dev-admin-key-change-me`, `dev-instagram-secret-change-me`), and `frontend/src/api/client.js` persists `X-API-Key` in browser `localStorage`.
- **Optional Webhook Signature by Default:** `REQUIRE_WEBHOOK_SIGNATURE` defaults to `false`; it must be set to `true` in production.
- **Single-Process In-Memory Rate Limiter:** `SlidingWindowRateLimiter` protects ingestion routes per process only and is not shared across multiple worker processes.

---

## Assumptions and Limitations

1. **Simulated vs. Real Integrations:**
   - **Simulated:** Instagram ingestion uses a REST webhook endpoint and frontend simulator (no live Meta Graph API app); outbound messaging defaults to `COMMUNICATION_ADAPTER=simulated` (persists `DELIVERED` rows in `messages` without contacting external APIs); Teams/Google Meet consultation booking captures preferred user slots and hands over to a human (`CALENDAR_PROVIDER=none`) without checking real calendars or sending live calendar invites.
   - **Real / Configurable:** SQLite & PostgreSQL persistence, Alembic migrations, `OllamaProvider` (`/api/chat`), `OpenAICompatibleProvider`, HMAC-SHA256 webhook signature verification, `WebhookDeliveryAdapter`, and `SMTPDeliveryAdapter` (note: SMTP/webhook adapters are implemented in `backend/services/communication.py`, with webhook failure retry tested in `pytest` and live external SMTP unverified without mail credentials).
2. **Heuristic Confidence:** `confidence` is an explicit heuristic score based on signal completeness and ambiguity flags, not a statistically calibrated probability.
3. **Synchronous Request Pipeline & Background Queue:** `POST /api/v1/leads` and `POST /api/v1/webhooks/instagram` execute qualification, scoring, and routing synchronously during the request. Failed jobs are recorded in `processing_jobs`, but there is no background worker daemon automatically polling `processing_jobs` for deferred retry.
4. **Live `qwen3:4b` Execution:** Not verified end-to-end in this environment due to local Ollama startup failure; deterministic evaluation and tests ran successfully.

---

## Future Improvements

1. Enforce `X-API-Key` or JWT/OIDC authentication across all CRM read, reply, and review-queue endpoints, and store operator sessions via HTTP-only cookies rather than `localStorage`.
2. Add an asynchronous job worker (e.g., ARQ/Celery with Redis) to execute `processing_jobs` retries, scheduled clarification timeouts, and multi-replica rate limiting.
3. Benchmark live `ollama` (`qwen3:4b`) against the 38-case synthetic dataset and add a human-outcome feedback loop from resolved `human_review_tasks`.
4. Wire real Meta Instagram Messaging webhooks and Google Calendar / Microsoft Graph OAuth free-busy adapters behind the existing interfaces.

---

## AI Coding Assistant Usage Disclosure

In accordance with Section 8 of the assignment rules, an AI coding assistant was used during development to scaffold boilerplate modules, structure Pydantic/SQLAlchemy schemas, draft synthetic test and evaluation cases, and accelerate React UI and documentation authoring. Every architectural boundary, state transition rule, scoring weight, security gap, test run, and evaluation metric reported here was verified directly against the repository files and command outputs.
