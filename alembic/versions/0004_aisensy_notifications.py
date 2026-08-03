"""AiSensy signed-webhook notification deduplication.

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "aisensy_notifications",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("notification_id", sa.String(128), nullable=False),
        sa.Column("provider_created_at", sa.String(32), nullable=False),
        sa.Column("topic", sa.String(128), nullable=False),
        sa.Column("api_version", sa.String(64), nullable=True),
        sa.Column("project_id", sa.String(128), nullable=False),
        sa.Column("app_id", sa.String(128), nullable=True),
        sa.Column("webhook_id", sa.String(128), nullable=True),
        sa.Column("delivery_attempt", sa.Integer(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("first_webhook_event_id", sa.BigInteger(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "delivery_attempt >= 1", name="ck_aisensy_notifications_delivery_attempt"
        ),
        sa.ForeignKeyConstraint(
            ["first_webhook_event_id"],
            ["webhook_events.id"],
            name="fk_aisensy_notifications_first_webhook_event_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_aisensy_notifications_tenant_id", "aisensy_notifications", ["tenant_id"]
    )
    op.create_index(
        "uq_aisensy_notifications_tenant_notification",
        "aisensy_notifications",
        ["tenant_id", "notification_id"],
        unique=True,
    )
    op.create_index(
        "ix_aisensy_notifications_tenant_topic",
        "aisensy_notifications",
        ["tenant_id", "topic"],
    )


def downgrade() -> None:
    op.drop_table("aisensy_notifications")
