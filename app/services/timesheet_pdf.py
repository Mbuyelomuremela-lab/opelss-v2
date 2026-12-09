"""Monthly intern timesheet as a PDF, laid out like the UNISA internship programme form.

Signatures and the supervisor's weekly comment are left blank: they are filled in by hand
after the timesheet is downloaded and printed.
"""
import calendar
import io
import os
from datetime import date, timedelta

from flask import current_app
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

DAY_NAMES = ["Mon", "Tues", "Wed", "Thurs", "Fri"]

PRIVACY_NOTICE = [
    "<b>Privacy Notice in terms of Protection of Personal Information Act No. 4 of 2013</b>",
    "The purpose of collection on timesheet and monthly progress report is for monitoring and evaluation of "
    "internship programme. The collection of personal information is solely for administration purpose only and "
    "sharing of personal information with third parties rendering database management facility on behalf of the "
    "university.",
    "1. I declare that all the personal information furnished by me on this form are true and correct, and I "
    "undertake to inform Unisa of any changes in my personal information.",
    "2. I undertake to comply with all the rules, regulations and decisions of the university and any amendments "
    "thereto and I have taken note of advice which may be applicable to employees in general.",
]


# ------------------------------------------------------------------ South African public holidays
def _easter(year):
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def sa_public_holidays(year):
    """{date: name} for South Africa. A holiday on a Sunday moves to the Monday (Public Holidays Act)."""
    fixed = {
        (1, 1): "New Year's Day", (3, 21): "Human Rights Day", (4, 27): "Freedom Day", (5, 1): "Workers' Day",
        (6, 16): "Youth Day", (8, 9): "National Women's Day", (9, 24): "Heritage Day",
        (12, 16): "Day of Reconciliation", (12, 25): "Christmas Day", (12, 26): "Day of Goodwill",
    }
    days = {date(year, m, d): name for (m, d), name in fixed.items()}
    easter = _easter(year)
    days[easter - timedelta(days=2)] = "Good Friday"
    days[easter + timedelta(days=1)] = "Family Holiday"
    for d, name in list(days.items()):
        if d.weekday() == 6:
            monday = d + timedelta(days=1)
            days.setdefault(monday, f"{name} (observed)")
    return days


def month_weeks(year, month):
    """Mon-Fri working weeks that fall in the month: list of lists of dates."""
    last = calendar.monthrange(year, month)[1]
    weeks, current = [], []
    for day in range(1, last + 1):
        d = date(year, month, day)
        if d.weekday() >= 5:
            continue
        if current and d.weekday() <= current[-1].weekday():
            weeks.append(current)
            current = []
        current.append(d)
    if current:
        weeks.append(current)
    return weeks


# ------------------------------------------------------------------ the document
def build_timesheet_pdf(user, year, month, records):
    """records: {date: AttendanceRecord}. Returns the PDF as bytes."""
    cfg = current_app.config
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.9 * cm, rightMargin=1.9 * cm,
                            topMargin=1.4 * cm, bottomMargin=1.6 * cm,
                            title=f"Timesheet {calendar.month_name[month]} {year}", author=user.full_name or "")
    bold = ParagraphStyle("b", fontName="Helvetica-Bold", fontSize=10.5, leading=14)
    title = ParagraphStyle("t", parent=bold, fontSize=11.5, alignment=TA_CENTER, spaceAfter=8)
    cell = ParagraphStyle("c", fontName="Helvetica", fontSize=10, leading=17)
    head = ParagraphStyle("h", parent=cell, fontName="Helvetica-Bold")
    note = ParagraphStyle("n", fontName="Helvetica", fontSize=10, leading=13.5, spaceAfter=7)

    story = []
    logo = os.path.join(current_app.static_folder, "images", "unisa_logo.png")
    if os.path.exists(logo):
        img = Image(logo, width=6.2 * cm, height=6.2 * cm * 111 / 518)
        img.hAlign = "RIGHT"
        story += [img, Spacer(1, 1.3 * cm)]

    month_name = calendar.month_name[month]
    profile = user.profile
    story.append(Paragraph(f"{year} {cfg['TIMESHEET_PROGRAMME']}", title))
    info = [
        [Paragraph(f"Department: {cfg['TIMESHEET_DEPARTMENT']}", bold), Paragraph(f"Directorate: {cfg['TIMESHEET_DIRECTORATE']}", bold)],
        [Paragraph(f"Personnel No: {(profile.staff_number if profile and profile.staff_number else '')}", bold),
         Paragraph(f"Month: {month_name}", bold)],
        [Paragraph(f"Contact number: {user.cellphone_number or ''}", bold),
         Paragraph(f"Intern Names: {user.full_name or ''}", bold)],
    ]
    t = Table(info, colWidths=[9.1 * cm, 8.1 * cm])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [t, Spacer(1, 2)]

    holidays = sa_public_holidays(year)
    widths = [1.35 * cm, 2.0 * cm, 1.85 * cm, 3.0 * cm, 3.7 * cm, 5.3 * cm]
    header = [Paragraph(h, head) for h in ("Day", "Start<br/>Time", "Finish<br/>Time", "Signature of<br/>Learner",
                                           "Signature of<br/>supervisor", "Weekly Comment by<br/>Supervisor")]
    for n, week in enumerate(month_weeks(year, month), start=1):
        first, last = week[0], week[-1]
        span = f"{first.day:02d}" if first == last else f"{first.day:02d} – {last.day:02d}"
        rows, heights = [header], [1.45 * cm]
        for d in week:
            r = records.get(d)
            if d in holidays and not (r and r.clock_in):
                start, finish = Paragraph(holidays[d], cell), ""
            else:
                start = r.clock_in.strftime("%H:%M") if r and r.clock_in else ""
                finish = r.clock_out.strftime("%H:%M") if r and r.clock_out else ""
            rows.append([DAY_NAMES[d.weekday()], start, finish, "", "", ""])
            heights.append(2.2 * cm)
        table = Table(rows, colWidths=widths, rowHeights=heights)
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 1), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
        ]))
        heading = Paragraph(f"Week {n}: DATE: {span} {month_name}", bold)
        # start a new page only if the heading, the column titles and one day would not fit
        story += [CondPageBreak(4.4 * cm), heading, table, Spacer(1, 0.9 * cm)]

    box = Table([[[Paragraph(p, note) for p in PRIVACY_NOTICE]]], colWidths=[17.2 * cm])
    box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.black),
                             ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                             ("TOPPADDING", (0, 0), (-1, -1), 6)]))
    story += [Spacer(1, 1.2 * cm), KeepTogether([box])]
    doc.build(story)
    return buf.getvalue()
