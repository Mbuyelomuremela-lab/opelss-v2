"""Staff side of micro-teaching: slots, bookings and attendance marking."""
from datetime import timedelta

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from sqlalchemy import or_

from app.extensions import db
from app.models import MicroTeachingSlot, MicroTeachingBooking, Site
from app.models.choices import BOOKING_STATUSES, MAX_RESCHEDULES_AFTER_ABSENCE, values
from app.routes.student import log_booking
from app.utils.helpers import paginate, clean, parse_uuid, parse_date, parse_time, parse_int
from app.utils.security import permission_required, scope_query, ensure_in_scope
from app.utils.timeutil import now, today

bookings_bp = Blueprint("bookings", __name__, url_prefix="/staff/micro-teaching")


def _sites():
    q = Site.query.filter(Site.active.is_(True), Site.hosts_micro_teaching.is_(True))
    if not current_user.sees_all_sites:
        q = q.filter(Site.id == current_user.site_id)
    return q.order_by(Site.name).all()


# ------------------------------------------------------------------ slots
@bookings_bp.route("/slots")
@permission_required("bookings.view")
def slots():
    args = request.args
    q = scope_query(MicroTeachingSlot.query, MicroTeachingSlot.site_id)
    if not args.get("past"):
        q = q.filter(MicroTeachingSlot.date >= today())
    site_id = parse_uuid(args.get("site"))
    if site_id:
        q = q.filter(MicroTeachingSlot.site_id == site_id)
    page = paginate(q.order_by(MicroTeachingSlot.date, MicroTeachingSlot.start_time),
                       page=args.get("page", 1, type=int), per_page=30)
    return render_template("bookings/slots.html", page=page, args=args, sites=_sites())


def _apply_slot(slot, form):
    errors = []
    site_id = parse_uuid(form.get("site_id"))
    if site_id not in {s.id for s in _sites()}:
        errors.append("Choose a venue.")
    d, start, end = parse_date(form.get("date")), parse_time(form.get("start_time")), parse_time(form.get("end_time"))
    if not d:
        errors.append("Choose a date.")
    elif d < today() and slot.id is None:
        errors.append("The date cannot be in the past.")
    if not start or not end or end <= start:
        errors.append("Enter a start time before the end time.")
    cap = parse_int(form.get("capacity"))
    if not cap or cap < 1:
        errors.append("Seats must be at least 1.")
    elif slot.id and cap < slot.seats_taken:
        errors.append(f"{slot.seats_taken} students are already booked; seats cannot be lower than that.")
    if errors:
        return errors
    slot.site_id, slot.date, slot.start_time, slot.end_time = site_id, d, start, end
    slot.capacity = cap
    slot.notes = clean(form.get("notes"), 255)
    slot.active = form.get("active", "1") == "1"
    return []


@bookings_bp.route("/slots/new", methods=["GET", "POST"])
@permission_required("bookings.manage_slots")
def slot_create():
    if request.method == "POST":
        repeat = min(max(parse_int(request.form.get("repeat_weeks"), 1) or 1, 1), 26)
        created = 0
        for week in range(repeat):
            slot = MicroTeachingSlot(created_by_id=current_user.id)
            errors = _apply_slot(slot, request.form)
            if errors:
                db.session.rollback()
                for e in errors:
                    flash(e, "danger")
                return render_template("bookings/slot_form.html", slot=None, form=request.form, sites=_sites()), 400
            slot.date = slot.date + timedelta(weeks=week)
            db.session.add(slot)
            created += 1
        db.session.commit()
        flash(f"{created} slot{'s' if created > 1 else ''} created.", "success")
        return redirect(url_for("bookings.slots"))
    return render_template("bookings/slot_form.html", slot=None, sites=_sites(),
                           form={"site_id": str(current_user.site_id or ""), "capacity": 10, "repeat_weeks": 1,
                                 "start_time": "09:00", "end_time": "11:00"})


@bookings_bp.route("/slots/<uuid:slot_id>/edit", methods=["GET", "POST"])
@permission_required("bookings.manage_slots")
def slot_edit(slot_id):
    slot = db.get_or_404(MicroTeachingSlot, slot_id)
    ensure_in_scope(slot.site_id)
    if request.method == "POST":
        errors = _apply_slot(slot, request.form)
        if not errors:
            db.session.commit()
            flash("Slot updated.", "success")
            return redirect(url_for("bookings.slot_view", slot_id=slot.id))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        return render_template("bookings/slot_form.html", slot=slot, form=request.form, sites=_sites()), 400
    form = {"site_id": str(slot.site_id), "date": slot.date.isoformat(), "start_time": slot.start_time.strftime("%H:%M"),
            "end_time": slot.end_time.strftime("%H:%M"), "capacity": slot.capacity, "notes": slot.notes or "",
            "active": "1" if slot.active else "0"}
    return render_template("bookings/slot_form.html", slot=slot, form=form, sites=_sites())


@bookings_bp.route("/slots/<uuid:slot_id>/delete", methods=["POST"])
@permission_required("bookings.manage_slots")
def slot_delete(slot_id):
    slot = db.get_or_404(MicroTeachingSlot, slot_id)
    ensure_in_scope(slot.site_id)
    if any(b.status != "cancelled" for b in slot.bookings):
        flash("Students are booked on this slot. Deactivate it instead, or ask the students to move first.", "danger")
        return redirect(url_for("bookings.slot_view", slot_id=slot.id))
    for b in slot.bookings:
        b.slot_id = None
    db.session.delete(slot)
    db.session.commit()
    flash("Slot deleted.", "info")
    return redirect(url_for("bookings.slots"))


@bookings_bp.route("/slots/<uuid:slot_id>")
@permission_required("bookings.view")
def slot_view(slot_id):
    slot = db.get_or_404(MicroTeachingSlot, slot_id)
    ensure_in_scope(slot.site_id)
    bookings = sorted([b for b in slot.bookings], key=lambda b: (b.status == "cancelled", b.full_name.lower()))
    return render_template("bookings/slot_view.html", slot=slot, bookings=bookings)


# ------------------------------------------------------------------ bookings
def filtered_bookings(args):
    q = MicroTeachingBooking.query.outerjoin(MicroTeachingSlot)
    q = scope_query(q, MicroTeachingSlot.site_id)
    term = (args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(or_(MicroTeachingBooking.full_name.ilike(like), MicroTeachingBooking.student_number.ilike(like),
                         MicroTeachingBooking.email.ilike(like), MicroTeachingBooking.reference.ilike(like)))
    if args.get("status"):
        q = q.filter(MicroTeachingBooking.status == args["status"])
    site_id = parse_uuid(args.get("site"))
    if site_id:
        q = q.filter(MicroTeachingSlot.site_id == site_id)
    if args.get("rescheduled"):
        q = q.filter(MicroTeachingBooking.reschedule_count > 0)
    start, end = parse_date(args.get("from")), parse_date(args.get("to"))
    if start:
        q = q.filter(MicroTeachingSlot.date >= start)
    if end:
        q = q.filter(MicroTeachingSlot.date <= end)
    return q


@bookings_bp.route("/bookings")
@permission_required("bookings.view")
def bookings():
    q = filtered_bookings(request.args)
    page = paginate(q.order_by(MicroTeachingSlot.date.desc(), MicroTeachingBooking.full_name),
                       page=request.args.get("page", 1, type=int), per_page=30)
    counts = {s: filtered_bookings({**request.args, "status": s}).count() for s in values(BOOKING_STATUSES)}
    return render_template("bookings/bookings.html", page=page, args=request.args, sites=_sites(), counts=counts,
                           max_reschedules=MAX_RESCHEDULES_AFTER_ABSENCE)


def _get_booking(booking_id):
    b = db.get_or_404(MicroTeachingBooking, booking_id)
    ensure_in_scope(b.slot.site_id if b.slot else None)
    return b


@bookings_bp.route("/bookings/<uuid:booking_id>")
@permission_required("bookings.view")
def booking_view(booking_id):
    b = _get_booking(booking_id)
    slots = []
    if current_user.can("bookings.override"):
        slots = (scope_query(MicroTeachingSlot.query, MicroTeachingSlot.site_id)
                 .filter(MicroTeachingSlot.date >= today(), MicroTeachingSlot.active.is_(True))
                 .order_by(MicroTeachingSlot.date).all())
        slots = [s for s in slots if s.seats_available > 0 and s.id != b.slot_id]
    return render_template("bookings/booking_view.html", b=b, slots=slots, max_reschedules=MAX_RESCHEDULES_AFTER_ABSENCE)


@bookings_bp.route("/bookings/<uuid:booking_id>/mark", methods=["POST"])
@permission_required("bookings.mark")
def mark(booking_id):
    b = _get_booking(booking_id)
    status = request.form.get("status")
    if status not in ("attended", "absent", "awaiting") or b.status == "cancelled":
        abort(400)
    if b.slot and b.slot.date > today() and status != "awaiting":
        flash("You can only mark attendance on or after the lesson date.", "warning")
        return redirect(request.referrer or url_for("bookings.booking_view", booking_id=b.id))
    old = b.status
    b.status = status
    b.marked_by_id, b.marked_at = current_user.id, now()
    b.staff_note = clean(request.form.get("note"), 255) or b.staff_note
    b.updated_at = now()
    log_booking(b, status, f"Marked {status} (was {old})" + (f": {b.staff_note}" if b.staff_note else ""),
                actor=current_user.full_name)
    db.session.commit()
    flash(f"{b.full_name} marked {status}.", "success")
    return redirect(request.referrer or url_for("bookings.booking_view", booking_id=b.id))


@bookings_bp.route("/bookings/<uuid:booking_id>/move", methods=["POST"])
@permission_required("bookings.override")
def move(booking_id):
    b = _get_booking(booking_id)
    slot = db.session.get(MicroTeachingSlot, parse_uuid(request.form.get("slot_id")))
    if slot is None or not slot.is_open:
        flash("Choose an open slot with seats.", "danger")
        return redirect(url_for("bookings.booking_view", booking_id=b.id))
    ensure_in_scope(slot.site_id)
    b.slot = slot
    b.status = "awaiting"
    b.updated_at = now()
    log_booking(b, "changed", "Moved by staff" + (f": {clean(request.form.get('note'), 200)}" if request.form.get("note") else ""),
                actor=current_user.full_name)
    db.session.commit()
    flash("Booking moved.", "success")
    return redirect(url_for("bookings.booking_view", booking_id=b.id))


@bookings_bp.route("/bookings/<uuid:booking_id>/grant-reschedule", methods=["POST"])
@permission_required("bookings.override")
def grant_reschedule(booking_id):
    b = _get_booking(booking_id)
    if b.reschedule_count > 0:
        b.reschedule_count -= 1
        log_booking(b, "extra_opportunity", "Staff granted an extra reschedule opportunity"
                    + (f": {clean(request.form.get('note'), 200)}" if request.form.get("note") else ""),
                    actor=current_user.full_name)
        db.session.commit()
        flash("Extra reschedule opportunity granted.", "success")
    return redirect(url_for("bookings.booking_view", booking_id=b.id))
