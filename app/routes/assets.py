"""Assets, fault reports and asset requests."""
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from sqlalchemy import or_

from app.extensions import db
from app.models import Asset, AssetHistory, FaultReport, AssetRequest, Site, User, EventAsset
from app.models.asset import CATEGORY_GROUP
from app.models.choices import (ASSET_CATEGORIES, ASSET_CONDITIONS, ASSET_STATUSES, ASSET_CLASSES,
                                FAULT_SEVERITIES, FAULT_STATUSES, ASSET_REQUEST_STATUSES, label, values)
from app.utils.helpers import paginate, clean, parse_uuid, parse_date, save_upload, delete_upload
from app.utils.security import permission_required, scope_query, ensure_in_scope
from app.utils.timeutil import now, today

assets_bp = Blueprint("assets", __name__, url_prefix="/staff/assets")

TRACKED_FIELDS = ["name", "tag_number", "tag_missing", "serial_number", "category", "brand", "model", "location",
                  "condition", "status", "notes", "site_id"]


def _site_choices():
    q = Site.query.filter(Site.active.is_(True))
    if not current_user.sees_all_sites:
        q = q.filter(Site.id == current_user.site_id)
    return q.order_by(Site.name).all()


def _history(asset, action, details=None):
    db.session.add(AssetHistory(asset=asset, user_id=current_user.id, action=action, details=details))


def _get_asset(asset_id):
    asset = db.get_or_404(Asset, asset_id)
    ensure_in_scope(asset.site_id)
    return asset


# ------------------------------------------------------------------ list / search
@assets_bp.route("/")
@permission_required("assets.view")
def index():
    args = request.args
    q = scope_query(Asset.query, Asset.site_id)
    term = (args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(or_(Asset.name.ilike(like), Asset.tag_number.ilike(like), Asset.serial_number.ilike(like),
                         Asset.brand.ilike(like), Asset.model.ilike(like), Asset.location.ilike(like)))
    for field in ("category", "condition", "status", "asset_class"):
        if args.get(field):
            q = q.filter(getattr(Asset, field) == args[field])
    site_id = parse_uuid(args.get("site"))
    if site_id and current_user.sees_all_sites:
        q = q.filter(Asset.site_id == site_id)
    if args.get("unverified"):
        q = q.filter(Asset.verified_at.is_(None))
    if args.get("no_tag"):
        q = q.filter(Asset.tag_missing.is_(True))
    sort = args.get("sort", "updated")
    order = {"tag": Asset.tag_number.nulls_last(), "name": Asset.name, "updated": Asset.updated_at.desc()}.get(sort, Asset.updated_at.desc())
    page = paginate(q.order_by(order), page=request.args.get("page", 1, type=int), per_page=25)
    return render_template("assets/index.html", page=page, sites=_site_choices(), args=args)


# ------------------------------------------------------------------ create / edit
def _apply_form(asset, form, files, is_new):
    errors = []
    tag = clean(form.get("tag_number"), 50)
    no_tag = bool(form.get("tag_missing")) and not tag  # typing a tag number always wins over the tick box
    if tag:
        dup = Asset.query.filter(Asset.tag_number == tag, Asset.id != asset.id).first() if asset.id else \
            Asset.query.filter_by(tag_number=tag).first()
        if dup:
            errors.append(f"Tag number {tag} is already used by '{dup.name}'.")
    elif not no_tag:
        errors.append("Enter the UNISA tag number, or tick 'No visible tag' if the item has none you can read.")
    if no_tag:
        has_photo = bool(asset.photo) or bool(files.get("photo") and files["photo"].filename)
        if not has_photo:
            errors.append("Add a photo of an item without a visible tag, so it can be identified later.")
        if not clean(form.get("location")):
            errors.append("Say which room / area an item without a tag is in, so it can be found and re-tagged.")
    if not clean(form.get("name")):
        errors.append("Name / description is required.")
    if form.get("category") not in CATEGORY_GROUP:
        errors.append("Choose a category.")
    if form.get("condition") not in values(ASSET_CONDITIONS):
        errors.append("Choose a condition.")
    if form.get("status") not in values(ASSET_STATUSES):
        errors.append("Choose an availability status.")
    group = CATEGORY_GROUP.get(form.get("category"))
    if group != "facility" and not clean(form.get("serial_number")):
        errors.append("Serial number is required for equipment and furniture (use N/A if none is printed).")
    site_id = parse_uuid(form.get("site_id"))
    if site_id is None or site_id not in {s.id for s in _site_choices()}:
        errors.append("Choose the site where the asset is kept.")
    if errors:
        return errors

    before = {f: getattr(asset, f) for f in TRACKED_FIELDS}
    asset.tag_number = tag or None
    asset.tag_missing = no_tag
    asset.serial_number = clean(form.get("serial_number"), 100)
    asset.name = clean(form.get("name"), 150)
    asset.category = form["category"]
    asset.asset_class = "facility" if group == "facility" else "equipment"
    asset.brand = clean(form.get("brand"), 80)
    asset.model = clean(form.get("model"), 80)
    asset.location = clean(form.get("location"), 120)
    asset.condition = form["condition"]
    asset.status = form["status"]
    asset.notes = clean(form.get("notes"))
    asset.site_id = site_id
    try:
        photo = save_upload(files.get("photo"), "assets")
    except ValueError as e:
        return [str(e)]
    if photo:
        delete_upload(asset.photo)
        asset.photo = photo
    asset.updated_by_id = current_user.id
    asset.updated_at = now()
    if is_new:
        asset.created_by_id = current_user.id
        asset.created_at = now()
    else:
        changes = []
        def show(v):
            return ("yes" if v else "no") if isinstance(v, bool) else (v or "—")
        for f in TRACKED_FIELDS:
            if before[f] != getattr(asset, f):
                changes.append(f"{f.replace('_', ' ')}: {show(before[f])} → {show(getattr(asset, f))}")
        if photo:
            changes.append("photo replaced")
        _history(asset, "updated", "; ".join(changes) or "No field changes")
    return []


@assets_bp.route("/new", methods=["GET", "POST"])
@permission_required("assets.add")
def create():
    asset = Asset()
    if request.method == "POST":
        errors = _apply_form(asset, request.form, request.files, is_new=True)
        if not errors:
            db.session.add(asset)
            _history(asset, "created", f"Recorded as {label(ASSET_CONDITIONS, asset.condition)}, "
                                       f"{label(ASSET_STATUSES, asset.status)}")
            db.session.commit()
            flash(f"Asset {asset.ref} recorded." + (" It is marked as having no visible tag: fill in the tag number "
                                                   "once it is re-tagged." if asset.tag_missing else ""), "success")
            return redirect(url_for("assets.view", asset_id=asset.id))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        return render_template("assets/form.html", asset=None, form=request.form, sites=_site_choices()), 400
    defaults = {"site_id": str(current_user.site_id or ""), "condition": "good", "status": "available"}
    return render_template("assets/form.html", asset=None, form=defaults, sites=_site_choices())


@assets_bp.route("/<uuid:asset_id>")
@permission_required("assets.view")
def view(asset_id):
    asset = _get_asset(asset_id)
    active_event = EventAsset.query.filter_by(asset_id=asset.id, returned_at=None).first()
    return render_template("assets/view.html", asset=asset, active_event=active_event,
                           conditions=ASSET_CONDITIONS, statuses=ASSET_STATUSES)


@assets_bp.route("/<uuid:asset_id>/edit", methods=["GET", "POST"])
@permission_required("assets.edit")
def edit(asset_id):
    asset = _get_asset(asset_id)
    if request.method == "POST":
        errors = _apply_form(asset, request.form, request.files, is_new=False)
        if not errors:
            db.session.commit()
            flash("Asset updated.", "success")
            return redirect(url_for("assets.view", asset_id=asset.id))
        db.session.rollback()
        for e in errors:
            flash(e, "danger")
        return render_template("assets/form.html", asset=asset, form=request.form, sites=_site_choices()), 400
    form = {f: getattr(asset, f) for f in TRACKED_FIELDS}
    form["site_id"] = str(asset.site_id or "")
    return render_template("assets/form.html", asset=asset, form=form, sites=_site_choices())


@assets_bp.route("/<uuid:asset_id>/quick-update", methods=["POST"])
@permission_required("assets.edit")
def quick_update(asset_id):
    """Update only condition and availability status."""
    asset = _get_asset(asset_id)
    cond, status = request.form.get("condition"), request.form.get("status")
    note = clean(request.form.get("note"), 500)
    if cond not in values(ASSET_CONDITIONS) or status not in values(ASSET_STATUSES):
        abort(400)
    changes = []
    if cond != asset.condition:
        changes.append(f"condition: {label(ASSET_CONDITIONS, asset.condition)} → {label(ASSET_CONDITIONS, cond)}")
    if status != asset.status:
        changes.append(f"status: {label(ASSET_STATUSES, asset.status)} → {label(ASSET_STATUSES, status)}")
    if note:
        changes.append(f"note: {note}")
    asset.condition, asset.status = cond, status
    asset.updated_by_id, asset.updated_at = current_user.id, now()
    _history(asset, "status", "; ".join(changes) or "Confirmed unchanged")
    db.session.commit()
    flash("Condition and status updated.", "success")
    return redirect(url_for("assets.view", asset_id=asset.id))


@assets_bp.route("/<uuid:asset_id>/verify", methods=["POST"])
@permission_required("assets.verify")
def verify(asset_id):
    asset = _get_asset(asset_id)
    asset.verified_by_id, asset.verified_at = current_user.id, now()
    _history(asset, "verified", clean(request.form.get("note"), 500) or "Physically verified")
    db.session.commit()
    flash("Asset verified.", "success")
    return redirect(url_for("assets.view", asset_id=asset.id))


@assets_bp.route("/<uuid:asset_id>/delete", methods=["POST"])
@permission_required("assets.delete")
def delete(asset_id):
    asset = _get_asset(asset_id)
    if request.form.get("confirm_tag", "").strip().upper() != asset.ref.upper():
        flash("Type the asset's reference to confirm the deletion.", "danger")
        return redirect(url_for("assets.view", asset_id=asset.id))
    tag = asset.ref
    delete_upload(asset.photo)
    db.session.delete(asset)
    db.session.commit()
    flash(f"Asset {tag} deleted.", "info")
    return redirect(url_for("assets.index"))


# ------------------------------------------------------------------ fault reports
@assets_bp.route("/faults")
@permission_required("faults.view")
def faults():
    args = request.args
    q = scope_query(FaultReport.query, FaultReport.site_id)
    if args.get("status"):
        q = q.filter(FaultReport.status == args["status"])
    elif not args.get("all"):
        q = q.filter(FaultReport.status.notin_(["resolved", "closed"]))
    if args.get("severity"):
        q = q.filter(FaultReport.severity == args["severity"])
    if args.get("category"):
        q = q.filter(FaultReport.category == args["category"])
    site_id = parse_uuid(args.get("site"))
    if site_id and current_user.sees_all_sites:
        q = q.filter(FaultReport.site_id == site_id)
    page = paginate(q.order_by(FaultReport.reported_at.desc()), page=args.get("page", 1, type=int), per_page=25)
    return render_template("assets/faults.html", page=page, args=args, sites=_site_choices())


@assets_bp.route("/faults/new", methods=["GET", "POST"])
@permission_required("faults.report")
def report_fault():
    asset = None
    if request.values.get("asset_id"):
        asset = _get_asset(parse_uuid(request.values.get("asset_id")) or abort(404))
    if request.method == "POST":
        form = request.form
        errors = []
        site_id = asset.site_id if asset else parse_uuid(form.get("site_id"))
        if site_id not in {s.id for s in _site_choices()}:
            errors.append("Choose the site.")
        category = asset.category if asset else form.get("category")
        if category not in CATEGORY_GROUP:
            errors.append("Choose what is affected (category).")
        if not clean(form.get("title")):
            errors.append("Give the problem a short title.")
        if form.get("severity") not in values(FAULT_SEVERITIES):
            errors.append("Choose how serious it is.")
        try:
            photo = save_upload(request.files.get("photo"), "faults")
        except ValueError as e:
            errors.append(str(e))
            photo = None
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("assets/fault_form.html", asset=asset, form=form, sites=_site_choices()), 400
        from app.utils.helpers import make_reference
        fault = FaultReport(reference=make_reference("FLT"), asset=asset, site_id=site_id, category=category,
                            title=clean(form["title"], 150), description=clean(form.get("description")),
                            severity=form["severity"], photo=photo, reported_by_id=current_user.id)
        db.session.add(fault)
        if asset:
            if form.get("mark_non_functional"):
                asset.condition = "non_functional"
                asset.updated_by_id, asset.updated_at = current_user.id, now()
            _history(asset, "fault", f"Fault {fault.reference} reported: {fault.title}")
        db.session.commit()
        flash(f"Fault {fault.reference} reported to HQ.", "success")
        return redirect(url_for("assets.fault_view", fault_id=fault.id))
    return render_template("assets/fault_form.html", asset=asset,
                           form={"site_id": str(current_user.site_id or ""), "severity": "medium"},
                           sites=_site_choices())


@assets_bp.route("/faults/<uuid:fault_id>", methods=["GET", "POST"])
@permission_required("faults.view")
def fault_view(fault_id):
    fault = db.get_or_404(FaultReport, fault_id)
    ensure_in_scope(fault.site_id)
    if request.method == "POST":
        if not current_user.can("faults.manage"):
            abort(403)
        status = request.form.get("status")
        if status not in values(FAULT_STATUSES):
            abort(400)
        fault.status = status
        fault.assigned_to_id = parse_uuid(request.form.get("assigned_to_id"))
        fault.resolution_note = clean(request.form.get("resolution_note"))
        fault.updated_at = now()
        if status in ("resolved", "closed") and not fault.resolved_at:
            fault.resolved_at = now()
            if fault.asset and request.form.get("restore_asset"):
                fault.asset.condition = "good"
                fault.asset.status = "available" if fault.asset.status == "under_repair" else fault.asset.status
                fault.asset.updated_by_id, fault.asset.updated_at = current_user.id, now()
        if fault.asset:
            _history(fault.asset, "fault", f"Fault {fault.reference} → {label(FAULT_STATUSES, status)}")
        db.session.commit()
        flash("Fault report updated.", "success")
        return redirect(url_for("assets.fault_view", fault_id=fault.id))
    staff = User.query.filter(User.active.is_(True)).order_by(User.full_name).all()
    return render_template("assets/fault_view.html", fault=fault, staff=staff)


# ------------------------------------------------------------------ asset requests
@assets_bp.route("/requests")
@permission_required("asset_requests.view", "asset_requests.create", any_of=True)
def requests_list():
    args = request.args
    q = AssetRequest.query.join(Asset)
    if not current_user.can("asset_requests.view"):
        # may request assets but not see other people's requests: show only their own
        q = q.filter(AssetRequest.requested_by_id == current_user.id)
    elif not current_user.can("asset_requests.review") and not current_user.sees_all_sites:
        q = q.filter(or_(AssetRequest.requested_by_id == current_user.id, Asset.site_id == current_user.site_id))
    if args.get("mine"):
        q = q.filter(AssetRequest.requested_by_id == current_user.id)
    if args.get("status"):
        q = q.filter(AssetRequest.status == args["status"])
    page = paginate(q.order_by(AssetRequest.created_at.desc()), page=args.get("page", 1, type=int), per_page=25)
    return render_template("assets/requests.html", page=page, args=args)


def _requestable_assets():
    """Assets the current user may ask to borrow: available, functional, in their scope, no pending request."""
    pending = db.session.query(AssetRequest.asset_id).filter(AssetRequest.status == "pending")
    q = scope_query(Asset.query, Asset.site_id).filter(
        Asset.status == "available", Asset.condition != "non_functional", Asset.id.notin_(pending))
    return q.order_by(Asset.name, Asset.tag_number).all()


def _save_request(asset, form):
    """Validate and store a request. Returns a list of errors (empty on success)."""
    start, end = parse_date(form.get("start_date")), parse_date(form.get("end_date"))
    errors = []
    if not clean(form.get("purpose")):
        errors.append("Explain what the asset is needed for.")
    if not start or not end or end < start:
        errors.append("Enter valid start and return dates.")
    elif start < today():
        errors.append("The start date cannot be in the past.")
    if AssetRequest.query.filter_by(asset_id=asset.id, status="pending").first():
        errors.append("There is already a pending request for this asset.")
    if errors:
        return errors
    req = AssetRequest(asset=asset, requested_by_id=current_user.id, purpose=clean(form["purpose"]),
                       destination=clean(form.get("destination"), 150), start_date=start, end_date=end)
    db.session.add(req)
    _history(asset, "request", f"Requested for {start:%d %b}–{end:%d %b %Y}")
    db.session.commit()
    flash("Request sent for review.", "success")
    return []


@assets_bp.route("/requests/new", methods=["GET", "POST"])
@permission_required("asset_requests.create")
def request_new():
    """Start a request by choosing the asset from a list (no need to browse the asset register)."""
    assets = _requestable_assets()
    if request.method == "POST":
        asset = db.session.get(Asset, parse_uuid(request.form.get("asset_id"))) if request.form.get("asset_id") else None
        if asset is None or asset.id not in {a.id for a in assets}:
            flash("Choose an available asset.", "danger")
            return render_template("assets/request_form.html", asset=None, assets=assets, form=request.form), 400
        errors = _save_request(asset, request.form)
        if not errors:
            return redirect(url_for("assets.requests_list", mine=1))
        for e in errors:
            flash(e, "danger")
        return render_template("assets/request_form.html", asset=None, assets=assets, form=request.form), 400
    return render_template("assets/request_form.html", asset=None, assets=assets,
                           form={"asset_id": request.args.get("asset_id", "")})


@assets_bp.route("/<uuid:asset_id>/request", methods=["GET", "POST"])
@permission_required("asset_requests.create")
def request_asset(asset_id):
    asset = db.get_or_404(Asset, asset_id)
    if not current_user.sees_all_sites and asset.site_id != current_user.site_id:
        abort(403)
    if not asset.is_requestable:
        flash(f"This asset cannot be requested: it is {label(ASSET_STATUSES, asset.status).lower()}"
              f"{' and not functional' if asset.condition == 'non_functional' else ''}.", "warning")
        if current_user.can("assets.view"):
            return redirect(url_for("assets.view", asset_id=asset.id))
        return redirect(url_for("assets.request_new"))
    if request.method == "POST":
        errors = _save_request(asset, request.form)
        if not errors:
            return redirect(url_for("assets.requests_list", mine=1))
        for e in errors:
            flash(e, "danger")
        return render_template("assets/request_form.html", asset=asset, form=request.form), 400
    return render_template("assets/request_form.html", asset=asset, form={})


@assets_bp.route("/requests/<uuid:request_id>/review", methods=["POST"])
@permission_required("asset_requests.review")
def review_request(request_id):
    req = db.get_or_404(AssetRequest, request_id)
    decision = request.form.get("decision")
    if req.status != "pending" or decision not in ("approved", "declined"):
        flash("This request was already reviewed.", "warning")
        return redirect(url_for("assets.requests_list"))
    if decision == "approved" and not req.asset.is_requestable:
        flash("The asset is no longer available (booked, on loan or not functional). Decline the request instead.", "danger")
        return redirect(url_for("assets.requests_list"))
    req.status = decision
    req.reviewed_by_id, req.reviewed_at = current_user.id, now()
    req.review_note = clean(request.form.get("review_note"))
    if decision == "approved":
        req.asset.status = "on_loan"
        req.asset.updated_by_id, req.asset.updated_at = current_user.id, now()
    _history(req.asset, "request", f"Request by {req.requested_by} {decision}"
                                   f"{': ' + req.review_note if req.review_note else ''}")
    db.session.commit()
    flash(f"Request {decision}.", "success")
    return redirect(request.referrer or url_for("assets.requests_list"))


@assets_bp.route("/requests/<uuid:request_id>/return", methods=["POST"])
@permission_required("asset_requests.review")
def return_request(request_id):
    req = db.get_or_404(AssetRequest, request_id)
    if req.status != "approved":
        abort(400)
    cond = request.form.get("condition")
    if cond not in values(ASSET_CONDITIONS):
        cond = req.asset.condition
    req.status = "returned"
    req.returned_at = now()
    req.returned_condition = cond
    req.return_received_by_id = current_user.id
    req.asset.condition = cond
    req.asset.status = "available" if cond != "non_functional" else "under_repair"
    req.asset.updated_by_id, req.asset.updated_at = current_user.id, now()
    _history(req.asset, "request", f"Returned by {req.requested_by} in {label(ASSET_CONDITIONS, cond)} condition")
    db.session.commit()
    flash("Asset marked as returned.", "success")
    return redirect(request.referrer or url_for("assets.requests_list"))


@assets_bp.route("/requests/<uuid:request_id>/cancel", methods=["POST"])
@permission_required("asset_requests.create")
def cancel_request(request_id):
    req = db.get_or_404(AssetRequest, request_id)
    if req.requested_by_id != current_user.id or req.status != "pending":
        abort(403)
    req.status = "cancelled"
    _history(req.asset, "request", "Request cancelled by requester")
    db.session.commit()
    flash("Request cancelled.", "info")
    return redirect(url_for("assets.requests_list", mine=1))
