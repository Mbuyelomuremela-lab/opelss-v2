import os
import uuid

import click
from flask import Flask, render_template
from flask_login import current_user
from flask_wtf.csrf import CSRFError

from .config import Config
from .extensions import db, migrate, login_manager, csrf


def create_app(config_object=Config):
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(config_object)
    if app.config.get("IS_VERCEL"):
        missing = [n for n, v in (("SECRET_KEY", app.config.get("SECRET_KEY")),
                                  ("DATABASE_URI or DATABASE_URL", app.config.get("SQLALCHEMY_DATABASE_URI"))) if not v]
        if missing:
            raise RuntimeError("Missing environment variables on Vercel: " + ", ".join(missing))
    if app.config.get("BEHIND_PROXY"):
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    try:
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    except OSError:
        pass  # read-only disk: uploads then need Azure Blob storage

    db.init_app(app=app)

    # import models
    from . import models  # noqa: F401  (registers every table for flask-migrate)
    from .models import User

    migrate.init_app(app=app, db=db)
    csrf.init_app(app)

    login_manager.init_app(app=app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access the staff site."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, uuid.UUID(user_id))
        except ValueError:
            return None

    # register blueprints
    from app.routes import ALL_BLUEPRINTS
    for bp in ALL_BLUEPRINTS:
        app.register_blueprint(bp)

    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_cli(app)
    return app


def _register_template_helpers(app):
    from .models import choices
    from .utils import timeutil

    @app.context_processor
    def inject_helpers():
        def can(*codes):
            return current_user.is_authenticated and current_user.can(*codes)

        def can_any(*codes):
            return current_user.is_authenticated and current_user.can_any(*codes)

        return {"can": can, "can_any": can_any, "choices": choices, "label": choices.label,
                "now": timeutil.now}

    app.jinja_env.filters["dt"] = timeutil.fmt_dt
    app.jinja_env.filters["d"] = timeutil.fmt_date
    app.jinja_env.filters["t"] = timeutil.fmt_time

    badge_colours = {
        # generic statuses -> bootstrap colour
        "open": "warning", "pending": "warning", "submitted": "warning", "awaiting": "info", "todo": "secondary",
        "assigned": "info", "acknowledged": "info", "in_progress": "primary", "approved": "success",
        "attended": "success", "resolved": "success", "done": "success", "completed": "success",
        "available": "success", "returned": "secondary", "closed": "secondary", "draft": "secondary",
        "declined": "danger", "absent": "danger", "ended": "secondary", "cancelled": "dark", "blocked": "danger",
        "on_loan": "warning", "booked": "info", "in_use": "primary", "under_repair": "warning",
        "missing": "danger", "written_off": "dark",
        "new": "success", "good": "success", "fair": "info", "poor": "warning", "damaged": "danger",
        "non_functional": "danger", "low": "secondary", "normal": "info", "medium": "warning",
        "high": "danger", "critical": "dark", "urgent": "danger",
    }

    @app.template_filter("badge")
    def badge(value):
        return badge_colours.get(value, "secondary")


def _register_error_handlers(app):
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/error.html", code=403, title="Not allowed",
                               message="You don't have permission to do that. Ask an administrator to grant it."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/error.html", code=404, title="Not found",
                               message="The page or record you're looking for doesn't exist."), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("errors/error.html", code=413, title="File too large",
                               message=f"Uploads are limited to {app.config['MAX_CONTENT_LENGTH'] // (1024 * 1024)} MB."), 413

    @app.errorhandler(CSRFError)
    def csrf_error(e):
        return render_template("errors/error.html", code=400, title="Form expired",
                               message="The form expired. Go back, refresh the page and try again."), 400


def _register_cli(app):
    @app.cli.command("init-system")
    @click.option("--email", prompt="Admin e-mail", help="Login e-mail of the default admin account")
    @click.option("--name", default="System Administrator", show_default=True)
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True,
                  help="Password for the admin account")
    @click.option("--reset-role-permissions", is_flag=True,
                  help="Put the default permissions back on the built-in roles")
    def init_system(email, name, password, reset_role_permissions):
        """Create permissions, default roles, the HQ site and the default admin account."""
        from .models import User
        from .services.permissions import sync_permissions, seed_roles, ensure_hq_site

        if len(password) < 8:
            raise click.BadParameter("Use at least 8 characters.", param_hint="--password")
        sync_permissions()
        seed_roles(reset=reset_role_permissions)
        hq = ensure_hq_site()
        email = email.strip().lower()
        admin = User.query.filter_by(primary_email=email).first()
        if admin is None:
            admin = User(primary_email=email, full_name=name)
            db.session.add(admin)
            click.echo(f"Created admin account {email}")
        else:
            click.echo(f"Updated existing account {email} to admin")
        admin.is_admin = True
        admin.active = True
        admin.site = admin.site or hq
        admin.set_password(password)
        db.session.commit()
        click.echo("Permissions, roles and HQ site are ready.")

    @app.cli.command("test-email")
    @click.argument("to")
    def test_email(to):
        """Send a test e-mail with the current MAIL_* settings."""
        from .services.emails import send_message
        backend = app.config["MAIL_BACKEND"]
        ok = send_message(to, "OPELSS test e-mail",
                          heading="E-mail is working",
                          intro=["This is a test message from OPELSS. If you can read this, e-mail is set up "
                                 "correctly."],
                          details=[("Mail backend", backend), ("Server", app.config.get("MAIL_SERVER") or "-"),
                                   ("Sender", app.config.get("MAIL_DEFAULT_SENDER") or "-")],
                          callout="Found this in Spam? Mark it 'Not spam' so OPELSS messages reach the inbox.",
                          tone="success")
        click.echo(f"{'Sent' if ok else 'FAILED'} via {backend}" + ("" if ok else ": see the error above / in the log"))
        raise SystemExit(0 if ok else 1)

    @app.cli.command("test-sms")
    @click.argument("number")
    def test_sms(number):
        """Send a test SMS with the current SMS_* settings."""
        from .services.sms import send_sms, to_e164
        backend = app.config["SMS_BACKEND"]
        ok = send_sms(number, "OPELSS test SMS: if you can read this, SMS is set up correctly.")
        click.echo(f"{'Sent' if ok else 'FAILED'} to {to_e164(app.config['SMS_REDIRECT_TO'] or number, app.config['SMS_COUNTRY_CODE'])} "
                   f"via {backend}" + ("" if ok else ": see the error above / in the log"))
        raise SystemExit(0 if ok else 1)

    @app.cli.command("storage-sync")
    def storage_sync_cmd():
        """Count the files already in storage (Azure Blob container or local folder)."""
        from .services import storage
        added, removed, total = storage.sync_from_backend()
        u = storage.usage()
        click.echo(f"{storage.backend()}: {total} files, {added} newly counted, {removed} gone. "
                   f"Using {storage.human(u['used'])} of {storage.human(u['limit'])} ({u['used_pct']}%).")

    @app.cli.command("storage-status")
    def storage_status_cmd():
        """Show storage use and this month's operations."""
        from .services import storage
        u = storage.usage()
        click.echo(f"backend {u['backend']} | stored {storage.human(u['used'])} of {storage.human(u['limit'])} "
                   f"({u['used_pct']}%), {u['files']} files | {u['month']}: writes {u['writes']}/{u['write_limit']}, "
                   f"reads {u['reads']}/{u['read_limit']}, refused {u['refused']}")

    @app.cli.command("sync-permissions")
    def sync_permissions_cmd():
        """Add new permission codes after an upgrade (keeps role assignments)."""
        from .services.permissions import sync_permissions, seed_roles
        sync_permissions()
        seed_roles(reset=False)
        db.session.commit()
        click.echo("Permissions synced.")
