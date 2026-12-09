"""Administration: staff accounts, roles, permissions, sites and the audit log."""
import re
import secrets
import string

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, session, current_app
from flask_login import current_user
from sqlalchemy import or_

from app.extensions import db
from app.models import User, Role, Permission, Region, Site, AuditLog, AttendanceRecord
from app.models.choices import SITE_TYPES, PROVINCES, values
from app.services.permissions import PERMISSIONS, grantable_codes, DELEGATION_CODES
from app.utils.helpers import paginate, clean, parse_uuid, parse_float, parse_int
from app.utils.security import permission_required, admin_required
from app.utils.timeutil import now

admin_bp = Blueprint("admin", __name__, url_prefix="/staff/admin")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def audit(action, target, details=None):
    db.session.add(AuditLog(user_id=current_user.id, action=action, target=target, details=details))


def temp_password():
    alphabet = string.ascii_letters + string.digits
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.isdigit() for c in pwd) and any(c.isalpha() for c in pwd):
            return pwd


def _can_assign_role(role):
    if role is None:
        return True
    if current_user.is_admin:
        return True
    return {p.code for p in role.permissions} <= grantable_codes(current_user)


def _can_manage_user(user):
    """Only the admin may change admin accounts."""
    return current_user.is_admin or not user.is_admin


def _assignable_roles():
    return [r for r in Role.query.order_by(Role.name).all() if _can_assign_role(r)]


# ------------------------------------------------------------------ users
@admin_bp.route("/users")
@permission_required("users.view")
def users():
    args = request.args
    q = User.query
    term = (args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(or_(User.full_name.ilike(like), User.primary_email.ilike(like), User.cellphone_number.ilike(like)))
    if args.get("role"):
        q = q.filter(User.role_id == parse_int(args["role"]))
    if args.get("site"):
        q = q.filter(User.site_id == parse_uuid(args["site"]))
    if args.get("inactive"):
        q = q.filter(User.active.is_(False))
    page = paginate(q.order_by(User.full_name), page=args.get("page", 1, type=int), per_page=30)
    return render_template("admin/users.html", page=page, args=args, roles=Role.query.order_by(Role.name).all(),
                           sites=Site.query.order_by(Site.name).all(), new_password=session.pop("new_password", None))


def _apply_user(user, form, is_new):
    errors = []
    name = clean(form.get("full_name"), 150)
    email = (form.get("primary_email") or "").strip().lower()
    if not name:
        errors.append("Enter the person's full name.")
    if not EMAIL_RE.match(email):
        errors.append("Enter a valid login e-mail.")
    elif User.query.filter(or_(User.primary_email == email, User.secondary_email == email), User.id != user.id).first():
        errors.append("That e-mail is already used by another account.")
    cell = clean(form.get("cellphone_number"), 15)
    if cell and User.query.filter(User.cellphone_number == cell, User.id != user.id).first():
        errors.append("That cellphone number is already used by another account.")
    role = db.session.get(Role, parse_int(form.get("role_id"))) if form.get("role_id") else None
    if role is not None and role.id != user.role_id and not _can_assign_role(role):
        errors.append(f"You can't assign the role '{role.name}': it has permissions you are not allowed to grant.")
    site = db.session.get(Site, parse_uuid(form.get("site_id"))) if form.get("site_id") else None
    if not is_new and user.id == current_user.id and site != user.site:
        errors.append("You can't change your own workplace. Ask another administrator to do it.")
    if role and role.requires_geofence and site is None:
        errors.append(f"'{role.name}' staff must be assigned to a site.")
    if errors:
        return errors
    if user.primary_email and user.primary_email != email:
        audit("user.login_email_changed", email, f"from {user.primary_email}")
    if not is_new and user.role_id != (role.id if role else None):
        audit("user.role_changed", email, f"{user.role.name if user.role else 'none'} → {role.name if role else 'none'}")
    user.full_name, user.primary_email, user.cellphone_number = name, email, cell
    user.role, user.site = role, site
    if current_user.is_admin and user.id != current_user.id:
        user.is_admin = bool(form.get("is_admin"))
    return []


@admin_bp.route("/users/new", methods=["GET", "POST"])
@permission_required("users.create")
def user_create():
    if request.method == "POST":
        user = User(active=True, must_change_password=True)
        errors = _apply_user(user, request.form, is_new=True)
        if not errors:
            pwd = temp_password()
            user.set_password(pwd)
            db.session.add(user)
            audit("user.created", user.primary_email, f"role={user.role.name if user.role else 'none'}")
            db.session.commit()
            session["new_password"] = {"email": user.primary_email, "password": pwd}
            flash(f"Account created for {user.full_name}.", "success")
            return redirect(url_for("admin.users"))
        for e in errors:
            flash(e, "danger")
        return render_template("admin/user_form.html", user=None, form=request.form, roles=_assignable_roles(),
                               sites=Site.query.order_by(Site.name).all()), 400
    return render_template("admin/user_form.html", user=None, form={}, roles=_assignable_roles(),
                           sites=Site.query.order_by(Site.name).all())


@admin_bp.route("/users/<uuid:user_id>", methods=["GET", "POST"])
@permission_required("users.view")
def user_edit(user_id):
    user = db.get_or_404(User, user_id)
    if request.method == "POST":
        if not current_user.can("users.edit") or not _can_manage_user(user):
            abort(403)
        errors = _apply_user(user, request.form, is_new=False)
        if not errors:
            db.session.commit()
            flash("Account updated.", "success")
            return redirect(url_for("admin.user_edit", user_id=user.id))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
    grantable = grantable_codes(current_user)
    role_codes = {p.code for p in user.role.permissions} if user.role else set()
    extra_codes = {p.code for p in user.extra_permissions}
    form = {"full_name": user.full_name, "primary_email": user.primary_email, "cellphone_number": user.cellphone_number,
            "role_id": str(user.role_id or ""), "site_id": str(user.site_id or ""), "is_admin": user.is_admin}
    roles = _assignable_roles()
    if user.role and user.role not in roles:
        roles.append(user.role)
    recent = (AttendanceRecord.query.filter_by(user_id=user.id).order_by(AttendanceRecord.work_date.desc()).limit(10).all()
              if current_user.can("attendance.view_all") else [])
    return render_template("admin/user_form.html", user=user, form=form, roles=roles,
                           sites=Site.query.order_by(Site.name).all(), catalogue=PERMISSIONS, grantable=grantable,
                           role_codes=role_codes, extra_codes=extra_codes, recent=recent)


@admin_bp.route("/users/<uuid:user_id>/permissions", methods=["POST"])
@permission_required("permissions.grant")
def user_permissions(user_id):
    user = db.get_or_404(User, user_id)
    if not _can_manage_user(user):
        abort(403)
    grantable = grantable_codes(current_user)
    wanted = set(request.form.getlist("codes"))
    current = {p.code for p in user.extra_permissions}
    added = (wanted & grantable) - current
    removed = (current & grantable) - wanted
    keep = current - grantable  # codes this granter may not touch stay as they are
    final = keep | (wanted & grantable)
    user.extra_permissions = Permission.query.filter(Permission.code.in_(final)).all() if final else []
    if added or removed:
        audit("permissions.user_changed", user.primary_email,
              f"granted: {', '.join(sorted(added)) or '-'}; revoked: {', '.join(sorted(removed)) or '-'}")
    db.session.commit()
    flash("Personal permissions saved.", "success")
    return redirect(url_for("admin.user_edit", user_id=user.id) + "#permissions")


@admin_bp.route("/users/<uuid:user_id>/toggle-active", methods=["POST"])
@permission_required("users.deactivate")
def user_toggle_active(user_id):
    user = db.get_or_404(User, user_id)
    if not _can_manage_user(user) or user.id == current_user.id:
        abort(403)
    user.active = not user.active
    audit("user.activated" if user.active else "user.deactivated", user.primary_email)
    db.session.commit()
    flash(f"{user.full_name} {'activated' if user.active else 'deactivated'}.", "success")
    return redirect(request.referrer or url_for("admin.users"))


# ------------------------------------------------------------------ roles
@admin_bp.route("/roles")
@permission_required("permissions.grant", "roles.manage", any_of=True)
def roles():
    roles = Role.query.order_by(Role.name).all()
    return render_template("admin/roles.html", roles=roles)


@admin_bp.route("/roles/new", methods=["POST"])
@permission_required("roles.manage")
def role_create():
    name = clean(request.form.get("name"), 100)
    if not name:
        flash("Enter a role name.", "danger")
        return redirect(url_for("admin.roles"))
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:50]
    if Role.query.filter(or_(Role.slug == slug, Role.name == name)).first():
        flash("A role with that name already exists.", "danger")
        return redirect(url_for("admin.roles"))
    role = Role(name=name, slug=slug, description=clean(request.form.get("description"), 255),
                requires_geofence=bool(request.form.get("requires_geofence")))
    db.session.add(role)
    audit("role.created", name)
    db.session.commit()
    flash(f"Role '{name}' created. Now choose its permissions.", "success")
    return redirect(url_for("admin.role_edit", role_id=role.id))


@admin_bp.route("/roles/<int:role_id>", methods=["GET", "POST"])
@permission_required("permissions.grant", "roles.manage", any_of=True)
def role_edit(role_id):
    role = db.get_or_404(Role, role_id)
    grantable = grantable_codes(current_user)
    if request.method == "POST":
        if current_user.can("roles.manage"):
            role.name = clean(request.form.get("name"), 100) or role.name
            role.description = clean(request.form.get("description"), 255)
            role.requires_geofence = bool(request.form.get("requires_geofence"))
            role.is_hq = bool(request.form.get("is_hq"))
        if current_user.can("permissions.grant"):
            wanted = set(request.form.getlist("codes"))
            current = {p.code for p in role.permissions}
            added = (wanted & grantable) - current
            removed = (current & grantable) - wanted
            final = (current - grantable) | (wanted & grantable)
            role.permissions = Permission.query.filter(Permission.code.in_(final)).all() if final else []
            if added or removed:
                audit("permissions.role_changed", role.name,
                      f"granted: {', '.join(sorted(added)) or '-'}; revoked: {', '.join(sorted(removed)) or '-'}")
        db.session.commit()
        flash("Role saved.", "success")
        return redirect(url_for("admin.role_edit", role_id=role.id))
    codes = {p.code for p in role.permissions}
    return render_template("admin/role_edit.html", role=role, catalogue=PERMISSIONS, codes=codes, grantable=grantable,
                           delegation=DELEGATION_CODES)


@admin_bp.route("/roles/<int:role_id>/delete", methods=["POST"])
@permission_required("roles.manage")
def role_delete(role_id):
    role = db.get_or_404(Role, role_id)
    if role.users:
        flash("Move the staff in this role to another role first.", "danger")
        return redirect(url_for("admin.role_edit", role_id=role.id))
    audit("role.deleted", role.name)
    db.session.delete(role)
    db.session.commit()
    flash("Role deleted.", "info")
    return redirect(url_for("admin.roles"))


# ------------------------------------------------------------------ sites and regions
@admin_bp.route("/sites")
@permission_required("sites.manage", "sites.location", any_of=True)
def sites():
    """HQ first, then each region with its regional office(s) and centres."""
    all_sites = Site.query.order_by(Site.name).all()
    regions = Region.query.order_by(Region.name).all()
    hq = [s for s in all_sites if s.site_type == "hq"]
    unassigned = [s for s in all_sites if s.site_type != "hq" and s.region_id is None]
    return render_template("admin/sites.html", hq=hq, regions=regions, unassigned=unassigned, total=len(all_sites))


@admin_bp.route("/regions/new", methods=["POST"])
@admin_bp.route("/regions/<int:region_id>", methods=["POST"])
@permission_required("sites.manage")
def region_save(region_id=None):
    region = db.get_or_404(Region, region_id) if region_id else Region()
    name = clean(request.form.get("name"), 100)
    if not name:
        flash("Enter the region's name.", "danger")
    elif Region.query.filter(db.func.lower(Region.name) == name.lower(), Region.id != region.id).first():
        flash("A region with that name already exists.", "danger")
    else:
        old = region.name
        region.name = name
        if region_id:
            region.active = bool(request.form.get("active"))
        else:
            db.session.add(region)
        audit("region.saved", name, f"renamed from {old}" if old and old != name else None)
        db.session.commit()
        flash(f"Region '{name}' saved.", "success")
    return redirect(url_for("admin.sites"))


@admin_bp.route("/regions/<int:region_id>/delete", methods=["POST"])
@permission_required("sites.manage")
def region_delete(region_id):
    region = db.get_or_404(Region, region_id)
    if region.sites:
        flash("Move this region's offices and centres to another region first, or mark the region inactive.", "danger")
        return redirect(url_for("admin.sites"))
    audit("region.deleted", region.name)
    db.session.delete(region)
    db.session.commit()
    flash("Region deleted.", "info")
    return redirect(url_for("admin.sites"))


def _apply_site(site, form, details=True, location=True):
    """details: name, type, region, address, contacts (sites.manage). location: GPS point and radius (sites.location).
    Fields the user may not change are left exactly as they are, whatever the form posts."""
    errors = []
    if details:
        name = clean(form.get("name"), 150)
        if not name:
            errors.append("Enter the site name.")
        elif Site.query.filter(Site.name == name, Site.id != site.id).first():
            errors.append("Another site already has that name.")
        site_type = form.get("site_type")
        region = None
        if site_type not in values(SITE_TYPES):
            errors.append("Choose a site type.")
        elif site_type == "hq":
            other_hq = Site.query.filter(Site.site_type == "hq", Site.id != site.id).first()
            if other_hq:
                errors.append(f"There is already a headquarters ({other_hq.name}). HQ is not under a region.")
        else:
            region = db.session.get(Region, parse_int(form.get("region_id"))) if form.get("region_id") else None
            if region is None:
                errors.append("Choose the region this " + ("regional office" if site_type == "regional_office" else "centre")
                              + " falls under.")
        # a physical address is checked when a lesson *at the venue* is created here (online lessons don't need one)
    if location:
        lat, lng = parse_float(form.get("latitude")), parse_float(form.get("longitude"))
        if (lat is None) != (lng is None):
            errors.append("Enter both latitude and longitude, or neither.")
        if lat is not None and lng is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180):
            errors.append("Coordinates are out of range.")
        radius = parse_int(form.get("radius_m"), 200)
        if radius is None or radius < 20 or radius > 5000:
            errors.append("Radius must be between 20 and 5000 metres.")
    if errors:
        return errors
    if details:
        site.name = name
        site.site_type = site_type
        site.region = region  # None for HQ
        site.province = form.get("province") or None
        site.physical_address = clean(form.get("physical_address"), 255)
        site.contact_number = clean(form.get("contact_number"), 20)
        site.contact_email = clean(form.get("contact_email"), 150)
        site.hosts_micro_teaching = bool(form.get("hosts_micro_teaching"))
        site.active = bool(form.get("active"))
    if location:
        site.latitude, site.longitude, site.radius_m = lat, lng, radius
    elif site.radius_m is None:
        site.radius_m = current_app.config["DEFAULT_GEOFENCE_RADIUS_M"]
    return []


SITE_DETAIL_FIELDS = ("name", "site_type", "province", "region_id", "physical_address",
                      "contact_number", "contact_email", "hosts_micro_teaching", "active")
SITE_LOCATION_FIELDS = ("latitude", "longitude", "radius_m")


@admin_bp.route("/sites/new", methods=["GET", "POST"])
@admin_bp.route("/sites/<uuid:site_id>", methods=["GET", "POST"])
@permission_required("sites.manage", "sites.location", any_of=True)
def site_edit(site_id=None):
    can_details, can_location = current_user.can("sites.manage"), current_user.can("sites.location")
    if site_id is None and not can_details:
        abort(403)  # adding a site needs sites.manage
    site = db.get_or_404(Site, site_id) if site_id else Site()
    ctx = dict(provinces=PROVINCES, types=SITE_TYPES, can_details=can_details, can_location=can_location,
               regions=Region.query.filter((Region.active.is_(True)) | (Region.id == site.region_id))
               .order_by(Region.name).all())
    if request.method == "POST":
        before = (site.latitude, site.longitude, site.radius_m)
        errors = _apply_site(site, request.form, details=can_details, location=can_location)
        if not errors:
            if site_id is None:
                db.session.add(site)
            moved = before != (site.latitude, site.longitude, site.radius_m)
            # the audit log is readable by permission granters, so coordinates are not written into it
            audit("site.saved", site.name, "location (GPS / radius) changed" if moved else None)
            db.session.commit()
            flash("Site saved.", "success")
            return redirect(url_for("admin.sites"))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        form = dict(request.form)
        if not can_location:
            form = {k: v for k, v in form.items() if k not in SITE_LOCATION_FIELDS}
        return render_template("admin/site_form.html", site=site if site_id else None, form=form, **ctx), 400
    if site_id:
        fields = SITE_DETAIL_FIELDS + (SITE_LOCATION_FIELDS if can_location else ())
        form = {c: getattr(site, c) for c in fields}
    else:
        form = {"site_type": "centre", "radius_m": 200, "hosts_micro_teaching": True, "active": True,
                "region_id": request.args.get("region", "")}
    return render_template("admin/site_form.html", site=site if site_id else None, form=form, **ctx)

# ------------------------------------------------------------------ audit
@admin_bp.route("/audit")
@permission_required("permissions.grant")
def audit_log():
    page = paginate(AuditLog.query.order_by(AuditLog.created_at.desc()),
                       page=request.args.get("page", 1, type=int), per_page=50)
    return render_template("admin/audit.html", page=page)


# ------------------------------------------------------------------ storage (uploaded files)
@admin_bp.route("/storage")
@admin_required
def storage():
    from sqlalchemy import func
    from app.models import StoredFile, StorageMonth
    from app.services import storage as st
    u = st.usage()
    folders = db.session.query(StoredFile.folder, func.count(), func.coalesce(func.sum(StoredFile.size_bytes), 0)) \
        .group_by(StoredFile.folder).order_by(func.sum(StoredFile.size_bytes).desc()).all()
    largest = StoredFile.query.order_by(StoredFile.size_bytes.desc()).limit(10).all()
    months = StorageMonth.query.order_by(StorageMonth.month.desc()).limit(12).all()
    unused = st.unused_files()
    return render_template("admin/storage.html", u=u, folders=folders, largest=largest, months=months,
                           unused=unused, unused_bytes=sum(f.size_bytes for f in unused), alert=st.alert(u),
                           human=st.human, referenced=st.referenced_keys())


@admin_bp.route("/storage/clean-unused", methods=["POST"])
@admin_required
def storage_clean_unused():
    from app.services import storage as st
    files = st.unused_files()
    freed = sum(f.size_bytes for f in files)
    keys = [f.key for f in files]
    for key in keys:
        st.delete_upload(key)
    audit("storage.cleaned", f"{len(keys)} unused files", f"freed {st.human(freed)}")
    db.session.commit()
    st.check_warnings()
    flash(f"Removed {len(keys)} unused files and freed {st.human(freed)}." if keys else "There were no unused files.",
          "success")
    return redirect(url_for("admin.storage"))


@admin_bp.route("/storage/recount", methods=["POST"])
@admin_required
def storage_recount():
    from app.services import storage as st
    added, removed, total = st.sync_from_backend()
    audit("storage.recounted", f"{total} files", f"{added} added, {removed} removed")
    db.session.commit()
    st.check_warnings()
    flash(f"Recounted {total} stored files ({added} newly counted, {removed} no longer there).", "success")
    return redirect(url_for("admin.storage"))

