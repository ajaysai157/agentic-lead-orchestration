# Prewise Lead Automation — End-to-End Workflow Diagram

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
