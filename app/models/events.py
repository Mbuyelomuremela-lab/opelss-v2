"""Multimedia & communication: events, campaigns, documents, equipment bookings and tasks."""
import uuid

from app.extensions import db
from app.utils.timeutil import now


class Event(db.Model):
    __tablename__ = "events"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = db.Column(db.String(200), nullable=False)
    event_type = db.Column(db.String(20), default="event", nullable=False)
    description = db.Column(db.Text)
    objectives = db.Column(db.Text)
    target_audience = db.Column(db.String(200))
    venue = db.Column(db.String(200))
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"))
    start_at = db.Column(db.DateTime, nullable=False, index=True)
    end_at = db.Column(db.DateTime, nullable=False)
    budget_amount = db.Column(db.Numeric(12, 2))
    resources_needed = db.Column(db.Text)
    expected_attendance = db.Column(db.Integer)
    actual_attendance = db.Column(db.Integer)
    status = db.Column(db.String(20), default="draft", nullable=False, index=True)

    created_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, default=now)
    updated_at = db.Column(db.DateTime, default=now)
    submitted_at = db.Column(db.DateTime)
    reviewed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime)
    review_note = db.Column(db.Text)

    site = db.relationship("Site")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    documents = db.relationship("EventDocument", back_populates="event", cascade="all, delete-orphan",
                                order_by="EventDocument.uploaded_at.desc()")
    equipment = db.relationship("EventAsset", back_populates="event", cascade="all, delete-orphan")
    tasks = db.relationship("Task", back_populates="event", order_by="Task.due_date")

    @property
    def is_editable(self):
        return self.status in ("draft", "declined")


class EventDocument(db.Model):
    __tablename__ = "event_documents"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("events.id", ondelete="CASCADE"), index=True)
    kind = db.Column(db.String(20), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255))
    uploaded_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    uploaded_at = db.Column(db.DateTime, default=now)

    event = db.relationship("Event", back_populates="documents")
    uploaded_by = db.relationship("User")


class EventAsset(db.Model):
    """Equipment reserved for an event or campaign. While booked it cannot be requested."""
    __tablename__ = "event_assets"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("events.id", ondelete="CASCADE"), index=True)
    asset_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    booked_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    booked_at = db.Column(db.DateTime, default=now)
    returned_at = db.Column(db.DateTime)
    returned_to_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))

    event = db.relationship("Event", back_populates="equipment")
    asset = db.relationship("Asset")
    booked_by = db.relationship("User", foreign_keys=[booked_by_id])
    returned_to = db.relationship("User", foreign_keys=[returned_to_id])


class Task(db.Model):
    __tablename__ = "tasks"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    event_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("events.id", ondelete="SET NULL"), index=True)
    assigned_to_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    assigned_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    due_date = db.Column(db.Date)
    priority = db.Column(db.String(20), default="normal", nullable=False)
    status = db.Column(db.String(20), default="todo", nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=now)
    updated_at = db.Column(db.DateTime, default=now)
    completed_at = db.Column(db.DateTime)

    event = db.relationship("Event", back_populates="tasks")
    assigned_to = db.relationship("User", foreign_keys=[assigned_to_id])
    assigned_by = db.relationship("User", foreign_keys=[assigned_by_id])
    updates = db.relationship("TaskUpdate", back_populates="task", cascade="all, delete-orphan",
                              order_by="TaskUpdate.created_at.desc()")


class TaskUpdate(db.Model):
    __tablename__ = "task_updates"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    status = db.Column(db.String(20))
    note = db.Column(db.Text)
    attachment = db.Column(db.String(255))
    attachment_name = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=now)

    task = db.relationship("Task", back_populates="updates")
    user = db.relationship("User")
