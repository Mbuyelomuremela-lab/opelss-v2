import math
import os
import secrets
import uuid
from datetime import datetime, date, time

from flask import current_app
from werkzeug.utils import secure_filename

from app.utils.timeutil import now

IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
DOCUMENT_EXTENSIONS = IMAGE_EXTENSIONS | {"pdf", "doc", "docx", "xls", "xlsx", "csv", "ppt", "pptx", "txt", "mp4", "zip"}


# ------------------------------------------------------------------ geo
def distance_m(lat1, lng1, lat2, lng2):
    """Great-circle distance in metres (haversine)."""
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def parse_float(value):
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def parse_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_time(value):
    if not value:
        return None
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).time()
        except ValueError:
            continue
    return None


def parse_datetime(value):
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def parse_uuid(value):
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def clean(value, max_len=None):
    value = (value or "").strip()
    if max_len:
        value = value[:max_len]
    return value or None


# ------------------------------------------------------------------ references
def make_reference(prefix):
    """Readable unique-ish reference e.g. ENQ-2612-7K3QX."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "".join(secrets.choice(alphabet) for _ in range(5))
    return f"{prefix}-{now():%y%m}-{code}"


# ------------------------------------------------------------------ uploads
def upload_root():
    root = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(root, exist_ok=True)
    return root


def save_upload(file_storage, folder, allowed=IMAGE_EXTENSIONS):
    """Save an uploaded file under UPLOAD_FOLDER/<folder>/ and return its relative path.

    Returns None when no file was sent. Raises ValueError for a disallowed type.
    """
    if not file_storage or not file_storage.filename:
        return None
    original = secure_filename(file_storage.filename)
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in allowed:
        raise ValueError(f"File type .{ext or '?'} is not allowed. Allowed: {', '.join(sorted(allowed))}")
    target_dir = os.path.join(upload_root(), folder)
    os.makedirs(target_dir, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(target_dir, name))
    return f"{folder}/{name}"


def delete_upload(relative_path):
    if not relative_path:
        return
    path = os.path.normpath(os.path.join(upload_root(), relative_path))
    if path.startswith(os.path.normpath(upload_root())) and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def paginate(query, page=1, per_page=25):
    """Paginate a legacy Model.query without 404-ing on an out-of-range page."""
    return query.paginate(page=page, per_page=per_page, error_out=False)
