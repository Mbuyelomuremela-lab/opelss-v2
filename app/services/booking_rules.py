"""How many times a student may rebook micro-teaching after being marked absent.

A student gets `chances` regular rebooking chances, then `grace` final grace chances. Both numbers are
stored in app_settings and changed by users with the bookings.settings permission.
"""
from flask import g, has_app_context

from app.extensions import db
from app.models.choices import MAX_RESCHEDULES_AFTER_ABSENCE

KEY_CHANCES = "booking.max_chances"
KEY_GRACE = "booking.grace_chances"
DEFAULT_CHANCES = MAX_RESCHEDULES_AFTER_ABSENCE  # 3
DEFAULT_GRACE = 1
LIMITS = {"chances": (0, 10), "grace": (0, 5)}


def _load():
    from app.models.settings import AppSetting
    values = {s.key: s.value for s in AppSetting.query.filter(AppSetting.key.in_([KEY_CHANCES, KEY_GRACE])).all()}

    def as_int(key, default):
        try:
            return int(values.get(key, default))
        except (TypeError, ValueError):
            return default

    chances, grace = as_int(KEY_CHANCES, DEFAULT_CHANCES), as_int(KEY_GRACE, DEFAULT_GRACE)
    return {"chances": chances, "grace": grace, "total": chances + grace}


def rules():
    """{'chances': 3, 'grace': 1, 'total': 4}, read once per request."""
    if not has_app_context():
        return {"chances": DEFAULT_CHANCES, "grace": DEFAULT_GRACE, "total": DEFAULT_CHANCES + DEFAULT_GRACE}
    if "_booking_rules" not in g:
        g._booking_rules = _load()
    return g._booking_rules


def save_rules(chances, grace, user):
    from app.models.settings import AppSetting
    for key, value in ((KEY_CHANCES, chances), (KEY_GRACE, grace)):
        setting = db.session.get(AppSetting, key)
        if setting is None:
            setting = AppSetting(key=key, value=str(value))
            db.session.add(setting)
        setting.value, setting.updated_by_id = str(value), user.id
    g.pop("_booking_rules", None)


def describe(count):
    """Label for the n-th rebooking after an absence, e.g. 'chance 2 of 3' or 'grace chance 1 of 1'."""
    r = rules()
    if count <= r["chances"]:
        return f"chance {count} of {r['chances']}"
    return f"grace chance {count - r['chances']} of {r['grace']}"
