from .auth import auth_bp
from .user import user_bp
from .main import main_bp
from .student import student_bp
from .dashboard import dashboard_bp
from .assets import assets_bp
from .visitors import visitors_bp
from .bookings import bookings_bp
from .enquiries import enquiries_bp
from .events import events_bp
from .attendance import attendance_bp
from .reports import reports_bp
from .admin import admin_bp
from .offsite import offsite_bp

ALL_BLUEPRINTS = [main_bp, auth_bp, user_bp, student_bp, dashboard_bp, assets_bp, visitors_bp, bookings_bp,
                  enquiries_bp, events_bp, attendance_bp, offsite_bp, reports_bp, admin_bp]

__all__ = ["ALL_BLUEPRINTS", "auth_bp", "user_bp", "main_bp"]
