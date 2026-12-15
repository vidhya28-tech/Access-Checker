"""Application configuration for Access-Checker."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    val = os.getenv(key)
    if val is None or not val.strip():
        return default
    try:
        return int(val)
    except ValueError:
        return default


class BaseConfig:
    """Base configuration loaded from environment variables."""

    APP_NAME = "Access-Checker"
    BASE_DIR = BASE_DIR
    FRONTEND_DIR = BASE_DIR / "frontend"
    UPLOAD_FOLDER = BASE_DIR / "uploads"
    DATA_DIR = BASE_DIR / "data"

    SECRET_KEY = os.getenv("SECRET_KEY") or os.urandom(32).hex()
    FLASK_ENV = os.getenv("FLASK_ENV", "development")
    DEBUG = _env_bool("FLASK_DEBUG", False)
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = _env_int("PORT", 5000)

    # Database configuration
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = _env_int("DB_PORT", 3306)
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "access_checker")

    # Cookie & security settings
    SESSION_COOKIE_NAME = "access_checker_session"
    SESSION_COOKIE_HTTPONLY = _env_bool("SESSION_COOKIE_HTTPONLY", True)
    SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME_SECONDS = 86400  # 24 hours

    # Upload settings
    MAX_UPLOAD_SIZE_MB = _env_int("MAX_UPLOAD_SIZE_MB", 5)
    MAX_CONTENT_LENGTH = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {
        ext.strip().lower()
        for ext in os.getenv("ALLOWED_IMAGE_EXTENSIONS", "jpg,jpeg,png,webp").split(",")
        if ext.strip()
    }

    # Optional SMTP email settings
    MAIL_SERVER = os.getenv("MAIL_SERVER", "").strip()
    MAIL_PORT = _env_int("MAIL_PORT", 587)
    MAIL_USE_TLS = _env_bool("MAIL_USE_TLS", True)
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "").strip()
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "").strip()
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "").strip()

    # Rate limiting
    RATE_LIMIT_WINDOW_SECONDS = _env_int("RATE_LIMIT_WINDOW_SECONDS", 60)
    RATE_LIMIT_MAX_REQUESTS = _env_int("RATE_LIMIT_MAX_REQUESTS", 120)
    AUTH_RATE_LIMIT_MAX_REQUESTS = _env_int("AUTH_RATE_LIMIT_MAX_REQUESTS", 15)

    # Data pipeline & automatic discovery
    DATA_CHUNK_SIZE = _env_int("DATA_CHUNK_SIZE", 1000)
    REQUEST_TIMEOUT_SECONDS = _env_int("REQUEST_TIMEOUT_SECONDS", 45)
    DISCOVERY_CACHE_TTL_HOURS = _env_int("DISCOVERY_CACHE_TTL_HOURS", 24)
    NOMINATIM_USER_AGENT = os.getenv(
        "NOMINATIM_USER_AGENT", "Access-Checker-Discovery/1.0 (civic accessibility research)"
    ).strip()
    WEBSITE_FETCH_TIMEOUT_SECONDS = _env_int("WEBSITE_FETCH_TIMEOUT_SECONDS", 10)
    FIRST_ADMIN_SETUP_TOKEN = os.getenv("FIRST_ADMIN_SETUP_TOKEN", "").strip()
    ROUTING_SERVICE_URL = os.getenv("ROUTING_SERVICE_URL", "").strip()
    GOOGLE_PLACES_API_KEY = os.getenv("GOOGLE_PLACES_API_KEY", "").strip()
    GOOGLE_SEARCH_API_KEY = os.getenv("GOOGLE_SEARCH_API_KEY", "").strip()
    GOOGLE_CSE_ID = os.getenv("GOOGLE_CSE_ID", "").strip()
    GOOGLE_SEARCH_DAILY_QUOTA = _env_int("GOOGLE_SEARCH_DAILY_QUOTA", 100)
    GOOGLE_SEARCH_RATE_LIMIT_SECONDS = float(os.getenv("GOOGLE_SEARCH_RATE_LIMIT_SECONDS", "1.2") or "1.2")

    @classmethod
    def is_google_places_configured(cls) -> bool:
        return bool(cls.GOOGLE_PLACES_API_KEY)

    @classmethod
    def validate_google_search_config(cls) -> dict:
        """Return safe boolean status for Google Custom Search without ever revealing secrets."""
        has_key = bool(cls.GOOGLE_SEARCH_API_KEY)
        has_cse = bool(cls.GOOGLE_CSE_ID)
        missing = []
        if not has_key:
            missing.append("GOOGLE_SEARCH_API_KEY")
        if not has_cse:
            missing.append("GOOGLE_CSE_ID")
        configured = has_key and has_cse
        return {
            "configured": configured,
            "has_api_key": has_key,
            "has_cse_id": has_cse,
            "daily_quota": int(cls.GOOGLE_SEARCH_DAILY_QUOTA),
            "missing": missing,
            "message": (
                "Google Custom Search JSON API is configured."
                if configured
                else f"Missing required Google Custom Search environment variable(s): {', '.join(missing)}"
            ),
        }

    @classmethod
    def is_mail_configured(cls) -> bool:
        return bool(cls.MAIL_SERVER and cls.MAIL_USERNAME and cls.MAIL_PASSWORD and cls.MAIL_DEFAULT_SENDER)


class DevelopmentConfig(BaseConfig):
    DEBUG = _env_bool("FLASK_DEBUG", True)


class ProductionConfig(BaseConfig):
    DEBUG = False
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", True)


class TestingConfig(BaseConfig):
    TESTING = True
    DEBUG = False
    DB_HOST = os.getenv("TEST_DB_HOST", os.getenv("DB_HOST", "127.0.0.1"))
    DB_PORT = _env_int("TEST_DB_PORT", _env_int("DB_PORT", 3306))
    DB_USER = os.getenv("TEST_DB_USER", os.getenv("DB_USER", "root"))
    DB_PASSWORD = os.getenv("TEST_DB_PASSWORD", os.getenv("DB_PASSWORD", ""))
    DB_NAME = os.getenv("TEST_DB_NAME", "access_checker_test")
    RATE_LIMIT_MAX_REQUESTS = 10000
    AUTH_RATE_LIMIT_MAX_REQUESTS = 10000


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def get_config(env_name: str | None = None):
    name = (env_name or os.getenv("FLASK_ENV") or "development").strip().lower()
    return CONFIG_MAP.get(name, DevelopmentConfig)
