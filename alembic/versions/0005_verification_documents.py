"""Degree-certificate persistence and identity-verification transition.

Revision ID: 0005
Revises: 0004
Create Date: 2026-07-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_verification_requests_state", "verification_requests", type_="check"
    )
    op.drop_constraint(
        "ck_verification_requests_state_details",
        "verification_requests",
        type_="check",
    )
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

    op.create_table(
        "verification_documents",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("document_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("document_type", sa.String(64), nullable=False),
        sa.Column("source_provider", sa.String(32), nullable=False),
        sa.Column("source_media_id", sa.String(128), nullable=False),
        sa.Column("mime_type", sa.String(128), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "document_type IN ('degree_certificate')",
            name="ck_verification_documents_type",
        ),
        sa.CheckConstraint(
            "source_provider IN ('aisensy')",
            name="ck_verification_documents_source_provider",
        ),
        sa.CheckConstraint(
            "mime_type IN ('application/pdf', 'image/jpeg', 'image/png')",
            name="ck_verification_documents_mime_type",
        ),
        sa.CheckConstraint(
            "file_size > 0", name="ck_verification_documents_file_size"
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["verification_requests.request_id"],
            name="fk_verification_documents_request_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "document_id", name="uq_verification_documents_document_id"
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "source_provider",
            "source_media_id",
            name="uq_verification_documents_provider_media",
        ),
        sa.UniqueConstraint(
            "request_id",
            "document_type",
            name="uq_verification_documents_request_type",
        ),
    )
    op.create_index(
        "ix_verification_documents_tenant_id",
        "verification_documents",
        ["tenant_id"],
    )
    op.create_index(
        "ix_verification_documents_tenant_request",
        "verification_documents",
        ["tenant_id", "request_id"],
    )


def downgrade() -> None:
    op.drop_table("verification_documents")

    op.execute(
        "DELETE FROM verification_audit_events "
        "WHERE event_type = 'verification_document_attached'"
    )
    op.execute(
        "UPDATE verification_requests "
        "SET state = 'awaiting_degree_certificate', updated_at = CURRENT_TIMESTAMP "
        "WHERE state = 'awaiting_identity_verification'"
    )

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
    op.create_check_constraint(
        "ck_verification_audit_events_type",
        "verification_audit_events",
        "event_type IN ('verification_request_created', "
        "'verification_details_updated', 'verification_details_confirmed')",
    )
    op.create_check_constraint(
        "ck_verification_audit_events_state",
        "verification_audit_events",
        "state IN ('collecting_details', 'awaiting_degree_certificate')",
    )

    op.drop_constraint(
        "ck_verification_requests_state", "verification_requests", type_="check"
    )
    op.drop_constraint(
        "ck_verification_requests_state_details",
        "verification_requests",
        type_="check",
    )
    op.create_check_constraint(
        "ck_verification_requests_state",
        "verification_requests",
        "state IN ('collecting_details', 'awaiting_degree_certificate')",
    )
    op.create_check_constraint(
        "ck_verification_requests_state_details",
        "verification_requests",
        "(state = 'collecting_details' AND confirmed_at IS NULL) OR "
        "(state = 'awaiting_degree_certificate' "
        "AND full_name IS NOT NULL AND btrim(full_name) <> '' "
        "AND registration_number IS NOT NULL AND btrim(registration_number) <> '' "
        "AND course IS NOT NULL AND btrim(course) <> '' "
        "AND passing_year IS NOT NULL "
        "AND college_name IS NOT NULL AND btrim(college_name) <> '' "
        "AND confirmed_at IS NOT NULL)",
    )
