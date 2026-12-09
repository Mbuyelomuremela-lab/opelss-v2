"""Visitors, micro-teaching, enquiries and staff attendance."""
import uuid

from app.extensions import db
from app.utils.timeutil import now


class Visitor(db.Model):
    __tablename__ = "visitors"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"), index=True)
    full_name = db.Column(db.String(150), nullable=False)
    visitor_type = db.Column(db.String(40), nullable=False, index=True)
    student_number = db.Column(db.String(20))  # UNISA student number or ID / school learner no.
    email = db.Column(db.String(150))
    phone = db.Column(db.String(20))
    organisation = db.Column(db.String(150))  # school, institution, company
    gender = db.Column(db.String(20))
    purpose = db.Column(db.String(40), nullable=False, index=True)
    purpose_detail = db.Column(db.String(255))
    group_size = db.Column(db.Integer, default=1, nullable=False)
    time_in = db.Column(db.DateTime, default=now, index=True)
    time_out = db.Column(db.DateTime)
    self_registered = db.Column(db.Boolean, default=False, nullable=False)
    notes = db.Column(db.Text)

    recorded_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, default=now)
    updated_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = db.Column(db.DateTime, default=now)

    site = db.relationship("Site")
    recorded_by = db.relationship("User", foreign_keys=[recorded_by_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_id])


# ------------------------------------------------------------------ micro-teaching
class MicroTeachingSlot(db.Model):
    __tablename__ = "mt_slots"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="CASCADE"), index=True, nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    capacity = db.Column(db.Integer, nullable=False, default=10)
    notes = db.Column(db.String(255))
    # physical: at the site's address. online: on Microsoft Teams; the site is the centre that runs it
    # (its staff manage the slot and mark attendance). The link is only shown to booked students.
    mode = db.Column(db.String(20), nullable=False, default="physical", server_default="physical")
    meeting_link = db.Column(db.String(500))
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, default=now)

    site = db.relationship("Site")
    created_by = db.relationship("User")
    bookings = db.relationship("MicroTeachingBooking", back_populates="slot")

    @property
    def is_online(self):
        return self.mode == "online"

    @property
    def mode_label(self):
        return "Online (Microsoft Teams)" if self.is_online else "At the venue"

    @property
    def place(self):
        """Where the lesson happens, in a few words: the venue name, or 'Online (Teams)' and who runs it."""
        site = self.site.name if self.site else ""
        return f"Online (Microsoft Teams), run by {site}" if self.is_online else site

    @property
    def seats_taken(self):
        return sum(1 for b in self.bookings if b.status != "cancelled")

    @property
    def seats_available(self):
        return max(self.capacity - self.seats_taken, 0)

    @property
    def is_open(self):
        from app.utils.timeutil import today
        return self.active and self.date >= today() and self.seats_available > 0

    @property
    def label(self):
        return f"{self.date:%a %d %b %Y} {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class MicroTeachingBooking(db.Model):
    __tablename__ = "mt_bookings"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reference = db.Column(db.String(20), unique=True, nullable=False)
    slot_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("mt_slots.id", ondelete="SET NULL"), index=True)
    # one booking per student: enforced on the student number
    student_number = db.Column(db.String(20), unique=True, nullable=False)
    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=False, index=True)
    phone = db.Column(db.String(20))
    module_code = db.Column(db.String(20))
    status = db.Column(db.String(20), default="awaiting", nullable=False, index=True)
    # times the student rebooked after being marked absent (limits: services/booking_rules.py)
    reschedule_count = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=now)
    updated_at = db.Column(db.DateTime, default=now)
    marked_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    marked_at = db.Column(db.DateTime)
    staff_note = db.Column(db.String(255))

    slot = db.relationship("MicroTeachingSlot", back_populates="bookings")
    marked_by = db.relationship("User")
    history = db.relationship("MicroTeachingBookingHistory", back_populates="booking",
                              cascade="all, delete-orphan", order_by="MicroTeachingBookingHistory.created_at")

    # ---- rebooking after an absence: `chances` regular chances, then `grace` final grace chances
    @property
    def rules(self):
        from app.services.booking_rules import rules
        return rules()

    @property
    def reschedules_left(self):
        return max(self.rules["total"] - self.reschedule_count, 0)

    @property
    def regular_left(self):
        return max(self.rules["chances"] - self.reschedule_count, 0)

    @property
    def next_is_grace(self):
        """The next rebooking after an absence would use a grace chance."""
        return self.regular_left == 0 and self.reschedules_left > 0

    @property
    def on_grace(self):
        """This booking was made with a grace chance."""
        return self.reschedule_count > self.rules["chances"]

    @property
    def lesson_day_reached(self):
        from app.utils.timeutil import today
        return self.slot is not None and self.slot.date <= today()

    @property
    def needs_marking(self):
        """The lesson day has come and the facilitator has not marked attended / absent yet."""
        return self.status == "awaiting" and self.lesson_day_reached

    @property
    def student_can_change(self):
        """Students may change freely until the lesson date, rebook after cancelling, and rebook after
        an absence while they still have chances."""
        if self.status == "awaiting":
            return not self.lesson_day_reached
        if self.status == "cancelled":
            return True
        if self.status == "absent":
            return self.reschedules_left > 0
        return False


class MicroTeachingBookingHistory(db.Model):
    __tablename__ = "mt_booking_history"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("mt_bookings.id", ondelete="CASCADE"), index=True)
    action = db.Column(db.String(40), nullable=False)  # booked, changed, rescheduled, attended, absent, cancelled
    details = db.Column(db.String(255))
    slot_label = db.Column(db.String(150))
    site_name = db.Column(db.String(150))
    actor = db.Column(db.String(150))  # "student" or staff name
    created_at = db.Column(db.DateTime, default=now)

    booking = db.relationship("MicroTeachingBooking", back_populates="history")


class StudentOTP(db.Model):
    __tablename__ = "student_otps"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), nullable=False, index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    purpose = db.Column(db.String(40), nullable=False)
    attempts = db.Column(db.Integer, default=0, nullable=False)
    used = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now)
    expires_at = db.Column(db.DateTime, nullable=False)


# ------------------------------------------------------------------ enquiries
class Enquiry(db.Model):
    __tablename__ = "enquiries"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reference = db.Column(db.String(20), unique=True, nullable=False, index=True)
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"), index=True)
    student_number = db.Column(db.String(20), index=True)
    student_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(20))
    category = db.Column(db.String(40), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    priority = db.Column(db.String(20), default="normal", nullable=False)
    status = db.Column(db.String(20), default="open", nullable=False, index=True)
    resolution = db.Column(db.Text)

    created_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, default=now, index=True)
    updated_at = db.Column(db.DateTime, default=now)
    assigned_to_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    assigned_at = db.Column(db.DateTime)
    in_progress_at = db.Column(db.DateTime)
    resolved_at = db.Column(db.DateTime)
    closed_at = db.Column(db.DateTime)

    site = db.relationship("Site")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    assigned_to = db.relationship("User", foreign_keys=[assigned_to_id])
    updates = db.relationship("EnquiryUpdate", back_populates="enquiry", cascade="all, delete-orphan",
                              order_by="EnquiryUpdate.created_at")

    @property
    def is_locked(self):
        """Once HQ takes it past 'open', the logging intern can no longer edit or delete it."""
        return self.status != "open"


class EnquiryUpdate(db.Model):
    __tablename__ = "enquiry_updates"

    id = db.Column(db.Integer, primary_key=True)
    enquiry_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("enquiries.id", ondelete="CASCADE"), index=True)
    status = db.Column(db.String(20))
    note = db.Column(db.Text)
    visible_to_student = db.Column(db.Boolean, default=True, nullable=False)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime, default=now)

    enquiry = db.relationship("Enquiry", back_populates="updates")
    user = db.relationship("User")


# ------------------------------------------------------------------ attendance
class AttendanceRecord(db.Model):
    __tablename__ = "attendance_records"
    __table_args__ = (db.UniqueConstraint("user_id", "work_date", name="uq_attendance_user_day"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"))
    work_date = db.Column(db.Date, nullable=False, index=True)
    clock_in = db.Column(db.DateTime)
    clock_out = db.Column(db.DateTime)
    early_reason = db.Column(db.Text)
    clock_in_lat = db.Column(db.Float)
    clock_in_lng = db.Column(db.Float)
    clock_out_lat = db.Column(db.Float)
    clock_out_lng = db.Column(db.Float)
    # set when the day was worked under an approved off-site request (no location / clock-out time check)
    offsite_request_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("offsite_requests.id", ondelete="SET NULL"))

    user = db.relationship("User")
    site = db.relationship("Site")
    offsite_request = db.relationship("OffsiteRequest")

    @property
    def hours(self):
        if self.clock_in and self.clock_out:
            return round((self.clock_out - self.clock_in).total_seconds() / 3600, 2)
        return None


class OffsiteRequest(db.Model):
    """A staff member's request to work away from their site (workshop, training, event...) for a period.

    While an approved request covers the day, the user can log in and clock in / out from anywhere and
    may clock out at any time without giving an early-leave reason. Requests are never deleted: they are
    the record of why the checks were off."""
    __tablename__ = "offsite_requests"

    id = db.Column(db.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reference = db.Column(db.String(20), unique=True, nullable=False)
    user_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    site_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("sites.id", ondelete="SET NULL"), index=True)  # home site when asked
    start_date = db.Column(db.Date, nullable=False, index=True)
    end_date = db.Column(db.Date, nullable=False, index=True)
    reason = db.Column(db.String(30), nullable=False)
    destination = db.Column(db.String(200), nullable=False)
    details = db.Column(db.Text, nullable=False)
    attachment = db.Column(db.String(255))
    attachment_name = db.Column(db.String(255))
    status = db.Column(db.String(20), default="pending", nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=now)

    reviewed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime)
    review_note = db.Column(db.Text)
    # cancelled by the requester, or ended early by an approver
    closed_by_id = db.Column(db.Uuid(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    closed_at = db.Column(db.DateTime)
    close_note = db.Column(db.Text)
    original_end_date = db.Column(db.Date)  # end date before an approver ended it early

    user = db.relationship("User", foreign_keys=[user_id])
    site = db.relationship("Site")
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    closed_by = db.relationship("User", foreign_keys=[closed_by_id])

    @property
    def days(self):
        return (self.end_date - self.start_date).days + 1

    def covers(self, day):
        return self.status in ("approved", "ended") and self.start_date <= day <= self.end_date

    @property
    def is_current(self):
        from app.utils.timeutil import today
        return self.covers(today())

    @property
    def is_upcoming(self):
        from app.utils.timeutil import today
        return self.status == "approved" and self.start_date > today()

    @property
    def is_past(self):
        from app.utils.timeutil import today
        return self.end_date < today()
