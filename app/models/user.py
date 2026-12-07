import uuid
from flask import g
from flask_login import UserMixin # required byt LoginManager
from werkzeug.security import generate_password_hash, check_password_hash


from app.extensions import db
from app.utils.timeutil import now


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    full_name = db.Column(db.String(150))
    primary_email = db.Column(db.String(150), unique=True)
    secondary_email = db.Column(db.String(150), unique=True, nullable=True)
    cellphone_number = db.Column(db.String(15), unique=True)
    active = db.Column(db.Boolean, default=True)
    password_hash = db.Column(db.String(255))

    # access
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id", ondelete="SET NULL"))
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"))
    must_change_password = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now)
    last_login_at = db.Column(db.DateTime)

    addresses = db.relationship("Address", secondary="user_addresses", back_populates="users")
    qualifications = db.relationship("Qualification", secondary="user_qualifications", back_populates="users")
    profile = db.relationship("Profile", back_populates="user", uselist=False, cascade="all, delete-orphan")
    role = db.relationship("Role", back_populates="users")
    site = db.relationship("Site", back_populates="users")
    extra_permissions = db.relationship("Permission", secondary="user_permissions", order_by="Permission.code")

    # UserMixin.is_active, return self.active.
    @property
    def is_active(self):
        return self.active

    def set_password(self, pwd: str) -> str:
        self.password_hash = generate_password_hash(password=pwd)

    def check_password(self, pwd) -> bool:
        if not self.password_hash:
            return False
        return check_password_hash(pwhash=self.password_hash, password=pwd)

    # ------------------------------------------------------------ permissions
    def permission_codes(self) -> set:
        """All permission codes the user holds: through the role plus granted directly."""
        cache = g.setdefault("_perm_cache", {})
        if self.id in cache:
            return cache[self.id]
        codes = {p.code for p in self.extra_permissions}
        if self.role:
            codes |= {p.code for p in self.role.permissions}
        cache[self.id] = codes
        return codes

    def can(self, *codes) -> bool:
        """True when the user holds every code given (the admin holds all)."""
        if self.is_admin:
            return True
        held = self.permission_codes()
        return all(c in held for c in codes)

    def can_any(self, *codes) -> bool:
        if self.is_admin:
            return True
        held = self.permission_codes()
        return any(c in held for c in codes)

    @property
    def sees_all_sites(self) -> bool:
        return self.can("scope.all_sites")

    @property
    def requires_geofence(self) -> bool:
        return bool(self.role and self.role.requires_geofence and not self.is_admin)

    @property
    def role_name(self):
        if self.is_admin:
            return "System Administrator"
        return self.role.name if self.role else "No role"

    @property
    def initials(self):
        parts = (self.full_name or self.primary_email or "?").split()
        return "".join(p[0] for p in parts[:2]).upper()

    @property
    def picture(self):
        return self.profile.picture_id if self.profile else None

    @property
    def residential_address(self):
        for a in self.addresses:
            if a.address_type == "residential":
                return a
        return None

    def __str__(self):
        return self.full_name or self.primary_email
