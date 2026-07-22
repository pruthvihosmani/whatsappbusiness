"""Degree-verification request workflow.

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "verification_requests",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("idempotency_key_hash", sa.String(64), nullable=False),
        sa.Column("contact_wa_id", sa.String(32), nullable=False),
        sa.Column("state", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=True),
        sa.Column("registration_number", sa.String(64), nullable=True),
        sa.Column("course", sa.String(100), nullable=True),
        sa.Column("passing_year", sa.Integer(), nullable=True),
        sa.Column("college_name", sa.String(256), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('collecting_details', 'awaiting_degree_certificate')",
            name="ck_verification_requests_state",
        ),
        sa.CheckConstraint(
            "(state = 'collecting_details' AND confirmed_at IS NULL) OR "
            "(state = 'awaiting_degree_certificate' "
            "AND full_name IS NOT NULL AND btrim(full_name) <> '' "
            "AND registration_number IS NOT NULL AND btrim(registration_number) <> '' "
            "AND course IS NOT NULL AND btrim(course) <> '' "
            "AND passing_year IS NOT NULL "
            "AND college_name IS NOT NULL AND btrim(college_name) <> '' "
            "AND confirmed_at IS NOT NULL)",
            name="ck_verification_requests_state_details",
        ),
        sa.CheckConstraint(
            "contact_wa_id ~ '^[1-9][0-9]{6,14}$'",
            name="ck_verification_requests_contact_wa_id",
        ),
        sa.CheckConstraint(
            "passing_year IS NULL OR passing_year BETWEEN 1950 AND 9999",
            name="ck_verification_requests_passing_year",
        ),
        sa.CheckConstraint("version >= 1", name="ck_verification_requests_version"),
        sa.UniqueConstraint("request_id", name="uq_verification_requests_request_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "idempotency_key_hash",
            name="uq_verification_requests_tenant_idempotency",
        ),
    )
    op.create_index("ix_verification_requests_tenant_id", "verification_requests", ["tenant_id"])
    op.create_index(
        "ix_verification_requests_tenant_state",
        "verification_requests",
        ["tenant_id", "state"],
    )
    op.create_index(
        "ix_verification_requests_tenant_contact",
        "verification_requests",
        ["tenant_id", "contact_wa_id"],
    )
    op.create_table(
        "verification_audit_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("state", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("correlation_id", sa.String(128), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('verification_request_created', "
            "'verification_details_updated', 'verification_details_confirmed')",
            name="ck_verification_audit_events_type",
        ),
        sa.CheckConstraint(
            "state IN ('collecting_details', 'awaiting_degree_certificate')",
            name="ck_verification_audit_events_state",
        ),
        sa.CheckConstraint("version >= 1", name="ck_verification_audit_events_version"),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["verification_requests.request_id"],
            name="fk_verification_audit_events_request_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("event_id", name="uq_verification_audit_events_event_id"),
    )
    op.create_index(
        "ix_verification_audit_events_tenant_id",
        "verification_audit_events",
        ["tenant_id"],
    )
    op.create_index(
        "ix_verification_audit_events_tenant_request",
        "verification_audit_events",
        ["tenant_id", "request_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_table("verification_audit_events")
    op.drop_table("verification_requests")
