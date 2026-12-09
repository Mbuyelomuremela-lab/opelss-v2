from urllib.parse import urlparse

from flask import Blueprint, request, render_template, redirect, url_for, flash, session, current_app
from flask_login import login_user, logout_user, login_required, current_user

from app.extensions import db
from app.models import User, AuditLog
from app.services import offsite, password_reset as reset
from app.utils.helpers import distance_m, parse_float
from app.utils.timeutil import now


auth_bp = Blueprint("auth", __name__, url_prefix="/auth", template_folder="templates")


def _safe_next(target):
    if target and urlparse(target).netloc == "" and target.startswith("/") and not target.startswith("//"):
        return target
    return None


def check_geofence(user, lat, lng):
    """Return an error message when a site-based user is outside their site's radius."""
    if not user.requires_geofence:
        return None
    site = user.site
    if site is None:
        return "Your account is not assigned to a support hub or region. Contact an administrator."
    if not site.has_coordinates:
        return f"GPS coordinates for {site.name} are not set yet. Ask an administrator to set them."
    if lat is None or lng is None:
        return "Your location is needed to log in. Allow location access in your browser and try again."
    radius = site.radius_m or current_app.config["DEFAULT_GEOFENCE_RADIUS_M"]
    dist = distance_m(lat, lng, site.latitude, site.longitude)
    if dist > radius:
        return (f"Login denied: you are about {dist:,.0f} m from {site.name}. "
                f"You can only log in within {radius} m of your workplace.")
    return None


@auth_bp.before_app_request
def require_password_change():
    """Someone on a temporary password must set their own before using any other page."""
    if (current_user.is_authenticated and current_user.must_change_password
            and request.endpoint not in ("auth.change_password", "auth.logout", "static")):
        return redirect(url_for("auth.change_password"))


@auth_bp.route("/login", methods=["GET","POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    if request.method == "GET":
        return render_template("staff/login.html")

    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    lat, lng = parse_float(request.form.get("lat")), parse_float(request.form.get("lng"))

    user = User.query.filter_by(primary_email=email).first()
    if user is None or not user.check_password(password):
        flash("Incorrect e-mail or password.", "danger")
        return render_template("staff/login.html", email=email), 401
    if not user.active:
        flash("Your account is deactivated. Contact an administrator.", "danger")
        return render_template("staff/login.html", email=email), 403

    away = offsite.active_request(user) if user.requires_geofence else None
    error = None if away else check_geofence(user, lat, lng)
    if away:
        db.session.add(AuditLog(user_id=user.id, action="login.offsite", target=user.primary_email,
                                details=f"location check skipped: approved off-site request {away.reference}"))
    if error:
        db.session.add(AuditLog(user_id=user.id, action="login.denied_location", target=user.primary_email,
                                details=f"{error} (lat={lat}, lng={lng})"))
        db.session.commit()
        flash(error, "danger")
        return render_template("staff/login.html", email=email), 403

    session.clear()
    login_user(user)
    session.permanent = True
    session["login_lat"], session["login_lng"] = lat, lng
    user.last_login_at = now()
    db.session.commit()

    if user.must_change_password:
        flash("Please set a new password before you continue.", "warning")
        return redirect(url_for("auth.change_password"))
    return redirect(_safe_next(request.args.get("next")) or url_for("dashboard.index"))


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    idle = request.args.get("reason") == "idle"
    logout_user()
    session.clear()
    if idle:
        flash("You were logged out after %d minutes without activity. Log in again to continue."
              % (current_app.permanent_session_lifetime.total_seconds() // 60), "warning")
        return redirect(url_for("auth.login"))
    flash("You have been logged out.", "info")
    return redirect(url_for("main.home"))


@auth_bp.route("/keep-alive", methods=["POST"])
def keep_alive():
    """Called by the 'Stay logged in' button: any request refreshes the session, so this just answers
    whether the person is still logged in (204) or the session has already ended (401)."""
    if not current_user.is_authenticated:
        return "", 401
    session.modified = True
    return "", 204


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current_password") or ""
        new = request.form.get("new_password") or ""
        confirm = request.form.get("confirm_password") or ""
        if not current_user.check_password(current):
            flash("Your current password is not correct.", "danger")
        elif password_problem(new):
            flash(password_problem(new), "danger")
        elif new != confirm:
            flash("The new passwords do not match.", "danger")
        elif new == current:
            flash("Choose a password different from the current one.", "danger")
        else:
            current_user.set_password(new)
            current_user.must_change_password = False
            db.session.add(AuditLog(user_id=current_user.id, action="password.changed", target=current_user.primary_email))
            db.session.commit()
            flash("Password updated.", "success")
            return redirect(url_for("user.profile"))
    return render_template("profile/change_password.html")


def password_problem(pwd):
    if len(pwd) < 8 or pwd.isdigit() or pwd.isalpha():
        return "Use at least 8 characters with letters and numbers."
    return None


# ------------------------------------------------------------------ forgot password (owner only, with a one-time code)
@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("auth.change_password"))
    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip()[:150]
        channel = request.form.get("channel")
        channels = reset.available_channels()
        if not identifier or channel not in dict(channels):
            flash("Enter your e-mail or cellphone number and choose where to send the code.", "danger")
            return render_template("staff/forgot_password.html", channels=channels,
                                   identifier=identifier, channel=channel), 400
        reset.start(identifier, channel)
        flash("If an account matches and has that contact detail saved, a 6-digit code is on its way. "
              "It expires in %d minutes." % current_app.config["OTP_TTL_MINUTES"], "info")
        return redirect(url_for("auth.reset_code"))
    return render_template("staff/forgot_password.html", channels=reset.available_channels(), channel="email")


@auth_bp.route("/forgot-password/code", methods=["GET", "POST"])
def reset_code():
    if reset.pending() is None:
        flash("Start by asking for a reset code.", "warning")
        return redirect(url_for("auth.forgot_password"))
    if request.method == "POST":
        ok, error = reset.verify(request.form.get("code"))
        if ok:
            return redirect(url_for("auth.reset_new_password"))
        flash(error, "danger")
        if reset.pending() is None:
            return redirect(url_for("auth.forgot_password"))
        return render_template("staff/reset_code.html", sent_to=(reset.pending() or {}).get("hint")), 400
    return render_template("staff/reset_code.html", sent_to=reset.pending().get("hint"))


@auth_bp.route("/forgot-password/new", methods=["GET", "POST"])
def reset_new_password():
    user = reset.verified_user()
    if user is None:
        flash("Your reset has expired. Ask for a new code.", "warning")
        return redirect(url_for("auth.forgot_password"))
    if request.method == "POST":
        new = request.form.get("new_password") or ""
        confirm = request.form.get("confirm_password") or ""
        if password_problem(new):
            flash(password_problem(new), "danger")
        elif new != confirm:
            flash("The passwords do not match.", "danger")
        elif user.check_password(new):
            flash("Choose a password different from your old one.", "danger")
        else:
            reset.complete(user, new)
            flash("Your password has been reset. You can log in now.", "success")
            return redirect(url_for("auth.login"))
        return render_template("staff/reset_new_password.html"), 400
    return render_template("staff/reset_new_password.html")
