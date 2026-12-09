"""Student self-service site. No login: bookings are confirmed with an e-mailed one-time PIN."""
import re

from flask import Blueprint, render_template, request, redirect, url_for, flash, session, abort

from app.extensions import db
from app.models import (Site, Visitor, Enquiry, MicroTeachingSlot, MicroTeachingBooking,
                        MicroTeachingBookingHistory)
from sqlalchemy import or_

from app.models.choices import VISITOR_TYPES, VISIT_PURPOSES, PROVINCES, LESSON_MODES, values
from app.services import otp as otp_service
from app.services.booking_rules import describe as describe_chance
from app.services.emails import send_message
from app.utils.helpers import clean, parse_uuid, make_reference
from app.utils.timeutil import now, today

student_bp = Blueprint("student", __name__, url_prefix="/students")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
STUDENT_NO_RE = re.compile(r"^\d{7,10}$")
PENDING_KEY = "mt_pending_booking"
MANAGE_KEY = "mt_manage_student_number"


def _sites(micro_teaching_only=False):
    q = Site.query.filter(Site.active.is_(True), Site.site_type != "hq")
    if micro_teaching_only:
        q = q.filter(Site.hosts_micro_teaching.is_(True))
    return q.order_by(Site.province, Site.name).all()


def log_booking(booking, action, details=None, actor="student"):
    slot = booking.slot
    db.session.add(MicroTeachingBookingHistory(
        booking=booking, action=action, details=details, actor=actor,
        slot_label=slot.label if slot else None, site_name=(slot.place[:150] if slot and slot.site else None)))


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def lesson_details(booking):
    """The rows that describe a booking's lesson, for e-mails."""
    slot = booking.slot
    rows = [("Reference", booking.reference), ("Student number", booking.student_number)]
    if booking.module_code:
        rows.append(("Module", booking.module_code))
    if slot is not None:
        rows += [("Date", f"{slot.date:%A, %d %B %Y}"),
                 ("Time", f"{slot.start_time:%H:%M} - {slot.end_time:%H:%M}")]
        if slot.is_online:
            rows += [("Delivery", "Online on Microsoft Teams"),
                     ("Run by", slot.site.name if slot.site else None),
                     ("Teams link", slot.meeting_link or "We'll e-mail it to you before the lesson."),
                     ("Notes", slot.notes)]
        else:
            rows.append(("Delivery", "In person, at the venue"))
            if slot.site is not None:
                rows += [("Venue", slot.site.name), ("Address", slot.site.physical_address)]
            rows.append(("Directions / notes", slot.notes))
    return rows


ONLINE_TIP = "Join a few minutes early from a quiet place, with your camera and microphone working."
CHANGE_WORDS = {"site_id": "venue", "date": "date", "start_time": "time", "end_time": "time",
                "mode": "delivery (online or at a venue)", "meeting_link": "Teams link", "notes": "notes"}


def _join_words(words):
    words = list(dict.fromkeys(words))  # keep order, drop repeats (start and end time are both 'time')
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def notify_booking(booking, event, changed=None):
    """E-mail the student about their booking.
    event: confirmed, changed (moved to another slot), updated (staff edited the slot: `changed` lists the
    fields), cancelled or absent."""
    manage_url = url_for("student.manage_booking_start", _external=True)
    slot = booking.slot
    online = slot is not None and slot.is_online
    greeting = f"Dear {booking.full_name},"
    manage_hint = ("Need to change or cancel? Use the manage link. You'll need your student number and this "
                   "e-mail address, and we'll send you a code to confirm it's you.")
    # online lesson with a link: joining is the main action, managing the booking the second one
    if online and slot.meeting_link:
        buttons = {"button": ("Join the Teams meeting", slot.meeting_link),
                   "secondary": ("Manage my booking", manage_url)}
    else:
        buttons = {"button": ("Manage my booking", manage_url)}
    where = "Teams link" if online else "venue"
    if event == "confirmed":
        send_message(booking.email, f"Micro-teaching booking confirmed - {booking.reference}",
                     preheader=("Your online micro-teaching lesson is booked." if online
                                else "Your micro-teaching lesson is booked. Date, time and venue inside."),
                     heading="Your micro-teaching lesson is booked",
                     greeting=greeting,
                     intro=["Thank you for booking. Here are the details of your lesson. Please keep this e-mail."],
                     details=lesson_details(booking),
                     callout=(ONLINE_TIP + " " + manage_hint) if online else manage_hint, tone="info",
                     **buttons)
    elif event == "changed":
        send_message(booking.email, f"Micro-teaching booking changed - {booking.reference}",
                     preheader=f"Your micro-teaching lesson has a new date, time or {where}.",
                     heading="Your booking has changed",
                     greeting=greeting,
                     intro=["Your micro-teaching lesson has been moved. These are the new details:"],
                     details=lesson_details(booking),
                     callout=(f"Please use the new date, time and {where} shown above. " + manage_hint),
                     tone="warning", **buttons)
    elif event == "updated":
        changed = changed or []
        link_only = set(changed) <= {"meeting_link"} and online and slot.meeting_link
        what = _join_words([CHANGE_WORDS.get(f, f) for f in changed]) if changed else "details"
        send_message(booking.email,
                     (f"Your Teams link is ready - {booking.reference}" if link_only
                      else f"Micro-teaching lesson updated - {booking.reference}"),
                     preheader=("Here is the Microsoft Teams link for your lesson." if link_only
                                else f"The {what} of your micro-teaching lesson changed."),
                     heading="Your Teams link is ready" if link_only else "Your lesson details were updated",
                     greeting=greeting,
                     intro=(["Here is the link to join your online micro-teaching lesson:"] if link_only
                            else [f"The {what} of your micro-teaching lesson changed. These are the up-to-date "
                                  "details:"]),
                     details=lesson_details(booking),
                     callout=(ONLINE_TIP if link_only
                              else "Please check the details above, as they replace what we sent before. " + manage_hint),
                     tone="info" if link_only else "warning", **buttons)
    elif event == "cancelled":
        send_message(booking.email, f"Micro-teaching booking cancelled - {booking.reference}",
                     preheader="Your micro-teaching booking was cancelled.",
                     heading="Your booking was cancelled",
                     greeting=greeting,
                     intro=["Your micro-teaching booking has been cancelled. This was the lesson:"],
                     details=lesson_details(booking),
                     callout="You can book a new slot at any time.", tone="info",
                     button=("Book a new slot", url_for("student.micro_teaching", _external=True)))
    elif event == "absent":
        left, r = booking.reschedules_left, booking.rules
        if booking.next_is_grace:
            callout, tone = (f"You have used all {r['chances']} regular rebooking chances. You have "
                             f"{_plural(left, 'final grace chance')} left, so please make sure you attend your next "
                             "lesson."), "danger"
        elif left:
            extra = f", plus {_plural(r['grace'], 'final grace chance')}" if r["grace"] else ""
            callout, tone = (f"You can choose a new date and venue. You have {booking.regular_left} of "
                             f"{r['chances']} rebooking chances left{extra}."), "warning"
        else:
            callout, tone = ("You have used all your rebooking chances. Please contact your nearest support hub "
                             "for help."), "danger"
        steps = None
        if left:
            steps = ["Click the button below.",
                     "Enter your student number and this e-mail address.",
                     "Type the 6-digit code we e-mail you.",
                     "Click 'Choose a new date / venue' and pick a slot."]
        send_message(booking.email, f"You missed your micro-teaching lesson - {booking.reference}",
                     preheader="You were marked absent. Here's how to book a new date.",
                     heading="You missed your micro-teaching lesson",
                     greeting=greeting,
                     intro=["You were marked absent for this lesson:"],
                     details=lesson_details(booking),
                     callout=callout, tone=tone,
                     steps=steps,
                     button=("Choose a new date" if left else "View my booking", manage_url))


@student_bp.route("/")
def home():
    return render_template("student/home.html")


# ------------------------------------------------------------------ enquiries
@student_bp.route("/enquiries/track", methods=["GET", "POST"])
def track_enquiry():
    enquiry = None
    if request.method == "POST":
        ref = (request.form.get("reference") or "").strip().upper()
        ident = (request.form.get("identity") or "").strip().lower()
        enquiry = Enquiry.query.filter_by(reference=ref).first()
        # empty values never match (imported enquiries have no e-mail; a blank identity must not open them)
        known = {v for v in ((enquiry.email or "").lower(), (enquiry.student_number or "").lower()) if v} if enquiry else set()
        if not ident or ident not in known:
            enquiry = None
            flash("No enquiry matches that reference number and e-mail / student number.", "warning")
    return render_template("student/track_enquiry.html", enquiry=enquiry)


# ------------------------------------------------------------------ visitor self-registration
@student_bp.route("/visit/register", methods=["GET", "POST"])
def register_visit():
    sites = _sites()
    form = request.form
    if request.method == "POST":
        if form.get("website"):  # honeypot field: bots fill it, people don't see it
            return redirect(url_for("student.home"))
        errors = []
        site = db.session.get(Site, parse_uuid(form.get("site_id"))) if form.get("site_id") else None
        if site is None or not site.active:
            errors.append("Choose the support hub you are visiting.")
        if not clean(form.get("full_name")):
            errors.append("Enter your full name.")
        if form.get("visitor_type") not in values(VISITOR_TYPES):
            errors.append("Tell us who you are (visitor type).")
        if form.get("purpose") not in values(VISIT_PURPOSES):
            errors.append("Choose the purpose of your visit.")
        if form.get("purpose") == "other" and not clean(form.get("purpose_detail")):
            errors.append("Describe the purpose of your visit.")
        email = clean(form.get("email"), 150)
        if email and not EMAIL_RE.match(email):
            errors.append("Enter a valid e-mail address or leave it empty.")
        if form.get("consent") != "yes":
            errors.append("Please agree that we may record your visit.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("student/register_visit.html", sites=sites, form=form), 400
        visitor = Visitor(site=site, full_name=clean(form["full_name"], 150), visitor_type=form["visitor_type"],
                          student_number=clean(form.get("student_number"), 20), email=email,
                          phone=clean(form.get("phone"), 20), organisation=clean(form.get("organisation"), 150),
                          purpose=form["purpose"], purpose_detail=clean(form.get("purpose_detail"), 255),
                          group_size=1, self_registered=True, time_in=now())
        db.session.add(visitor)
        db.session.commit()
        return render_template("student/visit_done.html", visitor=visitor)
    return render_template("student/register_visit.html", sites=sites, form={})


# ------------------------------------------------------------------ micro-teaching: browse & book
@student_bp.route("/micro-teaching")
def micro_teaching():
    province = request.args.get("province") or None
    site_id = parse_uuid(request.args.get("site"))
    mode = request.args.get("mode") if request.args.get("mode") in values(LESSON_MODES) else None
    q = (MicroTeachingSlot.query.join(Site)
         .filter(MicroTeachingSlot.active.is_(True), MicroTeachingSlot.date >= today(), Site.active.is_(True)))
    if mode:
        q = q.filter(MicroTeachingSlot.mode == mode)
    if province:
        # online lessons can be joined from anywhere, so they stay in the list whatever the province
        q = q.filter(or_(MicroTeachingSlot.mode == "online", Site.province == province))
    if site_id:
        q = q.filter(MicroTeachingSlot.site_id == site_id)
    slots = q.order_by(MicroTeachingSlot.date, MicroTeachingSlot.start_time).all()
    return render_template("student/micro_teaching.html", slots=slots, sites=_sites(True),
                           provinces=PROVINCES, province=province, site_id=site_id, mode=mode)


def _validate_booking_form(form):
    errors = []
    if not clean(form.get("full_name")):
        errors.append("Enter your full name.")
    if not STUDENT_NO_RE.match((form.get("student_number") or "").strip()):
        errors.append("Enter a valid UNISA student number (digits only).")
    if not EMAIL_RE.match((form.get("email") or "").strip()):
        errors.append("Enter a valid e-mail address. We will send a confirmation code to it.")
    return errors


@student_bp.route("/micro-teaching/book/<uuid:slot_id>", methods=["GET", "POST"])
def book_slot(slot_id):
    slot = db.get_or_404(MicroTeachingSlot, slot_id)
    if not slot.is_open:
        flash("That slot is full or no longer available. Choose another one.", "warning")
        return redirect(url_for("student.micro_teaching"))
    if request.method == "POST":
        form = request.form
        errors = _validate_booking_form(form)
        student_number = (form.get("student_number") or "").strip()
        existing = MicroTeachingBooking.query.filter_by(student_number=student_number).first()
        if existing and existing.status != "cancelled":
            flash("You already have a micro-teaching booking. Each student may hold one booking: "
                  "manage your existing booking instead.", "warning")
            return redirect(url_for("student.manage_booking_start"))
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("student/book.html", slot=slot, form=form), 400
        session[PENDING_KEY] = {
            "slot_id": str(slot.id), "student_number": student_number,
            "full_name": clean(form.get("full_name"), 150), "email": form["email"].strip().lower(),
            "phone": clean(form.get("phone"), 20), "module_code": clean(form.get("module_code"), 20),
        }
        ok, err = otp_service.issue_otp(session[PENDING_KEY]["email"], "book")
        if not ok:
            flash(err, "warning")
        else:
            flash("We sent a 6-digit code to your e-mail. Enter it to confirm the booking.", "info")
        return redirect(url_for("student.verify_otp", purpose="book"))
    return render_template("student/book.html", slot=slot, form={})


@student_bp.route("/micro-teaching/verify/<purpose>", methods=["GET", "POST"])
def verify_otp(purpose):
    if purpose not in ("book", "manage"):
        abort(404)
    if purpose == "book":
        pending = session.get(PENDING_KEY)
        if not pending:
            return redirect(url_for("student.micro_teaching"))
        email = pending["email"]
    else:
        email = session.get("mt_manage_email")
        if not email:
            return redirect(url_for("student.manage_booking_start"))

    if request.method == "POST":
        if request.form.get("resend"):
            ok, err = otp_service.issue_otp(email, purpose)
            flash("A new code was sent." if ok else err, "info" if ok else "warning")
            return redirect(url_for("student.verify_otp", purpose=purpose))
        ok, err = otp_service.verify_otp(email, purpose, request.form.get("code"))
        if not ok:
            flash(err, "danger")
            return render_template("student/verify_otp.html", email=email, purpose=purpose), 400
        if purpose == "book":
            return _finalise_booking(session.pop(PENDING_KEY))
        return redirect(url_for("student.my_booking"))
    return render_template("student/verify_otp.html", email=email, purpose=purpose)


def _finalise_booking(pending):
    slot = db.session.get(MicroTeachingSlot, parse_uuid(pending["slot_id"]))
    if slot is None or not slot.is_open:
        flash("Sorry, that slot filled up while you were confirming. Choose another one.", "warning")
        return redirect(url_for("student.micro_teaching"))
    booking = MicroTeachingBooking.query.filter_by(student_number=pending["student_number"]).first()
    if booking and booking.status != "cancelled":
        flash("You already have a booking.", "warning")
        return redirect(url_for("student.manage_booking_start"))
    if booking is None:
        booking = MicroTeachingBooking(reference=make_reference("MT"), student_number=pending["student_number"])
        db.session.add(booking)
        action = "booked"
    else:
        action = "rebooked"
    booking.slot = slot
    booking.full_name = pending["full_name"]
    booking.email = pending["email"]
    booking.phone = pending["phone"]
    booking.module_code = pending["module_code"]
    booking.status = "awaiting"
    booking.updated_at = now()
    log_booking(booking, action)
    db.session.commit()
    notify_booking(booking, "confirmed")
    session[MANAGE_KEY] = booking.student_number
    session["mt_manage_email"] = booking.email
    flash(f"Booking confirmed. Your reference is {booking.reference}.", "success")
    return redirect(url_for("student.my_booking"))


# ------------------------------------------------------------------ micro-teaching: manage
@student_bp.route("/micro-teaching/manage", methods=["GET", "POST"])
def manage_booking_start():
    if request.method == "POST":
        student_number = (request.form.get("student_number") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        booking = MicroTeachingBooking.query.filter_by(student_number=student_number).first()
        # same message either way, so the form does not reveal who has a booking
        if booking and booking.email.lower() == email:
            otp_service.issue_otp(email, "manage")
        session[MANAGE_KEY] = student_number
        session["mt_manage_email"] = email
        flash("If a booking matches those details, a 6-digit code has been sent to the e-mail used for the booking.", "info")
        return redirect(url_for("student.verify_otp", purpose="manage"))
    return render_template("student/manage_start.html")


def _current_booking():
    email = otp_service.verified_email("manage") or otp_service.verified_email("book")
    student_number = session.get(MANAGE_KEY)
    if not email or not student_number:
        return None
    booking = MicroTeachingBooking.query.filter_by(student_number=student_number).first()
    if booking is None or booking.email.lower() != email:
        return None
    return booking


@student_bp.route("/micro-teaching/my-booking")
def my_booking():
    booking = _current_booking()
    if booking is None:
        flash("Confirm your e-mail to manage your booking.", "warning")
        return redirect(url_for("student.manage_booking_start"))
    slots = []
    if booking.status in ("awaiting", "absent", "cancelled"):
        slots = (MicroTeachingSlot.query.join(Site)
                 .filter(MicroTeachingSlot.active.is_(True), MicroTeachingSlot.date >= today(), Site.active.is_(True))
                 .order_by(MicroTeachingSlot.date, MicroTeachingSlot.start_time).all())
        slots = [s for s in slots if s.seats_available > 0 and s.id != booking.slot_id]
    if not booking.student_can_change:
        slots = []
    return render_template("student/my_booking.html", booking=booking, slots=slots, rules=booking.rules)


@student_bp.route("/micro-teaching/my-booking/change", methods=["POST"])
def change_booking():
    booking = _current_booking()
    if booking is None:
        return redirect(url_for("student.manage_booking_start"))
    slot = db.session.get(MicroTeachingSlot, parse_uuid(request.form.get("slot_id")))
    if slot is None or not slot.is_open or slot.id == booking.slot_id:
        flash("Choose an available slot.", "danger")
        return redirect(url_for("student.my_booking"))
    if booking.status == "attended":
        flash("Your micro-teaching lesson is already marked as attended.", "info")
        return redirect(url_for("student.my_booking"))
    if booking.status == "awaiting" and booking.lesson_day_reached:
        flash("Your lesson date has arrived, so the booking can no longer be changed. If you miss the lesson, "
              "the facilitator marks you absent and you can then choose a new date.", "warning")
        return redirect(url_for("student.my_booking"))
    if booking.status == "absent":
        if booking.reschedules_left <= 0:
            flash("You have used all your rebooking chances. Contact your nearest support hub.", "danger")
            return redirect(url_for("student.my_booking"))
        booking.reschedule_count += 1
        action, details = "rescheduled", f"Rebooked after absence ({describe_chance(booking.reschedule_count)})"
    elif booking.status == "cancelled":
        action, details = "rebooked", None
    else:
        action, details = "changed", "Student changed date / venue"
    booking.slot = slot
    booking.status = "awaiting"
    booking.marked_by_id, booking.marked_at = None, None
    booking.updated_at = now()
    log_booking(booking, action, details)
    db.session.commit()
    notify_booking(booking, "confirmed" if action == "rebooked" else "changed")
    msg = "Your booking was updated."
    if action == "rescheduled":
        msg += (" This booking uses your final grace chance: please make sure you attend." if booking.on_grace and not booking.reschedules_left
                else f" This booking uses {describe_chance(booking.reschedule_count)}.")
    flash(msg, "success")
    return redirect(url_for("student.my_booking"))


@student_bp.route("/micro-teaching/my-booking/cancel", methods=["POST"])
def cancel_booking():
    booking = _current_booking()
    if booking is None:
        return redirect(url_for("student.manage_booking_start"))
    if booking.status != "awaiting":
        flash("Only bookings awaiting attendance can be cancelled.", "warning")
        return redirect(url_for("student.my_booking"))
    if booking.lesson_day_reached:
        flash("Your lesson date has arrived, so the booking can no longer be cancelled.", "warning")
        return redirect(url_for("student.my_booking"))
    booking.status = "cancelled"
    booking.updated_at = now()
    log_booking(booking, "cancelled", "Cancelled by student")
    db.session.commit()
    notify_booking(booking, "cancelled")
    flash("Your booking was cancelled. You can book a new slot at any time.", "info")
    return redirect(url_for("student.my_booking"))


@student_bp.route("/micro-teaching/sign-out", methods=["POST"])
def booking_sign_out():
    otp_service.clear_verification()
    session.pop(MANAGE_KEY, None)
    session.pop("mt_manage_email", None)
    return redirect(url_for("student.home"))
