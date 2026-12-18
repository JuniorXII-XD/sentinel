"""Log ingestion: external sources with API keys, and per-event source fields.

Revision ID: 0004
Revises: 0003
"""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ingest_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(40), nullable=False, unique=True),
        sa.Column("key_prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime()),
        sa.Column("revoked_at", sa.DateTime()),
    )
    with op.batch_alter_table("security_events") as batch:
        batch.add_column(sa.Column("source", sa.String(40), nullable=True))
        batch.add_column(sa.Column("source_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("external_id", sa.String(100), nullable=True))
        batch.create_foreign_key(
            "fk_security_events_source_id", "ingest_sources", ["source_id"], ["id"]
        )
        batch.create_unique_constraint(
            "uq_event_source_external", ["source_id", "external_id"]
        )
        batch.create_index("ix_security_events_source", ["source"])


def downgrade():
    raise RuntimeError(
        "Forward-only evidence migration; restore a verified backup to roll back."
    )
