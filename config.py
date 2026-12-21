import os
import secrets
import warnings
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _normalize_database_url(raw_url: str) -> str:
    """
    Normalize provider-supplied MySQL URLs for SQLAlchemy + PyMySQL.
    Example: mysql://user:pass@host:3306/db -> mysql+pymysql://user:pass@host:3306/db
    """
    if not raw_url:
        return ""
    url = raw_url.strip()
    if url.startswith("mysql://"):
        return "mysql+pymysql://" + url[len("mysql://"):]
    return url


def _build_cors_origins() -> list:
    origins = []
    raw_list = os.getenv("CORS_ORIGINS", "")
    frontend_url = os.getenv("FRONTEND_URL", "")
    for item in raw_list.split(",") + [frontend_url]:
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned not in origins:
            origins.append(cleaned)
    return origins


def _build_engine_options(db_uri: str) -> dict:
    if not db_uri or db_uri.startswith("sqlite:"):
        return {}

    options = {
        "pool_pre_ping": True,
        "pool_recycle": int(os.getenv("DB_POOL_RECYCLE", "280")),
        "pool_size": int(os.getenv("DB_POOL_SIZE", "5")),
        "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", "10")),
        "pool_timeout": int(os.getenv("DB_POOL_TIMEOUT", "30")),
    }

    # Optional TLS/SSL for managed cloud MySQL providers (Aiven, Railway, TiDB, etc.)
    ssl_ca = os.getenv("DATABASE_SSL_CA", "").strip()
    use_ssl = _as_bool(os.getenv("DATABASE_SSL"), default=False)
    if ssl_ca:
        options["connect_args"] = {"ssl": {"ca": ssl_ca}}
    elif use_ssl:
        options["connect_args"] = {"ssl": {}}

    return options


def _resolve_upload_folder() -> str:
    raw = os.getenv("UPLOAD_FOLDER", "uploads").strip() or "uploads"
    path = Path(raw)
    if not path.is_absolute():
        path = (BASE_DIR / path).resolve()
    return str(path)


class BaseConfig:
    """Shared settings across all environments (no hardcoded secrets or passwords)."""

    ENV = os.getenv("FLASK_ENV", os.getenv("APP_ENV", "development")).strip().lower()
    DEBUG = False
    TESTING = False

    SECRET_KEY = os.getenv("SECRET_KEY")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        hours=int(os.getenv("JWT_ACCESS_TOKEN_EXPIRES_HOURS", "24"))
    )
    JWT_TOKEN_LOCATION = ["headers"]
    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"

    # Database settings (resolved per subclass)
    DATABASE_URL = _normalize_database_url(os.getenv("DATABASE_URL", ""))
    SQLALCHEMY_DATABASE_URI = ""
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {}
    USE_SQLITE = False
    AUTO_CREATE_TABLES = _as_bool(os.getenv("AUTO_CREATE_TABLES"), default=True)

    # College email validation
    _domains = os.getenv("ALLOWED_EMAIL_DOMAINS", "college.edu,campus.edu,edu.in,ac.in")
    ALLOWED_EMAIL_DOMAINS = [d.strip().lower() for d in _domains.split(",") if d.strip()]

    # File uploads (set UPLOAD_FOLDER to a mounted persistent disk/volume in production)
    UPLOAD_FOLDER = _resolve_upload_folder()
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH_MB", "5")) * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # CORS
    CORS_ORIGINS = _build_cors_origins()

    # Reverse proxy support (Railway / Render / Nginx)
    TRUST_PROXY = _as_bool(os.getenv("TRUST_PROXY"), default=False)

    # Cookie hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Optional SMTP email notifications
    MAIL_ENABLED = _as_bool(os.getenv("MAIL_ENABLED"), default=False)
    MAIL_SERVER = os.getenv("MAIL_SERVER", "")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = _as_bool(os.getenv("MAIL_USE_TLS"), default=True)
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "noreply@campus.edu")

    # AI Matching weights (sum = 1.0)
    AI_MATCH_WEIGHTS = {
        "text": 0.35,
        "image": 0.35,
        "category": 0.15,
        "location": 0.10,
        "date": 0.05,
    }
    AI_MATCH_THRESHOLD = float(os.getenv("AI_MATCH_THRESHOLD", "42.0"))

    @classmethod
    def validate(cls) -> None:
        """Override in subclasses to enforce environment-specific startup checks."""
        pass


class DevelopmentConfig(BaseConfig):
    """Local development configuration (supports SQLite demo mode when DATABASE_URL is absent)."""

    ENV = "development"
    DEBUG = _as_bool(os.getenv("FLASK_DEBUG"), default=True)

    # Ephemeral runtime-only keys if not set in backend/.env (never hardcoded in source)
    if not BaseConfig.SECRET_KEY:
        SECRET_KEY = secrets.token_urlsafe(48)
        warnings.warn(
            "SECRET_KEY is not set; using an ephemeral dev key. Set SECRET_KEY in backend/.env.",
            RuntimeWarning,
            stacklevel=2,
        )
    if not BaseConfig.JWT_SECRET_KEY:
        JWT_SECRET_KEY = secrets.token_urlsafe(48)
        warnings.warn(
            "JWT_SECRET_KEY is not set; using an ephemeral dev key. Set JWT_SECRET_KEY in backend/.env.",
            RuntimeWarning,
            stacklevel=2,
        )

    SQLITE_PATH = os.getenv("SQLITE_PATH", str(BASE_DIR / "campus_lost_found.db"))
    _explicit_sqlite = _as_bool(os.getenv("USE_SQLITE"), default=not bool(BaseConfig.DATABASE_URL))
    USE_SQLITE = _explicit_sqlite or not bool(BaseConfig.DATABASE_URL)

    if USE_SQLITE:
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{Path(SQLITE_PATH).resolve().as_posix()}"
    else:
        SQLALCHEMY_DATABASE_URI = BaseConfig.DATABASE_URL

    SQLALCHEMY_ENGINE_OPTIONS = _build_engine_options(SQLALCHEMY_DATABASE_URI)
    CORS_ORIGINS = BaseConfig.CORS_ORIGINS or [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


class ProductionConfig(BaseConfig):
    """
    Hardened production configuration.
    Strictly requires environment variables for secrets, MySQL DATABASE_URL, and CORS origins.
    Refuses to run on local SQLite unless explicitly overridden (not recommended).
    """

    ENV = "production"
    DEBUG = False
    USE_SQLITE = False
    TRUST_PROXY = _as_bool(os.getenv("TRUST_PROXY"), default=True)
    SESSION_COOKIE_SECURE = True
    SQLALCHEMY_DATABASE_URI = BaseConfig.DATABASE_URL
    SQLALCHEMY_ENGINE_OPTIONS = _build_engine_options(BaseConfig.DATABASE_URL)
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "persistent_disk").strip().lower()

    @classmethod
    def validate(cls) -> None:
        errors = []

        if not cls.SECRET_KEY or len(cls.SECRET_KEY) < 32:
            errors.append(
                "SECRET_KEY environment variable is required and must be at least 32 characters."
            )
        if not cls.JWT_SECRET_KEY or len(cls.JWT_SECRET_KEY) < 32:
            errors.append(
                "JWT_SECRET_KEY environment variable is required and must be at least 32 characters."
            )
        if cls.SECRET_KEY and cls.JWT_SECRET_KEY and cls.SECRET_KEY == cls.JWT_SECRET_KEY:
            errors.append("SECRET_KEY and JWT_SECRET_KEY should be distinct random values.")

        if _as_bool(os.getenv("USE_SQLITE"), default=False):
            errors.append(
                "USE_SQLITE=true is disallowed in production. Configure a managed MySQL DATABASE_URL."
            )

        if not cls.SQLALCHEMY_DATABASE_URI:
            errors.append(
                "DATABASE_URL environment variable is required in production (e.g. mysql+pymysql://...)."
            )
        elif cls.SQLALCHEMY_DATABASE_URI.startswith("sqlite:"):
            errors.append(
                "SQLite DATABASE_URL is not supported in production. Use MySQL (mysql+pymysql://...)."
            )

        if not cls.CORS_ORIGINS:
            errors.append(
                "CORS_ORIGINS or FRONTEND_URL must be configured with your deployed frontend domain."
            )
        elif "*" in cls.CORS_ORIGINS:
            errors.append(
                "CORS_ORIGINS cannot contain '*' when credentials/auth headers are enabled in production."
            )

        if errors:
            raise RuntimeError(
                "Invalid production configuration:\n  - " + "\n  - ".join(errors)
            )


class TestConfig(BaseConfig):
    """Isolated automated test configuration (in-memory SQLite + ephemeral runtime keys)."""

    ENV = "testing"
    TESTING = True
    DEBUG = False
    USE_SQLITE = True
    SECRET_KEY = secrets.token_urlsafe(48)
    JWT_SECRET_KEY = secrets.token_urlsafe(48)
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    ALLOWED_EMAIL_DOMAINS = ["college.edu", "campus.edu", "edu.in", "ac.in"]
    CORS_ORIGINS = ["http://localhost:5173"]
    AI_MATCH_THRESHOLD = 20.0


def get_config():
    env = os.getenv("FLASK_ENV", os.getenv("APP_ENV", "development")).strip().lower()
    if env == "production":
        return ProductionConfig
    if env == "testing":
        return TestConfig
    return DevelopmentConfig


# Backward-compatible alias for any script importing Config directly
Config = get_config()
