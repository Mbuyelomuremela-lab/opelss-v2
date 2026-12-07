from datetime import timedelta

from flask import Blueprint, render_template, redirect, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app.extensions import db
from app.models import (Asset, FaultReport, AssetRequest, Visitor, MicroTeachingSlot, MicroTeachingBooking,
                        Enquiry, Event, Task, AttendanceRecord)
from app.routes.attendance import today_record
from app.utils.security import scope_query
from app.utils.timeutil import now, today

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/staff")


def _group_count(query, column):
    return dict(query.with_entities(column, func.count()).group_by(column).all())


@dashboard_bp.route("/")
@login_required
def index():
    if not current_user.can("dashboard.view"):
        # users without a dashboard still get a home: their profile
        return redirect(url_for("user.profile"))
    d = {}
    t = today()
    month_start = t.replace(day=1)
    can = current_user.can

    if can("attendance.clock"):
        d["attendance"] = today_record(current_user)

    if can("assets.view"):
        q = scope_query(Asset.query, Asset.site_id)
        d["assets_total"] = q.count()
        d["assets_by_status"] = _group_count(q, Asset.status)
        d["assets_by_condition"] = _group_count(q, Asset.condition)
        d["assets_unverified"] = q.filter(Asset.verified_at.is_(None)).count()

    if can("faults.view"):
        q = scope_query(FaultReport.query, FaultReport.site_id).filter(FaultReport.status.notin_(["resolved", "closed"]))
        d["faults_open"] = q.count()
        d["faults_recent"] = q.order_by(FaultReport.reported_at.desc()).limit(5).all()

    if can("asset_requests.review"):
        d["requests_pending"] = AssetRequest.query.filter_by(status="pending").count()
        d["requests_overdue"] = AssetRequest.query.filter(AssetRequest.status == "approved",
                                                          AssetRequest.end_date < t).count()
    elif can("asset_requests.create"):
        d["my_requests"] = AssetRequest.query.filter_by(requested_by_id=current_user.id).order_by(
            AssetRequest.created_at.desc()).limit(5).all()

    if can("visitors.view"):
        q = scope_query(Visitor.query, Visitor.site_id)
        total = lambda qq: qq.with_entities(func.coalesce(func.sum(Visitor.group_size), 0)).scalar()
        d["visitors_today"] = total(q.filter(func.date(Visitor.time_in) == t))
        d["visitors_month"] = total(q.filter(func.date(Visitor.time_in) >= month_start))
        d["visitors_on_site"] = q.filter(func.date(Visitor.time_in) == t, Visitor.time_out.is_(None)).count()
        d["visitors_by_purpose"] = sorted(
            q.filter(func.date(Visitor.time_in) >= month_start)
             .with_entities(Visitor.purpose, func.coalesce(func.sum(Visitor.group_size), 0))
             .group_by(Visitor.purpose).all(), key=lambda r: -r[1])[:6]

    if can("bookings.view"):
        slots = scope_query(MicroTeachingSlot.query, MicroTeachingSlot.site_id).filter(
            MicroTeachingSlot.active.is_(True), MicroTeachingSlot.date >= t, MicroTeachingSlot.date <= t + timedelta(days=14))
        slots = slots.order_by(MicroTeachingSlot.date, MicroTeachingSlot.start_time).all()
        d["slots_upcoming"] = slots[:6]
        d["seats_available"] = sum(s.seats_available for s in slots)
        bq = scope_query(MicroTeachingBooking.query.join(MicroTeachingSlot), MicroTeachingSlot.site_id)
        d["bookings_by_status"] = _group_count(bq, MicroTeachingBooking.status)
        d["bookings_to_mark"] = bq.filter(MicroTeachingBooking.status == "awaiting", MicroTeachingSlot.date <= t).count()

    if can("enquiries.view"):
        q = scope_query(Enquiry.query, Enquiry.site_id)
        d["enquiries_by_status"] = _group_count(q, Enquiry.status)
        if can("enquiries.manage"):
            d["enquiries_unassigned"] = q.filter(Enquiry.status == "open").count()
            d["enquiries_mine"] = q.filter(Enquiry.assigned_to_id == current_user.id,
                                           Enquiry.status.in_(["assigned", "in_progress"])).count()

    if can("events.view"):
        d["events_upcoming"] = (Event.query.filter(Event.end_at >= now(),
                                                   Event.status.in_(["approved", "in_progress", "submitted"]))
                                .order_by(Event.start_at).limit(5).all())
        if can("events.approve"):
            d["events_awaiting"] = Event.query.filter_by(status="submitted").count()

    if can("tasks.view") or can("tasks.assign"):
        d["my_tasks"] = (Task.query.filter(Task.assigned_to_id == current_user.id, Task.status != "done")
                         .order_by(Task.due_date.is_(None), Task.due_date).limit(6).all())

    if can("attendance.view_all"):
        d["clocked_in_today"] = AttendanceRecord.query.filter(AttendanceRecord.work_date == t,
                                                              AttendanceRecord.clock_in.isnot(None)).count()
        d["early_today"] = AttendanceRecord.query.filter(AttendanceRecord.work_date == t,
                                                         AttendanceRecord.early_reason.isnot(None)).count()

    return render_template("staff/dashboard.html", d=d, today=t)
