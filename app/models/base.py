from datetime import datetime, timezone

from app.extensions import db

# MySQL 8.x uses BIGINT AUTO_INCREMENT; SQLite requires INTEGER for rowid autoincrement.
PKType = db.BigInteger().with_variant(db.Integer, "sqlite")


def utc_now() -> datetime:
    """Return naive UTC timestamp for consistent MySQL DATETIME and SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    """Reusable created_at and updated_at timestamp columns."""

    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )
