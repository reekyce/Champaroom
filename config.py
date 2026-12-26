
import os
from pathlib import Path

from datetime import timedelta
from dotenv import load_dotenv
from sqlalchemy import URL


# =====================================================
# BASE DIRECTORY AND ENVIRONMENT
# =====================================================

BASE_DIR = Path(__file__).resolve().parent

# Render environment variables take priority over .env.
load_dotenv(BASE_DIR / ".env", override=False)


class Config:

    # =================================================
    # APPLICATION SECURITY
    # =================================================

    SECRET_KEY = os.getenv("SECRET_KEY")

    # =================================================
    # SESSION COOKIE SETTINGS
    # =================================================

    SESSION_COOKIE_SECURE = (
        os.getenv("COOKIE_SECURE", "true").lower() == "true"
    )

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    
    # Persistent login session (no automatic expiration)
    SESSION_PERMANENT = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=36500)

    SESSION_REFRESH_EACH_REQUEST = True

    # =================================================
    # DATABASE: SUPABASE POSTGRESQL
    # =================================================

    SQLALCHEMY_DATABASE_URI = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 5432)),
        database=os.getenv("DB_NAME", "postgres")
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }

    # =================================================
    # TELEGRAM INTEGRATION
    # =================================================

    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")
    TELEGRAM_BOT_USERNAME = "ChamparoomBot"

    # =================================================
    # APPLICATION URL
    # =================================================

    APP_BASE_URL = os.getenv(
        "APP_BASE_URL",
        "https://champaroom.onrender.com"
    )

    # =================================================
    # CHAMPARENTALROOM INTEGRATION
    # =================================================

    # Webhook receiver URL on Champarentalroom.
    CHAMPARENTALROOM_WEBHOOK_URL = os.getenv(
        "CHAMPARENTALROOM_WEBHOOK_URL",
        "http://127.0.0.1:5001/api/webhooks/champaroom"
    )

    # Shared HMAC secret.
    # Must match the receiver's CHAMPAROOM_WEBHOOK_SECRET.
    CHAMPAROOM_WEBHOOK_SECRET = os.getenv(
        "CHAMPAROOM_WEBHOOK_SECRET"
    )

    # Public URL used to generate business profile image links.
    CHAMPAROOM_PUBLIC_BASE_URL = os.getenv(
        "CHAMPAROOM_PUBLIC_BASE_URL",
        "http://127.0.0.1:5000"
    )
    
    CHAMPARENTALROOM_API_BASE_URL = os.getenv(
        "CHAMPARENTALROOM_API_BASE_URL",
        ""
    ).rstrip("/")

    CHAMPARENTALROOM_API_SECRET = os.getenv(
        "CHAMPARENTALROOM_API_SECRET"
    )
    
    # Trusted reverse proxy count (Render).
    TRUSTED_PROXY_COUNT = int(
        os.getenv("TRUSTED_PROXY_COUNT", "1")
    )

    # =================================================
    # SQLALCHEMY SETTINGS
    # =================================================

    SQLALCHEMY_TRACK_MODIFICATIONS = False
