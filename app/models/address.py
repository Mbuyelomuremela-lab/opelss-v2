import uuid

from app.extensions import db


user_address = db.Table(
    "user_addresses",
    db.Column("user_id", db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("address_id", db.ForeignKey("addresses.id", ondelete="CASCADE"), primary_key=True)
)


class Address(db.Model):
    __tablename__ = "addresses"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    address_type = db.Column(db.String(20), default="residential")
    street_no = db.Column(db.String(20))
    street_name = db.Column(db.String(100))
    suburb = db.Column(db.String(100))
    town = db.Column(db.String(100))
    province = db.Column(db.String(100))
    postal_code = db.Column(db.String(5))

    users = db.relationship("User", secondary=user_address, back_populates="addresses")
