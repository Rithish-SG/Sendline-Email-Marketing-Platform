import secrets

from app.extensions import db
from app.models.base import PKType, utc_now


def _generate_link_token() -> str:
    return secrets.token_urlsafe(24)


class CampaignTrackedLink(db.Model):
    """Pre-registered campaign URL allowing safe click tracking without open redirects."""

    __tablename__ = "campaign_tracked_links"
    __table_args__ = (db.Index("ix_ctl_campaign", "campaign_id"),)

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    campaign_id = db.Column(
        PKType,
        db.ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    link_token = db.Column(
        db.String(64),
        nullable=False,
        unique=True,
        default=_generate_link_token,
    )
    original_url = db.Column(db.String(2048), nullable=False)
    click_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    campaign = db.relationship("Campaign", back_populates="tracked_links")
    clicks = db.relationship(
        "CampaignClick",
        back_populates="tracked_link",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<CampaignTrackedLink id={self.id} campaign_id={self.campaign_id} clicks={self.click_count}>"


class CampaignOpen(db.Model):
    """Estimated email open event captured via tracking pixel with minimal metadata."""

    __tablename__ = "campaign_opens"
    __table_args__ = (
        db.Index("ix_opens_campaign_time", "campaign_id", "opened_at"),
        db.Index("ix_opens_recipient", "campaign_recipient_id"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    campaign_id = db.Column(
        PKType,
        db.ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    campaign_recipient_id = db.Column(
        PKType,
        db.ForeignKey("campaign_recipients.id", ondelete="CASCADE"),
        nullable=False,
    )
    subscriber_id = db.Column(
        PKType,
        db.ForeignKey("subscribers.id", ondelete="CASCADE"),
        nullable=False,
    )
    opened_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    is_proxy_suspected = db.Column(db.Boolean, nullable=False, default=False)
    user_agent_family = db.Column(db.String(80), nullable=True)

    recipient = db.relationship("CampaignRecipient")


class CampaignClick(db.Model):
    """Tracked link click event attributed to a specific campaign recipient and link."""

    __tablename__ = "campaign_clicks"
    __table_args__ = (
        db.Index("ix_clicks_campaign_time", "campaign_id", "clicked_at"),
        db.Index("ix_clicks_recipient", "campaign_recipient_id"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    campaign_id = db.Column(
        PKType,
        db.ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    campaign_recipient_id = db.Column(
        PKType,
        db.ForeignKey("campaign_recipients.id", ondelete="CASCADE"),
        nullable=False,
    )
    subscriber_id = db.Column(
        PKType,
        db.ForeignKey("subscribers.id", ondelete="CASCADE"),
        nullable=False,
    )
    tracked_link_id = db.Column(
        PKType,
        db.ForeignKey("campaign_tracked_links.id", ondelete="CASCADE"),
        nullable=False,
    )
    clicked_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    recipient = db.relationship("CampaignRecipient")
    tracked_link = db.relationship("CampaignTrackedLink", back_populates="clicks")
