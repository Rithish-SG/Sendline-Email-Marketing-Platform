from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager
from app.models.base import PKType, TimestampMixin, utc_now


class User(UserMixin, TimestampMixin, db.Model):
    """Authenticated workspace account owner."""

    __tablename__ = "users"

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    username = db.Column(db.String(80), nullable=False, unique=True, index=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    settings = db.relationship(
        "UserSettings",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    subscribers = db.relationship(
        "Subscriber",
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    segments = db.relationship(
        "Segment",
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    email_templates = db.relationship(
        "EmailTemplate",
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    campaigns = db.relationship(
        "Campaign",
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    automation_sequences = db.relationship(
        "AutomationSequence",
        back_populates="owner",
        cascade="all, delete-orphan",
    )

    def set_password(self, raw_password: str) -> None:
        """Hash and store password using Werkzeug secure password hashing."""
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        """Verify candidate password against stored hash."""
        return check_password_hash(self.password_hash, raw_password)

    @property
    def display_name(self) -> str:
        return self.full_name or self.username

    @property
    def initials(self) -> str:
        source = (self.full_name or self.username or "U").strip()
        parts = [p for p in source.split() if p]
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        return source[:2].upper()

    def __repr__(self) -> str:
        return f"<User id={self.id} username={self.username!r}>"


class UserSettings(db.Model):
    """Per-account sender identity, compliance footer, delivery safety, and tracking preferences."""

    __tablename__ = "user_settings"

    user_id = db.Column(
        PKType,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    sender_name = db.Column(db.String(120), nullable=False, default="Sendline Sender")
    reply_to_email = db.Column(db.String(255), nullable=True)
    company_name = db.Column(db.String(150), nullable=True)
    physical_address = db.Column(db.String(255), nullable=True)
    test_mode_enabled = db.Column(db.Boolean, nullable=False, default=True)
    test_recipient_email = db.Column(db.String(255), nullable=True)
    track_opens = db.Column(db.Boolean, nullable=False, default=True)
    track_clicks = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    user = db.relationship("User", back_populates="settings")

    @property
    def has_compliance_address(self) -> bool:
        return bool(self.physical_address and self.physical_address.strip())

    def __repr__(self) -> str:
        return f"<UserSettings user_id={self.user_id} test_mode={self.test_mode_enabled}>"


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    try:
        parsed_id = int(user_id)
    except (TypeError, ValueError):
        return None
    return db.session.get(User, parsed_id)
