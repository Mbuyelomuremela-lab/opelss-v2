"""Self-service password reset for staff, with a one-time code.

The person names their account (login e-mail, secondary e-mail or cellphone) and picks where the code
goes: their login e-mail, their secondary e-mail or an SMS to their cellphone. The code always goes to
a contact detail already saved on the account, never to an address typed on the page.

Every answer is the same whether or not an account matched, so the page can't be used to find out who
has an account. Codes are random 6-digit numbers stored only as hashes, single-use, short-lived, with a
limited number of wrong guesses, and a limited number of codes per account per hour.
"""
import re
import secrets
import uuid
from datetime import datetime, timedelta

from flask import current_app, request, session, url_for
from sqlalchemy import func, or_
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models import AuditLog, PasswordResetOTP, User
from app.services.emails import send_message
from app.services.sms import send_sms
from app.utils.timeutil import now

SESSION_KEY = "pw_reset"
CHANNELS = [("email", "My login e-mail"), ("secondary", "My secondary e-mail"), ("sms", "SMS to my cellphone")]


def available_channels():
    """The ways a code can really be delivered: SMS only once a gateway is set (SMS_BACKEND other than console)."""
    sms_ready = (current_app.config.get("SMS_BACKEND") or "console").lower() != "console"
    return [c for c in CHANNELS if c[0] != "sms" or sms_ready]
RESEND_SECONDS = 60
MAX_CODES_PER_HOUR = 5
NEW_PASSWORD_MINUTES = 10


def phone_variants(raw):
    """0721234567, +27721234567 and 27721234567 are the same South African number."""
    digits = re.sub(r"\D", "", raw or "")
    if not digits:
        return []
    if digits.startswith("27") and len(digits) == 11:
        local = "0" + digits[2:]
    elif len(digits) == 9:
        local = "0" + digits
    else:
        local = digits
    forms = {digits, local}
    if local.startswith("0"):
        forms |= {"27" + local[1:], "+27" + local[1:]}
    return sorted(forms)


def find_user(identifier):
    identifier = (identifier or "").strip()
    if not identifier:
        return None
    if "@" in identifier:
        email = identifier.lower()
        return User.query.filter(or_(func.lower(User.primary_email) == email,
                                     func.lower(User.secondary_email) == email)).first()
    variants = phone_variants(identifier)
    if len(re.sub(r"\D", "", identifier)) < 9:
        return None
    return User.query.filter(User.cellphone_number.in_(variants)).first() if variants else None


def destination(user, channel):
    if channel == "email":
        return user.primary_email
    if channel == "secondary":
        return user.secondary_email
    if channel == "sms":
        return user.cellphone_number
    return None


def mask(value, channel):
    if not value:
        return ""
    if channel == "sms":
        digits = re.sub(r"\D", "", value)
        return "*" * max(len(digits) - 3, 0) + digits[-3:]
    name, _, domain = value.partition("@")
    return (name[:1] + "***" + (name[-1:] if len(name) > 2 else "")) + "@" + domain


def _client_ip():
    return (request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip())[:64]


def sent_to_hint(identifier, channel):
    """Where to look for the code, built only from what the person typed and chose, never from the account,
    so the page still doesn't reveal whether an account exists."""
    ident = (identifier or "").strip().lower()
    label = {"email": "your login e-mail", "secondary": "your secondary e-mail",
             "sms": "your cellphone"}.get(channel, "your contact detail")
    if channel == "email" and "@" in ident:
        return f"{ident} ({label}, if that is the address you log in with)"
    if channel == "secondary" and "@" in ident:
        return f"{ident} ({label}, if that is the secondary e-mail on your account)"
    return f"{label} saved on your account (you entered: {ident})"


def start(identifier, channel):
    """Send a code if the account and contact detail exist. Always returns None: callers show one
    generic message, so nobody can tell from the page whether an account exists."""
    session.pop(SESSION_KEY, None)
    user = find_user(identifier)
    dest = destination(user, channel) if user is not None and user.active else None
    state = {"rid": None, "at": now().isoformat(), "tries": 0, "hint": sent_to_hint(identifier, channel)}
    if dest:
        rid = _issue(user, channel, dest)
        state["rid"] = rid
    session[SESSION_KEY] = state


def _issue(user, channel, dest):
    recent = (PasswordResetOTP.query.filter_by(user_id=user.id)
              .order_by(PasswordResetOTP.created_at.desc()).first())
    if recent and (now() - recent.created_at).total_seconds() < RESEND_SECONDS and not recent.used:
        return recent.id  # don't send again yet; the last code still works
    hour_ago = now() - timedelta(hours=1)
    if PasswordResetOTP.query.filter(PasswordResetOTP.user_id == user.id,
                                     PasswordResetOTP.created_at >= hour_ago).count() >= MAX_CODES_PER_HOUR:
        db.session.add(AuditLog(user_id=user.id, action="password.reset_throttled", target=user.primary_email,
                                details=f"ip={_client_ip()}"))
        db.session.commit()
        return None
    PasswordResetOTP.query.filter_by(user_id=user.id, used=False).update({"used": True})
    code = f"{secrets.randbelow(1_000_000):06d}"
    ttl = current_app.config["OTP_TTL_MINUTES"]
    otp = PasswordResetOTP(user_id=user.id, channel=channel, code_hash=generate_password_hash(code),
                           request_ip=_client_ip(), expires_at=now() + timedelta(minutes=ttl))
    db.session.add(otp)
    db.session.add(AuditLog(user_id=user.id, action="password.reset_requested", target=user.primary_email,
                            details=f"code sent by {channel} to {mask(dest, channel)}; ip={_client_ip()}"))
    db.session.commit()
    if channel == "sms":
        sent = send_sms(dest, f"OPELSS password reset code: {code}. It expires in {ttl} min. Never share this code.")
    else:
        sent = send_message(dest, f"{code} is your OPELSS password reset code",
                            preheader=f"Your reset code is {code}. It expires in {ttl} minutes.",
                            heading="Reset your password",
                            greeting=f"Hello {user.full_name}," if user.full_name else None,
                            intro=["Someone asked to reset the password of your OPELSS staff account. "
                                   "Enter this code on the reset page:"],
                            code=code,
                            code_note=f"The code expires in {ttl} minutes and can only be used once.",
                            callout="Never share this code with anyone, including OPELSS staff or administrators.",
                            tone="warning",
                            outro=["Didn't ask for this? Ignore this e-mail: your password stays the same."])
    if not sent:
        # the page still answers the same way (it must not reveal whether the account exists), but the dead code
        # is retired so the person can ask again straight away, and the failure is on record for the admins
        otp.used = True
        otp.created_at = now() - timedelta(seconds=RESEND_SECONDS)
        db.session.add(AuditLog(user_id=user.id, action="password.reset_send_failed", target=user.primary_email,
                                details=f"could not send the code by {channel} to {mask(dest, channel)}"))
        db.session.commit()
        return None
    return otp.id


def pending():
    """The reset in progress in this browser, or None."""
    state = session.get(SESSION_KEY)
    if not state:
        return None
    try:
        started = datetime.fromisoformat(state["at"])
    except (KeyError, ValueError):
        session.pop(SESSION_KEY, None)
        return None
    if (now() - started).total_seconds() > current_app.config["OTP_TTL_MINUTES"] * 60 + 60:
        session.pop(SESSION_KEY, None)
        return None
    return state


def verify(code):
    """Return (ok, error)."""
    state = pending()
    if state is None:
        return False, "This reset has expired. Start again."
    max_attempts = current_app.config["OTP_MAX_ATTEMPTS"]
    state["tries"] = state.get("tries", 0) + 1
    session[SESSION_KEY] = state
    if state["tries"] > max_attempts:
        session.pop(SESSION_KEY, None)
        return False, "Too many wrong attempts. Start again to get a new code."
    otp = db.session.get(PasswordResetOTP, state["rid"]) if state.get("rid") else None
    if otp is None or otp.used or otp.expires_at < now() or otp.attempts >= max_attempts:
        return False, "That code is not correct or has expired."
    if not check_password_hash(otp.code_hash, (code or "").strip()):
        otp.attempts += 1
        if otp.attempts >= max_attempts:
            otp.used = True
        db.session.commit()
        return False, "That code is not correct or has expired."
    otp.used = True
    db.session.commit()
    session[SESSION_KEY] = {"uid": str(otp.user_id), "verified_at": now().isoformat()}
    return True, None


def verified_user():
    state = session.get(SESSION_KEY) or {}
    if not state.get("uid"):
        return None
    try:
        at = datetime.fromisoformat(state["verified_at"])
    except (KeyError, ValueError):
        return None
    if (now() - at).total_seconds() > NEW_PASSWORD_MINUTES * 60:
        session.pop(SESSION_KEY, None)
        return None
    user = db.session.get(User, uuid.UUID(state["uid"]))
    return user if user is not None and user.active else None


def complete(user, new_password):
    user.set_password(new_password)
    user.must_change_password = False
    PasswordResetOTP.query.filter_by(user_id=user.id, used=False).update({"used": True})
    db.session.add(AuditLog(user_id=user.id, action="password.reset_by_owner", target=user.primary_email,
                            details=f"reset with a one-time code; ip={_client_ip()}"))
    db.session.commit()
    session.pop(SESSION_KEY, None)
    send_message(user.primary_email, "Your OPELSS password was changed",
                 preheader="The password of your OPELSS account was just changed.",
                 heading="Your password was changed",
                 greeting=f"Hello {user.full_name}," if user.full_name else None,
                 intro=["The password of your OPELSS staff account was just reset using a one-time code."],
                 details=[("When", now().strftime("%A, %d %B %Y at %H:%M")), ("Account", user.primary_email)],
                 callout="If this wasn't you, contact your administrator immediately.", tone="danger",
                 button=("Log in", url_for("auth.login", _external=True)))
