"""Staff profile: personal details, picture, address, qualifications and workplace."""
import re
import uuid

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user, login_required

from app.extensions import db
from app.models import User, Profile, Address, Qualification, Site, AuditLog
from app.utils.helpers import clean, parse_uuid, parse_float, parse_int, save_upload, delete_upload
from app.models.choices import PROVINCES


user_bp = Blueprint("user", __name__, url_prefix="/staff/profile", template_folder="templates")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[\d\s]{9,15}$")


def _profile():
    if current_user.profile is None:
        current_user.profile = Profile()
    return current_user.profile


@user_bp.route("/", methods=["GET"])
@login_required
def profile():
    sites = Site.query.filter(Site.active.is_(True)).order_by(Site.name).all()
    return render_template("profile/profile.html", user=current_user, profile=current_user.profile,
                           address=current_user.residential_address, sites=sites, provinces=PROVINCES)


def _unique(column, value, label_):
    if value and User.query.filter(column == value, User.id != current_user.id).first():
        return f"That {label_} is already used by another account."
    return None


@user_bp.route("/details", methods=["POST"])
@login_required
def update_details():
    form = request.form
    errors = []
    full_name = clean(form.get("full_name"), 150)
    if not full_name:
        errors.append("Enter your full name.")
    secondary = clean(form.get("secondary_email"), 150)
    secondary = secondary.lower() if secondary else None
    if secondary and not EMAIL_RE.match(secondary):
        errors.append("The secondary e-mail address is not valid.")
    if secondary and secondary == current_user.primary_email:
        errors.append("The secondary e-mail must differ from your login e-mail.")
    cell = clean(form.get("cellphone_number"), 15)
    for phone in (cell, clean(form.get("alternative_number"), 15), clean(form.get("emergency_contact_number"), 15)):
        if phone and not PHONE_RE.match(phone):
            errors.append(f"'{phone}' is not a valid phone number.")
    for err in (_unique(User.secondary_email, secondary, "e-mail address"),
                _unique(User.primary_email, secondary, "e-mail address"),
                _unique(User.cellphone_number, cell, "cellphone number")):
        if err:
            errors.append(err)

    new_login = None
    if form.get("primary_email") is not None and current_user.can("profile.edit_login_email"):
        new_login = (form.get("primary_email") or "").strip().lower()
        if new_login != current_user.primary_email:
            if not EMAIL_RE.match(new_login):
                errors.append("The login e-mail address is not valid.")
            elif _unique(User.primary_email, new_login, "e-mail address") or _unique(User.secondary_email, new_login, "e-mail"):
                errors.append("That login e-mail is already used by another account.")
        else:
            new_login = None

    if errors:
        for e in errors:
            flash(e, "danger")
        return redirect(url_for("user.profile"))

    current_user.full_name = full_name
    current_user.secondary_email = secondary
    current_user.cellphone_number = cell
    p = _profile()
    p.preferred_name = clean(form.get("preferred_name"), 80)
    p.job_title = clean(form.get("job_title"), 120)
    p.staff_number = clean(form.get("staff_number"), 30)
    p.alternative_number = clean(form.get("alternative_number"), 15)
    p.emergency_contact_name = clean(form.get("emergency_contact_name"), 150)
    p.emergency_contact_number = clean(form.get("emergency_contact_number"), 15)
    if new_login:
        db.session.add(AuditLog(user_id=current_user.id, action="profile.login_email_changed",
                                target=new_login, details=f"from {current_user.primary_email}"))
        current_user.primary_email = new_login
    db.session.commit()
    flash("Profile updated.", "success")
    return redirect(url_for("user.profile"))


@user_bp.route("/picture", methods=["POST"])
@login_required
def update_picture():
    p = _profile()
    if request.form.get("remove"):
        delete_upload(p.picture_id)
        p.picture_id = None
    else:
        try:
            path = save_upload(request.files.get("picture"), "profiles")
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("user.profile"))
        if not path:
            flash("Choose a picture to upload.", "warning")
            return redirect(url_for("user.profile"))
        delete_upload(p.picture_id)
        p.picture_id = path
    db.session.commit()
    flash("Profile picture updated.", "success")
    return redirect(url_for("user.profile"))


@user_bp.route("/address", methods=["POST"])
@login_required
def update_address():
    form = request.form
    addr = current_user.residential_address
    if addr is None:
        addr = Address(address_type="residential")
        current_user.addresses.append(addr)
    addr.street_no = clean(form.get("street_no"), 20)
    addr.street_name = clean(form.get("street_name"), 100)
    addr.suburb = clean(form.get("suburb"), 100)
    addr.town = clean(form.get("town"), 100)
    addr.province = clean(form.get("province"), 100)
    postal = clean(form.get("postal_code"), 5)
    if postal and not postal.isdigit():
        flash("Postal code must be 4 digits.", "danger")
        db.session.rollback()
        return redirect(url_for("user.profile"))
    addr.postal_code = postal
    db.session.commit()
    flash("Residential address saved.", "success")
    return redirect(url_for("user.profile") + "#address")


@user_bp.route("/qualifications", methods=["POST"])
@login_required
def add_qualification():
    form = request.form
    name = clean(form.get("name"), 100)
    if not name:
        flash("Enter the qualification name.", "danger")
        return redirect(url_for("user.profile") + "#qualifications")
    year = clean(form.get("graduation_year"), 5)
    if year and not (year.isdigit() and len(year) == 4):
        flash("Year must be 4 digits, e.g. 2023.", "danger")
        return redirect(url_for("user.profile") + "#qualifications")
    q = Qualification(name=name, field=clean(form.get("field"), 100), nqf_level=clean(form.get("nqf_level"), 10),
                      institution=clean(form.get("institution"), 150), graduation_year=year)
    current_user.qualifications.append(q)
    db.session.commit()
    flash("Qualification added.", "success")
    return redirect(url_for("user.profile") + "#qualifications")


@user_bp.route("/qualifications/<uuid:qual_id>/delete", methods=["POST"])
@login_required
def delete_qualification(qual_id):
    q = db.get_or_404(Qualification, qual_id)
    if q not in current_user.qualifications:
        abort(403)
    current_user.qualifications.remove(q)
    if not q.users:
        db.session.delete(q)
    db.session.commit()
    flash("Qualification removed.", "info")
    return redirect(url_for("user.profile") + "#qualifications")


@user_bp.route("/workplace", methods=["POST"])
@login_required
def update_workplace():
    if not current_user.can("profile.edit_workplace"):
        abort(403)
    site = db.session.get(Site, parse_uuid(request.form.get("site_id")))
    if site is None:
        flash("Choose a workplace.", "danger")
        return redirect(url_for("user.profile"))
    old = current_user.site.name if current_user.site else "none"
    current_user.site = site
    lat, lng = parse_float(request.form.get("latitude")), parse_float(request.form.get("longitude"))
    if lat is not None and lng is not None:
        site.latitude, site.longitude = lat, lng
    db.session.add(AuditLog(user_id=current_user.id, action="profile.workplace_changed", target=site.name,
                            details=f"from {old}"))
    db.session.commit()
    flash("Workplace updated.", "success")
    return redirect(url_for("user.profile"))
