from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import current_user
from sqlalchemy import or_, func

from app.extensions import db
from app.models import Visitor, Site
from app.models.choices import VISITOR_TYPES, VISIT_PURPOSES, values
from app.utils.helpers import paginate, clean, parse_uuid, parse_date, parse_int, parse_datetime
from app.utils.security import permission_required, scope_query, ensure_in_scope
from app.utils.timeutil import now, today

visitors_bp = Blueprint("visitors", __name__, url_prefix="/staff/visitors")


def _sites():
    q = Site.query.filter(Site.active.is_(True))
    if not current_user.sees_all_sites:
        q = q.filter(Site.id == current_user.site_id)
    return q.order_by(Site.name).all()


def filtered_visitors(args):
    q = scope_query(Visitor.query, Visitor.site_id)
    term = (args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(or_(Visitor.full_name.ilike(like), Visitor.student_number.ilike(like),
                         Visitor.organisation.ilike(like), Visitor.email.ilike(like)))
    for field in ("visitor_type", "purpose"):
        if args.get(field):
            q = q.filter(getattr(Visitor, field) == args[field])
    site_id = parse_uuid(args.get("site"))
    if site_id and current_user.sees_all_sites:
        q = q.filter(Visitor.site_id == site_id)
    start, end = parse_date(args.get("from")), parse_date(args.get("to"))
    if start:
        q = q.filter(func.date(Visitor.time_in) >= start)
    if end:
        q = q.filter(func.date(Visitor.time_in) <= end)
    if args.get("on_site"):
        q = q.filter(Visitor.time_out.is_(None), func.date(Visitor.time_in) == today())
    return q


@visitors_bp.route("/")
@permission_required("visitors.view")
def index():
    q = filtered_visitors(request.args)
    page = paginate(q.order_by(Visitor.time_in.desc()), page=request.args.get("page", 1, type=int), per_page=25)
    base = scope_query(Visitor.query, Visitor.site_id)
    stats = {
        "today": base.filter(func.date(Visitor.time_in) == today()).with_entities(func.coalesce(func.sum(Visitor.group_size), 0)).scalar(),
        "on_site": base.filter(func.date(Visitor.time_in) == today(), Visitor.time_out.is_(None)).count(),
    }
    return render_template("visitors/index.html", page=page, args=request.args, sites=_sites(), stats=stats)


def _apply(visitor, form):
    errors = []
    site_id = parse_uuid(form.get("site_id"))
    if site_id not in {s.id for s in _sites()}:
        errors.append("Choose the site.")
    if not clean(form.get("full_name")):
        errors.append("Enter the visitor's name.")
    if form.get("visitor_type") not in values(VISITOR_TYPES):
        errors.append("Choose the visitor type.")
    if form.get("purpose") not in values(VISIT_PURPOSES):
        errors.append("Choose the purpose of the visit.")
    time_in = parse_datetime(form.get("time_in")) or visitor.time_in or now()
    time_out = parse_datetime(form.get("time_out"))
    if time_out and time_out < time_in:
        errors.append("Time out cannot be before time in.")
    if errors:
        return errors
    visitor.site_id = site_id
    visitor.full_name = clean(form["full_name"], 150)
    visitor.visitor_type = form["visitor_type"]
    visitor.student_number = clean(form.get("student_number"), 20)
    visitor.email = clean(form.get("email"), 150)
    visitor.phone = clean(form.get("phone"), 20)
    visitor.organisation = clean(form.get("organisation"), 150)
    visitor.gender = clean(form.get("gender"), 20)
    visitor.purpose = form["purpose"]
    visitor.purpose_detail = clean(form.get("purpose_detail"), 255)
    visitor.group_size = max(parse_int(form.get("group_size"), 1) or 1, 1)
    visitor.time_in = time_in
    visitor.time_out = time_out
    visitor.notes = clean(form.get("notes"))
    visitor.updated_by_id, visitor.updated_at = current_user.id, now()
    return []


@visitors_bp.route("/new", methods=["GET", "POST"])
@permission_required("visitors.add")
def create():
    if request.method == "POST":
        v = Visitor(recorded_by_id=current_user.id)
        errors = _apply(v, request.form)
        if not errors:
            db.session.add(v)
            db.session.commit()
            flash(f"Visitor {v.full_name} recorded.", "success")
            if request.form.get("another"):
                return redirect(url_for("visitors.create"))
            return redirect(url_for("visitors.index"))
        for e in errors:
            flash(e, "danger")
        return render_template("visitors/form.html", visitor=None, form=request.form, sites=_sites()), 400
    return render_template("visitors/form.html", visitor=None, sites=_sites(),
                           form={"site_id": str(current_user.site_id or ""), "time_in": now().strftime("%Y-%m-%dT%H:%M"),
                                 "group_size": 1})


@visitors_bp.route("/<uuid:visitor_id>/edit", methods=["GET", "POST"])
@permission_required("visitors.edit")
def edit(visitor_id):
    v = db.get_or_404(Visitor, visitor_id)
    ensure_in_scope(v.site_id)
    if request.method == "POST":
        errors = _apply(v, request.form)
        if not errors:
            db.session.commit()
            flash("Visitor updated.", "success")
            return redirect(url_for("visitors.index"))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        return render_template("visitors/form.html", visitor=v, form=request.form, sites=_sites()), 400
    form = {c: getattr(v, c) for c in ("full_name", "visitor_type", "student_number", "email", "phone", "organisation",
                                       "gender", "purpose", "purpose_detail", "group_size", "notes")}
    form["site_id"] = str(v.site_id or "")
    form["time_in"] = v.time_in.strftime("%Y-%m-%dT%H:%M") if v.time_in else ""
    form["time_out"] = v.time_out.strftime("%Y-%m-%dT%H:%M") if v.time_out else ""
    return render_template("visitors/form.html", visitor=v, form=form, sites=_sites())


@visitors_bp.route("/<uuid:visitor_id>/sign-out", methods=["POST"])
@permission_required("visitors.edit")
def sign_out(visitor_id):
    v = db.get_or_404(Visitor, visitor_id)
    ensure_in_scope(v.site_id)
    if not v.time_out:
        v.time_out = now()
        v.updated_by_id, v.updated_at = current_user.id, now()
        db.session.commit()
        flash(f"{v.full_name} signed out at {v.time_out:%H:%M}.", "success")
    return redirect(request.referrer or url_for("visitors.index"))


@visitors_bp.route("/<uuid:visitor_id>/delete", methods=["POST"])
@permission_required("visitors.delete")
def delete(visitor_id):
    v = db.get_or_404(Visitor, visitor_id)
    ensure_in_scope(v.site_id)
    db.session.delete(v)
    db.session.commit()
    flash("Visitor record deleted.", "info")
    return redirect(url_for("visitors.index"))
