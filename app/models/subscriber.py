import secrets

from app.extensions import db
from app.models.base import PKType, TimestampMixin, utc_now


def _generate_unsubscribe_token() -> str:
    return secrets.token_urlsafe(32)


class Subscriber(TimestampMixin, db.Model):
    """Account-scoped opted-in contact record with explicit consent and unsubscribe state."""

    __tablename__ = "subscribers"
    __table_args__ = (
        db.UniqueConstraint("user_id", "email", name="uq_subscribers_user_email"),
        db.Index("ix_subscribers_user_status", "user_id", "status"),
        db.Index("ix_subscribers_created", "user_id", "created_at"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    user_id = db.Column(
        PKType,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    email = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(100), nullable=True)
    last_name = db.Column(db.String(100), nullable=True)
    company = db.Column(db.String(150), nullable=True)
    status = db.Column(
        db.Enum(
            "subscribed",
            "unsubscribed",
            "inactive",
            "bounced",
            name="subscriber_status",
        ),
        nullable=False,
        default="subscribed",
    )
    consent_source = db.Column(db.String(150), nullable=False)
    consent_granted = db.Column(db.Boolean, nullable=False, default=True)
    consent_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    unsubscribe_token = db.Column(
        db.String(64),
        nullable=False,
        unique=True,
        default=_generate_unsubscribe_token,
    )
    subscribed_at = db.Column(db.DateTime, nullable=True, default=utc_now)
    unsubscribed_at = db.Column(db.DateTime, nullable=True)
    unsubscribe_reason = db.Column(db.String(255), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    is_sample_data = db.Column(db.Boolean, nullable=False, default=False)

    owner = db.relationship("User", back_populates="subscribers")
    segment_links = db.relationship(
        "SubscriberSegment",
        back_populates="subscriber",
        cascade="all, delete-orphan",
    )

    @property
    def full_name(self) -> str:
        parts = [p for p in [self.first_name, self.last_name] if p]
        return " ".join(parts)

    @property
    def is_eligible_for_send(self) -> bool:
        return self.status == "subscribed" and bool(self.consent_granted)

    @property
    def segments(self) -> list["Segment"]:
        return [link.segment for link in self.segment_links if link.segment is not None]

    def mark_unsubscribed(self, reason: str | None = None) -> None:
        self.status = "unsubscribed"
        self.unsubscribed_at = utc_now()
        if reason is not None:
            cleaned = reason.strip()
            self.unsubscribe_reason = cleaned[:255] if cleaned else None

    def mark_subscribed(self) -> None:
        self.status = "subscribed"
        self.consent_granted = True
        if self.subscribed_at is None:
            self.subscribed_at = utc_now()
        self.unsubscribed_at = None

    def __repr__(self) -> str:
        return f"<Subscriber id={self.id} user_id={self.user_id} email={self.email!r} status={self.status!r}>"


class Segment(TimestampMixin, db.Model):
    """Named subscriber grouping owned by a workspace user."""

    __tablename__ = "segments"
    __table_args__ = (
        db.UniqueConstraint("user_id", "name", name="uq_segments_user_name"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    user_id = db.Column(
        PKType,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(500), nullable=True)
    is_sample_data = db.Column(db.Boolean, nullable=False, default=False)

    owner = db.relationship("User", back_populates="segments")
    subscriber_links = db.relationship(
        "SubscriberSegment",
        back_populates="segment",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Segment id={self.id} user_id={self.user_id} name={self.name!r}>"


class SubscriberSegment(db.Model):
    """Many-to-many join between subscribers and segments."""

    __tablename__ = "subscriber_segments"
    __table_args__ = (
        db.UniqueConstraint("subscriber_id", "segment_id", name="uq_sub_seg"),
        db.Index("ix_sub_seg_segment", "segment_id"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    subscriber_id = db.Column(
        PKType,
        db.ForeignKey("subscribers.id", ondelete="CASCADE"),
        nullable=False,
    )
    segment_id = db.Column(
        PKType,
        db.ForeignKey("segments.id", ondelete="CASCADE"),
        nullable=False,
    )
    added_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    subscriber = db.relationship("Subscriber", back_populates="segment_links")
    segment = db.relationship("Segment", back_populates="subscriber_links")

    def __repr__(self) -> str:
        return f"<SubscriberSegment subscriber_id={self.subscriber_id} segment_id={self.segment_id}>"
