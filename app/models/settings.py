"""App-wide settings that users with the right permission can change from the app."""
from app.extensions import db
from app.utils.timeutil import now


class AppSetting(db.Model):
    __tablename__ = "app_settings"

    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.String(255), nullable=False)
    updated_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)

    updated_by = db.relationship("User")
