"""uploaded-file book-keeping: stored_files and monthly storage operation counters

Revision ID: e5b9d3f7a612
Revises: d2a7c5e1f480
Create Date: 2026-12-09

After upgrading an install that already has uploads, run `flask storage-sync` once so the files
already stored are counted.
"""
from alembic import op
import sqlalchemy as sa

revision = "e5b9d3f7a612"
down_revision = "d2a7c5e1f480"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stored_files",
        sa.Column("key", sa.String(length=255), primary_key=True),
        sa.Column("folder", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("content_type", sa.String(length=120)),
        sa.Column("original_name", sa.String(length=255)),
        sa.Column("uploaded_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_stored_files_folder", "stored_files", ["folder"])
    op.create_table(
        "storage_months",
        sa.Column("month", sa.String(length=7), primary_key=True),
        sa.Column("writes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reads", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deletes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("refused", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ops_warned", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_table("storage_months")
    op.drop_index("ix_stored_files_folder", table_name="stored_files")
    op.drop_table("stored_files")
