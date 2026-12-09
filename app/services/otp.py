"""One-time PINs that confirm a student owns the e-mail address on a booking."""
import secrets
from datetime import timedelta

from flask import current_app, session
from werkzeug.security import generate_password_hash, check_password_hash

from app.extensions import db
from app.models import StudentOTP
from app.services.emails import send_message
from app.utils.timeutil import now

SESSION_KEY = "student_verified"


def issue_otp(email, purpose):
    email = email.strip().lower()
    recent = (StudentOTP.query.filter_by(email=email, purpose=purpose, used=False)
              .order_by(StudentOTP.created_at.desc()).first())
    if recent and (now() - recent.created_at).total_seconds() < 60:
        return False, "A code was sent less than a minute ago. Check your inbox or wait a moment."
    StudentOTP.query.filter_by(email=email, purpose=purpose, used=False).update({"used": True})
    code = f"{secrets.randbelow(1_000_000):06d}"
    ttl = current_app.config["OTP_TTL_MINUTES"]
    otp = StudentOTP(email=email, purpose=purpose, code_hash=generate_password_hash(code),
                     expires_at=now() + timedelta(minutes=ttl))
    db.session.add(otp)
    db.session.commit()
    what = "confirm your micro-teaching booking" if purpose == "book" else "open your micro-teaching booking"
    sent = send_message(email, f"{code} is your OPELSS verification code",
                        preheader=f"Your code is {code}. It expires in {ttl} minutes.",
                        heading="Your verification code",
                        intro=[f"Use this code to {what}:"],
                        code=code,
                        code_note=f"The code expires in {ttl} minutes and can only be used once.",
                        outro=["If you didn't ask for this code, you can ignore this e-mail. Never share the code "
                               "with anyone."])
    if not sent:
        db.session.delete(otp)  # no code went out: don't block a retry with the one-minute wait
        db.session.commit()
        return False, "We couldn't send the code to that e-mail address right now. Check it and try again in a few minutes."
    return True, None


def verify_otp(email, purpose, code):
    email = email.strip().lower()
    otp = (StudentOTP.query.filter_by(email=email, purpose=purpose, used=False)
           .order_by(StudentOTP.created_at.desc()).first())
    if otp is None or otp.expires_at < now():
        return False, "The code has expired. Request a new one."
    if otp.attempts >= current_app.config["OTP_MAX_ATTEMPTS"]:
        otp.used = True
        db.session.commit()
        return False, "Too many wrong attempts. Request a new code."
    if not check_password_hash(otp.code_hash, (code or "").strip()):
        otp.attempts += 1
        db.session.commit()
        return False, "That code is not correct."
    otp.used = True
    db.session.commit()
    session[SESSION_KEY] = {"email": email, "purpose": purpose, "at": now().isoformat()}
    return True, None


def verified_email(purpose, max_minutes=20):
    data = session.get(SESSION_KEY)
    if not data or data.get("purpose") != purpose:
        return None
    from datetime import datetime
    try:
        at = datetime.fromisoformat(data["at"])
    except (KeyError, ValueError):
        return None
    if (now() - at).total_seconds() > max_minutes * 60:
        session.pop(SESSION_KEY, None)
        return None
    return data["email"]


def clear_verification():
    session.pop(SESSION_KEY, None)
