import secrets

from sqlalchemy.dialects import mysql

from app.extensions import db
from app.models.base import PKType, TimestampMixin, utc_now

RichTextType = db.Text().with_variant(mysql.MEDIUMTEXT(), "mysql")


def _generate_tracking_token() -> str:
    return secrets.token_urlsafe(32)


class Campaign(TimestampMixin, db.Model):
    """Email campaign definition, audience target, lifecycle status, and aggregate metrics."""

    __tablename__ = "campaigns"
    __table_args__ = (
        db.Index("ix_campaigns_user_status", "user_id", "status"),
        db.Index("ix_campaigns_scheduled", "status", "scheduled_at"),
        db.Index("ix_campaigns_created", "user_id", "created_at"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    user_id = db.Column(
        PKType,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    template_id = db.Column(
        PKType,
        db.ForeignKey("email_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    segment_id = db.Column(
        PKType,
        db.ForeignKey("segments.id", ondelete="SET NULL"),
        nullable=True,
    )
    audience_type = db.Column(
        db.Enum("all_subscribed", "segment", name="campaign_audience_type"),
        nullable=False,
        default="segment",
    )
    name = db.Column(db.String(180), nullable=False)
    subject = db.Column(db.String(255), nullable=False)
    preheader = db.Column(db.String(255), nullable=True)
    sender_name = db.Column(db.String(120), nullable=True)
    reply_to = db.Column(db.String(255), nullable=True)
    html_body = db.Column(RichTextType, nullable=False)
    text_body = db.Column(RichTextType, nullable=False)
    status = db.Column(
        db.Enum(
            "draft",
            "scheduled",
            "sending",
            "sent",
            "paused",
            "cancelled",
            "failed",
            name="campaign_status",
        ),
        nullable=False,
        default="draft",
    )
    send_mode = db.Column(
        db.Enum("test", "live", name="campaign_send_mode"),
        nullable=False,
        default="test",
    )
    scheduled_at = db.Column(db.DateTime, nullable=True)
    sent_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)

    total_recipients = db.Column(db.Integer, nullable=False, default=0)
    sent_count = db.Column(db.Integer, nullable=False, default=0)
    failed_count = db.Column(db.Integer, nullable=False, default=0)
    skipped_count = db.Column(db.Integer, nullable=False, default=0)
    unique_opens = db.Column(db.Integer, nullable=False, default=0)
    total_opens = db.Column(db.Integer, nullable=False, default=0)
    unique_clicks = db.Column(db.Integer, nullable=False, default=0)
    total_clicks = db.Column(db.Integer, nullable=False, default=0)
    is_sample_data = db.Column(db.Boolean, nullable=False, default=False)

    owner = db.relationship("User", back_populates="campaigns")
    template = db.relationship("EmailTemplate")
    segment = db.relationship("Segment")
    recipients = db.relationship(
        "CampaignRecipient",
        back_populates="campaign",
        cascade="all, delete-orphan",
    )
    tracked_links = db.relationship(
        "CampaignTrackedLink",
        back_populates="campaign",
        cascade="all, delete-orphan",
    )

    @property
    def is_editable(self) -> bool:
        return self.status in {"draft", "paused", "scheduled"}

    @property
    def estimated_open_rate(self) -> float | None:
        if not self.sent_count:
            return None
        return round((self.unique_opens / self.sent_count) * 100.0, 1)

    @property
    def click_rate(self) -> float | None:
        if not self.sent_count:
            return None
        return round((self.unique_clicks / self.sent_count) * 100.0, 1)

    def __repr__(self) -> str:
        return f"<Campaign id={self.id} name={self.name!r} status={self.status!r}>"


class CampaignRecipient(TimestampMixin, db.Model):
    """Per-subscriber campaign delivery state preventing duplicate sends and tracking errors."""

    __tablename__ = "campaign_recipients"
    __table_args__ = (
        db.UniqueConstraint("campaign_id", "subscriber_id", name="uq_campaign_recipient"),
        db.Index("ix_cr_campaign_status", "campaign_id", "status"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    campaign_id = db.Column(
        PKType,
        db.ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    subscriber_id = db.Column(
        PKType,
        db.ForeignKey("subscribers.id", ondelete="CASCADE"),
        nullable=False,
    )
    recipient_email = db.Column(db.String(255), nullable=False)
    delivered_to_email = db.Column(db.String(255), nullable=True)
    tracking_token = db.Column(
        db.String(64),
        nullable=False,
        unique=True,
        default=_generate_tracking_token,
    )
    status = db.Column(
        db.Enum(
            "pending",
            "sending",
            "sent",
            "failed",
            "skipped_unsubscribed",
            "skipped_ineligible",
            name="recipient_delivery_status",
        ),
        nullable=False,
        default="pending",
    )
    provider_message_id = db.Column(db.String(255), nullable=True)
    error_code = db.Column(db.String(64), nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    sent_at = db.Column(db.DateTime, nullable=True)
    first_opened_at = db.Column(db.DateTime, nullable=True)
    first_clicked_at = db.Column(db.DateTime, nullable=True)
    open_count = db.Column(db.Integer, nullable=False, default=0)
    click_count = db.Column(db.Integer, nullable=False, default=0)

    campaign = db.relationship("Campaign", back_populates="recipients")
    subscriber = db.relationship("Subscriber")

    def __repr__(self) -> str:
        return f"<CampaignRecipient campaign_id={self.campaign_id} subscriber_id={self.subscriber_id} status={self.status!r}>"


class SchedulerRun(db.Model):
    """Auditable log of scheduler worker executions (CLI/cron or explicit UI trigger)."""

    __tablename__ = "scheduler_runs"

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    user_id = db.Column(
        PKType,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    trigger_source = db.Column(
        db.Enum("cli_worker", "manual_ui", name="scheduler_trigger_source"),
        nullable=False,
    )
    campaigns_processed = db.Column(db.Integer, nullable=False, default=0)
    sequence_steps_processed = db.Column(db.Integer, nullable=False, default=0)
    errors_count = db.Column(db.Integer, nullable=False, default=0)
    notes = db.Column(db.String(500), nullable=True)
    started_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    finished_at = db.Column(db.DateTime, nullable=True)

    def __repr__(self) -> str:
        return f"<SchedulerRun id={self.id} source={self.trigger_source!r} campaigns={self.campaigns_processed}>"
