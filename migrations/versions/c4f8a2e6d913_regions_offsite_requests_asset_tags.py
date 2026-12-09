"""regions, off-site work requests, assets without a visible tag

- sites: support hub / e-learning lab / teacher centre become one type ("centre"); the free-text
  region becomes a link to the new regions table (HQ is not under a region); the code column goes.
- offsite_requests: approved periods when a user's location and clock-out time are not checked.
- attendance_records.offsite_request_id: which request a day was worked under.
- assets: tag_number may be empty when the item has no visible UNISA tag (tag_missing).

Revision ID: c4f8a2e6d913
Revises: b7e3d91c5a24
Create Date: 2026-12-09 16:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = "c4f8a2e6d913"
down_revision = "b7e3d91c5a24"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()

    # ---- regions
    op.create_table(
        "regions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    with op.batch_alter_table("sites", schema=None) as batch_op:
        batch_op.add_column(sa.Column("region_id", sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f("ix_sites_region_id"), ["region_id"], unique=False)
        batch_op.create_foreign_key("fk_sites_region_id_regions", "regions", ["region_id"], ["id"], ondelete="SET NULL")

    # carry the old free-text regions over (HQ is not under any region)
    names = conn.execute(sa.text(
        "SELECT DISTINCT trim(region) FROM sites WHERE site_type <> 'hq' AND region IS NOT NULL AND trim(region) <> ''"
    )).scalars().all()
    for name in names:
        conn.execute(sa.text("INSERT INTO regions (name, active, created_at) VALUES (:n, true, now())"), {"n": name[:100]})
    conn.execute(sa.text(
        "UPDATE sites SET region_id = r.id FROM regions r WHERE trim(sites.region) = r.name AND sites.site_type <> 'hq'"
    ))
    conn.execute(sa.text("UPDATE sites SET site_type = 'centre' WHERE site_type IN ('support_hub', 'lab')"))

    with op.batch_alter_table("sites", schema=None) as batch_op:
        batch_op.drop_column("region")
        batch_op.drop_column("code")
        batch_op.alter_column("site_type", server_default=None)

    # ---- off-site work requests
    op.create_table(
        "offsite_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.String(length=20), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(length=30), nullable=False),
        sa.Column("destination", sa.String(length=200), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("attachment", sa.String(length=255), nullable=True),
        sa.Column("attachment_name", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("closed_by_id", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("close_note", sa.Text(), nullable=True),
        sa.Column("original_end_date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["closed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reference"),
    )
    with op.batch_alter_table("offsite_requests", schema=None) as batch_op:
        for col in ("user_id", "site_id", "start_date", "end_date", "status"):
            batch_op.create_index(batch_op.f(f"ix_offsite_requests_{col}"), [col], unique=False)

    with op.batch_alter_table("attendance_records", schema=None) as batch_op:
        batch_op.add_column(sa.Column("offsite_request_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key("fk_attendance_offsite_request", "offsite_requests", ["offsite_request_id"], ["id"],
                                    ondelete="SET NULL")

    # ---- assets without a visible tag
    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.add_column(sa.Column("tag_missing", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.create_index(batch_op.f("ix_assets_tag_missing"), ["tag_missing"], unique=False)
        batch_op.alter_column("tag_number", existing_type=sa.String(length=50), nullable=True)


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text(
        "UPDATE assets SET tag_number = 'NO-TAG-' || upper(substr(CAST(id AS text), 1, 6)) WHERE tag_number IS NULL"))
    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.alter_column("tag_number", existing_type=sa.String(length=50), nullable=False)
        batch_op.drop_index(batch_op.f("ix_assets_tag_missing"))
        batch_op.drop_column("tag_missing")

    with op.batch_alter_table("attendance_records", schema=None) as batch_op:
        batch_op.drop_constraint("fk_attendance_offsite_request", type_="foreignkey")
        batch_op.drop_column("offsite_request_id")
    with op.batch_alter_table("offsite_requests", schema=None) as batch_op:
        for col in ("user_id", "site_id", "start_date", "end_date", "status"):
            batch_op.drop_index(batch_op.f(f"ix_offsite_requests_{col}"))
    op.drop_table("offsite_requests")

    with op.batch_alter_table("sites", schema=None) as batch_op:
        batch_op.add_column(sa.Column("code", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("region", sa.String(length=100), nullable=True))
        batch_op.create_unique_constraint("sites_code_key", ["code"])
    conn.execute(sa.text("UPDATE sites SET region = r.name FROM regions r WHERE sites.region_id = r.id"))
    conn.execute(sa.text("UPDATE sites SET site_type = 'lab' WHERE site_type = 'centre'"))
    with op.batch_alter_table("sites", schema=None) as batch_op:
        batch_op.drop_constraint("fk_sites_region_id_regions", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_sites_region_id"))
        batch_op.drop_column("region_id")
    op.drop_table("regions")
