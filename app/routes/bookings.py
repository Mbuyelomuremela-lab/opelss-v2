"""Staff side of micro-teaching: slots, bookings and attendance marking."""
from urllib.parse import urlparse

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, g
from flask_login import current_user
from sqlalchemy import func, or_

from app.extensions import db
from app.models import AuditLog, MicroTeachingSlot, MicroTeachingBooking, Site
from app.models.choices import BOOKING_STATUSES, LESSON_MODES, values
from app.routes.student import log_booking, notify_booking
from app.services import booking_rules
from app.utils.helpers import paginate, clean, parse_uuid, parse_date, parse_time, parse_int
from app.utils.security import permission_required, scope_query, ensure_in_scope
from app.utils.timeutil import now, today

bookings_bp = Blueprint("bookings", __name__, url_prefix="/staff/micro-teaching")


def _sites():
    q = Site.query.filter(Site.active.is_(True), Site.hosts_micro_teaching.is_(True))
    if not current_user.sees_all_sites:
        q = q.filter(Site.id == current_user.site_id)
    return q.order_by(Site.name).all()


# ------------------------------------------------------------------ reminders: lessons that still need marking
def unmarked_query():
    """Bookings whose lesson day has come (today or earlier) but are still 'awaiting', in the user's scope."""
    q = (MicroTeachingBooking.query.join(MicroTeachingSlot)
         .filter(MicroTeachingBooking.status == "awaiting", MicroTeachingSlot.date <= today()))
    return scope_query(q, MicroTeachingSlot.site_id)


def mark_reminder():
    """{'total', 'today', 'overdue', 'oldest'} for the reminder banners and sidebar badge, or None."""
    if not current_user.is_authenticated or not current_user.can_any("bookings.mark", "bookings.override"):
        return None
    if "_mark_reminder" not in g:
        rows = (unmarked_query().with_entities(MicroTeachingSlot.date, func.count(MicroTeachingBooking.id))
                .group_by(MicroTeachingSlot.date).all())
        t = today()
        g._mark_reminder = {
            "today": sum(n for d, n in rows if d == t),
            "overdue": sum(n for d, n in rows if d < t),
            "oldest": min((d for d, _ in rows), default=None),
        }
        g._mark_reminder["total"] = g._mark_reminder["today"] + g._mark_reminder["overdue"]
    return g._mark_reminder


@bookings_bp.app_context_processor
def _inject_mark_reminder():
    return {"mark_reminder": mark_reminder, "booking_rules": booking_rules.rules}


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
    if args.get("mode") in values(LESSON_MODES):
        q = q.filter(MicroTeachingSlot.mode == args["mode"])
    page = paginate(q.order_by(MicroTeachingSlot.date, MicroTeachingSlot.start_time),
                       page=args.get("page", 1, type=int), per_page=30)
    return render_template("bookings/slots.html", page=page, args=args, sites=_sites())


def _clean_link(value):
    """A meeting link must be a full https:// address."""
    link = (value or "").strip()
    if not link:
        return None, None
    parts = urlparse(link)
    if parts.scheme != "https" or not parts.netloc or " " in link or len(link) > 500:
        return None, "The Teams link must be a full web address starting with https://"
    return link, None


def _apply_slot(slot, form):
    errors = []
    mode = form.get("mode") or "physical"
    if mode not in values(LESSON_MODES):
        errors.append("Choose how the lesson is delivered.")
        mode = "physical"
    site_id = parse_uuid(form.get("site_id"))
    venues = {s.id: s for s in _sites()}
    link, link_error = _clean_link(form.get("meeting_link"))
    if site_id not in venues:
        errors.append("Choose the centre that runs this online lesson." if mode == "online" else "Choose a venue.")
    elif mode == "physical" and not venues[site_id].physical_address:
        errors.append(f"{venues[site_id].name} has no physical address yet, and students need it to find the venue. "
                      "Ask someone with 'Manage sites' to add it under Sites & regions, or make it an online lesson.")
    if mode == "online" and link_error:
        errors.append(link_error)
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
    slot.mode = mode
    slot.meeting_link = link if mode == "online" else None
    slot.active = form.get("active", "1") == "1"
    return []


# what students are told about a lesson: when any of these change, booked students are e-mailed
STUDENT_FACING = ("site_id", "date", "start_time", "end_time", "mode", "meeting_link", "notes")


def _snapshot(slot):
    return {f: getattr(slot, f) for f in STUDENT_FACING}


@bookings_bp.route("/slots/new", methods=["GET", "POST"])
@permission_required("bookings.manage_slots")
def slot_create():
    if request.method == "POST":
        slot = MicroTeachingSlot(created_by_id=current_user.id)
        errors = _apply_slot(slot, request.form)
        if errors:
            db.session.rollback()
            for e in errors:
                flash(e, "danger")
            return render_template("bookings/slot_form.html", slot=None, form=request.form, sites=_sites()), 400
        db.session.add(slot)
        db.session.commit()
        flash("Slot created.", "success")
        return redirect(url_for("bookings.slots"))
    return render_template("bookings/slot_form.html", slot=None, sites=_sites(),
                           form={"site_id": str(current_user.site_id or ""), "capacity": 10,
                                 "start_time": "09:00", "end_time": "11:00"})


@bookings_bp.route("/slots/<uuid:slot_id>/edit", methods=["GET", "POST"])
@permission_required("bookings.manage_slots")
def slot_edit(slot_id):
    slot = db.get_or_404(MicroTeachingSlot, slot_id)
    ensure_in_scope(slot.site_id)
    if request.method == "POST":
        before = _snapshot(slot)
        errors = _apply_slot(slot, request.form)
        if not errors:
            changed = [f for f, v in before.items() if getattr(slot, f) != v]
            db.session.commit()
            told = 0
            if changed:
                for b in slot.bookings:
                    if b.status == "awaiting":
                        log_booking(b, "changed", "Lesson details updated by staff", actor=current_user.full_name)
                        told += 1
                db.session.commit()
                for b in slot.bookings:
                    if b.status == "awaiting":
                        notify_booking(b, "updated", changed=changed)
            flash("Slot updated." + (f" {told} booked student{'s were' if told != 1 else ' was'} e-mailed the new "
                                     "details." if told else ""), "success")
            return redirect(url_for("bookings.slot_view", slot_id=slot.id))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        return render_template("bookings/slot_form.html", slot=slot, form=request.form, sites=_sites()), 400
    form = {"site_id": str(slot.site_id), "date": slot.date.isoformat(), "start_time": slot.start_time.strftime("%H:%M"),
            "end_time": slot.end_time.strftime("%H:%M"), "capacity": slot.capacity, "notes": slot.notes or "",
            "active": "1" if slot.active else "0", "mode": slot.mode, "meeting_link": slot.meeting_link or ""}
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
    if args.get("mode") in values(LESSON_MODES):
        q = q.filter(MicroTeachingSlot.mode == args["mode"])
    if args.get("rescheduled"):
        q = q.filter(MicroTeachingBooking.reschedule_count > 0)
    if args.get("unmarked"):
        q = q.filter(MicroTeachingBooking.status == "awaiting", MicroTeachingSlot.date <= today())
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
                           rules=booking_rules.rules())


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
    return render_template("bookings/booking_view.html", b=b, slots=slots, rules=booking_rules.rules())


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
    if status == "absent" and old != "absent":
        notify_booking(b, "absent")
    msg = f"{b.full_name} marked {status}."
    if status == "absent" and old != "absent":
        msg += (" They were e-mailed how to book again." if b.reschedules_left
                else " They have no rebooking chances left; they were told to contact the hub.")
    flash(msg, "success")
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
    notify_booking(b, "changed")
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
        flash("Extra rebooking chance granted.", "success")
    return redirect(url_for("bookings.booking_view", booking_id=b.id))


# ------------------------------------------------------------------ settings: rebooking chances
@bookings_bp.route("/settings", methods=["GET", "POST"])
@permission_required("bookings.settings")
def settings():
    rules = booking_rules.rules()
    if request.method == "POST":
        chances, grace = parse_int(request.form.get("chances")), parse_int(request.form.get("grace"))
        (lo_c, hi_c), (lo_g, hi_g) = booking_rules.LIMITS["chances"], booking_rules.LIMITS["grace"]
        errors = []
        if chances is None or not lo_c <= chances <= hi_c:
            errors.append(f"Rebooking chances must be a whole number from {lo_c} to {hi_c}.")
        if grace is None or not lo_g <= grace <= hi_g:
            errors.append(f"Grace chances must be a whole number from {lo_g} to {hi_g}.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("bookings/settings.html", rules=rules, form=request.form), 400
        booking_rules.save_rules(chances, grace, current_user)
        db.session.add(AuditLog(user_id=current_user.id, action="bookings.settings_changed", target="rebooking chances",
                                details=f"chances {rules['chances']} → {chances}; grace {rules['grace']} → {grace}"))
        db.session.commit()
        flash(f"Saved. Students now get {chances} rebooking chance{'s' if chances != 1 else ''} after an absence"
              f" plus {grace} grace chance{'s' if grace != 1 else ''}.", "success")
        return redirect(url_for("bookings.settings"))
    used = (scope_query(MicroTeachingBooking.query.outerjoin(MicroTeachingSlot), MicroTeachingSlot.site_id)
            .filter(MicroTeachingBooking.reschedule_count > 0).count())
    return render_template("bookings/settings.html", rules=rules, form={"chances": rules["chances"], "grace": rules["grace"]},
                           used=used)
