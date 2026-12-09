"""One-time import of the previous OPELSS app's data (repo opelss_temp) into this app's tables.

Usage (from the project folder, with the venv):

    python scripts/import_legacy.py --mapping instance/legacy/mapping.json

* reads the OLD database from LEGACY_DATABASE_URL (instance/azure.env or the environment) - read-only;
* writes into the database in DATABASE_URI (this app's normal setting), which must already be migrated
  (`flask db upgrade`) and must not contain any users yet;
* everything happens in one transaction: if anything fails, nothing is written.

What is converted and how is described in docs/legacy/README.md. Programmes are NOT imported: they are
exported to instance/legacy/programmes.json (git-ignored) for a later programmes feature.
Account-specific decisions (roles, skipped accounts, regions) live in the private mapping file.
"""
import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

PROVINCE_CODES = {
    "eastern cape": "EC", "free state": "FS", "gauteng": "GP", "kwa-zulu natal": "KZN", "kwazulu-natal": "KZN",
    "limpopo": "LP", "mpumalanga": "MP", "northen cape": "NC", "northern cape": "NC", "north west": "NW",
    "western cape": "WC",
}
VISITOR_TYPES = {"educator": "educator", "unisa student": "unisa_student", "learner": "high_school_learner",
                 "other": "other"}
# first keyword found in the old free-text purpose decides the new purpose; the text is kept as detail
PURPOSE_KEYWORDS = [
    ("micro", "micro_teaching"), ("applica", "application"), ("regist", "registration"),
    ("enquir", "enquiry"), ("inquir", "enquiry"), ("workshop", "workshop"), ("training", "training"),
    ("internet", "internet_access"), ("computer", "computer_use"), ("print", "computer_use"),
    ("assignment", "academic_visit"), ("exam", "academic_visit"), ("study", "academic_visit"),
    ("lesson", "afterschool"), ("class", "afterschool"), ("event", "event"),
]
ENQUIRY_CATEGORIES = {"registration": "registration", "module / course changes": "registration",
                      "academic results / transcripts": "assessment", "myLife email": "mylife_myunisa",
                      "mylife email": "mylife_myunisa", "student portal / student account": "mylife_myunisa"}
ENQUIRY_STATUSES = {"open": "open", "assigned": "assigned", "in progress": "in_progress", "resolved": "resolved",
                    "not resolved": "closed", "closed": "closed"}
ASSET_STATE = {  # old status -> (condition, status)
    "working fine": ("good", "available"),
    "slow": ("fair", "available"),
    "urgent repair": ("damaged", "available"),
    "missing/stolen": ("fair", "missing"),
}
FAULT_SEVERITY = {"urgent repair": "high"}  # "Slow" items keep condition "fair" and a note, no fault report


def legacy_url():
    url = os.environ.get("LEGACY_DATABASE_URL")
    env = ROOT / "instance" / "azure.env"
    if not url and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("LEGACY_DATABASE_URL="):
                url = line.split("=", 1)[1].strip().strip("\"'")
    if not url:
        sys.exit("LEGACY_DATABASE_URL is not set (environment or instance/azure.env).")
    return url


def asset_category(old_cat, name):
    c, n = (old_cat or "").strip().lower(), (name or "").strip().lower()
    if c == "laptop/desktop":
        return "desktop" if any(k in n for k in ("desktop", "monitor", "tower", "pc", "all-in-one", "aio")) and \
            not any(k in n for k in ("lap", "leptop", "notebook")) else "laptop"
    simple = {"smartboard": "smart_board", "projector": "projector", "ups": "ups", "router": "router",
              "printer": "printer", "monitor": "other_equipment"}
    if c in simple:
        return simple[c]
    if "chair" in n:
        return "chair"
    if any(k in n for k in ("table", "desk", "workstation")):
        return "table"
    if any(k in n for k in ("lap", "leptop", "notebook")):
        return "laptop"
    if any(k in n for k in ("aircon", "air con", "air-con")):
        return "air_conditioner"
    if any(k in n for k in ("tv", "television")):
        return "tv"
    return "other_equipment"


def visit_purpose(text):
    t = (text or "").lower()
    for key, value in PURPOSE_KEYWORDS:
        if key in t:
            return value
    return "other"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mapping", required=True, help="private JSON file with regions / roles / skipped accounts")
    ap.add_argument("--dry-run", action="store_true", help="convert everything, then roll back")
    args = ap.parse_args()
    mapping = json.loads(Path(args.mapping).read_text(encoding="utf-8"))

    from app import create_app
    from app.extensions import db
    from app.models import (Asset, AssetHistory, AttendanceRecord, AuditLog, Enquiry, EnquiryUpdate,
                            FaultReport, Profile, Region, Role, Site, User, Visitor)
    from app.services.permissions import ensure_hq_site, seed_roles, sync_permissions
    from app.utils.helpers import make_reference
    from app.utils.timeutil import now

    src_url = legacy_url()
    app = create_app()
    with app.app_context():
        target = db.engine.url
        if target.database and target.database in src_url and (target.host or "") in src_url:
            sys.exit("Refusing: DATABASE_URI points at the legacy database.")
        if User.query.count():
            sys.exit("Refusing: the target database already has users. Import into a freshly migrated database.")

        src = psycopg.connect(src_url, row_factory=dict_row)
        src.read_only = True
        q = lambda sql, *a: src.execute(sql, a).fetchall()  # noqa: E731
        stamp = now()
        counts = defaultdict(int)

        sync_permissions()
        seed_roles(reset=False)
        roles = {r.slug: r for r in Role.query.all()}

        # ---------------------------------------------------------- regions and sites
        regions, region_of = {}, {}
        for name, labs in mapping["regions"].items():
            regions[name] = Region(name=name)
            db.session.add(regions[name])
            for lab in labs:
                region_of[lab] = regions[name]
        counts["regions"] = len(regions)

        hq = ensure_hq_site()
        site_of = {}  # legacy lab id -> Site
        for lab in q("select l.*, p.name as province from labs l join provinces p on p.id = l.province_id"):
            prov = PROVINCE_CODES.get(lab["province"].strip().lower())
            if lab["name"] == mapping["hq_lab"]:
                site = hq
            else:
                if lab["name"] not in region_of:
                    sys.exit(f"Centre '{lab['name']}' is not in any region in the mapping file.")
                site = Site(name=lab["name"].strip(), site_type="centre", region=region_of[lab["name"]])
                db.session.add(site)
                counts["centres"] += 1
            site.province = prov or site.province
            site.latitude, site.longitude = lab["latitude"], lab["longitude"]
            site.radius_m = int(round(lab["radius_meters"] or 200))
            site_of[lab["id"]] = site
        db.session.flush()

        # ---------------------------------------------------------- users
        skip = set(mapping.get("skip_user_ids", []))
        reassign = {int(k): v for k, v in mapping.get("reassign_records", {}).items()}
        by_role, by_id = mapping["role_by_old_role"], mapping.get("role_by_user_id", {})
        user_of = {}  # legacy user id -> User
        emails = set()
        for u in q("select * from users order by id"):
            if u["id"] in skip:
                counts["accounts skipped"] += 1
                continue
            rule = by_id.get(str(u["id"])) or by_role.get(u["role"])
            if not rule:
                sys.exit(f"No role rule for old role '{u['role']}' (user {u['id']}).")
            site = site_of.get(u["assigned_lab_id"]) or hq
            slug = rule["role"]
            if slug == "intern_hub" and site.site_type == "hq":
                slug = "intern_hq"
            email = u["email"].strip().lower()
            if email in emails:
                sys.exit(f"Duplicate e-mail after lower-casing (user {u['id']}).")
            emails.add(email)
            user = User(full_name=" ".join(u["full_name"].split()), primary_email=email,
                        password_hash=u["password_hash"],  # same werkzeug scrypt format: passwords keep working
                        active=bool(u["active"]), is_admin=bool(rule.get("admin")), role=roles[slug],
                        site=site, must_change_password=False, created_at=stamp)
            db.session.add(user)
            if (u.get("staff_number") or "").strip():
                db.session.add(Profile(user=user, staff_number=u["staff_number"].strip()))
            user_of[u["id"]] = user
            counts["accounts"] += 1
        db.session.flush()

        def who(legacy_id):
            if legacy_id is None:
                return None
            legacy_id = reassign.get(legacy_id, legacy_id)
            user = user_of.get(legacy_id)
            return user.id if user else None

        # ---------------------------------------------------------- activity log -> audit log (+ dates)
        created_at, created_by = {}, {}
        for a in q("select * from activity_logs order by timestamp, id"):
            key = (a["entity_type"], a["entity_id"])
            if a["action"] == "created" and key not in created_at:
                created_at[key], created_by[key] = a["timestamp"], a["user_id"]
            db.session.add(AuditLog(
                user_id=who(a["user_id"]), action=f"legacy.{a['entity_type']}.{a['action']}"[:80],
                target=(a["entity_label"] or f"{a['entity_type']} #{a['entity_id']}")[:255],
                details=f"{a['actor_name']} ({a['actor_role']}) - recorded in the previous OPELSS app",
                created_at=a["timestamp"]))
            counts["audit log entries"] += 1

        # ---------------------------------------------------------- assets (+ open fault reports)
        for a in q("select * from assets order by id"):
            old = (a["status"] or "").strip().lower()
            condition, status = ASSET_STATE.get(old, ("good", "available"))
            category = asset_category(a["category"], a["asset_name"])
            fault = (a["fault_description"] or "").strip()
            when = created_at.get(("asset", a["id"]), stamp)
            serial = (a["serial_number"] or "").strip()
            asset = Asset(tag_number=None, tag_missing=True, serial_number=serial or None,
                          name=" ".join((a["asset_name"] or "Unnamed").split())[:150],
                          asset_class="equipment", category=category, condition=condition, status=status,
                          notes=(f"Previous app status: {a['status']}." + (f" Fault: {fault}" if fault else "")),
                          site=site_of.get(a["lab_id"]), created_by_id=who(a["created_by"]),
                          created_at=when, updated_at=when)
            db.session.add(asset)
            db.session.flush()
            db.session.add(AssetHistory(asset_id=asset.id, user_id=None, action="created", created_at=stamp,
                                        details=f"Imported from the previous OPELSS app (old category "
                                                f"'{a['category']}', status '{a['status']}'); no tag yet."))
            counts["assets"] += 1
            if old in FAULT_SEVERITY:
                db.session.add(FaultReport(
                    reference=make_reference("FLT"), asset_id=asset.id, site_id=asset.site_id, category=category,
                    title=f"{asset.name}: {a['status']}"[:150], description=fault or f"Marked '{a['status']}' in the previous app.",
                    severity=FAULT_SEVERITY[old], status="open", reported_by_id=asset.created_by_id,
                    reported_at=when, updated_at=when))
                counts["open fault reports"] += 1

        # ---------------------------------------------------------- visitors
        for v in q("select * from visitors order by id"):
            purpose_text = " ".join((v["purpose"] or "").split())
            db.session.add(Visitor(
                site_id=site_of[v["lab_id"]].id if v["lab_id"] in site_of else None,
                full_name=" ".join(v["visitor_name"].split())[:150],
                visitor_type=VISITOR_TYPES.get(v["category"].strip().lower(), "other"),
                student_number=(v["student_number"] or None), phone=(v["cellphone_number"] or None),
                purpose=visit_purpose(purpose_text), purpose_detail=purpose_text[:255] or None,
                group_size=1, time_in=datetime.combine(v["visit_date"], time(0, 0)), time_out=None,
                self_registered=False, created_at=datetime.combine(v["visit_date"], time(0, 0)), updated_at=stamp))
            counts["visitors"] += 1

        # ---------------------------------------------------------- enquiries (+ timeline)
        for e in q("select * from enquiries order by id"):
            status = ENQUIRY_STATUSES.get(e["status"].strip().lower(), "open")
            category = ENQUIRY_CATEGORIES.get(e["category"].strip().lower(), "other")
            resolution = "\n".join(x for x in (e["resolution_note"], e["not_resolved_reason"] and
                                               f"Not resolved: {e['not_resolved_reason']}") if x) or None
            enq = Enquiry(reference=e["tracking_number"][:20], site_id=site_of[e["lab_id"]].id if e["lab_id"] in site_of else None,
                          student_number=(e["student_number"] or "")[:20] or None,
                          student_name=" ".join(e["student_name"].split())[:150], email="",
                          category=category, subject=e["category"][:200], description=e["description"],
                          priority="high" if e["escalated"] else "normal", status=status, resolution=resolution,
                          created_by_id=who(created_by.get(("enquiry", e["id"]))),
                          created_at=e["created_at"] or stamp, updated_at=e["closed_at"] or e["resolved_at"] or e["created_at"] or stamp,
                          assigned_to_id=who(e["assigned_to"]), assigned_at=e["assigned_at"],
                          in_progress_at=e["in_progress_at"], resolved_at=e["resolved_at"], closed_at=e["closed_at"])
            db.session.add(enq)
            db.session.flush()
            steps = [("open", "Enquiry logged (previous OPELSS app).", None, e["created_at"]),
                     (None, e["escalation_reason"] and f"Escalated to HQ: {e['escalation_reason']}", None, e["escalated_at"]),
                     ("assigned", "Assigned.", e["assigned_by"], e["assigned_at"]),
                     ("in_progress", "Work started.", e["assigned_to"], e["in_progress_at"]),
                     ("resolved", e["resolution_note"] or "Resolved.", e["assigned_to"], e["resolved_at"]),
                     ("closed", e["not_resolved_reason"] and f"Closed, not resolved: {e['not_resolved_reason']}" or "Closed.",
                      e["closed_by"], e["closed_at"])]
            for st, note, actor, when in steps:
                if when and note:
                    db.session.add(EnquiryUpdate(enquiry_id=enq.id, status=st, note=note, user_id=who(actor),
                                                 visible_to_student=True, created_at=when))
                    counts["enquiry timeline entries"] += 1
            counts["enquiries"] += 1

        # ---------------------------------------------------------- attendance
        for r in q("select * from attendance_logs order by id"):
            uid = r["user_id"]  # a skipped (dummy) account's clock-ins are not real attendance: dropped
            if uid not in user_of:
                counts["attendance days dropped (skipped accounts)"] += 1
                continue
            d = r["date"]
            db.session.add(AttendanceRecord(
                user_id=user_of[uid].id, site_id=site_of[r["lab_id"]].id if r["lab_id"] in site_of else None,
                work_date=d, clock_in=r["clock_in_time"] and datetime.combine(d, r["clock_in_time"]),
                clock_out=r["clock_out_time"] and datetime.combine(d, r["clock_out_time"]),
                early_reason=r["early_departure_reason"], clock_in_lat=r["login_latitude"],
                clock_in_lng=r["login_longitude"], clock_out_lat=r["logout_latitude"],
                clock_out_lng=r["logout_longitude"]))
            counts["attendance days"] += 1

        # ---------------------------------------------------------- programmes: export only
        progs = q("select * from programmes order by id")
        facs = q("select * from programme_facilitators order by programme_id, user_id")
        export = {
            "exported_at": stamp.isoformat(), "note": "Not imported. See docs/legacy/programmes.md.",
            "programmes": progs, "programme_facilitators": facs,
            "labs": {str(k): {"name": s.name, "site_id": str(s.id)} for k, s in site_of.items()},
            "users": {str(k): {"name": u.full_name, "user_id": str(u.id)} for k, u in user_of.items()},
            "reassign_records": {str(k): v for k, v in reassign.items()},
        }
        out = ROOT / "instance" / "legacy" / "programmes.json"
        counts["programmes exported (not imported)"] = len(progs)

        db.session.add(AuditLog(action="legacy.import", target="previous OPELSS app",
                                details=json.dumps(dict(counts)), created_at=stamp))
        if args.dry_run:
            db.session.rollback()
            print("DRY RUN - nothing written.")
        else:
            db.session.commit()
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(export, default=str, indent=2), encoding="utf-8")
            print("Imported and committed.")
        src.close()
        for k, v in counts.items():
            print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
