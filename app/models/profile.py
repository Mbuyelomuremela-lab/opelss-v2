import uuid

from app.extensions import db


user_qualification = db.Table(
    "user_qualifications",
    db.Column("user_id", db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("qualification_id", db.ForeignKey("qualifications.id", ondelete="CASCADE"), primary_key=True)
)

class Profile(db.Model):
    __tablename__ = "profiles"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id"), unique=True)
    picture_id = db.Column(db.String(255), nullable=True)

    user = db.relationship("User", back_populates="profile")


class Qualification(db.Model):
    __tablename__ = "qualifications"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = db.Column(db.String(100))
    field = db.Column(db.String(100))
    nqf_level = db.Column(db.String(10))
    graduation_year = db.Column(db.String(5))

    users = db.relationship("User", secondary=user_qualification, back_populates="qualifications")
