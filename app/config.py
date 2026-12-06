import os
from dotenv import load_dotenv
from datetime import timedelta

# load environment variables from the .env file
load_dotenv()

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