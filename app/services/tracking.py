import html
import re

from flask import current_app, has_request_context, url_for

from app.extensions import db
from app.models.base import utc_now
from app.models.campaign import Campaign, CampaignRecipient
from app.models.tracking import CampaignClick, CampaignOpen, CampaignTrackedLink
from app.services.mailer import build_external_url

# Valid 43-byte 1x1 transparent GIF89a
TRANSPARENT_GIF_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff"
    b"!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01"
    b"\x00\x00\x02\x02D\x01\x00;"
)

_HREF_RE = re.compile(r'href=(["\'])(https?://[^"\']+)\1', re.IGNORECASE)


def build_external_tracking_open_url(tracking_token: str) -> str:
    """Build open-tracking pixel URL using APP_BASE_URL across request and CLI contexts."""
    path = (
        url_for("analytics.track_open", tracking_token=tracking_token, _external=False)
        if has_request_context()
        else f"/t/o/{tracking_token}.gif"
    )
    return build_external_url(path)


def build_external_tracking_click_url(tracking_token: str, link_token: str) -> str:
    """Build tracked-link click URL using APP_BASE_URL across request and CLI contexts."""
    path = (
        url_for(
            "analytics.track_click",
            tracking_token=tracking_token,
            link_token=link_token,
            _external=False,
        )
        if has_request_context()
        else f"/t/c/{tracking_token}/{link_token}"
    )
    return build_external_url(path)


def rewrite_tracked_links(
    html_body: str, campaign: Campaign, recipient: CampaignRecipient
) -> str:
    """Register campaign HTTP(S) links and rewrite them to tracked redirect URLs."""
    if not html_body:
        return html_body

    existing_links = {
        link.original_url: link
        for link in CampaignTrackedLink.query.filter_by(campaign_id=campaign.id).all()
    }

    def _replace_href(match: re.Match[str]) -> str:
        quote_char = match.group(1)
        raw_url = match.group(2)
        clean_url = html.unescape(raw_url).strip()

        # Never proxy or wrap the public unsubscribe URL
        if "/unsubscribe/" in clean_url:
            return match.group(0)
        if len(clean_url) > 2048:
            return match.group(0)

        link = existing_links.get(clean_url)
        if link is None:
            link = CampaignTrackedLink(campaign_id=campaign.id, original_url=clean_url)
            db.session.add(link)
            db.session.flush()
            existing_links[clean_url] = link

        tracked_url = build_external_tracking_click_url(
            recipient.tracking_token, link.link_token
        )
        return f"href={quote_char}{html.escape(tracked_url, quote=True)}{quote_char}"

    return _HREF_RE.sub(_replace_href, html_body)


def inject_open_tracking_pixel(html_body: str, tracking_token: str) -> str:
    """Append a 1x1 transparent tracking pixel to HTML email body."""
    open_url = html.escape(build_external_tracking_open_url(tracking_token), quote=True)
    pixel_tag = (
        f'<img src="{open_url}" alt="" width="1" height="1" '
        'style="display:block;border:0;outline:none;width:1px;height:1px;" />'
    )
    lower = html_body.lower()
    idx = lower.rfind("</body>")
    if idx != -1:
        return f"{html_body[:idx]}{pixel_tag}{html_body[idx:]}"
    return f"{html_body}{pixel_tag}"


def apply_campaign_tracking(
    html_body: str, campaign: Campaign, recipient: CampaignRecipient
) -> str:
    """Instrument campaign HTML with link click tracking and/or open pixel per user settings."""
    owner_settings = campaign.owner.settings if campaign.owner else None
    track_clicks = True if owner_settings is None else bool(owner_settings.track_clicks)
    track_opens = True if owner_settings is None else bool(owner_settings.track_opens)

    updated = html_body
    if track_clicks:
        updated = rewrite_tracked_links(updated, campaign, recipient)
    if track_opens:
        updated = inject_open_tracking_pixel(updated, recipient.tracking_token)
    return updated


def classify_user_agent(user_agent: str | None) -> tuple[str, bool]:
    """Return coarse privacy-preserving client family and proxy suspicion flag."""
    if not user_agent:
        return "Unknown Client", False
    ua = user_agent.lower()
    if "googleimageproxy" in ua or "ggpht.com" in ua:
        return "Gmail Image Proxy", True
    if "yahoo" in ua and "proxy" in ua:
        return "Yahoo Image Proxy", True
    if "apple" in ua or "cfnetwork" in ua:
        return "Apple Mail / Proxy", True
    if "iphone" in ua or "android" in ua or "mobile" in ua:
        return "Mobile Client", False
    if "mozilla" in ua or "chrome" in ua or "firefox" in ua or "safari" in ua or "edg" in ua:
        return "Desktop Browser", False
    return "Email Client", False


def record_open_event(tracking_token: str, user_agent: str | None) -> bool:
    """Persist an estimated open event for a recipient token."""
    recipient = CampaignRecipient.query.filter_by(tracking_token=tracking_token).first()
    if recipient is None:
        return False

    campaign = db.session.get(Campaign, recipient.campaign_id)
    if campaign is None:
        return False

    ua_family, is_proxy = classify_user_agent(user_agent)
    now = utc_now()

    event = CampaignOpen(
        campaign_id=campaign.id,
        campaign_recipient_id=recipient.id,
        subscriber_id=recipient.subscriber_id,
        opened_at=now,
        is_proxy_suspected=is_proxy,
        user_agent_family=ua_family,
    )
    db.session.add(event)

    if recipient.first_opened_at is None:
        recipient.first_opened_at = now
        campaign.unique_opens += 1

    recipient.open_count += 1
    campaign.total_opens += 1
    db.session.commit()
    return True


def record_click_event(tracking_token: str, link_token: str) -> str | None:
    """Persist a tracked link click event and return the verified destination URL."""
    recipient = CampaignRecipient.query.filter_by(tracking_token=tracking_token).first()
    if recipient is None:
        return None

    tracked_link = CampaignTrackedLink.query.filter_by(
        link_token=link_token, campaign_id=recipient.campaign_id
    ).first()
    if tracked_link is None:
        return None

    target_url = tracked_link.original_url.strip()
    if not target_url.lower().startswith(("http://", "https://")):
        return None

    campaign = db.session.get(Campaign, recipient.campaign_id)
    if campaign is None:
        return None

    now = utc_now()
    click = CampaignClick(
        campaign_id=campaign.id,
        campaign_recipient_id=recipient.id,
        subscriber_id=recipient.subscriber_id,
        tracked_link_id=tracked_link.id,
        clicked_at=now,
    )
    db.session.add(click)

    tracked_link.click_count += 1
    if recipient.first_clicked_at is None:
        recipient.first_clicked_at = now
        campaign.unique_clicks += 1

    recipient.click_count += 1
    campaign.total_clicks += 1
    db.session.commit()
    return target_url
