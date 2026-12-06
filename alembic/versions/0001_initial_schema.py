"""Initial 14-table Prewise CRM and workflow schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "leads",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("primary_source", sa.String(50), nullable=False, index=True),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("email", sa.String(255), nullable=True, index=True),
        sa.Column("phone", sa.String(40), nullable=True, index=True),
        sa.Column("company", sa.String(200), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("status", sa.String(40), nullable=False, index=True),
        sa.Column("owner", sa.String(120), nullable=True, index=True),
        sa.Column("opted_out", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("opted_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("clarification_rounds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("follow_up_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_contacted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latest_classification", sa.String(20), nullable=True, index=True),
        sa.Column("latest_score", sa.Integer(), nullable=True),
        sa.Column("latest_confidence", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "lead_identities",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("identity_type", sa.String(50), nullable=False),
        sa.Column("identity_value", sa.String(255), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("identity_type", "identity_value", name="uq_identity_type_value"),
    )
    op.create_index("ix_lead_identities_lead_id", "lead_identities", ["lead_id"])

    op.create_table(
        "inbound_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("source", sa.String(50), nullable=False, index=True),
        sa.Column("channel_type", sa.String(50), nullable=False),
        sa.Column("external_event_id", sa.String(200), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.Column("normalized_payload", sa.JSON(), nullable=False),
        sa.Column("processing_status", sa.String(40), nullable=False),
        sa.Column("result_summary", sa.JSON(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("source", "external_event_id", name="uq_inbound_source_event_id"),
    )

    op.create_table(
        "qualifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("inbound_event_id", sa.String(36), sa.ForeignKey("inbound_events.id", ondelete="SET NULL"), nullable=True),
        sa.Column("need", sa.Text(), nullable=True),
        sa.Column("service_category", sa.String(80), nullable=True),
        sa.Column("budget_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("budget_currency", sa.String(10), nullable=True),
        sa.Column("budget_raw", sa.String(120), nullable=True),
        sa.Column("timeline", sa.String(160), nullable=True),
        sa.Column("timeline_urgency", sa.String(40), nullable=True),
        sa.Column("decision_maker_role", sa.String(120), nullable=True),
        sa.Column("is_decision_maker", sa.Boolean(), nullable=True),
        sa.Column("company", sa.String(200), nullable=True),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("extracted_name", sa.String(200), nullable=True),
        sa.Column("extracted_email", sa.String(255), nullable=True),
        sa.Column("extracted_phone", sa.String(40), nullable=True),
        sa.Column("intent", sa.String(60), nullable=False),
        sa.Column("language", sa.String(40), nullable=False),
        sa.Column("missing_information", sa.JSON(), nullable=False),
        sa.Column("completeness_score", sa.Float(), nullable=False),
        sa.Column("ambiguity_flags", sa.JSON(), nullable=False),
        sa.Column("sensitive_flags", sa.JSON(), nullable=False),
        sa.Column("opt_out_requested", sa.Boolean(), nullable=False),
        sa.Column("injection_detected", sa.Boolean(), nullable=False),
        sa.Column("model_provider", sa.String(60), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("repair_attempted", sa.Boolean(), nullable=False),
        sa.Column("raw_model_output", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "scoring_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("qualification_id", sa.String(36), sa.ForeignKey("qualifications.id", ondelete="SET NULL"), nullable=True),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("classification", sa.String(20), nullable=False, index=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("signal_breakdown", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("confidence_type", sa.String(40), nullable=False),
        sa.Column("insufficient_evidence", sa.Boolean(), nullable=False),
        sa.Column("evidence_references", sa.JSON(), nullable=False),
        sa.Column("rubric_version", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "conversations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("channel", sa.String(50), nullable=False),
        sa.Column("external_thread_id", sa.String(200), nullable=True),
        sa.Column("state", sa.String(40), nullable=False),
        sa.Column("pending_questions", sa.JSON(), nullable=False),
        sa.Column("booking_platform", sa.String(40), nullable=True),
        sa.Column("booking_preferred_slot", sa.String(200), nullable=True),
        sa.Column("booking_status", sa.String(40), nullable=True),
        sa.Column("clarification_deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("direction", sa.String(20), nullable=False),
        sa.Column("message_type", sa.String(40), nullable=False),
        sa.Column("channel", sa.String(50), nullable=False),
        sa.Column("template_id", sa.String(80), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("delivery_status", sa.String(30), nullable=False),
        sa.Column("delivery_adapter", sa.String(40), nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("idempotency_key", name="uq_message_idempotency_key"),
    )

    op.create_table(
        "activity_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("event_type", sa.String(60), nullable=False, index=True),
        sa.Column("actor", sa.String(80), nullable=False),
        sa.Column("summary", sa.String(300), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("model_version", sa.String(100), nullable=True),
        sa.Column("prompt_version", sa.String(40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )

    op.create_table(
        "human_review_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("trigger_type", sa.String(60), nullable=False),
        sa.Column("trigger_details", sa.JSON(), nullable=False),
        sa.Column("qualification_summary", sa.JSON(), nullable=False),
        sa.Column("score_snapshot", sa.Integer(), nullable=True),
        sa.Column("confidence_snapshot", sa.Float(), nullable=True),
        sa.Column("recommended_action", sa.String(120), nullable=False),
        sa.Column("assigned_owner", sa.String(120), nullable=True, index=True),
        sa.Column("status", sa.String(30), nullable=False, index=True),
        sa.Column("decision_notes", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.String(120), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_type", sa.String(60), nullable=False, index=True),
        sa.Column("lead_id", sa.String(36), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("inbound_event_id", sa.String(36), sa.ForeignKey("inbound_events.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, index=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("version", sa.String(40), unique=True, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "model_configurations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("config_name", sa.String(80), unique=True, nullable=False),
        sa.Column("provider", sa.String(60), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("temperature", sa.Float(), nullable=False),
        sa.Column("timeout_seconds", sa.Float(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("variant_name", sa.String(80), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("model_provider", sa.String(60), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("dataset_size", sa.Integer(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("report_markdown", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("case_id", sa.String(60), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("expected_label", sa.String(30), nullable=True),
        sa.Column("predicted_label", sa.String(30), nullable=True),
        sa.Column("expected_route", sa.String(40), nullable=False),
        sa.Column("predicted_route", sa.String(40), nullable=False),
        sa.Column("field_accuracy", sa.Float(), nullable=False),
        sa.Column("duplicate_correct", sa.Boolean(), nullable=True),
        sa.Column("safety_correct", sa.Boolean(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    for table in [
        "evaluation_results",
        "evaluation_runs",
        "model_configurations",
        "prompt_versions",
        "processing_jobs",
        "human_review_tasks",
        "activity_logs",
        "messages",
        "conversations",
        "scoring_results",
        "qualifications",
        "inbound_events",
        "lead_identities",
        "leads",
    ]:
        op.drop_table(table)
