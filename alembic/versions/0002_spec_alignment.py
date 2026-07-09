"""Phase-1 spec alignment: signature_ok, window_expires_at, media, retention, FTS.

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "webhook_events",
        sa.Column("signature_ok", sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    # window_expires_at replaces last_customer_message_at (backfill = +24h)
    op.add_column(
        "conversations",
        sa.Column("window_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE conversations SET window_expires_at = "
        "last_customer_message_at + interval '24 hours' "
        "WHERE last_customer_message_at IS NOT NULL"
    )
    op.drop_column("conversations", "last_customer_message_at")
    op.add_column(
        "conversations",
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
    )

    op.create_table(
        "media_assets",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("wamid", sa.String(255), nullable=False),
        sa.Column("media_id", sa.String(128), nullable=False),
        sa.Column("mime_type", sa.String(128), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column("storage_path", sa.String(512), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.String(1024), nullable=True),
        sa.Column(
            "webhook_event_id",
            sa.BigInteger(),
            sa.ForeignKey("webhook_events.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("wamid", name="uq_media_assets_wamid"),
    )
    op.create_index("ix_media_assets_tenant_id", "media_assets", ["tenant_id"])

    op.create_table(
        "retention_runs",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("ran_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("messages_purged", sa.BigInteger(), nullable=False),
        sa.Column("statuses_purged", sa.BigInteger(), nullable=False),
        sa.Column("media_purged", sa.BigInteger(), nullable=False),
        sa.Column("raw_events_purged", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_retention_runs_tenant_id", "retention_runs", ["tenant_id"])

    # full-text search over message bodies (expression index; no stored column)
    op.execute(
        "CREATE INDEX ix_messages_body_fts ON messages "
        "USING GIN (to_tsvector('english', coalesce(body, '')))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_messages_body_fts")
    op.drop_table("retention_runs")
    op.drop_table("media_assets")
    op.add_column(
        "conversations",
        sa.Column("last_customer_message_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE conversations SET last_customer_message_at = "
        "window_expires_at - interval '24 hours' WHERE window_expires_at IS NOT NULL"
    )
    op.drop_column("conversations", "status")
    op.drop_column("conversations", "window_expires_at")
    op.drop_column("webhook_events", "signature_ok")
