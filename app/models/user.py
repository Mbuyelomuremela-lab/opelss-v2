import uuid
from flask_login import UserMixin # required byt LoginManager
from werkzeug.security import generate_password_hash, check_password_hash


from app.extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    full_name = db.Column(db.String(150))
    primary_email = db.Column(db.String(150), unique=True)
    secondary_email = db.Column(db.String(150), unique=True, nullable=True)
    cellphone_number = db.Column(db.String(15), unique=True)
    active = db.Column(db.Boolean, default=True)
    password_hash = db.Column(db.String(255))
    
    addresses = db.relationship("Address", secondary="user_addresses", back_populates="users")
    qualifications = db.relationship("Qualification", secondary="user_qualifications", back_populates="users")
    profile = db.relationship("Profile", back_populates="user", uselist=False, cascade="all, delete-orphan")

    # UserMixin.is_active, return self.active. 
    @property
    def is_active(self):
        return self.active

    def set_password(self, pwd: str) -> str:
        self.password_hash = generate_password_hash(password=pwd) 

    def check_password(self, pwd) -> bool:
        return check_password_hash(pwhash=self.password_hash, password=pwd)