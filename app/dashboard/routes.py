from datetime import timedelta

from flask import current_app, jsonify, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app.dashboard import dashboard_bp
from app.extensions import db
from app.models.base import utc_now
from app.models.campaign import Campaign
from app.models.subscriber import Segment, Subscriber
from app.models.template import EmailTemplate


@dashboard_bp.route("/")
@login_required
def overview():
    """Workspace overview grounded in real persisted account state."""
    user_settings = current_user.settings
    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    is_mysql = db_uri.startswith("mysql")

    total_subscribers = (
        db.session.query(func.count(Subscriber.id))
        .filter(Subscriber.user_id == current_user.id)
        .scalar()
        or 0
    )
    active_subscribers = (
        db.session.query(func.count(Subscriber.id))
        .filter(
            Subscriber.user_id == current_user.id,
            Subscriber.status == "subscribed",
            Subscriber.consent_granted.is_(True),
        )
        .scalar()
        or 0
    )
    segment_count = (
        db.session.query(func.count(Segment.id))
        .filter(Segment.user_id == current_user.id)
        .scalar()
        or 0
    )
    template_count = (
        db.session.query(func.count(EmailTemplate.id))
        .filter(EmailTemplate.user_id == current_user.id)
        .scalar()
        or 0
    )

    campaign_counts_raw = (
        db.session.query(Campaign.status, func.count(Campaign.id))
        .filter(Campaign.user_id == current_user.id)
        .group_by(Campaign.status)
        .all()
    )
    camp_map = {k: int(v) for k, v in campaign_counts_raw}
    sent_campaigns = camp_map.get("sent", 0)
    draft_campaigns = camp_map.get("draft", 0)
    scheduled_campaigns = camp_map.get("scheduled", 0)

    delivery_agg = (
        db.session.query(
            func.coalesce(func.sum(Campaign.sent_count), 0),
            func.coalesce(func.sum(Campaign.unique_opens), 0),
            func.coalesce(func.sum(Campaign.unique_clicks), 0),
        )
        .filter(
            Campaign.user_id == current_user.id,
            Campaign.status.in_(["sent", "failed"]),
        )
        .first()
    )

    delivered_emails = int(delivery_agg[0] or 0)
    unique_opens = int(delivery_agg[1] or 0)
    unique_clicks = int(delivery_agg[2] or 0)

    est_open_rate = (
        round((unique_opens / delivered_emails) * 100.0, 1)
        if delivered_emails > 0
        else None
    )
    click_rate = (
        round((unique_clicks / delivered_emails) * 100.0, 1)
        if delivered_emails > 0
        else None
    )

    recent_campaigns = (
        Campaign.query.filter_by(user_id=current_user.id)
        .order_by(Campaign.updated_at.desc())
        .limit(5)
        .all()
    )

    readiness_checks = [
        {
            "label": "Sender identity configured",
            "ready": bool(user_settings and user_settings.sender_name),
            "status_text": user_settings.sender_name if (user_settings and user_settings.sender_name) else "Missing",
            "url": url_for("auth.settings"),
        },
        {
            "label": "Physical mailing address for compliance footer",
            "ready": bool(user_settings and user_settings.has_compliance_address),
            "status_text": "Configured" if (user_settings and user_settings.has_compliance_address) else "Action needed",
            "url": url_for("auth.settings"),
        },
        {
            "label": "SMTP test-mode safety inbox",
            "ready": bool(user_settings and user_settings.test_recipient_email),
            "status_text": user_settings.test_recipient_email if (user_settings and user_settings.test_recipient_email) else "Not set",
            "url": f"{url_for('auth.settings')}#delivery-preferences",
        },
        {
            "label": "Opted-in subscriber list",
            "ready": active_subscribers > 0,
            "status_text": f"{active_subscribers} active ({segment_count} segments)" if active_subscribers > 0 else "No active contacts yet",
            "url": url_for("subscribers.index") if total_subscribers > 0 else url_for("subscribers.create"),
        },
        {
            "label": "Reusable email templates",
            "ready": template_count > 0,
            "status_text": f"{template_count} ready" if template_count > 0 else "None created",
            "url": url_for("email_templates.index"),
        },
        {
            "label": "Primary database engine",
            "ready": is_mysql,
            "status_text": "MySQL 8.x" if is_mysql else "SQLite local fallback",
            "url": f"{url_for('auth.settings')}#environment-diagnostics",
        },
    ]

    return render_template(
        "dashboard/overview.html",
        user_settings=user_settings,
        readiness_checks=readiness_checks,
        total_subscribers=int(total_subscribers),
        active_subscribers=int(active_subscribers),
        segment_count=int(segment_count),
        sent_campaigns=sent_campaigns,
        draft_campaigns=draft_campaigns,
        scheduled_campaigns=scheduled_campaigns,
        delivered_emails=delivered_emails,
        unique_opens=unique_opens,
        unique_clicks=unique_clicks,
        est_open_rate=est_open_rate,
        click_rate=click_rate,
        recent_campaigns=recent_campaigns,
        is_mysql=is_mysql,
    )


@dashboard_bp.route("/api/dashboard/performance", methods=["GET"])
@login_required
def performance_data():
    """Return real per-campaign performance series from DB for Chart.js."""
    range_key = (request.args.get("range") or "30d").strip().lower()
    days_map = {"7d": 7, "30d": 30, "90d": 90}
    days = days_map.get(range_key, 30)
    cutoff = utc_now() - timedelta(days=days)

    campaigns = (
        Campaign.query.filter(
            Campaign.user_id == current_user.id,
            Campaign.status.in_(["sent", "failed"]),
            Campaign.sent_at.isnot(None),
            Campaign.sent_at >= cutoff,
        )
        .order_by(Campaign.sent_at.asc())
        .limit(12)
        .all()
    )

    labels = [
        f"{c.name[:22]} ({c.sent_at.strftime('%m-%d')})" if c.sent_at else c.name[:22]
        for c in campaigns
    ]
    return jsonify(
        {
            "range_days": days,
            "labels": labels,
            "sent": [c.sent_count for c in campaigns],
            "unique_opens": [c.unique_opens for c in campaigns],
            "unique_clicks": [c.unique_clicks for c in campaigns],
        }
    )
