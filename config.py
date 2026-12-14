
import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import URL

BASE_DIR = Path(__file__).resolve().parent

# Environment variables from Render take priority
load_dotenv(BASE_DIR / ".env", override=False)


class Config:
    # Application security
    SECRET_KEY = os.getenv("SECRET_KEY")

    # Session cookie settings
    SESSION_COOKIE_SECURE = (
        os.getenv("COOKIE_SECURE", "true").lower() == "true"
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Database: Supabase PostgreSQL
    SQLALCHEMY_DATABASE_URI = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 5432)),
        database=os.getenv("DB_NAME", "postgres")
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Telegram Integration
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")
    TELEGRAM_BOT_USERNAME = "ChamparoomBot"

    # Application URL
    APP_BASE_URL = os.getenv(
        "APP_BASE_URL",
        "https://champaroom.onrender.com"
    )
