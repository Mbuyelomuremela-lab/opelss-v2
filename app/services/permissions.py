"""The permission catalogue, the default roles, and the seeding routine.

Every action in the app checks one of the codes below. The admin account holds
all of them. Everyone else gets them through their role and/or directly on
their own account (see Admin > Roles & Permissions).
"""
from app.extensions import db
from app.models import Permission, Role, Site

PERMISSIONS = {
    # module: [(code, description)]
    "dashboard": [
        ("dashboard.view", "View the dashboard overview"),
    ],
    "scope": [
        ("scope.all_sites", "See and work with data from all sites (HQ). Without it a user only sees their own site"),
    ],
    "assets": [
        ("assets.view", "View assets"),
        ("assets.add", "Record new assets"),
        ("assets.edit", "Update asset details, condition and status"),
        ("assets.delete", "Delete assets"),
        ("assets.verify", "Verify assets (physical check)"),
    ],
    "faults": [
        ("faults.view", "View fault reports"),
        ("faults.report", "Report non-functional assets and facility problems"),
        ("faults.manage", "Assign, update and resolve fault reports"),
    ],
    "asset_requests": [
        ("asset_requests.view", "View asset requests"),
        ("asset_requests.create", "Request an asset for use outside the office"),
        ("asset_requests.review", "Approve or decline asset requests and receive returns"),
    ],
    "visitors": [
        ("visitors.view", "View visitors"),
        ("visitors.add", "Record visitors"),
        ("visitors.edit", "Edit visitors and sign them out"),
        ("visitors.delete", "Delete visitor records"),
    ],
    "bookings": [
        ("bookings.view", "View micro-teaching slots and student bookings"),
        ("bookings.manage_slots", "Create, edit and delete micro-teaching slots"),
        ("bookings.mark", "Mark student attendance (attended / absent)"),
        ("bookings.override", "Edit any booking and grant extra reschedule opportunities"),
    ],
    "enquiries": [
        ("enquiries.view", "View escalated enquiries"),
        ("enquiries.create", "Log and escalate student enquiries"),
        ("enquiries.edit", "Edit own enquiries while they are open"),
        ("enquiries.delete", "Delete own enquiries while they are open"),
        ("enquiries.manage", "Assign enquiries and change their status (HQ)"),
    ],
    "events": [
        ("events.view", "View events and campaigns"),
        ("events.create", "Create events and campaigns"),
        ("events.edit", "Edit events, upload reports and documents, book equipment"),
        ("events.delete", "Delete events and campaigns"),
        ("events.approve", "Approve or decline event and campaign plans"),
    ],
    "tasks": [
        ("tasks.view", "View and update tasks assigned to me"),
        ("tasks.assign", "Assign tasks to other users and track all tasks"),
    ],
    "attendance": [
        ("attendance.clock", "Clock in and clock out"),
        ("attendance.timesheet", "Download own monthly timesheet"),
        ("attendance.view_all", "View everyone's attendance and timesheets"),
    ],
    "reports": [
        ("reports.export", "Export data to Excel / CSV"),
    ],
    "users": [
        ("users.view", "View staff accounts"),
        ("users.create", "Create staff accounts"),
        ("users.edit", "Edit staff accounts, roles and sites; reset passwords"),
        ("users.deactivate", "Activate and deactivate staff accounts"),
    ],
    "sites": [
        ("sites.manage", "Manage support hubs, labs, regional offices and their GPS coordinates"),
    ],
    "profile": [
        ("profile.edit_login_email", "Change own login email address"),
        ("profile.edit_workplace", "Change own workplace (site) and its coordinates"),
    ],
    "permissions": [
        ("permissions.grant", "Grant and revoke permissions they hold to roles and users"),
        ("permissions.delegate", "Grant other users the right to grant permissions"),
        ("roles.manage", "Create, rename and delete roles"),
    ],
}

ALL_CODES = [code for items in PERMISSIONS.values() for code, _ in items]

# Codes that only someone with permissions.delegate may hand out
DELEGATION_CODES = {"permissions.grant", "permissions.delegate", "roles.manage"}

_HUB_BASE = [
    "dashboard.view",
    "assets.view", "assets.add", "assets.edit",
    "faults.view", "faults.report",
    "asset_requests.view", "asset_requests.create",
    "visitors.view", "visitors.add", "visitors.edit",
    "bookings.view", "bookings.mark",
    "enquiries.view", "enquiries.create", "enquiries.edit", "enquiries.delete",
    "events.view", "tasks.view",
    "attendance.clock", "attendance.timesheet",
]
_HQ_BASE = _HUB_BASE + [
    "scope.all_sites", "assets.delete", "assets.verify",
    "visitors.delete", "reports.export", "faults.manage",
]

DEFAULT_ROLES = [
    {
        "slug": "intern_hub", "name": "Intern (Support Hub / Lab / Centre)", "is_hq": False, "requires_geofence": True,
        "description": "Works at an assigned support hub, e-learning lab, teacher centre or regional office.",
        "permissions": _HUB_BASE,
    },
    {
        "slug": "intern_hq", "name": "Intern (Headquarters)", "is_hq": True, "requires_geofence": False,
        "description": "HQ intern with a view across all sites.",
        "permissions": _HQ_BASE + ["enquiries.manage"],
    },
    {
        "slug": "line_manager", "name": "Line Manager", "is_hq": True, "requires_geofence": False,
        "description": "Manages interns, reviews requests and attendance.",
        "permissions": _HQ_BASE + [
            "enquiries.manage", "asset_requests.review", "attendance.view_all", "users.view",
            "bookings.manage_slots", "bookings.override", "tasks.assign", "events.approve",
        ],
    },
    {
        "slug": "senior_student_support", "name": "Senior Staff (Student Support)", "is_hq": True, "requires_geofence": False,
        "description": "Student support: micro-teaching, enquiries and visitors.",
        "permissions": _HQ_BASE + [
            "enquiries.manage", "bookings.manage_slots", "bookings.override", "attendance.view_all",
            "tasks.assign", "users.view",
        ],
    },
    {
        "slug": "senior_multimedia", "name": "Senior Staff (Multimedia & Communication)", "is_hq": True, "requires_geofence": False,
        "description": "Events, campaigns, communication and media.",
        "permissions": _HQ_BASE + [
            "events.create", "events.edit", "events.delete", "tasks.assign", "users.view",
        ],
    },
    {
        "slug": "senior_infrastructure", "name": "Senior Staff (Infrastructure & Facility)", "is_hq": True, "requires_geofence": False,
        "description": "Assets, facilities, repairs and asset loans.",
        "permissions": _HQ_BASE + [
            "asset_requests.review", "sites.manage", "tasks.assign", "users.view",
        ],
    },
]


def sync_permissions():
    """Insert any permission codes that are missing and refresh descriptions."""
    existing = {p.code: p for p in Permission.query.all()}
    for module, items in PERMISSIONS.items():
        for code, description in items:
            perm = existing.get(code)
            if perm is None:
                db.session.add(Permission(code=code, module=module, description=description))
            else:
                perm.module, perm.description = module, description
    db.session.flush()


def seed_roles(reset=False):
    """Create the default roles. Existing roles keep their permissions unless reset=True."""
    perms = {p.code: p for p in Permission.query.all()}
    for spec in DEFAULT_ROLES:
        role = Role.query.filter_by(slug=spec["slug"]).first()
        created = role is None
        if created:
            role = Role(slug=spec["slug"], is_system=True)
            db.session.add(role)
        role.name = spec["name"]
        role.description = spec["description"]
        role.is_hq = spec["is_hq"]
        if created:
            role.requires_geofence = spec["requires_geofence"]
        if created or reset:
            role.permissions = [perms[c] for c in spec["permissions"] if c in perms]
    db.session.flush()


def ensure_hq_site():
    site = Site.query.filter_by(site_type="hq").first()
    if site is None:
        site = Site(name="OAU Headquarters", code="HQ", site_type="hq", province="GP",
                    region="Head Office", hosts_micro_teaching=False)
        db.session.add(site)
        db.session.flush()
    return site


def grantable_codes(user):
    """Permission codes this user is allowed to hand out."""
    if user.is_admin:
        return set(ALL_CODES)
    if not user.can("permissions.grant"):
        return set()
    held = user.permission_codes()
    codes = set(held)
    if not user.can("permissions.delegate"):
        codes -= DELEGATION_CODES
    return codes
