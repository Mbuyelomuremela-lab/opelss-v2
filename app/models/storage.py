"""Book-keeping for uploaded files, so the app always knows how much storage it uses.

Azure Blob's free allowance (5 GB stored, ~10k writes and ~20k reads a month) must never be exceeded:
every upload is recorded here *before* it is accepted, and uploads are refused once a limit is near.
"""
from app.extensions import db
from app.utils.timeutil import now


class StoredFile(db.Model):
    """One uploaded file (in Azure Blob or the local uploads folder)."""
    __tablename__ = "stored_files"

    key = db.Column(db.String(255), primary_key=True)          # e.g. assets/9f1c...e2.jpg
    folder = db.Column(db.String(40), nullable=False, index=True)
    size_bytes = db.Column(db.BigInteger, nullable=False, default=0)
    content_type = db.Column(db.String(120))
    original_name = db.Column(db.String(255))
    uploaded_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    uploaded_by = db.relationship("User")


class StorageMonth(db.Model):
    """Operations counted per calendar month (the free allowance resets monthly)."""
    __tablename__ = "storage_months"

    month = db.Column(db.String(7), primary_key=True)           # YYYY-MM
    writes = db.Column(db.Integer, nullable=False, default=0)
    reads = db.Column(db.Integer, nullable=False, default=0)
    deletes = db.Column(db.Integer, nullable=False, default=0)
    refused = db.Column(db.Integer, nullable=False, default=0)  # uploads turned away by a limit
    # highest warning already e-mailed this month for operations (0, 80, 90, 100)
    ops_warned = db.Column(db.Integer, nullable=False, default=0)
