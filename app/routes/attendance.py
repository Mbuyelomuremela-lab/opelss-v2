"""Clock in / clock out, attendance views and monthly timesheets."""
import calendar
from datetime import date, datetime, time

from flask import Blueprint, Response, render_template, request, redirect, url_for, flash, abort, current_app
from flask_login import login_required, current_user

from app.extensions import db
from app.models import AttendanceRecord, OffsiteRequest, User, Site
from app.models.choices import EARLY_KNOCK_OFF
from app.services.exporter import workbook_response
from app.services.offsite import active_request
from app.services.timesheet_pdf import build_timesheet_pdf
from app.utils.helpers import parse_float, parse_uuid, parse_date, distance_m
from app.utils.security import permission_required
from app.utils.timeutil import now, today

attendance_bp = Blueprint("attendance", __name__, url_prefix="/staff/attendance")


def today_record(user):
    return AttendanceRecord.query.filter_by(user_id=user.id, work_date=today()).first()


def _location_error(lat, lng):
    """Site-based staff must also be inside their geofence to clock in or out, unless an approved off-site
    request covers today."""
    if not current_user.requires_geofence or active_request(current_user):
        return None
    from app.routes.auth import check_geofence
    return check_geofence(current_user, lat, lng)


@attendance_bp.route("/clock-in", methods=["POST"])
@permission_required("attendance.clock")
def clock_in():
    lat, lng = parse_float(request.form.get("lat")), parse_float(request.form.get("lng"))
    err = _location_error(lat, lng)
    if err:
        flash(err, "danger")
        return redirect(request.referrer or url_for("dashboard.index"))
    record = today_record(current_user)
    if record and record.clock_in:
        flash(f"You already clocked in today at {record.clock_in:%H:%M}.", "info")
    else:
        away = active_request(current_user)
        record = record or AttendanceRecord(user_id=current_user.id, work_date=today())
        record.site_id = current_user.site_id
        record.clock_in = now()
        record.clock_in_lat, record.clock_in_lng = lat, lng
        record.offsite_request_id = away.id if away else None
        db.session.add(record)
        db.session.commit()
        flash(f"Clocked in at {record.clock_in:%H:%M}" + (f" (off-site: {away.destination})." if away else "."), "success")
    return redirect(request.referrer or url_for("dashboard.index"))


@attendance_bp.route("/clock-out", methods=["POST"])
@permission_required("attendance.clock")
def clock_out():
    record = today_record(current_user)
    if not record or not record.clock_in:
        flash("You have not clocked in today.", "warning")
        return redirect(request.referrer or url_for("dashboard.index"))
    if record.clock_out:
        flash(f"You already clocked out at {record.clock_out:%H:%M}.", "info")
        return redirect(request.referrer or url_for("dashboard.index"))
    lat, lng = parse_float(request.form.get("lat")), parse_float(request.form.get("lng"))
    err = _location_error(lat, lng)
    if err:
        flash(err, "danger")
        return redirect(request.referrer or url_for("dashboard.index"))
    t = now()
    reason = (request.form.get("early_reason") or "").strip()
    away = active_request(current_user)
    if away:
        record.offsite_request_id = away.id
    if t.time() < time(*EARLY_KNOCK_OFF) and len(reason) < 5 and not away:
        flash(f"You are clocking out before {EARLY_KNOCK_OFF[0]:02d}:{EARLY_KNOCK_OFF[1]:02d}. "
              "Please give a reason for leaving early.", "danger")
        return redirect(url_for("attendance.my_attendance", early=1))
    record.clock_out = t
    record.early_reason = reason or None
    record.clock_out_lat, record.clock_out_lng = lat, lng
    db.session.commit()
    flash(f"Clocked out at {t:%H:%M}.", "success")
    return redirect(request.referrer or url_for("dashboard.index"))


def _month_from_args():
    try:
        year = int(request.args.get("year") or today().year)
        month = int(request.args.get("month") or today().month)
        date(year, month, 1)
    except ValueError:
        year, month = today().year, today().month
    return year, month


def _records_for(user_id, year, month):
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    return (AttendanceRecord.query.filter(AttendanceRecord.user_id == user_id,
                                          AttendanceRecord.work_date.between(first, last))
            .order_by(AttendanceRecord.work_date).all())


def _month_options():
    t = today()
    opts = []
    y, m = t.year, t.month
    for _ in range(12):
        opts.append((y, m, f"{calendar.month_name[m]} {y}"))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return opts


@attendance_bp.route("/")
@permission_required("attendance.clock", "attendance.view_all", any_of=True)
def my_attendance():
    year, month = _month_from_args()
    records = _records_for(current_user.id, year, month)
    total = round(sum(r.hours or 0 for r in records), 2)
    return render_template("attendance/mine.html", records=records, year=year, month=month,
                           month_name=calendar.month_name[month], months=_month_options(),
                           today_rec=today_record(current_user), total=total,
                           early_cutoff=f"{EARLY_KNOCK_OFF[0]:02d}:{EARLY_KNOCK_OFF[1]:02d}")


def _timesheet_rows(user, year, month):
    by_day = {r.work_date: r for r in _records_for(user.id, year, month)}
    rows = []
    for day in range(1, calendar.monthrange(year, month)[1] + 1):
        d = date(year, month, day)
        r = by_day.get(d)
        rows.append([
            d.strftime("%Y-%m-%d"), d.strftime("%A"),
            r.clock_in.strftime("%H:%M") if r and r.clock_in else "",
            r.clock_out.strftime("%H:%M") if r and r.clock_out else "",
            r.hours if r and r.hours is not None else "",
            (r.early_reason or "") if r else "",
            (f"Off-site ({r.offsite_request.reference}): {r.offsite_request.destination}" if r and r.offsite_request
             else "" if r else ("Weekend" if d.weekday() >= 5 else "No record")),
        ])
    return rows


@attendance_bp.route("/timesheet.<fmt>")
@login_required
def timesheet(fmt):
    if fmt not in ("xlsx", "csv", "pdf"):
        abort(404)
    if fmt != "pdf" and not current_user.can("attendance.view_all"):
        abort(403)  # staff download their own timesheet as the PDF; Excel / CSV is for managers
    year, month = _month_from_args()
    user_id = parse_uuid(request.args.get("user"))
    if user_id and user_id != current_user.id:
        if not current_user.can("attendance.view_all"):
            abort(403)
        user = db.get_or_404(User, user_id)
    else:
        if not current_user.can_any("attendance.timesheet", "attendance.view_all"):
            abort(403)
        user = current_user
    safe_name = "".join(ch for ch in (user.full_name or "staff") if ch.isalnum() or ch in " -_").strip().replace(" ", "_")
    if fmt == "pdf":
        records = {r.work_date: r for r in _records_for(user.id, year, month)}
        pdf = build_timesheet_pdf(user, year, month, records)
        return Response(pdf, mimetype="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{safe_name}_Timesheet_{calendar.month_name[month]}_{year}.pdf"'})
    rows = _timesheet_rows(user, year, month)
    total = round(sum(r[4] for r in rows if isinstance(r[4], (int, float))), 2)
    title = [
        ["OPELSS monthly timesheet"],
        ["Name", user.full_name or user.primary_email],
        ["Role", user.role_name],
        ["Workplace", user.site.name if user.site else ""],
        ["Month", f"{calendar.month_name[month]} {year}"],
        ["Total hours", total],
        [],
    ]
    headers = ["Date", "Day", "Clock in", "Clock out", "Hours", "Reason for leaving early", "Note"]
    return workbook_response(f"timesheet_{safe_name}_{year}-{month:02d}", headers, rows, fmt,
                             preamble=title, sheet_title="Timesheet")


@attendance_bp.route("/all")
@permission_required("attendance.view_all")
def all_attendance():
    day = parse_date(request.args.get("date")) or today()
    site_id = parse_uuid(request.args.get("site"))
    q = User.query.filter(User.active.is_(True), User.is_admin.is_(False))
    if site_id:
        q = q.filter(User.site_id == site_id)
    users = q.order_by(User.full_name).all()
    users = [u for u in users if u.can("attendance.clock")]
    recs = {r.user_id: r for r in AttendanceRecord.query.filter_by(work_date=day).all()}
    offsite = {r.user_id: r for r in OffsiteRequest.query.filter(
        OffsiteRequest.status.in_(["approved", "ended"]), OffsiteRequest.start_date <= day,
        OffsiteRequest.end_date >= day).all()}
    sites = Site.query.order_by(Site.name).all()
    return render_template("attendance/all.html", users=users, recs=recs, day=day, sites=sites, site_id=site_id,
                           months=_month_options(), offsite=offsite)
