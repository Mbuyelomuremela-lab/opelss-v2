import os
from dotenv import load_dotenv
from datetime import timedelta

# load environment variables from the .env file
load_dotenv()

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _flag(name, default):
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class Config:
    PORT = int(os.getenv("PORT",3000))
    SECRET_KEY = os.getenv("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URI")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # cookies setup via a secure https protocol only
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = os.getenv("FLASK_ENV") == "production" # returns false if in development, so that cookies are setup over http localy, in production, true, https
    SESSION_COOKIE_SAMESITE = "Lax"

    # permanent session expiration time, after 30 mins of inactive
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    SESSION_REFRESH_EACH_REQUEST = True

    # uploads (asset photos, profile pictures, event documents) are kept outside the
    # static folder and served only to logged-in staff
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER") or os.path.join(BASE_DIR, "instance", "uploads")
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_MB", 15)) * 1024 * 1024

    # CSRF tokens on every form
    WTF_CSRF_TIME_LIMIT = None

    # default login radius (metres) for site-based staff when a site has none set
    DEFAULT_GEOFENCE_RADIUS_M = int(os.getenv("DEFAULT_GEOFENCE_RADIUS_M", 200))

    # student OTPs
    OTP_TTL_MINUTES = int(os.getenv("OTP_TTL_MINUTES", 30))
    OTP_MAX_ATTEMPTS = 5

    # e-mail: console (server log) or smtp. See app/services/mailer.py and .env.example
    MAIL_BACKEND = os.getenv("MAIL_BACKEND", "console")
    MAIL_SERVER = os.getenv("MAIL_SERVER", "")
    MAIL_PORT = int(os.getenv("MAIL_PORT") or 587)
    MAIL_USE_TLS = _flag("MAIL_USE_TLS", True)    # STARTTLS, usually port 587
    MAIL_USE_SSL = _flag("MAIL_USE_SSL", False)   # implicit TLS, usually port 465
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "")  # e.g. OPELSS <noreply@yourdomain>
    MAIL_REPLY_TO = os.getenv("MAIL_REPLY_TO", "")
    MAIL_TIMEOUT = int(os.getenv("MAIL_TIMEOUT") or 15)
    MAIL_REDIRECT_TO = os.getenv("MAIL_REDIRECT_TO", "")  # testing: send every e-mail here instead

    # SMS: console, smsportal, bulksms or twilio. See app/services/sms.py and .env.example
    SMS_BACKEND = os.getenv("SMS_BACKEND", "console")
    SMS_USERNAME = os.getenv("SMS_USERNAME", "")
    SMS_PASSWORD = os.getenv("SMS_PASSWORD", "")
    SMS_SENDER = os.getenv("SMS_SENDER", "")
    SMS_COUNTRY_CODE = os.getenv("SMS_COUNTRY_CODE", "27")
    SMS_REDIRECT_TO = os.getenv("SMS_REDIRECT_TO", "")  # testing: send every SMS here instead

    # PDF timesheet header
    TIMESHEET_PROGRAMME = os.getenv("TIMESHEET_PROGRAMME", "UNISA INTERNSHIP PROGRAMME")
    TIMESHEET_DEPARTMENT = os.getenv("TIMESHEET_DEPARTMENT", "OAU")
    TIMESHEET_DIRECTORATE = os.getenv("TIMESHEET_DIRECTORATE", "HRD")

    # home page videos from the TippyTube channel (@tippytube2340)
    YOUTUBE_CHANNEL_ID = os.getenv("YOUTUBE_CHANNEL_ID", "UCjc_Y8l3kx8z4hA58ctjQuA")
    YOUTUBE_CHANNEL_HANDLE = os.getenv("YOUTUBE_CHANNEL_HANDLE", "@tippytube2340")
