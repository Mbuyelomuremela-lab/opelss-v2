"""Assets, asset history, fault reports and requests to use assets outside the office."""
import uuid

from app.extensions import db
from app.utils.timeutil import now
from .choices import ASSET_CATEGORIES


CATEGORY_GROUP = {c[0]: c[2] for c in ASSET_CATEGORIES}


class Asset(db.Model):
    __tablename__ = "assets"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # the UNISA asset tag. Empty when the item has no visible tag (tag_missing): the item is then known by
    # `ref` until someone fills in the tag number
    tag_number = db.Column(db.String(50), unique=True, index=True)
    tag_missing = db.Column(db.Boolean, default=False, nullable=False, index=True)
    serial_number = db.Column(db.String(100), index=True)
    name = db.Column(db.String(150), nullable=False)
    asset_class = db.Column(db.String(20), nullable=False, default="equipment")
    category = db.Column(db.String(40), nullable=False, index=True)
    brand = db.Column(db.String(80))
    model = db.Column(db.String(80))
    location = db.Column(db.String(120))  # room / area inside the site
    condition = db.Column(db.String(30), nullable=False, default="good", index=True)
    status = db.Column(db.String(30), nullable=False, default="available", index=True)
    notes = db.Column(db.Text)
    photo = db.Column(db.String(255))

    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"), index=True)

    created_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, default=now)  # the date the asset was loaded into the app
    updated_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = db.Column(db.DateTime, default=now)
    verified_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    verified_at = db.Column(db.DateTime)

    site = db.relationship("Site")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])
    verified_by = db.relationship("User", foreign_keys=[verified_by_id])
    history = db.relationship("AssetHistory", back_populates="asset", cascade="all, delete-orphan",
                              order_by="AssetHistory.created_at.desc()")
    faults = db.relationship("FaultReport", back_populates="asset", order_by="FaultReport.reported_at.desc()")
    requests = db.relationship("AssetRequest", back_populates="asset", cascade="all, delete-orphan",
                               order_by="AssetRequest.created_at.desc()")

    @property
    def ref(self):
        """What to call the asset: its tag number, or a stable stand-in while it has no visible tag."""
        if self.tag_number:
            return self.tag_number
        return f"NO-TAG-{str(self.id)[:6].upper()}" if self.id else "NO-TAG"

    @property
    def is_requestable(self):
        return self.status == "available" and self.condition != "non_functional"


class AssetHistory(db.Model):
    __tablename__ = "asset_history"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    action = db.Column(db.String(40), nullable=False)  # created, updated, verified, status, fault, request
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=now)

    asset = db.relationship("Asset", back_populates="history")
    user = db.relationship("User")


class FaultReport(db.Model):
    """A report of a non-functional asset or a facility problem that needs HQ attention."""
    __tablename__ = "fault_reports"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reference = db.Column(db.String(20), unique=True, nullable=False)
    asset_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("assets.id", ondelete="SET NULL"), index=True)
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"), index=True)
    category = db.Column(db.String(40), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    severity = db.Column(db.String(20), default="medium", nullable=False)
    status = db.Column(db.String(20), default="open", nullable=False, index=True)
    photo = db.Column(db.String(255))

    reported_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    reported_at = db.Column(db.DateTime, default=now)
    assigned_to_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = db.Column(db.DateTime, default=now)
    resolved_at = db.Column(db.DateTime)
    resolution_note = db.Column(db.Text)

    asset = db.relationship("Asset", back_populates="faults")
    site = db.relationship("Site")
    reported_by = db.relationship("User", foreign_keys=[reported_by_id])
    assigned_to = db.relationship("User", foreign_keys=[assigned_to_id])


class AssetRequest(db.Model):
    """A staff member's request to take an asset out of the office."""
    __tablename__ = "asset_requests"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    asset_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    requested_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    purpose = db.Column(db.Text, nullable=False)
    destination = db.Column(db.String(150))
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), default="pending", nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=now)

    reviewed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime)
    review_note = db.Column(db.Text)
    returned_at = db.Column(db.DateTime)
    returned_condition = db.Column(db.String(30))
    return_received_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))

    asset = db.relationship("Asset", back_populates="requests")
    requested_by = db.relationship("User", foreign_keys=[requested_by_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    return_received_by = db.relationship("User", foreign_keys=[return_received_by_id])
