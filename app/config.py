import os
from dotenv import load_dotenv
from datetime import timedelta

# load environment variables from the .env file
load_dotenv()

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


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
    OTP_TTL_MINUTES = int(os.getenv("OTP_TTL_MINUTES", 10))
    OTP_MAX_ATTEMPTS = 5

    # e-mail and SMS: no provider yet, so messages are written to the server log
    MAIL_BACKEND = os.getenv("MAIL_BACKEND", "console")
    SMS_BACKEND = os.getenv("SMS_BACKEND", "console")

    # PDF timesheet header
    TIMESHEET_PROGRAMME = os.getenv("TIMESHEET_PROGRAMME", "UNISA INTERNSHIP PROGRAMME")
    TIMESHEET_DEPARTMENT = os.getenv("TIMESHEET_DEPARTMENT", "OAU")
    TIMESHEET_DIRECTORATE = os.getenv("TIMESHEET_DIRECTORATE", "HRD")

    # home page videos from the TippyTube channel (@tippytube2340)
    YOUTUBE_CHANNEL_ID = os.getenv("YOUTUBE_CHANNEL_ID", "UCjc_Y8l3kx8z4hA58ctjQuA")
    YOUTUBE_CHANNEL_HANDLE = os.getenv("YOUTUBE_CHANNEL_HANDLE", "@tippytube2340")
