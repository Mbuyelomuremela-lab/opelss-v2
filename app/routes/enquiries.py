"""Escalated student enquiries: logged at the hubs, handled by HQ."""
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from sqlalchemy import or_

from app.extensions import db
from app.models import Enquiry, EnquiryUpdate, Site, User
from app.models.choices import ENQUIRY_CATEGORIES, ENQUIRY_STATUSES, ENQUIRY_PRIORITIES, label, values
from app.utils.helpers import paginate, clean, parse_uuid, parse_date, make_reference
from app.utils.security import permission_required, scope_query, ensure_in_scope
from app.utils.timeutil import now

enquiries_bp = Blueprint("enquiries", __name__, url_prefix="/staff/enquiries")

STATUS_TIMESTAMP = {"assigned": "assigned_at", "in_progress": "in_progress_at",
                    "resolved": "resolved_at", "closed": "closed_at"}


def _sites():
    q = Site.query.filter(Site.active.is_(True))
    if not current_user.sees_all_sites:
        q = q.filter(Site.id == current_user.site_id)
    return q.order_by(Site.name).all()


def filtered_enquiries(args):
    q = scope_query(Enquiry.query, Enquiry.site_id)
    term = (args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(or_(Enquiry.reference.ilike(like), Enquiry.student_name.ilike(like),
                         Enquiry.student_number.ilike(like), Enquiry.subject.ilike(like)))
    for field in ("status", "category", "priority"):
        if args.get(field):
            q = q.filter(getattr(Enquiry, field) == args[field])
    site_id = parse_uuid(args.get("site"))
    if site_id:
        q = q.filter(Enquiry.site_id == site_id)
    if args.get("mine"):
        q = q.filter(Enquiry.assigned_to_id == current_user.id)
    start, end = parse_date(args.get("from")), parse_date(args.get("to"))
    if start:
        q = q.filter(Enquiry.created_at >= start)
    if end:
        from datetime import timedelta
        q = q.filter(Enquiry.created_at < end + timedelta(days=1))
    return q


@enquiries_bp.route("/")
@permission_required("enquiries.view")
def index():
    q = filtered_enquiries(request.args)
    page = paginate(q.order_by(Enquiry.created_at.desc()), page=request.args.get("page", 1, type=int), per_page=25)
    base = scope_query(Enquiry.query, Enquiry.site_id)
    counts = {s: base.filter(Enquiry.status == s).count() for s in values(ENQUIRY_STATUSES)}
    return render_template("enquiries/index.html", page=page, args=request.args, sites=_sites(), counts=counts)


def _apply(enq, form):
    errors = []
    site_id = parse_uuid(form.get("site_id"))
    if site_id not in {s.id for s in _sites()}:
        errors.append("Choose the site.")
    if not clean(form.get("student_name")):
        errors.append("Enter the student's name.")
    if not clean(form.get("email")) or "@" not in form.get("email", ""):
        errors.append("Enter the student's e-mail address (they use it to track the enquiry).")
    if form.get("category") not in values(ENQUIRY_CATEGORIES):
        errors.append("Choose a category.")
    if form.get("priority") not in values(ENQUIRY_PRIORITIES):
        errors.append("Choose a priority.")
    if not clean(form.get("subject")):
        errors.append("Enter a subject.")
    if not clean(form.get("description")):
        errors.append("Describe the enquiry.")
    if errors:
        return errors
    enq.site_id = site_id
    enq.student_name = clean(form["student_name"], 150)
    enq.student_number = clean(form.get("student_number"), 20)
    enq.email = clean(form["email"], 150).lower()
    enq.phone = clean(form.get("phone"), 20)
    enq.category = form["category"]
    enq.priority = form["priority"]
    enq.subject = clean(form["subject"], 200)
    enq.description = clean(form["description"])
    enq.updated_at = now()
    return []


def _can_change(enq):
    """Hub staff may edit/delete only their own enquiries, and only while still open; HQ managers any time."""
    if current_user.can("enquiries.manage"):
        return True
    return enq.created_by_id == current_user.id and not enq.is_locked


@enquiries_bp.route("/new", methods=["GET", "POST"])
@permission_required("enquiries.create")
def create():
    if request.method == "POST":
        enq = Enquiry(reference=make_reference("ENQ"), created_by_id=current_user.id, status="open")
        errors = _apply(enq, request.form)
        if not errors:
            db.session.add(enq)
            db.session.add(EnquiryUpdate(enquiry=enq, status="open", user_id=current_user.id,
                                         note="Enquiry logged and escalated to HQ."))
            db.session.commit()
            flash(f"Enquiry {enq.reference} escalated. Give this reference number to the student.", "success")
            return redirect(url_for("enquiries.view", enquiry_id=enq.id))
        for e in errors:
            flash(e, "danger")
        return render_template("enquiries/form.html", enquiry=None, form=request.form, sites=_sites()), 400
    return render_template("enquiries/form.html", enquiry=None, sites=_sites(),
                           form={"site_id": str(current_user.site_id or ""), "priority": "normal"})


@enquiries_bp.route("/<uuid:enquiry_id>")
@permission_required("enquiries.view")
def view(enquiry_id):
    enq = db.get_or_404(Enquiry, enquiry_id)
    ensure_in_scope(enq.site_id)
    staff = []
    if current_user.can("enquiries.manage"):
        staff = User.query.filter(User.active.is_(True)).order_by(User.full_name).all()
    return render_template("enquiries/view.html", enq=enq, staff=staff, can_change=_can_change(enq))


@enquiries_bp.route("/<uuid:enquiry_id>/edit", methods=["GET", "POST"])
@permission_required("enquiries.edit")
def edit(enquiry_id):
    enq = db.get_or_404(Enquiry, enquiry_id)
    ensure_in_scope(enq.site_id)
    if not _can_change(enq):
        flash("You can only edit enquiries you logged yourself." if not enq.is_locked else
              f"This enquiry is {label(ENQUIRY_STATUSES, enq.status).lower()} and can no longer be edited.", "warning")
        return redirect(url_for("enquiries.view", enquiry_id=enq.id))
    if request.method == "POST":
        errors = _apply(enq, request.form)
        if not errors:
            db.session.add(EnquiryUpdate(enquiry=enq, user_id=current_user.id, note="Details edited.",
                                         visible_to_student=False))
            db.session.commit()
            flash("Enquiry updated.", "success")
            return redirect(url_for("enquiries.view", enquiry_id=enq.id))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        return render_template("enquiries/form.html", enquiry=enq, form=request.form, sites=_sites()), 400
    form = {c: getattr(enq, c) or "" for c in ("student_name", "student_number", "email", "phone", "category",
                                               "priority", "subject", "description")}
    form["site_id"] = str(enq.site_id or "")
    return render_template("enquiries/form.html", enquiry=enq, form=form, sites=_sites())


@enquiries_bp.route("/<uuid:enquiry_id>/delete", methods=["POST"])
@permission_required("enquiries.delete")
def delete(enquiry_id):
    enq = db.get_or_404(Enquiry, enquiry_id)
    ensure_in_scope(enq.site_id)
    if not _can_change(enq):
        flash("You can only delete open enquiries you logged yourself.", "warning")
        return redirect(url_for("enquiries.view", enquiry_id=enq.id))
    ref = enq.reference
    db.session.delete(enq)
    db.session.commit()
    flash(f"Enquiry {ref} deleted.", "info")
    return redirect(url_for("enquiries.index"))


@enquiries_bp.route("/<uuid:enquiry_id>/update", methods=["POST"])
@permission_required("enquiries.manage")
def update(enquiry_id):
    enq = db.get_or_404(Enquiry, enquiry_id)
    ensure_in_scope(enq.site_id)
    form = request.form
    status = form.get("status")
    if status not in values(ENQUIRY_STATUSES):
        abort(400)
    assignee_id = parse_uuid(form.get("assigned_to_id"))
    note = clean(form.get("note"))
    notes = []
    if assignee_id != enq.assigned_to_id:
        assignee = db.session.get(User, assignee_id) if assignee_id else None
        enq.assigned_to = assignee
        if assignee:
            enq.assigned_at = now()
            notes.append(f"Assigned to {assignee.full_name}.")
            if status == "open":
                status = "assigned"
        else:
            notes.append("Unassigned.")
    if status != enq.status:
        if status != "open" and not enq.assigned_to_id and not assignee_id:
            flash("Assign the enquiry to someone before moving it past 'open'.", "danger")
            return redirect(url_for("enquiries.view", enquiry_id=enq.id))
        notes.append(f"Status changed to {label(ENQUIRY_STATUSES, status)}.")
        enq.status = status
        col = STATUS_TIMESTAMP.get(status)
        if col and getattr(enq, col) is None:
            setattr(enq, col, now())
    if status in ("resolved", "closed") and form.get("resolution"):
        enq.resolution = clean(form.get("resolution"))
    if not notes and not note:
        flash("Nothing changed.", "info")
        return redirect(url_for("enquiries.view", enquiry_id=enq.id))
    enq.updated_at = now()
    db.session.add(EnquiryUpdate(enquiry=enq, status=enq.status, user_id=current_user.id,
                                 note=" ".join(notes + ([note] if note else [])),
                                 visible_to_student=bool(form.get("visible_to_student"))))
    db.session.commit()
    flash("Enquiry updated.", "success")
    return redirect(url_for("enquiries.view", enquiry_id=enq.id))
