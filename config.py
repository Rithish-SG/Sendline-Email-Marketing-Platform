import os
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
load_dotenv(BASE_DIR / ".env")

_INSECURE_SECRET_KEYS = frozenset(
    {
        "dev-only-insecure-change-in-env",
        "test-secret-key-not-for-production",
        "replace-with-a-long-random-secret-key",
        "changeme",
        "change-me",
        "secret",
        "default",
        "insecure",
    }
)
_INSECURE_SECRET_SUBSTRINGS = (
    "replace-with",
    "dev-only",
    "insecure",
    "placeholder",
    "changeme",
    "change-me",
    "your-secret",
)
_DISALLOWED_PROD_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "0.0.0.0", "::1", "your-real-domain.com"}
)


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def validate_production_secret_key(secret_key: str | None) -> str:
    """Validate that production SECRET_KEY is explicitly set, non-placeholder, and strong."""
    if not isinstance(secret_key, str) or not secret_key.strip():
        raise RuntimeError(
            "Production configuration error: SECRET_KEY must be explicitly set."
        )
    cleaned = secret_key.strip()
    lowered = cleaned.lower()
    if lowered in _INSECURE_SECRET_KEYS or any(
        sub in lowered for sub in _INSECURE_SECRET_SUBSTRINGS
    ):
        raise RuntimeError(
            "Production configuration error: SECRET_KEY cannot use a default or placeholder value."
        )
    if len(cleaned) < 32:
        raise RuntimeError(
            "Production configuration error: SECRET_KEY must be at least 32 characters long."
        )
    if len(set(cleaned)) < 8:
        raise RuntimeError(
            "Production configuration error: SECRET_KEY does not have sufficient complexity."
        )
    return cleaned


def normalize_app_base_url(
    raw_url: str | None, *, require_https: bool = False
) -> str:
    """Validate and normalize APP_BASE_URL without trailing slashes."""
    cleaned = (raw_url or "").strip().rstrip("/")
    if not cleaned:
        raise RuntimeError(
            "Configuration error: APP_BASE_URL must be configured as an absolute URL."
        )
    if any(ch.isspace() for ch in cleaned):
        raise RuntimeError(
            "Configuration error: APP_BASE_URL must not contain whitespace."
        )

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    allowed_schemes = {"https"} if require_https else {"http", "https"}
    if scheme not in allowed_schemes:
        if require_https:
            raise RuntimeError(
                "Production configuration error: APP_BASE_URL must use https://."
            )
        raise RuntimeError(
            "Configuration error: APP_BASE_URL must use http:// or https://."
        )

    if not parsed.netloc or not parsed.hostname:
        raise RuntimeError(
            "Configuration error: APP_BASE_URL must be a valid absolute URL with a hostname."
        )
    if parsed.username or parsed.password:
        raise RuntimeError(
            "Configuration error: APP_BASE_URL must not contain embedded credentials."
        )
    if parsed.query or parsed.fragment:
        raise RuntimeError(
            "Configuration error: APP_BASE_URL must not contain query parameters or fragments."
        )
    if require_https and parsed.hostname.lower() in _DISALLOWED_PROD_HOSTS:
        raise RuntimeError(
            "Production configuration error: APP_BASE_URL must point to a real HTTPS domain, not localhost or a placeholder."
        )

    path = parsed.path.rstrip("/")
    return f"{scheme}://{parsed.netloc}{path}"


def validate_production_config(config: dict) -> None:
    """Validate required secrets, database URI, and HTTPS base URL for production startup."""
    if not (config.get("SQLALCHEMY_DATABASE_URI") or "").strip():
        raise RuntimeError(
            "Production configuration error: DATABASE_URL must be configured."
        )
    config["SECRET_KEY"] = validate_production_secret_key(config.get("SECRET_KEY"))
    config["APP_BASE_URL"] = normalize_app_base_url(
        config.get("APP_BASE_URL"), require_https=True
    )


class BaseConfig:
    """Shared Flask configuration across environments."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-change-in-env")
    APP_BASE_URL = (os.environ.get("APP_BASE_URL") or "http://localhost:5000").strip().rstrip("/")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Session & CSRF hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    WTF_CSRF_TIME_LIMIT = 3600

    # Mail / SMTP settings (read exclusively from environment)
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "1025"))
    MAIL_USE_TLS = _as_bool(os.environ.get("MAIL_USE_TLS"), default=False)
    MAIL_USE_SSL = _as_bool(os.environ.get("MAIL_USE_SSL"), default=False)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME") or None
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD") or None
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "noreply@example.com")
    MAIL_SUPPRESS_SEND = _as_bool(os.environ.get("MAIL_SUPPRESS_SEND"), default=True)

    # Delivery safety & upload limits
    DEFAULT_TEST_MODE = _as_bool(os.environ.get("DEFAULT_TEST_MODE"), default=True)
    DEFAULT_TEST_INBOX = os.environ.get("DEFAULT_TEST_INBOX", "qa-inbox@example.com")
    MAX_CSV_UPLOAD_MB = int(os.environ.get("MAX_CSV_UPLOAD_MB", "5"))
    MAX_CONTENT_LENGTH = (MAX_CSV_UPLOAD_MB + 2) * 1024 * 1024

    @staticmethod
    def build_engine_options(database_uri: str) -> dict:
        if database_uri.startswith("sqlite"):
            return {}
        return {
            "pool_pre_ping": True,
            "pool_recycle": 280,
        }


class DevelopmentConfig(BaseConfig):
    """Local development config targeting MySQL 8.x when DATABASE_URL is configured."""

    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{(INSTANCE_DIR / 'sendline_dev.db').as_posix()}",
    )
    SQLALCHEMY_ENGINE_OPTIONS = BaseConfig.build_engine_options(SQLALCHEMY_DATABASE_URI)


class TestingConfig(BaseConfig):
    """Isolated test configuration for automated pytest runs."""

    TESTING = True
    WTF_CSRF_ENABLED = True
    MAIL_SUPPRESS_SEND = True
    SECRET_KEY = "test-secret-key-not-for-production"
    APP_BASE_URL = (os.environ.get("APP_BASE_URL") or "http://localhost:5000").strip().rstrip("/")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "TEST_DATABASE_URL",
        "sqlite:///:memory:",
    )
    SQLALCHEMY_ENGINE_OPTIONS = BaseConfig.build_engine_options(SQLALCHEMY_DATABASE_URI)


class ProductionConfig(BaseConfig):
    """Production configuration enforcing explicit secrets, HTTPS base URL, and database URI."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    SECRET_KEY = os.environ.get("SECRET_KEY")
    APP_BASE_URL = os.environ.get("APP_BASE_URL", "")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "")
    SQLALCHEMY_ENGINE_OPTIONS = BaseConfig.build_engine_options(SQLALCHEMY_DATABASE_URI)


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
