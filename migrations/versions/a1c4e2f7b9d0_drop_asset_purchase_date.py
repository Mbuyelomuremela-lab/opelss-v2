"""Drop assets.purchase_date: the app records the date an asset was loaded (created_at) instead.

Revision ID: a1c4e2f7b9d0
Revises: 496e3860f2d1
Create Date: 2026-12-09

"""
from alembic import op
import sqlalchemy as sa


revision = 'a1c4e2f7b9d0'
down_revision = '496e3860f2d1'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.drop_column('purchase_date')


def downgrade():
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('purchase_date', sa.Date(), nullable=True))
