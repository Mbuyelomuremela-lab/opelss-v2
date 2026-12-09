"""password reset codes and app settings (rebooking chances)

Revision ID: b7e3d91c5a24
Revises: a1c4e2f7b9d0
Create Date: 2026-12-09 12:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = "b7e3d91c5a24"
down_revision = "a1c4e2f7b9d0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "password_reset_otps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("code_hash", sa.String(length=255), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False),
        sa.Column("request_ip", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("password_reset_otps", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_password_reset_otps_user_id"), ["user_id"], unique=False)

    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("value", sa.String(length=255), nullable=False),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade():
    op.drop_table("app_settings")
    with op.batch_alter_table("password_reset_otps", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_password_reset_otps_user_id"))
    op.drop_table("password_reset_otps")
