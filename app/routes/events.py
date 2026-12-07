"""Multimedia & communication: events, campaigns, documents, equipment bookings and tasks."""
from decimal import Decimal, InvalidOperation

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from sqlalchemy import or_

from app.extensions import db
from app.models import Event, EventDocument, EventAsset, Task, TaskUpdate, Asset, AssetHistory, Site, User
from app.models.choices import (EVENT_TYPES, EVENT_STATUSES, EVENT_DOC_KINDS, TASK_STATUSES, TASK_PRIORITIES,
                                label, values)
from app.utils.helpers import (clean, parse_uuid, parse_date, parse_datetime, parse_int, save_upload, delete_upload,
                               DOCUMENT_EXTENSIONS)
from app.utils.security import permission_required
from app.utils.timeutil import now, today

events_bp = Blueprint("events", __name__, url_prefix="/staff/events")


# ------------------------------------------------------------------ events
@events_bp.route("/")
@permission_required("events.view")
def index():
    args = request.args
    q = Event.query
    if args.get("status"):
        q = q.filter(Event.status == args["status"])
    if args.get("type"):
        q = q.filter(Event.event_type == args["type"])
    when = args.get("when", "upcoming")
    if when == "upcoming":
        q = q.filter(Event.end_at >= now())
    elif when == "past":
        q = q.filter(Event.end_at < now())
    term = (args.get("q") or "").strip()
    if term:
        q = q.filter(or_(Event.title.ilike(f"%{term}%"), Event.venue.ilike(f"%{term}%")))
    order = Event.start_at.desc() if when == "past" else Event.start_at
    events = q.order_by(order).all()
    counts = {s: Event.query.filter(Event.status == s).count() for s in values(EVENT_STATUSES)}
    return render_template("events/index.html", events=events, args=args, when=when, counts=counts)


def _apply(event, form):
    errors = []
    if not clean(form.get("title")):
        errors.append("Enter a title.")
    if form.get("event_type") not in values(EVENT_TYPES):
        errors.append("Choose event or campaign.")
    start, end = parse_datetime(form.get("start_at")), parse_datetime(form.get("end_at"))
    if not start or not end or end < start:
        errors.append("Enter a start and an end that comes after it.")
    budget = None
    if form.get("budget_amount"):
        try:
            budget = Decimal(form["budget_amount"].replace(",", "").replace("R", "").strip())
            if budget < 0:
                raise InvalidOperation
        except InvalidOperation:
            errors.append("Budget must be a positive amount.")
    if errors:
        return errors
    event.title = clean(form["title"], 200)
    event.event_type = form["event_type"]
    event.description = clean(form.get("description"))
    event.objectives = clean(form.get("objectives"))
    event.target_audience = clean(form.get("target_audience"), 200)
    event.venue = clean(form.get("venue"), 200)
    event.site_id = parse_uuid(form.get("site_id"))
    event.start_at, event.end_at = start, end
    event.budget_amount = budget
    event.resources_needed = clean(form.get("resources_needed"))
    event.expected_attendance = parse_int(form.get("expected_attendance"))
    if form.get("actual_attendance") is not None:
        event.actual_attendance = parse_int(form.get("actual_attendance"))
    event.updated_at = now()
    return []


def _sites():
    return Site.query.filter(Site.active.is_(True)).order_by(Site.name).all()


@events_bp.route("/new", methods=["GET", "POST"])
@permission_required("events.create")
def create():
    if request.method == "POST":
        ev = Event(created_by_id=current_user.id, status="draft")
        errors = _apply(ev, request.form)
        if not errors:
            db.session.add(ev)
            if request.form.get("submit_now"):
                ev.status, ev.submitted_at = "submitted", now()
            db.session.commit()
            flash("Event saved" + (" and sent for approval." if ev.status == "submitted" else " as a draft."), "success")
            return redirect(url_for("events.view", event_id=ev.id))
        for e in errors:
            flash(e, "danger")
        return render_template("events/form.html", event=None, form=request.form, sites=_sites()), 400
    return render_template("events/form.html", event=None, form={"event_type": "event"}, sites=_sites())


@events_bp.route("/<uuid:event_id>")
@permission_required("events.view")
def view(event_id):
    ev = db.get_or_404(Event, event_id)
    booked_ids = {ea.asset_id for ea in EventAsset.query.filter_by(returned_at=None).all()}
    available = []
    if current_user.can("events.edit"):
        available = (Asset.query.filter(Asset.status == "available", Asset.condition != "non_functional",
                                        Asset.asset_class == "equipment")
                     .order_by(Asset.category, Asset.tag_number).all())
        available = [a for a in available if a.id not in booked_ids]
    staff = User.query.filter(User.active.is_(True)).order_by(User.full_name).all() if current_user.can("tasks.assign") else []
    return render_template("events/view.html", ev=ev, available=available, staff=staff)


@events_bp.route("/<uuid:event_id>/edit", methods=["GET", "POST"])
@permission_required("events.edit")
def edit(event_id):
    ev = db.get_or_404(Event, event_id)
    if request.method == "POST":
        errors = _apply(ev, request.form)
        if not errors:
            if ev.status == "approved" and request.form.get("reapprove"):
                ev.status, ev.submitted_at = "submitted", now()
            db.session.commit()
            flash("Event updated.", "success")
            return redirect(url_for("events.view", event_id=ev.id))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        return render_template("events/form.html", event=ev, form=request.form, sites=_sites()), 400
    form = {c: getattr(ev, c) if getattr(ev, c) is not None else "" for c in (
        "title", "event_type", "description", "objectives", "target_audience", "venue", "budget_amount",
        "resources_needed", "expected_attendance", "actual_attendance")}
    form["site_id"] = str(ev.site_id or "")
    form["start_at"] = ev.start_at.strftime("%Y-%m-%dT%H:%M")
    form["end_at"] = ev.end_at.strftime("%Y-%m-%dT%H:%M")
    return render_template("events/form.html", event=ev, form=form, sites=_sites())


@events_bp.route("/<uuid:event_id>/status", methods=["POST"])
@permission_required("events.view")
def change_status(event_id):
    ev = db.get_or_404(Event, event_id)
    action = request.form.get("action")
    note = clean(request.form.get("note"))
    if action == "submit":
        if not current_user.can_any("events.create", "events.edit") or ev.status not in ("draft", "declined"):
            abort(403)
        ev.status, ev.submitted_at = "submitted", now()
        msg = "Sent for approval."
    elif action in ("approve", "decline"):
        if not current_user.can("events.approve") or ev.status != "submitted":
            abort(403)
        if action == "decline" and not note:
            flash("Give a reason when declining.", "danger")
            return redirect(url_for("events.view", event_id=ev.id))
        ev.status = "approved" if action == "approve" else "declined"
        ev.reviewed_by_id, ev.reviewed_at, ev.review_note = current_user.id, now(), note
        msg = f"Plan {ev.status}."
    elif action in ("start", "complete", "cancel"):
        if not current_user.can("events.edit"):
            abort(403)
        allowed = {"start": ("approved",), "complete": ("approved", "in_progress"),
                   "cancel": ("draft", "submitted", "approved", "in_progress", "declined")}
        if ev.status not in allowed[action]:
            abort(400)
        ev.status = {"start": "in_progress", "complete": "completed", "cancel": "cancelled"}[action]
        if action in ("complete", "cancel"):
            _return_all_equipment(ev)
        msg = f"Marked {label(EVENT_STATUSES, ev.status).lower()}."
    else:
        abort(400)
    ev.updated_at = now()
    db.session.commit()
    flash(msg, "success")
    return redirect(url_for("events.view", event_id=ev.id))


@events_bp.route("/<uuid:event_id>/delete", methods=["POST"])
@permission_required("events.delete")
def delete(event_id):
    ev = db.get_or_404(Event, event_id)
    _return_all_equipment(ev)
    for doc in ev.documents:
        delete_upload(doc.filename)
    title = ev.title
    db.session.delete(ev)
    db.session.commit()
    flash(f"'{title}' deleted.", "info")
    return redirect(url_for("events.index"))


# ------------------------------------------------------------------ documents
@events_bp.route("/<uuid:event_id>/documents", methods=["POST"])
@permission_required("events.edit")
def upload_document(event_id):
    ev = db.get_or_404(Event, event_id)
    kind = request.form.get("kind")
    if kind not in values(EVENT_DOC_KINDS):
        abort(400)
    saved = 0
    for f in request.files.getlist("files"):
        try:
            path = save_upload(f, "events", DOCUMENT_EXTENSIONS)
        except ValueError as e:
            flash(str(e), "danger")
            continue
        if path:
            db.session.add(EventDocument(event=ev, kind=kind, filename=path, original_name=f.filename[:255],
                                         uploaded_by_id=current_user.id))
            saved += 1
    db.session.commit()
    if saved:
        flash(f"{saved} file{'s' if saved > 1 else ''} uploaded.", "success")
    return redirect(url_for("events.view", event_id=ev.id) + "#documents")


@events_bp.route("/documents/<int:doc_id>/delete", methods=["POST"])
@permission_required("events.edit")
def delete_document(doc_id):
    doc = db.get_or_404(EventDocument, doc_id)
    event_id = doc.event_id
    delete_upload(doc.filename)
    db.session.delete(doc)
    db.session.commit()
    flash("Document removed.", "info")
    return redirect(url_for("events.view", event_id=event_id) + "#documents")


# ------------------------------------------------------------------ equipment
def _return_all_equipment(ev):
    for ea in ev.equipment:
        if ea.returned_at is None:
            _return(ea)


def _return(ea):
    ea.returned_at, ea.returned_to_id = now(), current_user.id
    if ea.asset.status == "booked":
        ea.asset.status = "available"
        ea.asset.updated_by_id, ea.asset.updated_at = current_user.id, now()
    db.session.add(AssetHistory(asset=ea.asset, user_id=current_user.id, action="request",
                                details=f"Returned from event '{ea.event.title}'"))


@events_bp.route("/<uuid:event_id>/equipment", methods=["POST"])
@permission_required("events.edit")
def book_equipment(event_id):
    ev = db.get_or_404(Event, event_id)
    if ev.status in ("completed", "cancelled", "declined"):
        flash("Equipment can only be booked for active events.", "warning")
        return redirect(url_for("events.view", event_id=ev.id))
    count = 0
    for raw in request.form.getlist("asset_ids"):
        asset = db.session.get(Asset, parse_uuid(raw))
        if asset is None or not asset.is_requestable:
            continue
        if EventAsset.query.filter_by(asset_id=asset.id, returned_at=None).first():
            continue
        asset.status = "booked"
        asset.updated_by_id, asset.updated_at = current_user.id, now()
        db.session.add(EventAsset(event=ev, asset=asset, booked_by_id=current_user.id))
        db.session.add(AssetHistory(asset=asset, user_id=current_user.id, action="request",
                                    details=f"Booked for {label(EVENT_TYPES, ev.event_type).lower()} '{ev.title}'"))
        count += 1
    db.session.commit()
    flash(f"{count} item{'s' if count != 1 else ''} booked." if count else "No available items were selected.",
          "success" if count else "warning")
    return redirect(url_for("events.view", event_id=ev.id) + "#equipment")


@events_bp.route("/equipment/<int:booking_id>/return", methods=["POST"])
@permission_required("events.edit")
def return_equipment(booking_id):
    ea = db.get_or_404(EventAsset, booking_id)
    if ea.returned_at is None:
        _return(ea)
        db.session.commit()
        flash(f"{ea.asset.tag_number} returned.", "success")
    return redirect(url_for("events.view", event_id=ea.event_id) + "#equipment")


# ------------------------------------------------------------------ tasks
@events_bp.route("/tasks")
@permission_required("tasks.view", "tasks.assign", any_of=True)
def tasks():
    args = request.args
    q = Task.query
    show_all = current_user.can("tasks.assign") and args.get("view") != "mine"
    if not show_all:
        q = q.filter(Task.assigned_to_id == current_user.id)
    elif args.get("assignee"):
        q = q.filter(Task.assigned_to_id == parse_uuid(args["assignee"]))
    if args.get("status"):
        q = q.filter(Task.status == args["status"])
    elif not args.get("all"):
        q = q.filter(Task.status != "done")
    if args.get("event"):
        q = q.filter(Task.event_id == parse_uuid(args["event"]))
    tasks = q.order_by(Task.due_date.is_(None), Task.due_date, Task.created_at).all()
    staff = User.query.filter(User.active.is_(True)).order_by(User.full_name).all() if show_all else []
    return render_template("events/tasks.html", tasks=tasks, args=args, staff=staff, show_all=show_all, today=today())


@events_bp.route("/tasks/new", methods=["GET", "POST"])
@permission_required("tasks.assign")
def task_create():
    staff = User.query.filter(User.active.is_(True)).order_by(User.full_name).all()
    events = Event.query.filter(Event.status.notin_(["completed", "cancelled"])).order_by(Event.start_at).all()
    if request.method == "POST":
        form = request.form
        assignee = db.session.get(User, parse_uuid(form.get("assigned_to_id"))) if form.get("assigned_to_id") else None
        errors = []
        if not clean(form.get("title")):
            errors.append("Enter a task title.")
        if assignee is None or not assignee.active:
            errors.append("Choose who the task is for.")
        if form.get("priority") not in values(TASK_PRIORITIES):
            errors.append("Choose a priority.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("events/task_form.html", form=form, staff=staff, events=events), 400
        task = Task(title=clean(form["title"], 200), description=clean(form.get("description")),
                    event_id=parse_uuid(form.get("event_id")), assigned_to=assignee, assigned_by_id=current_user.id,
                    due_date=parse_date(form.get("due_date")), priority=form["priority"])
        db.session.add(task)
        db.session.add(TaskUpdate(task=task, user_id=current_user.id, status="todo",
                                  note=f"Assigned to {assignee.full_name}."))
        db.session.commit()
        flash("Task assigned.", "success")
        if task.event_id and form.get("back_to_event"):
            return redirect(url_for("events.view", event_id=task.event_id) + "#tasks")
        return redirect(url_for("events.task_view", task_id=task.id))
    return render_template("events/task_form.html", staff=staff, events=events,
                           form={"priority": "normal", "event_id": request.args.get("event", "")})


def _task_access(task):
    if task.assigned_to_id == current_user.id or current_user.can("tasks.assign"):
        return
    abort(403)


@events_bp.route("/tasks/<uuid:task_id>", methods=["GET", "POST"])
@permission_required("tasks.view", "tasks.assign", any_of=True)
def task_view(task_id):
    task = db.get_or_404(Task, task_id)
    _task_access(task)
    if request.method == "POST":
        status = request.form.get("status")
        note = clean(request.form.get("note"))
        if status not in values(TASK_STATUSES):
            abort(400)
        if not note and status == task.status and not request.files.get("attachment"):
            flash("Add a note, a file or a new status.", "warning")
            return redirect(url_for("events.task_view", task_id=task.id))
        try:
            path = save_upload(request.files.get("attachment"), "tasks", DOCUMENT_EXTENSIONS)
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("events.task_view", task_id=task.id))
        f = request.files.get("attachment")
        db.session.add(TaskUpdate(task=task, user_id=current_user.id, status=status, note=note, attachment=path,
                                  attachment_name=f.filename[:255] if path else None))
        task.status = status
        task.updated_at = now()
        task.completed_at = now() if status == "done" else None
        db.session.commit()
        flash("Task updated.", "success")
        return redirect(url_for("events.task_view", task_id=task.id))
    return render_template("events/task_view.html", task=task, today=today())


@events_bp.route("/tasks/<uuid:task_id>/delete", methods=["POST"])
@permission_required("tasks.assign")
def task_delete(task_id):
    task = db.get_or_404(Task, task_id)
    for u in task.updates:
        delete_upload(u.attachment)
    db.session.delete(task)
    db.session.commit()
    flash("Task deleted.", "info")
    return redirect(url_for("events.tasks"))
