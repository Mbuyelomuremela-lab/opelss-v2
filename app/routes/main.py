import os

from flask import Blueprint, render_template, send_from_directory, abort, current_app
from flask_login import login_required

from app.models import Site
from app.models.choices import PROVINCES
from app.services.youtube import random_videos


main_bp = Blueprint("main", __name__, url_prefix="/", template_folder="templates")


@main_bp.route("/")
def home():
    sites = Site.query.filter(Site.active.is_(True), Site.site_type != "hq").all()
    provinces = len({s.province for s in sites if s.province})
    return render_template("home.html", site_count=len(sites), province_count=provinces,
                           videos=random_videos(6), channel_url="https://www.youtube.com/" + current_app.config["YOUTUBE_CHANNEL_HANDLE"])


@main_bp.route("/support-hubs")
def support_hubs():
    sites = Site.query.filter(Site.active.is_(True), Site.site_type != "hq").all()
    by_region = {}
    for s in sorted(sites, key=lambda s: (s.region is None, s.region.name if s.region else "",
                                          s.site_type != "regional_office", s.name)):
        by_region.setdefault(s.region.name if s.region else "Other", []).append(s)
    return render_template("support_hubs.html", by_region=by_region, provinces=dict(PROVINCES))


@main_bp.route("/files/<path:filename>")
@login_required
def uploaded_file(filename):
    root = current_app.config["UPLOAD_FOLDER"]
    full = os.path.normpath(os.path.join(root, filename))
    if not full.startswith(os.path.normpath(root)) or not os.path.isfile(full):
        abort(404)
    if os.path.relpath(full, os.path.normpath(root)).replace("\\", "/").split("/")[0] == "offsite":
        abort(404)  # off-site attachments are personal: only served through offsite.attachment
    return send_from_directory(root, filename)
