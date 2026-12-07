from datetime import datetime, date
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Africa/Johannesburg")


def now() -> datetime:
    """Current South African time, stored as a naive datetime."""
    return datetime.now(LOCAL_TZ).replace(tzinfo=None)


def today() -> date:
    return now().date()


def fmt_dt(value, fmt="%d %b %Y %H:%M"):
    if not value:
        return "—"
    return value.strftime(fmt)


def fmt_date(value, fmt="%d %b %Y"):
    if not value:
        return "—"
    return value.strftime(fmt)


def fmt_time(value, fmt="%H:%M"):
    if not value:
        return "—"
    return value.strftime(fmt)
