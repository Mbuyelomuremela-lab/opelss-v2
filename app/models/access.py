"""Roles, permissions and workplaces (sites)."""
import uuid

from app.extensions import db
from app.utils.timeutil import now


role_permission = db.Table(
    "role_permissions",
    db.Column("role_id", db.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    db.Column("permission_id", db.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)

user_permission = db.Table(
    "user_permissions",
    db.Column("user_id", db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("permission_id", db.ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class Permission(db.Model):
    __tablename__ = "permissions"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(80), unique=True, nullable=False)
    module = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(255))

    roles = db.relationship("Role", secondary=role_permission, back_populates="permissions")


class Role(db.Model):
    __tablename__ = "roles"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255))
    # site-based roles: login is only allowed within the radius of the assigned site
    requires_geofence = db.Column(db.Boolean, default=False, nullable=False)
    # HQ roles (affects labels only - data scope is the "scope.all_sites" permission)
    is_hq = db.Column(db.Boolean, default=False, nullable=False)
    is_system = db.Column(db.Boolean, default=False, nullable=False)

    permissions = db.relationship("Permission", secondary=role_permission, back_populates="roles", order_by="Permission.code")
    users = db.relationship("User", back_populates="role")


class Region(db.Model):
    """A UNISA region. Regional offices and centres (labs / support hubs) fall under a region; HQ does not."""
    __tablename__ = "regions"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=now)

    sites = db.relationship("Site", back_populates="region", order_by="Site.name")

    def sites_of(self, site_type):
        return [s for s in self.sites if s.site_type == site_type]


class Site(db.Model):
    """A workplace: HQ, a regional office, or a centre (teacher centre / e-learning lab / support hub,
    which are three names for the same kind of place)."""
    __tablename__ = "sites"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = db.Column(db.String(150), nullable=False, unique=True)
    site_type = db.Column(db.String(30), nullable=False, default="centre")
    province = db.Column(db.String(5))
    region_id = db.Column(db.Integer, db.ForeignKey("regions.id", ondelete="SET NULL"), index=True)
    physical_address = db.Column(db.String(255))
    contact_number = db.Column(db.String(20))
    contact_email = db.Column(db.String(150))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    radius_m = db.Column(db.Integer, default=200, nullable=False)
    hosts_micro_teaching = db.Column(db.Boolean, default=True, nullable=False)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=now)

    users = db.relationship("User", back_populates="site")
    region = db.relationship("Region", back_populates="sites")

    @property
    def is_hq(self):
        return self.site_type == "hq"

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None


class AuditLog(db.Model):
    """Who changed which permission, role or account, and when."""
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    action = db.Column(db.String(80), nullable=False)
    target = db.Column(db.String(255))
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=now, index=True)

    user = db.relationship("User")


class PasswordResetOTP(db.Model):
    """A one-time code a staff member asked for on the "Forgot password?" page.

    Only a hash of the code is stored. Each code is single-use, expires after OTP_TTL_MINUTES and
    allows OTP_MAX_ATTEMPTS wrong guesses."""
    __tablename__ = "password_reset_otps"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    channel = db.Column(db.String(20), nullable=False)  # email | secondary | sms
    code_hash = db.Column(db.String(255), nullable=False)
    attempts = db.Column(db.Integer, default=0, nullable=False)
    used = db.Column(db.Boolean, default=False, nullable=False)
    request_ip = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
