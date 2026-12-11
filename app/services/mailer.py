import html
from typing import Callable

from flask import current_app, has_request_context, url_for
from flask_mail import Message

from app.extensions import db, mail
from app.models.base import utc_now
from app.models.campaign import Campaign, CampaignRecipient
from app.models.subscriber import Subscriber, SubscriberSegment
from app.models.user import User, UserSettings
from app.services.sanitizer import (
    build_sample_preview_context,
    render_safe_placeholders,
)


def build_external_url(path: str) -> str:
    """Build an absolute application URL using the normalized APP_BASE_URL configuration."""
    base_url = (current_app.config.get("APP_BASE_URL") or "http://localhost:5000").strip().rstrip("/")
    clean_path = path if path.startswith("/") else f"/{path}"
    return f"{base_url}{clean_path}"


def build_external_unsubscribe_url(token: str) -> str:
    """Build unsubscribe link using APP_BASE_URL across HTTP request and CLI scheduler contexts."""
    path = (
        url_for("public_unsubscribe", token=token, _external=False)
        if has_request_context()
        else f"/unsubscribe/{token}"
    )
    return build_external_url(path)


def resolve_audience_preview(
    user_id: int, audience_type: str, segment_id: int | None
) -> tuple[list[Subscriber], list[Subscriber]]:
    """Return (eligible_subscribers, suppressed_subscribers) for the selected audience."""
    if audience_type == "segment":
        if not segment_id:
            return [], []
        contacts = (
            Subscriber.query.join(
                SubscriberSegment, SubscriberSegment.subscriber_id == Subscriber.id
            )
            .filter(
                Subscriber.user_id == user_id,
                SubscriberSegment.segment_id == segment_id,
            )
            .order_by(Subscriber.email.asc())
            .all()
        )
    else:
        contacts = (
            Subscriber.query.filter(Subscriber.user_id == user_id)
            .order_by(Subscriber.email.asc())
            .all()
        )

    eligible = [c for c in contacts if c.is_eligible_for_send]
    suppressed = [c for c in contacts if not c.is_eligible_for_send]
    return eligible, suppressed


def build_subscriber_context(
    subscriber: Subscriber,
    user_settings: UserSettings | None,
    owner: User,
    unsubscribe_url: str,
) -> dict[str, str]:
    """Assemble safe template placeholder context for a single subscriber."""
    sender_name = (
        user_settings.sender_name
        if user_settings and user_settings.sender_name
        else owner.display_name
    )
    company_name = (
        user_settings.company_name
        if user_settings and user_settings.company_name
        else sender_name
    )
    physical_address = (
        user_settings.physical_address
        if user_settings and user_settings.physical_address
        else "Physical mailing address not configured — update Settings before production sending"
    )
    return {
        "first_name": subscriber.first_name or "there",
        "last_name": subscriber.last_name or "",
        "full_name": subscriber.full_name or subscriber.email,
        "email": subscriber.email,
        "company": subscriber.company or "",
        "unsubscribe_url": unsubscribe_url,
        "sender_name": sender_name,
        "company_name": company_name,
        "physical_address": physical_address,
    }


def append_compliance_footer(
    html_body: str,
    text_body: str,
    *,
    sender_name: str,
    company_name: str | None,
    physical_address: str | None,
    unsubscribe_url: str,
) -> tuple[str, str]:
    """Append mandatory sender identity, mailing address, and unsubscribe link to both parts."""
    escaped_sender = html.escape(sender_name or "Sendline Sender")
    escaped_company = html.escape(company_name) if company_name else ""
    escaped_address = html.escape(
        physical_address
        or "Mailing address not configured (set in Workspace Settings before live sends)"
    )
    escaped_unsub = html.escape(unsubscribe_url, quote=True)

    org_line = f"{escaped_sender} ({escaped_company})" if escaped_company else escaped_sender
    html_footer = (
        '<div style="margin-top:28px;padding:16px 20px;border-top:1px solid #e2e5e9;'
        'font-family:Arial,sans-serif;font-size:12px;line-height:1.6;color:#64748b;text-align:center;">'
        f"<div>Sent by {org_line} · {escaped_address}</div>"
        f'<div style="margin-top:6px;"><a href="{escaped_unsub}" style="color:#475569;text-decoration:underline;">Unsubscribe from future emails</a></div>'
        "</div>"
    )

    text_org = f"{sender_name} ({company_name})" if company_name else sender_name
    text_addr = (
        physical_address
        or "Mailing address not configured (set in Workspace Settings before live sends)"
    )
    text_footer = (
        f"\n\n---\nSent by {text_org} | {text_addr}\n"
        f"Unsubscribe: {unsubscribe_url}"
    )

    return f"{html_body}\n{html_footer}", f"{text_body}{text_footer}"


def _format_sender(sender_name: str | None) -> str | tuple[str, str]:
    default_addr = current_app.config.get("MAIL_DEFAULT_SENDER", "noreply@example.com")
    if sender_name and sender_name.strip():
        return (sender_name.strip(), default_addr)
    return default_addr


def send_campaign_test_email(campaign: Campaign, target_email: str, owner: User) -> None:
    """Send a single non-production test preview email via Flask-Mail."""
    user_settings = owner.settings
    context = build_sample_preview_context(user_settings, owner)
    sender_name = campaign.sender_name or context["sender_name"]
    reply_to = campaign.reply_to or (user_settings.reply_to_email if user_settings else owner.email)

    subject = render_safe_placeholders(campaign.subject, context, escape_html=False)
    html_body = render_safe_placeholders(campaign.html_body, context, escape_html=True)
    text_body = render_safe_placeholders(campaign.text_body, context, escape_html=False)
    html_full, text_full = append_compliance_footer(
        html_body,
        text_body,
        sender_name=sender_name,
        company_name=user_settings.company_name if user_settings else None,
        physical_address=user_settings.physical_address if user_settings else None,
        unsubscribe_url=build_external_unsubscribe_url("sample-preview-token"),
    )

    msg = Message(
        subject=f"[TEST PREVIEW] {subject}",
        sender=_format_sender(sender_name),
        recipients=[target_email.strip().lower()],
        reply_to=reply_to,
        body=text_full,
        html=html_full,
    )
    mail.send(msg)


def execute_campaign_send(
    campaign: Campaign,
    *,
    body_transformer: Callable[[str, Campaign, CampaignRecipient], str] | None = None,
) -> Campaign:
    """Deliver a campaign safely to eligible opted-in subscribers with duplicate-send guards."""
    if campaign.status in {"sent", "cancelled", "sending"}:
        raise ValueError(f"Campaign in status '{campaign.status}' cannot be sent.")

    owner = db.session.get(User, campaign.user_id)
    if owner is None:
        raise ValueError("Campaign owner account no longer exists.")

    user_settings = owner.settings
    test_mode = True if user_settings is None else bool(user_settings.test_mode_enabled)
    test_inbox = (
        (user_settings.test_recipient_email if user_settings else None) or owner.email
    )

    campaign.status = "sending"
    campaign.send_mode = "test" if test_mode else "live"
    if campaign.sent_at is None:
        campaign.sent_at = utc_now()
    db.session.flush()

    eligible, suppressed = resolve_audience_preview(
        campaign.user_id, campaign.audience_type, campaign.segment_id
    )
    existing_by_sub_id = {
        rec.subscriber_id: rec
        for rec in CampaignRecipient.query.filter_by(campaign_id=campaign.id).all()
    }

    # Record suppressed/ineligible audience rows so reports remain transparent
    for sub in suppressed:
        rec = existing_by_sub_id.get(sub.id)
        if rec is None:
            rec = CampaignRecipient(
                campaign_id=campaign.id,
                subscriber_id=sub.id,
                recipient_email=sub.email,
                status=(
                    "skipped_unsubscribed"
                    if sub.status == "unsubscribed"
                    else "skipped_ineligible"
                ),
            )
            db.session.add(rec)
            existing_by_sub_id[sub.id] = rec
        elif rec.status in {"pending", "failed"}:
            rec.status = (
                "skipped_unsubscribed"
                if sub.status == "unsubscribed"
                else "skipped_ineligible"
            )

    sender_name = campaign.sender_name or (
        user_settings.sender_name if user_settings else owner.display_name
    )
    reply_to = campaign.reply_to or (
        user_settings.reply_to_email if user_settings else owner.email
    )
    company_name = user_settings.company_name if user_settings else None
    physical_address = user_settings.physical_address if user_settings else None

    for sub in eligible:
        rec = existing_by_sub_id.get(sub.id)
        if rec is not None and rec.status == "sent":
            # Prevent duplicate sends to already delivered recipients
            continue

        if rec is None:
            rec = CampaignRecipient(
                campaign_id=campaign.id,
                subscriber_id=sub.id,
                recipient_email=sub.email,
                status="sending",
            )
            db.session.add(rec)
            db.session.flush()
            existing_by_sub_id[sub.id] = rec
        else:
            rec.status = "sending"
            rec.error_code = None
            rec.error_message = None

        rec.attempts += 1
        unsub_url = build_external_unsubscribe_url(sub.unsubscribe_token)
        context = build_subscriber_context(sub, user_settings, owner, unsub_url)

        rendered_subject = render_safe_placeholders(
            campaign.subject, context, escape_html=False
        )
        if test_mode:
            rendered_subject = f"[TEST -> {sub.email}] {rendered_subject}"
            target_recipient = test_inbox
        else:
            target_recipient = sub.email

        html_body = render_safe_placeholders(campaign.html_body, context, escape_html=True)
        text_body = render_safe_placeholders(campaign.text_body, context, escape_html=False)
        html_full, text_full = append_compliance_footer(
            html_body,
            text_body,
            sender_name=sender_name,
            company_name=company_name,
            physical_address=physical_address,
            unsubscribe_url=unsub_url,
        )

        if body_transformer is not None:
            html_full = body_transformer(html_full, campaign, rec)
        else:
            from app.services.tracking import apply_campaign_tracking

            html_full = apply_campaign_tracking(html_full, campaign, rec)

        try:
            msg = Message(
                subject=rendered_subject,
                sender=_format_sender(sender_name),
                recipients=[target_recipient],
                reply_to=reply_to,
                body=text_full,
                html=html_full,
                extra_headers={"List-Unsubscribe": f"<{unsub_url}>"},
            )
            mail.send(msg)
            rec.status = "sent"
            rec.delivered_to_email = target_recipient
            rec.provider_message_id = getattr(msg, "msgId", None)
            rec.sent_at = utc_now()
        except Exception as exc:  # noqa: BLE001
            rec.status = "failed"
            rec.delivered_to_email = target_recipient
            rec.error_code = type(exc).__name__[:64]
            rec.error_message = str(exc)[:1000]

    db.session.flush()

    all_recipients = CampaignRecipient.query.filter_by(campaign_id=campaign.id).all()
    campaign.total_recipients = len(all_recipients)
    campaign.sent_count = sum(1 for r in all_recipients if r.status == "sent")
    campaign.failed_count = sum(1 for r in all_recipients if r.status == "failed")
    campaign.skipped_count = sum(
        1 for r in all_recipients if r.status in {"skipped_unsubscribed", "skipped_ineligible"}
    )
    campaign.completed_at = utc_now()
    campaign.status = (
        "failed" if campaign.sent_count == 0 and campaign.failed_count > 0 else "sent"
    )

    db.session.commit()
    return campaign
