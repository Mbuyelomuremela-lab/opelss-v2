"""micro-teaching slots: delivery mode (physical / online on Microsoft Teams) and meeting link

Revision ID: d2a7c5e1f480
Revises: c4f8a2e6d913
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

revision = "d2a7c5e1f480"
down_revision = "c4f8a2e6d913"
branch_labels = None
depends_on = None


def upgrade():
    # existing slots were all held at a venue
    op.add_column("mt_slots", sa.Column("mode", sa.String(length=20), nullable=False, server_default="physical"))
    op.add_column("mt_slots", sa.Column("meeting_link", sa.String(length=500), nullable=True))


def downgrade():
    op.drop_column("mt_slots", "meeting_link")
    op.drop_column("mt_slots", "mode")
