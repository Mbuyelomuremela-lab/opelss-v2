"""Export data to Excel or CSV for analysis outside the app."""
from datetime import timedelta

from flask import Blueprint, render_template, request, abort
from flask_login import current_user
from sqlalchemy import func

from app.models import (Asset, FaultReport, AssetRequest, Visitor, MicroTeachingSlot, MicroTeachingBooking,
                        MicroTeachingBookingHistory, Enquiry, Event, Task, AttendanceRecord, Site, User)
from app.models.choices import (ASSET_CATEGORIES, ASSET_CONDITIONS, ASSET_STATUSES, VISITOR_TYPES, VISIT_PURPOSES,
                                BOOKING_STATUSES, ENQUIRY_STATUSES, ENQUIRY_CATEGORIES, EVENT_STATUSES, EVENT_TYPES,
                                TASK_STATUSES, FAULT_STATUSES, ASSET_REQUEST_STATUSES, label)
from app.services.exporter import workbook_response
from app.utils.helpers import parse_date, parse_uuid
from app.utils.security import permission_required, scope_query
from app.utils.timeutil import now

reports_bp = Blueprint("reports", __name__, url_prefix="/staff/reports")

CAT = [(c[0], c[1]) for c in ASSET_CATEGORIES]


def _name(u):
    return u.full_name if u else ""


def _site(obj):
    return obj.site.name if getattr(obj, "site", None) else ""


def _range(q, column, start, end):
    if start:
        q = q.filter(column >= start)
    if end:
        q = q.filter(column < end + timedelta(days=1))
    return q


def ds_assets(start, end, site_id):
    q = scope_query(Asset.query, Asset.site_id)
    if site_id:
        q = q.filter(Asset.site_id == site_id)
    headers = ["Tag number", "Serial number", "Name", "Class", "Category", "Brand", "Model", "Site", "Location",
               "Condition", "Status", "Recorded by", "Date loaded", "Last updated by",
               "Last updated at", "Verified by", "Verified at", "Notes"]
    rows = [[a.ref, a.serial_number, a.name, a.asset_class, label(CAT, a.category), a.brand, a.model, _site(a),
             a.location, label(ASSET_CONDITIONS, a.condition), label(ASSET_STATUSES, a.status),
             _name(a.created_by), a.created_at, _name(a.updated_by), a.updated_at, _name(a.verified_by), a.verified_at,
             a.notes] for a in q.order_by(Asset.tag_number).all()]
    return headers, rows


def ds_faults(start, end, site_id):
    q = _range(scope_query(FaultReport.query, FaultReport.site_id), FaultReport.reported_at, start, end)
    if site_id:
        q = q.filter(FaultReport.site_id == site_id)
    headers = ["Reference", "Site", "Asset tag", "Category", "Title", "Description", "Severity", "Status",
               "Reported by", "Reported at", "Assigned to", "Resolved at", "Resolution"]
    rows = [[f.reference, _site(f), f.asset.ref if f.asset else "", label(CAT, f.category), f.title,
             f.description, f.severity, label(FAULT_STATUSES, f.status), _name(f.reported_by), f.reported_at,
             _name(f.assigned_to), f.resolved_at, f.resolution_note] for f in q.order_by(FaultReport.reported_at).all()]
    return headers, rows


def ds_asset_requests(start, end, site_id):
    q = _range(scope_query(AssetRequest.query.join(Asset), Asset.site_id), AssetRequest.created_at, start, end)
    if site_id:
        q = q.filter(Asset.site_id == site_id)
    headers = ["Asset tag", "Asset", "Site", "Requested by", "Requested at", "Purpose", "Destination", "From", "To",
               "Status", "Reviewed by", "Reviewed at", "Review note", "Returned at", "Returned condition"]
    rows = [[r.asset.ref, r.asset.name, _site(r.asset), _name(r.requested_by), r.created_at, r.purpose,
             r.destination, r.start_date, r.end_date, label(ASSET_REQUEST_STATUSES, r.status), _name(r.reviewed_by),
             r.reviewed_at, r.review_note, r.returned_at, r.returned_condition]
            for r in q.order_by(AssetRequest.created_at).all()]
    return headers, rows


def ds_visitors(start, end, site_id):
    q = _range(scope_query(Visitor.query, Visitor.site_id), Visitor.time_in, start, end)
    if site_id:
        q = q.filter(Visitor.site_id == site_id)
    headers = ["Date", "Time in", "Time out", "Site", "Name", "Visitor type", "Student / ID number", "E-mail", "Phone",
               "Organisation / school", "Gender", "Purpose", "Purpose detail", "Group size", "Self-registered",
               "Recorded by", "Notes"]
    rows = [[v.time_in.date() if v.time_in else "", v.time_in.strftime("%H:%M") if v.time_in else "",
             v.time_out.strftime("%H:%M") if v.time_out else "", _site(v), v.full_name,
             label(VISITOR_TYPES, v.visitor_type), v.student_number, v.email, v.phone, v.organisation, v.gender,
             label(VISIT_PURPOSES, v.purpose), v.purpose_detail, v.group_size, "Yes" if v.self_registered else "No",
             _name(v.recorded_by), v.notes] for v in q.order_by(Visitor.time_in).all()]
    return headers, rows


def ds_attendance(start, end, site_id):
    if not current_user.can("attendance.view_all"):
        abort(403)
    q = AttendanceRecord.query
    if start:
        q = q.filter(AttendanceRecord.work_date >= start)
    if end:
        q = q.filter(AttendanceRecord.work_date <= end)
    if site_id:
        q = q.filter(AttendanceRecord.site_id == site_id)
    headers = ["Date", "Staff member", "E-mail", "Role", "Site", "Clock in", "Clock out", "Hours",
               "Reason for leaving early"]
    rows = [[r.work_date, _name(r.user), r.user.primary_email if r.user else "", r.user.role_name if r.user else "",
             _site(r), r.clock_in.strftime("%H:%M") if r.clock_in else "",
             r.clock_out.strftime("%H:%M") if r.clock_out else "", r.hours, r.early_reason]
            for r in q.order_by(AttendanceRecord.work_date, AttendanceRecord.user_id).all()]
    return headers, rows


def ds_bookings(start, end, site_id):
    q = scope_query(MicroTeachingBooking.query.outerjoin(MicroTeachingSlot), MicroTeachingSlot.site_id)
    if start:
        q = q.filter(MicroTeachingSlot.date >= start)
    if end:
        q = q.filter(MicroTeachingSlot.date <= end)
    if site_id:
        q = q.filter(MicroTeachingSlot.site_id == site_id)
    headers = ["Reference", "Student number", "Name", "E-mail", "Phone", "Module", "Delivery", "Venue / run by",
               "Lesson date", "Time",
               "Status", "Reschedules after absence", "Marked by", "Marked at", "Booked at", "Staff note"]
    rows = []
    for b in q.order_by(MicroTeachingSlot.date).all():
        s = b.slot
        rows.append([b.reference, b.student_number, b.full_name, b.email, b.phone, b.module_code,
                     ("Online (Teams)" if s.is_online else "At the venue") if s else "",
                     s.site.name if s else "", s.date if s else "",
                     f"{s.start_time:%H:%M}-{s.end_time:%H:%M}" if s else "", label(BOOKING_STATUSES, b.status),
                     b.reschedule_count, _name(b.marked_by), b.marked_at, b.created_at, b.staff_note])
    return headers, rows


def ds_booking_history(start, end, site_id):
    q = (MicroTeachingBookingHistory.query.join(MicroTeachingBooking)
         .outerjoin(MicroTeachingSlot, MicroTeachingBooking.slot_id == MicroTeachingSlot.id))
    q = scope_query(q, MicroTeachingSlot.site_id)
    q = _range(q, MicroTeachingBookingHistory.created_at, start, end)
    if site_id:
        q = q.filter(MicroTeachingSlot.site_id == site_id)
    headers = ["When", "Booking reference", "Student number", "Name", "Action", "Details", "Slot", "Venue", "By"]
    rows = [[h.created_at, h.booking.reference, h.booking.student_number, h.booking.full_name, h.action, h.details,
             h.slot_label, h.site_name, h.actor] for h in q.order_by(MicroTeachingBookingHistory.created_at).all()]
    return headers, rows


def ds_slots(start, end, site_id):
    q = scope_query(MicroTeachingSlot.query, MicroTeachingSlot.site_id)
    if start:
        q = q.filter(MicroTeachingSlot.date >= start)
    if end:
        q = q.filter(MicroTeachingSlot.date <= end)
    if site_id:
        q = q.filter(MicroTeachingSlot.site_id == site_id)
    headers = ["Date", "Start", "End", "Delivery", "Venue / run by", "Teams link", "Seats", "Booked", "Available",
               "Attended", "Absent", "Active", "Notes"]
    rows = []
    for s in q.order_by(MicroTeachingSlot.date, MicroTeachingSlot.start_time).all():
        rows.append([s.date, s.start_time.strftime("%H:%M"), s.end_time.strftime("%H:%M"),
                     "Online (Teams)" if s.is_online else "At the venue", _site(s), s.meeting_link or "", s.capacity,
                     s.seats_taken, s.seats_available, sum(1 for b in s.bookings if b.status == "attended"),
                     sum(1 for b in s.bookings if b.status == "absent"), "Yes" if s.active else "No", s.notes])
    return headers, rows


def ds_enquiries(start, end, site_id):
    q = _range(scope_query(Enquiry.query, Enquiry.site_id), Enquiry.created_at, start, end)
    if site_id:
        q = q.filter(Enquiry.site_id == site_id)
    headers = ["Reference", "Site", "Student number", "Student", "E-mail", "Phone", "Category", "Priority", "Subject",
               "Status", "Logged by", "Submitted at", "Assigned to", "Assigned at", "In progress at", "Resolved at",
               "Closed at", "Days open", "Resolution"]
    rows = []
    for e in q.order_by(Enquiry.created_at).all():
        end_at = e.closed_at or e.resolved_at or now()
        rows.append([e.reference, _site(e), e.student_number, e.student_name, e.email, e.phone,
                     label(ENQUIRY_CATEGORIES, e.category), e.priority, e.subject, label(ENQUIRY_STATUSES, e.status),
                     _name(e.created_by), e.created_at, _name(e.assigned_to), e.assigned_at, e.in_progress_at,
                     e.resolved_at, e.closed_at, (end_at - e.created_at).days if e.created_at else "", e.resolution])
    return headers, rows


def ds_events(start, end, site_id):
    if not current_user.can("events.view"):
        abort(403)
    q = _range(Event.query, Event.start_at, start, end)
    headers = ["Title", "Type", "Status", "Start", "End", "Venue", "Budget", "Expected attendance", "Actual attendance",
               "Created by", "Approved / declined by", "Reviewed at", "Review note", "Documents", "Equipment booked"]
    rows = [[e.title, label(EVENT_TYPES, e.event_type), label(EVENT_STATUSES, e.status), e.start_at, e.end_at,
             e.venue, e.budget_amount, e.expected_attendance, e.actual_attendance, _name(e.created_by),
             _name(e.reviewed_by), e.reviewed_at, e.review_note, len(e.documents), len(e.equipment)]
            for e in q.order_by(Event.start_at).all()]
    return headers, rows


def ds_tasks(start, end, site_id):
    if not current_user.can("tasks.assign"):
        abort(403)
    q = _range(Task.query, Task.created_at, start, end)
    headers = ["Title", "Event", "Assigned to", "Assigned by", "Priority", "Status", "Due", "Created", "Completed",
               "Updates"]
    rows = [[t.title, t.event.title if t.event else "", _name(t.assigned_to), _name(t.assigned_by), t.priority,
             label(TASK_STATUSES, t.status), t.due_date, t.created_at, t.completed_at, len(t.updates)]
            for t in q.order_by(Task.created_at).all()]
    return headers, rows


DATASETS = {
    # key: (title, description, function, permission needed besides reports.export, date filter meaning)
    "assets": ("Assets", "Every asset with condition, status and who recorded / updated / verified it", ds_assets, "assets.view"),
    "faults": ("Fault reports", "Non-functional assets and facility problems", ds_faults, "faults.view"),
    "asset_requests": ("Asset requests", "Requests to use assets outside the office", ds_asset_requests, "asset_requests.view"),
    "visitors": ("Visitors", "Visitors to labs, hubs and regional offices", ds_visitors, "visitors.view"),
    "attendance": ("Staff attendance", "Clock in / clock out records", ds_attendance, "attendance.view_all"),
    "bookings": ("Micro-teaching bookings", "Student bookings with attendance status", ds_bookings, "bookings.view"),
    "booking_history": ("Micro-teaching booking history", "Every booking change, reschedule and attendance mark", ds_booking_history, "bookings.view"),
    "slots": ("Micro-teaching slots", "Slots with seats booked and available", ds_slots, "bookings.view"),
    "enquiries": ("Enquiries", "Escalated enquiries with their timeline", ds_enquiries, "enquiries.view"),
    "events": ("Events & campaigns", "Plans, approvals and outcomes", ds_events, "events.view"),
    "tasks": ("Tasks", "Assigned tasks and their status", ds_tasks, "tasks.assign"),
}


@reports_bp.route("/")
@permission_required("reports.export")
def index():
    available = {k: v for k, v in DATASETS.items() if current_user.can(v[3])}
    sites = scope_query(Site.query, Site.id).order_by(Site.name).all()
    return render_template("reports/index.html", datasets=available, sites=sites)


@reports_bp.route("/export/<dataset>.<fmt>")
@permission_required("reports.export")
def export(dataset, fmt):
    if dataset not in DATASETS or fmt not in ("xlsx", "csv"):
        abort(404)
    title, _desc, fn, perm = DATASETS[dataset]
    if not current_user.can(perm):
        abort(403)
    start, end = parse_date(request.args.get("from")), parse_date(request.args.get("to"))
    site_id = parse_uuid(request.args.get("site"))
    headers, rows = fn(start, end, site_id)
    stamp = now().strftime("%Y%m%d_%H%M")
    return workbook_response(f"opelss_{dataset}_{stamp}", headers, rows, fmt, sheet_title=title)
