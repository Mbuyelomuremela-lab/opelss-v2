from functools import wraps

from flask import abort, flash, redirect, request, url_for
from flask_login import current_user


def permission_required(*codes, any_of=False):
    """Allow the view only to logged-in staff holding the permission code(s)."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login", next=request.full_path))
            ok = current_user.can_any(*codes) if any_of else current_user.can(*codes)
            if not ok:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login"))
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def scope_query(query, site_column):
    """Limit a query to the user's own site unless they hold scope.all_sites."""
    if current_user.sees_all_sites:
        return query
    if current_user.site_id is None:
        return query.filter(False)
    return query.filter(site_column == current_user.site_id)


def ensure_in_scope(site_id):
    """Abort with 403 if a record belongs to another site and the user is site-bound."""
    if current_user.sees_all_sites:
        return
    if site_id is None or site_id != current_user.site_id:
        abort(403)


def flash_errors(errors):
    for e in errors:
        flash(e, "danger")
