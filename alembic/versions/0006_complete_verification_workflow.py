"""Complete identity, email, payment, submission, and status workflow.

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


REQUEST_STATES = (
    "'collecting_details', 'awaiting_degree_certificate', "
    "'awaiting_identity_verification', 'awaiting_email_verification', "
    "'awaiting_payment_proof', 'awaiting_review_confirmation', "
    "'submitted', 'under_review', 'clarification_required', "
    "'verified_successfully'"
)

AUDIT_EVENTS = (
    "'verification_request_created', 'verification_details_updated', "
    "'verification_details_confirmed', 'verification_document_attached', "
    "'verification_identity_started', 'verification_identity_verified', "
    "'verification_email_challenge_sent', 'verification_email_verified', "
    "'verification_payment_proof_attached', 'verification_submitted', "
    "'verification_status_changed', "
    "'verification_clarification_document_attached'"
)


def _drop_request_checks() -> None:
    for name in (
        "ck_verification_requests_state",
        "ck_verification_requests_state_details",
    ):
        op.drop_constraint(name, "verification_requests", type_="check")


def _drop_audit_checks() -> None:
    op.drop_constraint(
        "ck_verification_audit_events_type",
        "verification_audit_events",
        type_="check",
    )
    op.drop_constraint(
        "ck_verification_audit_events_state",
        "verification_audit_events",
        type_="check",
    )


def upgrade() -> None:
    _drop_request_checks()
    op.add_column(
        "verification_requests", sa.Column("identity_provider", sa.String(32))
    )
    op.add_column(
        "verification_requests", sa.Column("identity_subject_hash", sa.String(64))
    )
    op.add_column(
        "verification_requests",
        sa.Column("identity_verified_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "verification_requests", sa.Column("verified_email", sa.String(320))
    )
    op.add_column(
        "verification_requests",
        sa.Column("email_verified_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "verification_requests", sa.Column("reference_number", sa.String(32))
    )
    op.add_column(
        "verification_requests",
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "verification_requests", sa.Column("clarification_reason", sa.String(64))
    )
    op.create_unique_constraint(
        "uq_verification_requests_reference_number",
        "verification_requests",
        ["reference_number"],
    )
    op.create_check_constraint(
        "ck_verification_requests_state",
        "verification_requests",
        f"state IN ({REQUEST_STATES})",
    )
    op.create_check_constraint(
        "ck_verification_requests_state_details",
        "verification_requests",
        "(state = 'collecting_details' AND confirmed_at IS NULL) OR "
        "(state <> 'collecting_details' "
        "AND full_name IS NOT NULL AND btrim(full_name) <> '' "
        "AND registration_number IS NOT NULL AND btrim(registration_number) <> '' "
        "AND course IS NOT NULL AND btrim(course) <> '' "
        "AND passing_year IS NOT NULL "
        "AND college_name IS NOT NULL AND btrim(college_name) <> '' "
        "AND confirmed_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_verification_requests_identity_progress",
        "verification_requests",
        "state NOT IN ('awaiting_email_verification', 'awaiting_payment_proof', "
        "'awaiting_review_confirmation', 'submitted', 'under_review', "
        "'clarification_required', 'verified_successfully') OR "
        "(identity_provider = 'digilocker' "
        "AND identity_subject_hash IS NOT NULL "
        "AND length(identity_subject_hash) = 64 "
        "AND identity_verified_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_verification_requests_email_progress",
        "verification_requests",
        "state NOT IN ('awaiting_payment_proof', 'awaiting_review_confirmation', "
        "'submitted', 'under_review', 'clarification_required', "
        "'verified_successfully') OR "
        "(verified_email IS NOT NULL AND btrim(verified_email) <> '' "
        "AND email_verified_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_verification_requests_submission_progress",
        "verification_requests",
        "state NOT IN ('submitted', 'under_review', 'clarification_required', "
        "'verified_successfully') OR "
        "(reference_number IS NOT NULL AND btrim(reference_number) <> '' "
        "AND submitted_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_verification_requests_clarification_reason",
        "verification_requests",
        "state <> 'clarification_required' OR "
        "clarification_reason IN ('document_unreadable', 'document_mismatch', "
        "'additional_document_required', 'payment_unverified')",
    )

    _drop_audit_checks()
    op.create_check_constraint(
        "ck_verification_audit_events_type",
        "verification_audit_events",
        f"event_type IN ({AUDIT_EVENTS})",
    )
    op.create_check_constraint(
        "ck_verification_audit_events_state",
        "verification_audit_events",
        f"state IN ({REQUEST_STATES})",
    )

    op.drop_constraint(
        "ck_verification_documents_type", "verification_documents", type_="check"
    )
    op.drop_constraint(
        "uq_verification_documents_request_type",
        "verification_documents",
        type_="unique",
    )
    op.add_column(
        "verification_documents",
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "verification_documents",
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
    )
    op.alter_column("verification_documents", "revision", server_default=None)
    op.create_check_constraint(
        "ck_verification_documents_type",
        "verification_documents",
        "document_type IN ('degree_certificate', 'payment_proof')",
    )
    op.create_check_constraint(
        "ck_verification_documents_revision",
        "verification_documents",
        "revision >= 1",
    )
    op.create_unique_constraint(
        "uq_verification_documents_request_type_revision",
        "verification_documents",
        ["request_id", "document_type", "revision"],
    )
    op.create_index(
        "uq_verification_documents_current_request_type",
        "verification_documents",
        ["request_id", "document_type"],
        unique=True,
        postgresql_where=sa.text("superseded_at IS NULL"),
    )

    op.create_table(
        "verification_identity_sessions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("code_verifier", sa.String(128)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "provider IN ('digilocker')",
            name="ck_verification_identity_sessions_provider",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["verification_requests.request_id"],
            name="fk_verification_identity_sessions_request_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "session_id", name="uq_verification_identity_sessions_session_id"
        ),
        sa.UniqueConstraint(
            "state_hash", name="uq_verification_identity_sessions_state_hash"
        ),
    )
    op.create_index(
        "ix_verification_identity_sessions_tenant_id",
        "verification_identity_sessions",
        ["tenant_id"],
    )
    op.create_index(
        "ix_verification_identity_sessions_tenant_request",
        "verification_identity_sessions",
        ["tenant_id", "request_id", "created_at"],
    )

    op.create_table(
        "verification_email_challenges",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("challenge_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "attempts >= 0", name="ck_verification_email_attempts"
        ),
        sa.CheckConstraint(
            "max_attempts > 0", name="ck_verification_email_max_attempts"
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["verification_requests.request_id"],
            name="fk_verification_email_challenges_request_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "challenge_id", name="uq_verification_email_challenges_challenge_id"
        ),
    )
    op.create_index(
        "ix_verification_email_challenges_tenant_id",
        "verification_email_challenges",
        ["tenant_id"],
    )
    op.create_index(
        "ix_verification_email_challenges_tenant_request",
        "verification_email_challenges",
        ["tenant_id", "request_id", "created_at"],
    )

    op.create_table(
        "verification_status_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("status_event_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("previous_state", sa.String(64), nullable=False),
        sa.Column("current_state", sa.String(64), nullable=False),
        sa.Column("reason_code", sa.String(64)),
        sa.Column("correlation_id", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "previous_state IN ('submitted', 'under_review', "
            "'clarification_required', 'verified_successfully')",
            name="ck_verification_status_events_previous",
        ),
        sa.CheckConstraint(
            "current_state IN ('submitted', 'under_review', "
            "'clarification_required', 'verified_successfully')",
            name="ck_verification_status_events_current",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR reason_code IN ('document_unreadable', "
            "'document_mismatch', 'additional_document_required', "
            "'payment_unverified', 'document_reuploaded')",
            name="ck_verification_status_events_reason",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["verification_requests.request_id"],
            name="fk_verification_status_events_request_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "status_event_id", name="uq_verification_status_events_event_id"
        ),
    )
    op.create_index(
        "ix_verification_status_events_tenant_id",
        "verification_status_events",
        ["tenant_id"],
    )
    op.create_index(
        "ix_verification_status_events_tenant_request",
        "verification_status_events",
        ["tenant_id", "request_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("verification_status_events")
    op.drop_table("verification_email_challenges")
    op.drop_table("verification_identity_sessions")

    op.execute("DELETE FROM verification_documents WHERE document_type = 'payment_proof'")
    op.execute("DELETE FROM verification_documents WHERE revision > 1")
    op.execute("UPDATE verification_documents SET superseded_at = NULL")
    op.drop_index(
        "uq_verification_documents_current_request_type",
        table_name="verification_documents",
    )
    op.drop_constraint(
        "uq_verification_documents_request_type_revision",
        "verification_documents",
        type_="unique",
    )
    op.drop_constraint(
        "ck_verification_documents_revision",
        "verification_documents",
        type_="check",
    )
    op.drop_constraint(
        "ck_verification_documents_type", "verification_documents", type_="check"
    )
    op.drop_column("verification_documents", "superseded_at")
    op.drop_column("verification_documents", "revision")
    op.create_unique_constraint(
        "uq_verification_documents_request_type",
        "verification_documents",
        ["request_id", "document_type"],
    )
    op.create_check_constraint(
        "ck_verification_documents_type",
        "verification_documents",
        "document_type IN ('degree_certificate')",
    )

    _drop_audit_checks()
    op.execute(
        "DELETE FROM verification_audit_events WHERE event_type IN ("
        "'verification_identity_started', 'verification_identity_verified', "
        "'verification_email_challenge_sent', 'verification_email_verified', "
        "'verification_payment_proof_attached', 'verification_submitted', "
        "'verification_status_changed', "
        "'verification_clarification_document_attached')"
    )
    op.create_check_constraint(
        "ck_verification_audit_events_type",
        "verification_audit_events",
        "event_type IN ('verification_request_created', "
        "'verification_details_updated', 'verification_details_confirmed', "
        "'verification_document_attached')",
    )
    op.create_check_constraint(
        "ck_verification_audit_events_state",
        "verification_audit_events",
        "state IN ('collecting_details', 'awaiting_degree_certificate', "
        "'awaiting_identity_verification')",
    )

    for name in (
        "ck_verification_requests_clarification_reason",
        "ck_verification_requests_submission_progress",
        "ck_verification_requests_email_progress",
        "ck_verification_requests_identity_progress",
        "ck_verification_requests_state_details",
        "ck_verification_requests_state",
    ):
        op.drop_constraint(name, "verification_requests", type_="check")
    op.execute(
        "UPDATE verification_requests SET state = 'awaiting_identity_verification' "
        "WHERE state NOT IN ('collecting_details', 'awaiting_degree_certificate', "
        "'awaiting_identity_verification')"
    )
    op.drop_constraint(
        "uq_verification_requests_reference_number",
        "verification_requests",
        type_="unique",
    )
    for column in (
        "clarification_reason",
        "submitted_at",
        "reference_number",
        "email_verified_at",
        "verified_email",
        "identity_verified_at",
        "identity_subject_hash",
        "identity_provider",
    ):
        op.drop_column("verification_requests", column)
    op.create_check_constraint(
        "ck_verification_requests_state",
        "verification_requests",
        "state IN ('collecting_details', 'awaiting_degree_certificate', "
        "'awaiting_identity_verification')",
    )
    op.create_check_constraint(
        "ck_verification_requests_state_details",
        "verification_requests",
        "(state = 'collecting_details' AND confirmed_at IS NULL) OR "
        "(state IN ('awaiting_degree_certificate', "
        "'awaiting_identity_verification') "
        "AND full_name IS NOT NULL AND btrim(full_name) <> '' "
        "AND registration_number IS NOT NULL AND btrim(registration_number) <> '' "
        "AND course IS NOT NULL AND btrim(course) <> '' "
        "AND passing_year IS NOT NULL "
        "AND college_name IS NOT NULL AND btrim(college_name) <> '' "
        "AND confirmed_at IS NOT NULL)",
    )
