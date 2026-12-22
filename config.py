"""Application configuration for Heavenhive - Blissful Abodes."""

import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    """Base configuration loaded from environment variables."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "heavenhive-dev-secret-change-in-production")
    FLASK_ENV = os.environ.get("FLASK_ENV", "development")
    DEBUG = FLASK_ENV == "development"

    # Session security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = FLASK_ENV == "production"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # CSRF protection
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # Database configuration
    # If DATABASE_URL is set (PostgreSQL), it is used for persistent storage (Vercel / production).
    DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

    DATABASE_MODE = "postgres" if DATABASE_URL else os.environ.get("DATABASE_MODE", "sqlite").lower()

    _default_sqlite_path = (
        "/tmp/heavenhive.db"
        if os.environ.get("VERCEL")
        else os.path.join(BASE_DIR, "instance", "heavenhive.db")
    )
    SQLITE_DB_PATH = os.environ.get("SQLITE_DB_PATH", _default_sqlite_path)
    if not os.path.isabs(SQLITE_DB_PATH):
        SQLITE_DB_PATH = os.path.join(BASE_DIR, SQLITE_DB_PATH)

    # Default admin bootstrap (only used when no admin exists yet)
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "Heavenhive@2026")

    # Optional AWS configuration (never hardcode credentials)
    AWS_MODE = os.environ.get("AWS_MODE", "false").lower() in ("true", "1", "yes")
    AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
    DYNAMODB_ROOMS_TABLE = os.environ.get("DYNAMODB_ROOMS_TABLE", "heavenhive_rooms")
    DYNAMODB_GUESTS_TABLE = os.environ.get("DYNAMODB_GUESTS_TABLE", "heavenhive_guests")
    DYNAMODB_BOOKINGS_TABLE = os.environ.get("DYNAMODB_BOOKINGS_TABLE", "heavenhive_bookings")
    DYNAMODB_ADMIN_TABLE = os.environ.get("DYNAMODB_ADMIN_TABLE", "heavenhive_admins")
    SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")

    # Brand metadata
    BRAND_NAME = "HEAVENHIVE"
    BRAND_TAGLINE = "Find Your Perfect Escape."
    BRAND_SUBTITLE = "Blissful Abodes"

    # Razorpay Payment Gateway (configure in .env / Render; never hardcode secrets)
    RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
    RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
    RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
    TAX_RATE_PERCENT = float(os.environ.get("TAX_RATE_PERCENT", "12.0"))


class TestConfig(Config):
    """Testing configuration using an isolated SQLite database."""

    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = False
    SESSION_COOKIE_SECURE = False
    DATABASE_MODE = "sqlite"
    AWS_MODE = False
