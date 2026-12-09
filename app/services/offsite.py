"""Off-site work periods: when an approved request covers today, location and clock-out time aren't checked."""
from flask import g

from app.models import OffsiteRequest
from app.utils.timeutil import today


def active_request(user, day=None):
    """The approved request covering `day` (default today) for this user, or None."""
    if user is None or getattr(user, "id", None) is None:
        return None
    day = day or today()
    cache = g.setdefault("_offsite_cache", {})
    key = (user.id, day)
    if key not in cache:
        cache[key] = (OffsiteRequest.query
                      .filter(OffsiteRequest.user_id == user.id,
                              OffsiteRequest.status.in_(["approved", "ended"]),
                              OffsiteRequest.start_date <= day, OffsiteRequest.end_date >= day)
                      .order_by(OffsiteRequest.start_date).first())
    return cache[key]


def overlapping(user, start, end, exclude_id=None):
    """A pending or approved request of this user that overlaps start..end."""
    q = OffsiteRequest.query.filter(OffsiteRequest.user_id == user.id,
                                    OffsiteRequest.status.in_(["pending", "approved", "ended"]),
                                    OffsiteRequest.start_date <= end, OffsiteRequest.end_date >= start)
    if exclude_id:
        q = q.filter(OffsiteRequest.id != exclude_id)
    return q.first()


def forget(user):
    """Drop cached lookups after a request changed in this request cycle."""
    cache = g.get("_offsite_cache")
    if cache:
        for key in [k for k in cache if k[0] == user.id]:
            cache.pop(key, None)
