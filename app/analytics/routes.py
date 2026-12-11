import csv
import io

from flask import Response, abort, redirect, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app.analytics import analytics_bp
from app.extensions import db
from app.models.campaign import Campaign, CampaignRecipient
from app.models.tracking import CampaignClick, CampaignOpen, CampaignTrackedLink
from app.services.sanitizer import neutralize_csv_cell
from app.services.tracking import (
    TRANSPARENT_GIF_BYTES,
    record_click_event,
    record_open_event,
)


@analytics_bp.route("/t/o/<tracking_token>.gif", methods=["GET"])
def track_open(tracking_token: str):
    """Public open pixel endpoint returning a 1x1 transparent GIF."""
    record_open_event(tracking_token, request.headers.get("User-Agent"))
    return Response(
        TRANSPARENT_GIF_BYTES,
        mimetype="image/gif",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
        },
    )


@analytics_bp.route("/t/c/<tracking_token>/<link_token>", methods=["GET"])
def track_click(tracking_token: str, link_token: str):
    """Public tracked-link click endpoint redirecting only to pre-registered URLs."""
    target_url = record_click_event(tracking_token, link_token)
    if not target_url:
        abort(404)
    return redirect(target_url, code=302)


@analytics_bp.route("/reports/", methods=["GET"])
@login_required
def index():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "sent_or_failed").strip().lower()
    page = request.args.get("page", 1, type=int)

    query = Campaign.query.filter_by(user_id=current_user.id)
    if q:
        like_term = f"%{q}%"
        query = query.filter(
            or_(Campaign.name.ilike(like_term), Campaign.subject.ilike(like_term))
        )

    if status == "sent":
        query = query.filter(Campaign.status == "sent")
    elif status == "failed":
        query = query.filter(Campaign.status == "failed")
    elif status == "sent_or_failed":
        query = query.filter(Campaign.status.in_(["sent", "failed"]))

    pagination = query.order_by(Campaign.sent_at.desc(), Campaign.updated_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )

    agg = (
        db.session.query(
            func.count(Campaign.id),
            func.coalesce(func.sum(Campaign.sent_count), 0),
            func.coalesce(func.sum(Campaign.failed_count), 0),
            func.coalesce(func.sum(Campaign.unique_opens), 0),
            func.coalesce(func.sum(Campaign.unique_clicks), 0),
        )
        .filter(
            Campaign.user_id == current_user.id,
            Campaign.status.in_(["sent", "failed"]),
        )
        .first()
    )

    total_campaigns = int(agg[0] or 0)
    total_delivered = int(agg[1] or 0)
    total_failed = int(agg[2] or 0)
    total_unique_opens = int(agg[3] or 0)
    total_unique_clicks = int(agg[4] or 0)

    est_open_rate = (
        round((total_unique_opens / total_delivered) * 100.0, 1)
        if total_delivered > 0
        else None
    )
    click_rate = (
        round((total_unique_clicks / total_delivered) * 100.0, 1)
        if total_delivered > 0
        else None
    )

    summary = {
        "total_campaigns": total_campaigns,
        "total_delivered": total_delivered,
        "total_failed": total_failed,
        "total_unique_opens": total_unique_opens,
        "total_unique_clicks": total_unique_clicks,
        "est_open_rate": est_open_rate,
        "click_rate": click_rate,
    }

    return render_template(
        "reports/index.html",
        pagination=pagination,
        campaigns=pagination.items,
        summary=summary,
        q=q,
        status=status,
    )


@analytics_bp.route("/reports/campaigns/<int:campaign_id>", methods=["GET"])
@login_required
def campaign_report(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()

    rec_filter = (request.args.get("filter") or "all").strip().lower()
    page = request.args.get("page", 1, type=int)

    rec_query = CampaignRecipient.query.filter_by(campaign_id=campaign.id)
    if rec_filter == "sent":
        rec_query = rec_query.filter(CampaignRecipient.status == "sent")
    elif rec_filter == "opened":
        rec_query = rec_query.filter(CampaignRecipient.open_count > 0)
    elif rec_filter == "clicked":
        rec_query = rec_query.filter(CampaignRecipient.click_count > 0)
    elif rec_filter == "failed":
        rec_query = rec_query.filter(CampaignRecipient.status == "failed")
    elif rec_filter == "skipped":
        rec_query = rec_query.filter(
            CampaignRecipient.status.in_(["skipped_unsubscribed", "skipped_ineligible"])
        )

    recipients_pagination = rec_query.order_by(CampaignRecipient.id.asc()).paginate(
        page=page, per_page=25, error_out=False
    )

    proxy_opens_count = (
        db.session.query(func.count(CampaignOpen.id))
        .filter(
            CampaignOpen.campaign_id == campaign.id,
            CampaignOpen.is_proxy_suspected.is_(True),
        )
        .scalar()
        or 0
    )

    links = (
        CampaignTrackedLink.query.filter_by(campaign_id=campaign.id)
        .order_by(CampaignTrackedLink.click_count.desc(), CampaignTrackedLink.id.asc())
        .all()
    )
    unique_clickers_rows = (
        db.session.query(
            CampaignClick.tracked_link_id,
            func.count(func.distinct(CampaignClick.campaign_recipient_id)),
        )
        .filter(CampaignClick.campaign_id == campaign.id)
        .group_by(CampaignClick.tracked_link_id)
        .all()
    )
    unique_clickers_map = {lid: int(cnt) for lid, cnt in unique_clickers_rows}

    link_rows = [
        {
            "link": link,
            "unique_clickers": unique_clickers_map.get(link.id, 0),
            "share_pct": (
                round((link.click_count / campaign.total_clicks) * 100.0, 1)
                if campaign.total_clicks > 0
                else 0.0
            ),
        }
        for link in links
    ]

    chart_payload = {
        "labels": ["Delivered", "Est. Unique Opens", "Unique Clicks", "Failed", "Skipped"],
        "values": [
            campaign.sent_count,
            campaign.unique_opens,
            campaign.unique_clicks,
            campaign.failed_count,
            campaign.skipped_count,
        ],
    }

    return render_template(
        "reports/campaign_detail.html",
        campaign=campaign,
        recipients_pagination=recipients_pagination,
        recipients=recipients_pagination.items,
        rec_filter=rec_filter,
        proxy_opens_count=int(proxy_opens_count),
        link_rows=link_rows,
        chart_payload=chart_payload,
    )


@analytics_bp.route("/reports/campaigns/<int:campaign_id>/export.csv", methods=["GET"])
@login_required
def export_campaign_csv(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()

    recipients = (
        CampaignRecipient.query.filter_by(campaign_id=campaign.id)
        .order_by(CampaignRecipient.id.asc())
        .all()
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "campaign_name",
            "send_mode",
            "recipient_email",
            "delivered_to_email",
            "status",
            "sent_at_utc",
            "open_count",
            "first_opened_at_utc",
            "click_count",
            "first_clicked_at_utc",
            "error_code",
            "error_message",
        ]
    )
    for rec in recipients:
        writer.writerow(
            [
                neutralize_csv_cell(campaign.name),
                neutralize_csv_cell(campaign.send_mode),
                neutralize_csv_cell(rec.recipient_email),
                neutralize_csv_cell(rec.delivered_to_email),
                neutralize_csv_cell(rec.status),
                neutralize_csv_cell(rec.sent_at.isoformat() if rec.sent_at else ""),
                neutralize_csv_cell(rec.open_count),
                neutralize_csv_cell(
                    rec.first_opened_at.isoformat() if rec.first_opened_at else ""
                ),
                neutralize_csv_cell(rec.click_count),
                neutralize_csv_cell(
                    rec.first_clicked_at.isoformat() if rec.first_clicked_at else ""
                ),
                neutralize_csv_cell(rec.error_code),
                neutralize_csv_cell(rec.error_message),
            ]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=campaign_{campaign.id}_report.csv"
        },
    )
