"""Uploaded files: Azure Blob storage when AZURE_STORAGE_CONNECTION_STRING is set, else the local folder.

Azure's free allowance must never be exceeded, so every file is counted before it is accepted:

* bytes stored  - each file is a row in stored_files; uploads that would pass STORAGE_LIMIT_GB are refused;
* writes/month  - every upload (and every listing) is counted; uploads stop at STORAGE_MONTHLY_WRITE_LIMIT;
* reads/month   - counted and warned about, never blocked. Files are served with long browser caching
                  and an ETag, so the same picture is not downloaded from Azure again and again.

Admins get an e-mail when storage or monthly operations reach 80 %, 90 % and 100 %, and a notice on the
dashboard; the admin "Storage" page shows the figures. When a limit is reached the app keeps working:
only new uploads are refused, with a clear message.

Book-keeping is written in its own transaction, so a form that fails after the file was stored still
counts the file (it shows up as "unused" on the storage page and can be removed there).
"""
import io
import logging
import mimetypes
import os
import uuid
from datetime import timedelta

from flask import abort, current_app, request, send_from_directory, make_response
from sqlalchemy import text
from werkzeug.utils import secure_filename

from app.extensions import db
from app.utils.helpers import IMAGE_EXTENSIONS, DOCUMENT_EXTENSIONS  # noqa: F401  (re-exported)
from app.utils.timeutil import now

log = logging.getLogger(__name__)

WARN_LEVELS = (80, 90, 100)
CACHE_SECONDS = 365 * 24 * 3600   # keys are random and never reused, so a file never changes
IMAGE_MAX_SIDE = 1600             # photos are shrunk to this before storing
IMAGE_SHRINK_ABOVE = 400 * 1024   # ... when bigger than this


class StorageFull(ValueError):
    """An upload was refused because a storage limit was reached (message is shown to the user)."""


# ------------------------------------------------------------------ settings
def backend():
    return "azure" if current_app.config.get("AZURE_STORAGE_CONNECTION_STRING") else "local"


def limits():
    cfg = current_app.config
    return {"bytes": int(float(cfg["STORAGE_LIMIT_GB"]) * 1024 ** 3),
            "writes": int(cfg["STORAGE_MONTHLY_WRITE_LIMIT"]),
            "reads": int(cfg["STORAGE_MONTHLY_READ_LIMIT"])}


def _month():
    return now().strftime("%Y-%m")


_container_cache = {}


def _container():
    cfg = current_app.config
    key = (cfg["AZURE_STORAGE_CONNECTION_STRING"], cfg["AZURE_STORAGE_CONTAINER"])
    if key not in _container_cache:
        from azure.storage.blob import BlobServiceClient
        service = BlobServiceClient.from_connection_string(key[0], connection_timeout=10, read_timeout=60)
        _container_cache[key] = service.get_container_client(key[1])
    return _container_cache[key]


def _local_root():
    root = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(root, exist_ok=True)
    return root


def _local_path(key):
    root = os.path.normpath(_local_root())
    path = os.path.normpath(os.path.join(root, key))
    if not path.startswith(root + os.sep):
        return None
    return path


# ------------------------------------------------------------------ book-keeping (own transaction)
def _bump(**counts):
    """Add to this month's operation counters, committed at once whatever the request does later."""
    cols = [c for c in ("writes", "reads", "deletes", "refused") if counts.get(c)]
    if not cols:
        return
    sets = ", ".join(f"{c} = storage_months.{c} + :{c}" for c in cols)
    params = {"m": _month(), **{c: int(counts[c]) for c in cols}}
    values = ", ".join(f":{c}" if c in cols else "0" for c in ("writes", "reads", "deletes", "refused"))
    try:
        with db.engine.begin() as conn:
            conn.execute(text(f"INSERT INTO storage_months (month, writes, reads, deletes, refused, ops_warned) "
                              f"VALUES (:m, {values}, 0) ON CONFLICT (month) DO UPDATE SET {sets}"), params)
    except Exception:  # counting must never break the page
        log.exception("storage: could not update the monthly counters")


def _record(key, folder, size, content_type, original_name, user_id):
    with db.engine.begin() as conn:
        conn.execute(text("INSERT INTO stored_files (key, folder, size_bytes, content_type, original_name, "
                          "uploaded_by_id, created_at) VALUES (:k, :f, :s, :c, :o, :u, :t) "
                          "ON CONFLICT (key) DO UPDATE SET size_bytes = EXCLUDED.size_bytes"),
                     {"k": key, "f": folder, "s": size, "c": content_type, "o": (original_name or "")[:255] or None,
                      "u": user_id, "t": now()})


def _forget(key):
    with db.engine.begin() as conn:
        conn.execute(text("DELETE FROM stored_files WHERE key = :k"), {"k": key})


def usage():
    """Current figures for the storage page, the dashboard notice and the limit checks."""
    lim = limits()
    with db.engine.connect() as conn:
        used, files = conn.execute(text("SELECT COALESCE(SUM(size_bytes), 0), COUNT(*) FROM stored_files")).one()
        row = conn.execute(text("SELECT writes, reads, deletes, refused, ops_warned FROM storage_months "
                                "WHERE month = :m"), {"m": _month()}).first()
    used, files = int(used or 0), int(files or 0)  # SUM() comes back as Decimal
    writes, reads, deletes, refused, ops_warned = row or (0, 0, 0, 0, 0)
    pct = lambda a, b: round(100.0 * a / b, 1) if b else 0.0  # noqa: E731
    return {"backend": backend(), "month": _month(), "used": int(used), "files": int(files),
            "limit": lim["bytes"], "free": max(lim["bytes"] - int(used), 0), "used_pct": pct(used, lim["bytes"]),
            "writes": writes, "write_limit": lim["writes"], "writes_pct": pct(writes, lim["writes"]),
            "reads": reads, "read_limit": lim["reads"], "reads_pct": pct(reads, lim["reads"]),
            "deletes": deletes, "refused": refused, "ops_warned": ops_warned}


def _level(pct):
    return max([lv for lv in WARN_LEVELS if pct >= lv], default=0)


def alert(u=None):
    """The notice admins see on the dashboard, or None while everything is below 80 %."""
    u = u or usage()
    msgs = []
    if u["used_pct"] >= 80:
        msgs.append(f"file storage is {u['used_pct']:.0f}% full ({human(u['used'])} of {human(u['limit'])})")
    if u["writes_pct"] >= 80:
        msgs.append(f"{u['writes_pct']:.0f}% of this month's uploads are used ({u['writes']:,} of {u['write_limit']:,})")
    if u["reads_pct"] >= 80:
        msgs.append(f"{u['reads_pct']:.0f}% of this month's free file downloads are used")
    if not msgs:
        return None
    top = max(u["used_pct"], u["writes_pct"])
    sentence = "; ".join(msgs)
    return {"level": "danger" if top >= 90 else "warning", "messages": msgs,
            "text": sentence[0].upper() + sentence[1:] + ".",
            "blocked": u["used_pct"] >= 100 or u["writes_pct"] >= 100}


def check_warnings(u=None):
    """E-mail the admins the first time storage or monthly operations pass 80 / 90 / 100 %."""
    try:
        u = u or usage()
        store_level = _level(u["used_pct"])
        ops_level = _level(max(u["writes_pct"], u["reads_pct"]))
        with db.engine.begin() as conn:
            row = conn.execute(text("SELECT value FROM app_settings WHERE key = 'storage.warned_level'")).first()
            warned = int(row[0]) if row else 0
            send_store = store_level > warned
            if store_level != warned:  # also lowers it again after a clean-up, so the next rise warns again
                conn.execute(text("INSERT INTO app_settings (key, value, updated_at) VALUES ('storage.warned_level', :v, :t) "
                                  "ON CONFLICT (key) DO UPDATE SET value = :v, updated_at = :t"),
                             {"v": str(store_level), "t": now()})
            send_ops = ops_level > u["ops_warned"]
            if send_ops:
                conn.execute(text("UPDATE storage_months SET ops_warned = :v WHERE month = :m"),
                             {"v": ops_level, "m": u["month"]})
        if send_store or send_ops:
            _email_admins(u, store_level if send_store else 0, ops_level if send_ops else 0)
    except Exception:
        log.exception("storage: warning check failed")


def _email_admins(u, store_level, ops_level):
    from flask import url_for
    from app.models import User
    from app.services.emails import send_message

    worst = max(store_level, ops_level)
    if worst >= 100:
        heading, tone = "Uploads are paused: a storage limit was reached", "danger"
    else:
        heading, tone = f"File storage is above {worst}%", "danger" if worst >= 90 else "warning"
    intro = []
    if store_level:
        intro.append(f"OPELSS file storage is {u['used_pct']:.1f}% full: {human(u['used'])} of the "
                     f"{human(u['limit'])} limit.")
    if ops_level:
        intro.append(f"This month ({u['month']}) {u['writes']:,} of {u['write_limit']:,} uploads and "
                     f"{u['reads']:,} of {u['read_limit']:,} file downloads have been used.")
    intro.append("The limits keep OPELSS inside Azure's free allowance. When one is reached, new uploads are "
                 "refused but everything else keeps working. Monthly counts start again on the 1st.")
    try:
        link = url_for("admin.storage", _external=True)
    except RuntimeError:
        link = None
    for admin in User.query.filter_by(is_admin=True, active=True).all():
        send_message(admin.primary_email, f"OPELSS storage: {heading}", heading=heading, tone=tone,
                     greeting=f"Hi {admin.full_name.split(' ')[0] if admin.full_name else ''}".strip(),
                     intro=intro,
                     details=[("Stored", f"{human(u['used'])} of {human(u['limit'])} ({u['used_pct']:.1f}%)"),
                              ("Files", f"{u['files']:,}"),
                              ("Uploads this month", f"{u['writes']:,} of {u['write_limit']:,}"),
                              ("Downloads this month", f"{u['reads']:,} of {u['read_limit']:,}")],
                     callout="Free space: remove unused files on the Storage page, or delete old photos and "
                             "documents that are no longer needed.",
                     button=("Open the Storage page", link) if link else None)


def human(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# ------------------------------------------------------------------ upload / delete / serve
def _shrink_image(data, ext):
    """Make phone photos small (max 1600 px, sensible quality). Returns (bytes, ext)."""
    original_ext = ext
    if ext not in ("jpg", "jpeg", "png", "webp") or len(data) <= IMAGE_SHRINK_ABOVE:
        return data, ext
    try:
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE))
        out = io.BytesIO()
        if ext == "png" and img.mode in ("RGBA", "LA", "P"):
            img.save(out, "PNG", optimize=True)
        else:
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            ext = "webp" if ext == "webp" else "jpg"
            img.save(out, "WEBP" if ext == "webp" else "JPEG", quality=82, optimize=True)
        small = out.getvalue()
        return (small, ext) if len(small) < len(data) else (data, original_ext)
    except Exception:
        log.warning("storage: could not shrink an image, storing it as sent", exc_info=True)
        return data, ext


def save_upload(file_storage, folder, allowed=IMAGE_EXTENSIONS):
    """Store an uploaded file and return its key (folder/random.ext), or None when no file was sent.

    Raises ValueError (StorageFull when a limit is reached) with a message to show the user.
    """
    if not file_storage or not file_storage.filename:
        return None
    original = secure_filename(file_storage.filename) or "file"
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in allowed:
        raise ValueError(f"File type .{ext or '?'} is not allowed. Allowed: {', '.join(sorted(allowed))}")
    data = file_storage.read()
    if not data:
        raise ValueError(f"{file_storage.filename} is empty.")
    if ext in IMAGE_EXTENSIONS:
        data, ext = _shrink_image(data, ext)

    u = usage()
    if u["used"] + len(data) > u["limit"]:
        _bump(refused=1)
        check_warnings(u)
        raise StorageFull("File storage is full, so uploads are paused. Everything else still works. "
                          "An administrator has been told and can free space.")
    if u["writes"] + 1 > u["write_limit"]:
        _bump(refused=1)
        check_warnings(u)
        raise StorageFull("This month's upload allowance is used up, so uploads are paused until the 1st. "
                          "Everything else still works.")

    key = f"{folder}/{uuid.uuid4().hex}.{ext}"
    content_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
    try:
        if backend() == "azure":
            from azure.storage.blob import ContentSettings
            _container().upload_blob(key, data, overwrite=False, content_settings=ContentSettings(
                content_type=content_type, cache_control=f"private, max-age={CACHE_SECONDS}, immutable"))
        else:
            path = _local_path(key)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
    except Exception:
        log.exception("storage: upload of %s failed", key)
        raise ValueError("The file could not be saved. Please try again in a moment.")
    finally:
        _bump(writes=1)  # an attempt is an operation too: count it either way

    from flask_login import current_user
    user_id = current_user.id if getattr(current_user, "is_authenticated", False) else None
    _record(key, folder, len(data), content_type, file_storage.filename, user_id)
    check_warnings()
    return key


def delete_upload(key):
    """Remove a stored file (missing files are ignored). Deleting is free on Azure."""
    if not key:
        return
    try:
        if backend() == "azure":
            from azure.core.exceptions import ResourceNotFoundError
            try:
                _container().delete_blob(key)
            except ResourceNotFoundError:
                pass
        else:
            path = _local_path(key)
            if path and os.path.isfile(path):
                os.remove(path)
        _forget(key)
        _bump(deletes=1)
    except Exception:
        log.exception("storage: could not delete %s", key)


def send_upload(key, download_name=None, as_attachment=False):
    """Response with the file. Browsers keep it for a year (the key never changes), and a repeat
    request with the ETag is answered with 304 without touching Azure."""
    if not key or ".." in key or key.startswith("/"):
        abort(404)
    etag = uuid.uuid5(uuid.NAMESPACE_URL, key).hex
    cache = f"private, max-age={CACHE_SECONDS}, immutable"
    if etag in request.if_none_match:
        resp = make_response("", 304)
        resp.headers["Cache-Control"] = cache
        resp.set_etag(etag)
        return resp
    if backend() == "azure":
        from azure.core.exceptions import ResourceNotFoundError
        try:
            stream = _container().download_blob(key)
            data = stream.readall()
            ctype = stream.properties.content_settings.content_type
        except ResourceNotFoundError:
            abort(404)
        except Exception:
            log.exception("storage: download of %s failed", key)
            abort(503)
        finally:
            _bump(reads=1)
        resp = make_response(data)
        resp.mimetype = ctype or mimetypes.guess_type(key)[0] or "application/octet-stream"
        if download_name or as_attachment:
            from werkzeug.http import dump_options_header
            resp.headers["Content-Disposition"] = dump_options_header(
                "attachment" if as_attachment else "inline", {"filename": download_name or os.path.basename(key)})
    else:
        path = _local_path(key)
        if not path or not os.path.isfile(path):
            abort(404)
        resp = send_from_directory(_local_root(), key, download_name=download_name, as_attachment=as_attachment)
    resp.headers["Cache-Control"] = cache
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.set_etag(etag)
    return resp


# ------------------------------------------------------------------ admin helpers
def referenced_keys():
    """Keys that some record still points at."""
    from app.models import Asset, EventDocument, FaultReport, OffsiteRequest, Profile, TaskUpdate
    keys = set()
    for col in (Asset.photo, FaultReport.photo, Profile.picture_id, EventDocument.filename,
                TaskUpdate.attachment, OffsiteRequest.attachment):
        keys.update(k for (k,) in db.session.query(col).filter(col.isnot(None)).all())
    return keys


def unused_files(min_age_hours=24):
    """Stored files no record points at (e.g. a form that failed after the upload), older than a day."""
    from app.models import StoredFile
    used = referenced_keys()
    cutoff = now() - timedelta(hours=min_age_hours)
    return [f for f in StoredFile.query.filter(StoredFile.created_at < cutoff).all() if f.key not in used]


def sync_from_backend():
    """Rebuild stored_files from what is really in the container / folder. Returns (added, removed, total).

    One listing call per 5,000 files, counted as writes (that is how Azure bills listing)."""
    found = {}
    if backend() == "azure":
        pages = 0
        for page in _container().list_blobs(results_per_page=5000).by_page():
            pages += 1
            for b in page:
                found[b.name] = (b.size, b.content_settings.content_type if b.content_settings else None,
                                 b.creation_time.replace(tzinfo=None) if b.creation_time else now())
        _bump(writes=max(pages, 1))
    else:
        root = _local_root()
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                full = os.path.join(dirpath, name)
                key = os.path.relpath(full, root).replace("\\", "/")
                found[key] = (os.path.getsize(full), mimetypes.guess_type(name)[0], now())
    from app.models import StoredFile
    known = {f.key: f for f in StoredFile.query.all()}
    added = removed = 0
    for key, (size, ctype, created) in found.items():
        if key not in known:
            db.session.add(StoredFile(key=key, folder=key.split("/", 1)[0] if "/" in key else "",
                                      size_bytes=size or 0, content_type=ctype, created_at=created))
            added += 1
        elif known[key].size_bytes != size:
            known[key].size_bytes = size or 0
    for key, f in known.items():
        if key not in found:
            db.session.delete(f)
            removed += 1
    db.session.commit()
    return added, removed, len(found)
