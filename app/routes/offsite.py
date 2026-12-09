"""Off-site work requests.

A staff member who will work away from their site (workshop, training, event...) asks for a period, says
why and where, and may attach an invitation or programme. Someone with attendance.offsite_approve
approves or declines it; nobody approves their own. While an approved period covers the day, login and
clock-in / clock-out skip the location check and clocking out early needs no reason. When the period is
over, the normal checks apply again by themselves. Requests are kept as the record: they are cancelled,
declined or ended, never deleted.
"""
import os

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, send_from_directory
from flask_login import current_user
from sqlalchemy import or_

from app.extensions import db
from app.models import OffsiteRequest, User, AuditLog
from app.models.choices import OFFSITE_REASONS, OFFSITE_STATUSES, OFFSITE_MAX_DAYS, label, values
from app.services import offsite as offsite_service
from app.services.emails import send_message
from app.utils.helpers import (clean, parse_date, paginate, save_upload, make_reference, upload_root,
                               DOCUMENT_EXTENSIONS)
from app.utils.security import permission_required
from app.utils.timeutil import now, today

offsite_bp = Blueprint("offsite", __name__, url_prefix="/staff/off-site")

ATTACHMENT_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp", "pdf", "doc", "docx"}
assert ATTACHMENT_EXTENSIONS <= DOCUMENT_EXTENSIONS


def _approver_scope(query):
    """Approvers see requests from every site with scope.all_sites, otherwise from their own site."""
    if current_user.sees_all_sites:
        return query
    if current_user.site_id is None:
        return query.filter(False)
    return query.filter(OffsiteRequest.site_id == current_user.site_id)


def _can_review(req):
    if req.user_id == current_user.id or not current_user.can("attendance.offsite_approve"):
        return False
    return current_user.sees_all_sites or (req.site_id is not None and req.site_id == current_user.site_id)


def _get(req_id):
    req = db.get_or_404(OffsiteRequest, req_id)
    if req.user_id != current_user.id and not _can_review(req):
        abort(403)
    return req


def _audit(action, req, details=None):
    db.session.add(AuditLog(user_id=current_user.id, action=action, target=f"{req.reference} ({req.user.primary_email})",
                            details=details))


def _period(req):
    if req.start_date == req.end_date:
        return f"{req.start_date:%a %d %b %Y}"
    return f"{req.start_date:%a %d %b} – {req.end_date:%a %d %b %Y}"


def pending_count():
    if not current_user.is_authenticated or not current_user.can("attendance.offsite_approve"):
        return 0
    return (_approver_scope(OffsiteRequest.query)
            .filter(OffsiteRequest.status == "pending", OffsiteRequest.end_date >= today(),
                    OffsiteRequest.user_id != current_user.id).count())


@offsite_bp.app_context_processor
def _inject():
    def offsite_today():
        if not current_user.is_authenticated:
            return None
        return offsite_service.active_request(current_user)
    return {"offsite_pending_count": pending_count, "offsite_today": offsite_today}


def _approvers_for(req):
    users = User.query.filter(User.active.is_(True), User.id != req.user_id).all()
    return [u for u in users if u.primary_email and u.can("attendance.offsite_approve")
            and (u.sees_all_sites or (req.site_id is not None and u.site_id == req.site_id))]


def _request_details(req, with_person=False):
    rows = [("Reference", req.reference)]
    if with_person:
        rows.append(("Staff member", req.user.full_name))
        if req.site is not None:
            rows.append(("Site", req.site.name))
    rows += [("When", f"{_period(req)} ({req.days} day{'s' if req.days != 1 else ''})"),
             ("Reason", label(OFFSITE_REASONS, req.reason)),
             ("Where", req.destination)]
    if with_person:
        rows.append(("Details", req.details))
        if req.attachment:
            rows.append(("Attachment", req.attachment_name or "Yes (open the request to view it)"))
    return rows


def _notify_approvers(req):
    link = url_for("offsite.view", req_id=req.id, _external=True)
    subject = f"Off-site request to review: {req.user.full_name} - {req.reference}"
    for u in _approvers_for(req):
        send_message(u.primary_email, subject,
                     preheader=f"{req.user.full_name} asked to work off-site {_period(req)}.",
                     heading="An off-site request needs your decision",
                     greeting=f"Hello {u.full_name}," if u.full_name else None,
                     intro=[f"{req.user.full_name} asked to work away from their site. Please approve or decline it."],
                     details=_request_details(req, with_person=True),
                     callout="Until it is approved, the normal location and clock-out time checks apply.",
                     tone="info",
                     button=("Review the request", link))


def _notify_requester(req, what):
    if not req.user.primary_email:
        return
    link = url_for("offsite.view", req_id=req.id, _external=True)
    by = current_user.full_name
    note = req.review_note if what in ("approved", "declined") else req.close_note
    details = _request_details(req) + [("Note", note)]
    if what == "approved":
        heading, subject_word, tone = "Your off-site request was approved", "approved", "success"
        intro = [f"{by} approved your off-site request."]
        callout = ("During this period you can log in and clock in / out from where you are, and clock out at any "
                   "time. After the period, the normal location and clock-out time checks apply again.")
    elif what == "declined":
        heading, subject_word, tone = "Your off-site request was declined", "declined", "danger"
        intro = [f"{by} declined your off-site request."]
        callout = "The normal location and clock-out time checks still apply. See the note for the reason."
    elif what == "ended":
        heading, subject_word, tone = "Your off-site period was ended early", "ended", "warning"
        intro = [f"{by} ended your off-site period early."]
        callout = "Today is still covered. From tomorrow the normal location and clock-out time checks apply."
    elif what == "cancelled_by_approver":
        heading, subject_word, tone = "Your off-site request was cancelled", "cancelled", "warning"
        intro = [f"{by} cancelled your approved off-site request before it started."]
        callout = "The normal location and clock-out time checks apply on these days."
    else:
        return
    send_message(req.user.primary_email, f"Off-site request {subject_word} - {req.reference}",
                 preheader=f"{heading} ({_period(req)}).",
                 heading=heading,
                 greeting=f"Dear {req.user.full_name},",
                 intro=intro, details=details, callout=callout, tone=tone,
                 button=("View the request", link))


# ------------------------------------------------------------------ lists
@offsite_bp.route("/")
@permission_required("attendance.offsite_request", "attendance.offsite_approve", any_of=True)
def index():
    args = request.args
    can_review = current_user.can("attendance.offsite_approve")
    view = args.get("view") or ("review" if can_review and not current_user.can("attendance.offsite_request") else "mine")
    if view == "review" and not can_review:
        abort(403)
    if view == "review":
        q = _approver_scope(OffsiteRequest.query).filter(OffsiteRequest.user_id != current_user.id)
        status = args.get("status", "pending")
        if status == "current":
            q = q.filter(OffsiteRequest.status == "approved", OffsiteRequest.start_date <= today(),
                         OffsiteRequest.end_date >= today())
        elif status in values(OFFSITE_STATUSES):
            q = q.filter(OffsiteRequest.status == status)
        term = (args.get("q") or "").strip()
        if term:
            like = f"%{term}%"
            q = q.join(User, OffsiteRequest.user_id == User.id).filter(
                or_(User.full_name.ilike(like), OffsiteRequest.reference.ilike(like), OffsiteRequest.destination.ilike(like)))
        order = OffsiteRequest.start_date if status in ("pending", "current") else OffsiteRequest.start_date.desc()
    else:
        status = None
        q = OffsiteRequest.query.filter(OffsiteRequest.user_id == current_user.id)
        order = OffsiteRequest.start_date.desc()
    page = paginate(q.order_by(order, OffsiteRequest.created_at.desc()), page=args.get("page", 1, type=int), per_page=25)
    return render_template("offsite/index.html", page=page, view=view, status=status, args=args, can_review=can_review,
                           active=offsite_service.active_request(current_user), today=today())


# ------------------------------------------------------------------ new request
@offsite_bp.route("/new", methods=["GET", "POST"])
@permission_required("attendance.offsite_request")
def create():
    form = request.form if request.method == "POST" else {"start_date": today().isoformat(), "end_date": today().isoformat()}
    if request.method == "POST":
        errors = []
        start, end = parse_date(form.get("start_date")), parse_date(form.get("end_date"))
        reason = form.get("reason")
        destination = clean(form.get("destination"), 200)
        details = clean(form.get("details"), 4000)
        if not start or not end:
            errors.append("Choose the first and last day you will be off-site.")
        elif start < today():
            errors.append("The period cannot start in the past.")
        elif end < start:
            errors.append("The last day cannot be before the first day.")
        elif (end - start).days + 1 > OFFSITE_MAX_DAYS:
            errors.append(f"A request can cover at most {OFFSITE_MAX_DAYS} days. Submit another one for the rest.")
        elif offsite_service.overlapping(current_user, start, end):
            other = offsite_service.overlapping(current_user, start, end)
            errors.append(f"These dates overlap your request {other.reference} ({label(OFFSITE_STATUSES, other.status).lower()}).")
        if reason not in values(OFFSITE_REASONS):
            errors.append("Choose what the trip is for.")
        if not destination:
            errors.append("Say where you will be (venue and town).")
        if not details or len(details) < 10:
            errors.append("Describe the workshop, training or event (at least 10 characters).")
        path = None
        if not errors:
            f = request.files.get("attachment")
            try:
                path = save_upload(f, "offsite", ATTACHMENT_EXTENSIONS)
            except ValueError as e:
                errors.append(str(e))
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("offsite/form.html", form=form, reasons=OFFSITE_REASONS, max_days=OFFSITE_MAX_DAYS), 400
        req = OffsiteRequest(reference=make_reference("OFS"), user_id=current_user.id, site_id=current_user.site_id,
                             start_date=start, end_date=end, reason=reason, destination=destination, details=details,
                             attachment=path, attachment_name=(request.files["attachment"].filename[:255] if path else None),
                             status="pending", created_at=now())
        db.session.add(req)
        db.session.flush()
        _audit("offsite.requested", req, f"{_period(req)} · {label(OFFSITE_REASONS, reason)} · {destination}")
        db.session.commit()
        _notify_approvers(req)
        flash(f"Request {req.reference} sent for approval. You will get an e-mail when it is decided.", "success")
        return redirect(url_for("offsite.view", req_id=req.id))
    return render_template("offsite/form.html", form=form, reasons=OFFSITE_REASONS, max_days=OFFSITE_MAX_DAYS)


# ------------------------------------------------------------------ view and decisions
@offsite_bp.route("/<uuid:req_id>")
@permission_required("attendance.offsite_request", "attendance.offsite_approve", any_of=True)
def view(req_id):
    req = _get(req_id)
    return render_template("offsite/view.html", req=req, can_review=_can_review(req), today=today(),
                           own=req.user_id == current_user.id)


@offsite_bp.route("/<uuid:req_id>/attachment")
@permission_required("attendance.offsite_request", "attendance.offsite_approve", any_of=True)
def attachment(req_id):
    req = _get(req_id)
    if not req.attachment:
        abort(404)
    root = upload_root()
    full = os.path.normpath(os.path.join(root, req.attachment))
    if not full.startswith(os.path.normpath(root)) or not os.path.isfile(full):
        abort(404)
    return send_from_directory(root, req.attachment, download_name=req.attachment_name or os.path.basename(req.attachment))


@offsite_bp.route("/<uuid:req_id>/decide", methods=["POST"])
@permission_required("attendance.offsite_approve")
def decide(req_id):
    req = db.get_or_404(OffsiteRequest, req_id)
    if req.user_id == current_user.id:
        flash("You can't approve or decline your own request. Another approver must do it.", "danger")
        return redirect(url_for("offsite.view", req_id=req.id))
    if not _can_review(req):
        abort(403)
    decision = request.form.get("decision")
    note = clean(request.form.get("note"), 1000)
    if req.status != "pending":
        flash("This request was already decided.", "info")
        return redirect(url_for("offsite.view", req_id=req.id))
    if decision not in ("approve", "decline"):
        abort(400)
    if decision == "approve" and req.end_date < today():
        flash("This period is already over, so it can't be approved any more.", "warning")
        return redirect(url_for("offsite.view", req_id=req.id))
    if decision == "decline" and not note:
        flash("Give a short reason when you decline, so the requester knows what to fix.", "danger")
        return redirect(url_for("offsite.view", req_id=req.id))
    req.status = "approved" if decision == "approve" else "declined"
    req.reviewed_by_id, req.reviewed_at, req.review_note = current_user.id, now(), note
    _audit(f"offsite.{req.status}", req, f"{_period(req)}" + (f" · {note}" if note else ""))
    db.session.commit()
    offsite_service.forget(req.user)
    _notify_requester(req, req.status)
    flash(f"Request {req.reference} {req.status}.", "success")
    return redirect(url_for("offsite.index", view="review"))


@offsite_bp.route("/<uuid:req_id>/cancel", methods=["POST"])
@permission_required("attendance.offsite_request", "attendance.offsite_approve", any_of=True)
def cancel(req_id):
    """The requester withdraws a request that is pending or hasn't started; an approver may cancel an approved
    one that hasn't started yet."""
    req = _get(req_id)
    own = req.user_id == current_user.id
    note = clean(request.form.get("note"), 1000)
    if req.status == "pending" and own:
        pass
    elif req.status == "approved" and req.start_date > today() and (own or _can_review(req)):
        pass
    else:
        flash("This request can't be cancelled now.", "warning")
        return redirect(url_for("offsite.view", req_id=req.id))
    req.status = "cancelled"
    req.closed_by_id, req.closed_at, req.close_note = current_user.id, now(), note
    _audit("offsite.cancelled", req, note)
    db.session.commit()
    offsite_service.forget(req.user)
    if not own:
        _notify_requester(req, "cancelled_by_approver")
    flash(f"Request {req.reference} cancelled.", "info")
    return redirect(url_for("offsite.view", req_id=req.id))


@offsite_bp.route("/<uuid:req_id>/end", methods=["POST"])
@permission_required("attendance.offsite_request", "attendance.offsite_approve", any_of=True)
def end(req_id):
    """End a running period early (the requester is back, or an approver withdraws it). Today stays covered,
    so someone who clocked in off-site can still clock out; from tomorrow the normal checks apply. The days
    already worked off-site stay on record."""
    req = _get(req_id)
    own = req.user_id == current_user.id
    if not (req.status == "approved" and req.start_date <= today() < req.end_date) or not (own or _can_review(req)):
        flash("Only a period that is running now and goes past today can be ended early.", "warning")
        return redirect(url_for("offsite.view", req_id=req.id))
    note = clean(request.form.get("note"), 1000)
    req.closed_by_id, req.closed_at, req.close_note = current_user.id, now(), note
    req.original_end_date = req.end_date
    req.end_date = today()
    req.status = "ended"
    _audit("offsite.ended", req, f"was until {req.original_end_date:%d %b %Y}" + (f" · {note}" if note else ""))
    db.session.commit()
    offsite_service.forget(req.user)
    if not own:
        _notify_requester(req, "ended")
    flash("Off-site period ended. Today is still covered; from tomorrow the normal location and clock-out time checks apply.", "info")
    return redirect(url_for("offsite.view", req_id=req.id))
