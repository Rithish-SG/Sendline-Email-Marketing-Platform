from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app.campaigns import campaigns_bp
from app.campaigns.forms import (
    CampaignConfirmSendForm,
    CampaignForm,
    CampaignScheduleForm,
    CampaignTestSendForm,
)
from app.extensions import db
from app.models.base import utc_now
from app.models.campaign import Campaign, CampaignRecipient, SchedulerRun
from app.models.subscriber import Segment
from app.models.template import EmailTemplate
from app.services.mailer import (
    append_compliance_footer,
    execute_campaign_send,
    resolve_audience_preview,
    send_campaign_test_email,
)
from app.services.sanitizer import (
    build_sample_preview_context,
    html_to_plain_text,
    render_safe_placeholders,
    sanitize_email_html,
)
from app.services.scheduler import run_due_jobs


def _populate_campaign_choices(form: CampaignForm) -> tuple[list[EmailTemplate], list[Segment]]:
    templates = (
        EmailTemplate.query.filter_by(user_id=current_user.id)
        .order_by(EmailTemplate.name.asc())
        .all()
    )
    segments = (
        Segment.query.filter_by(user_id=current_user.id)
        .order_by(Segment.name.asc())
        .all()
    )
    form.template_id.choices = [(0, "— Compose from scratch —")] + [
        (tpl.id, f"{tpl.name} ({tpl.category})") for tpl in templates
    ]
    form.segment_id.choices = [(0, "— Select a segment —")] + [
        (seg.id, seg.name) for seg in segments
    ]
    return templates, segments


def _build_campaign_preview_doc(campaign: Campaign) -> str:
    user_settings = current_user.settings
    context = build_sample_preview_context(user_settings, current_user)
    sender_name = campaign.sender_name or context["sender_name"]
    rendered_html = render_safe_placeholders(campaign.html_body, context, escape_html=True)
    rendered_html, _ = append_compliance_footer(
        rendered_html,
        "",
        sender_name=sender_name,
        company_name=user_settings.company_name if user_settings else None,
        physical_address=user_settings.physical_address if user_settings else None,
        unsubscribe_url="#unsubscribe-preview",
    )
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<style>body{margin:0;padding:12px;background:#ffffff;color:#0f172a;font-family:Arial,sans-serif;}</style>"
        f"</head><body>{rendered_html}</body></html>"
    )


@campaigns_bp.route("/", methods=["GET"])
@login_required
def index():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "all").strip().lower()
    page = request.args.get("page", 1, type=int)

    query = Campaign.query.filter_by(user_id=current_user.id)
    if q:
        like_term = f"%{q}%"
        query = query.filter(
            or_(Campaign.name.ilike(like_term), Campaign.subject.ilike(like_term))
        )
    if status in {"draft", "scheduled", "sending", "sent", "paused", "cancelled", "failed"}:
        query = query.filter(Campaign.status == status)

    pagination = query.order_by(Campaign.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )

    raw_counts = (
        db.session.query(Campaign.status, func.count(Campaign.id))
        .filter(Campaign.user_id == current_user.id)
        .group_by(Campaign.status)
        .all()
    )
    counts_map = {k: int(v) for k, v in raw_counts}
    counts = {
        "total": sum(counts_map.values()),
        "draft": counts_map.get("draft", 0),
        "scheduled": counts_map.get("scheduled", 0),
        "sent": counts_map.get("sent", 0),
    }

    last_run = (
        SchedulerRun.query.filter(
            or_(SchedulerRun.user_id == current_user.id, SchedulerRun.user_id.is_(None))
        )
        .order_by(SchedulerRun.started_at.desc())
        .first()
    )

    return render_template(
        "campaigns/index.html",
        pagination=pagination,
        campaigns=pagination.items,
        counts=counts,
        last_run=last_run,
        q=q,
        status=status,
    )


@campaigns_bp.route("/template-payload/<int:template_id>", methods=["GET"])
@login_required
def template_payload(template_id: int):
    tpl = EmailTemplate.query.filter_by(
        id=template_id, user_id=current_user.id
    ).first_or_404()
    return jsonify(
        {
            "subject": tpl.subject,
            "preheader": tpl.preheader or "",
            "html_body": tpl.html_body,
            "text_body": tpl.text_body,
        }
    )


@campaigns_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    form = CampaignForm()
    templates, segments = _populate_campaign_choices(form)

    if request.method == "GET":
        preselect_tpl_id = request.args.get("template_id", type=int)
        if preselect_tpl_id:
            tpl = EmailTemplate.query.filter_by(
                id=preselect_tpl_id, user_id=current_user.id
            ).first()
            if tpl is not None:
                form.template_id.data = tpl.id
                form.subject.data = tpl.subject
                form.preheader.data = tpl.preheader
                form.html_body.data = tpl.html_body
                form.text_body.data = tpl.text_body
        if current_user.settings:
            form.sender_name.data = current_user.settings.sender_name
            form.reply_to.data = current_user.settings.reply_to_email

    if form.validate_on_submit():
        tpl_id = form.template_id.data or None
        if tpl_id and not any(t.id == tpl_id for t in templates):
            flash("Selected template was not found.", "danger")
            return redirect(url_for("campaigns.create"))

        seg_id = form.segment_id.data if form.audience_type.data == "segment" else None
        if form.audience_type.data == "segment" and not any(s.id == seg_id for s in segments):
            form.segment_id.errors.append("Selected segment was not found.")
        else:
            clean_html = sanitize_email_html(form.html_body.data)
            plain = (form.text_body.data or "").strip() or html_to_plain_text(clean_html)
            campaign = Campaign(
                user_id=current_user.id,
                template_id=tpl_id,
                segment_id=seg_id,
                audience_type=form.audience_type.data,
                name=form.name.data.strip(),
                subject=form.subject.data.strip(),
                preheader=(form.preheader.data or "").strip() or None,
                sender_name=(form.sender_name.data or "").strip() or None,
                reply_to=(form.reply_to.data or "").strip().lower() or None,
                html_body=clean_html,
                text_body=plain,
                status="draft",
                send_mode=(
                    "test"
                    if (current_user.settings is None or current_user.settings.test_mode_enabled)
                    else "live"
                ),
            )
            db.session.add(campaign)
            db.session.commit()
            flash(f"Campaign '{campaign.name}' saved as draft.", "success")
            return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    return render_template("campaigns/form.html", form=form, campaign=None, is_edit=False)


@campaigns_bp.route("/<int:campaign_id>", methods=["GET"])
@login_required
def detail(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()

    eligible, suppressed = resolve_audience_preview(
        current_user.id, campaign.audience_type, campaign.segment_id
    )
    user_settings = current_user.settings
    default_test_inbox = (
        user_settings.test_recipient_email
        if (user_settings and user_settings.test_recipient_email)
        else current_user.email
    )

    test_form = CampaignTestSendForm(data={"test_email": default_test_inbox})
    confirm_form = CampaignConfirmSendForm()
    schedule_form = CampaignScheduleForm(
        data={"scheduled_at": campaign.scheduled_at} if campaign.scheduled_at else None
    )

    recipients = (
        CampaignRecipient.query.filter_by(campaign_id=campaign.id)
        .order_by(CampaignRecipient.id.asc())
        .limit(100)
        .all()
    )

    preview_srcdoc = _build_campaign_preview_doc(campaign)
    context = build_sample_preview_context(user_settings, current_user)
    preview_text = render_safe_placeholders(campaign.text_body, context, escape_html=False)
    _, preview_text_full = append_compliance_footer(
        "",
        preview_text,
        sender_name=campaign.sender_name or context["sender_name"],
        company_name=user_settings.company_name if user_settings else None,
        physical_address=user_settings.physical_address if user_settings else None,
        unsubscribe_url="#unsubscribe-preview",
    )

    return render_template(
        "campaigns/detail.html",
        campaign=campaign,
        eligible=eligible,
        suppressed=suppressed,
        test_form=test_form,
        confirm_form=confirm_form,
        schedule_form=schedule_form,
        recipients=recipients,
        preview_srcdoc=preview_srcdoc,
        preview_text=preview_text_full,
        user_settings=user_settings,
    )


@campaigns_bp.route("/<int:campaign_id>/edit", methods=["GET", "POST"])
@login_required
def edit(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()

    if not campaign.is_editable:
        flash(f"Campaigns in '{campaign.status}' status cannot be edited.", "warning")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    if request.method == "GET":
        form = CampaignForm(obj=campaign)
        form.template_id.data = campaign.template_id or 0
        form.segment_id.data = campaign.segment_id or 0
    else:
        form = CampaignForm()

    templates, segments = _populate_campaign_choices(form)

    if form.validate_on_submit():
        tpl_id = form.template_id.data or None
        if tpl_id and not any(t.id == tpl_id for t in templates):
            flash("Selected template was not found.", "danger")
            return redirect(url_for("campaigns.edit", campaign_id=campaign.id))

        seg_id = form.segment_id.data if form.audience_type.data == "segment" else None
        if form.audience_type.data == "segment" and not any(s.id == seg_id for s in segments):
            form.segment_id.errors.append("Selected segment was not found.")
        else:
            clean_html = sanitize_email_html(form.html_body.data)
            plain = (form.text_body.data or "").strip() or html_to_plain_text(clean_html)
            campaign.template_id = tpl_id
            campaign.segment_id = seg_id
            campaign.audience_type = form.audience_type.data
            campaign.name = form.name.data.strip()
            campaign.subject = form.subject.data.strip()
            campaign.preheader = (form.preheader.data or "").strip() or None
            campaign.sender_name = (form.sender_name.data or "").strip() or None
            campaign.reply_to = (form.reply_to.data or "").strip().lower() or None
            campaign.html_body = clean_html
            campaign.text_body = plain
            db.session.commit()
            flash(f"Campaign '{campaign.name}' updated.", "success")
            return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    return render_template("campaigns/form.html", form=form, campaign=campaign, is_edit=True)


@campaigns_bp.route("/<int:campaign_id>/test-send", methods=["POST"])
@login_required
def test_send(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()
    form = CampaignTestSendForm()
    if form.validate_on_submit():
        try:
            send_campaign_test_email(campaign, form.test_email.data, current_user)
            flash(f"Test preview email dispatched to {form.test_email.data.strip().lower()}.", "success")
        except Exception as exc:  # noqa: BLE001
            flash(f"Test email failed: {exc}", "danger")
    else:
        for err in form.test_email.errors:
            flash(err, "danger")
    return redirect(url_for("campaigns.detail", campaign_id=campaign.id))


@campaigns_bp.route("/<int:campaign_id>/send", methods=["POST"])
@login_required
def send_now(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()

    if campaign.status in {"sent", "cancelled", "sending"}:
        flash(f"Campaign in '{campaign.status}' status cannot be sent again.", "warning")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    form = CampaignConfirmSendForm()
    if not form.validate_on_submit():
        flash("Explicit confirmation is required before sending a campaign.", "warning")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    eligible, _ = resolve_audience_preview(
        current_user.id, campaign.audience_type, campaign.segment_id
    )
    if not eligible:
        flash("Cannot send: 0 eligible opted-in subscribers in selected audience.", "warning")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    execute_campaign_send(campaign)
    mode_label = "SMTP Test Mode" if campaign.send_mode == "test" else "Live Mode"
    flash(
        f"Campaign processed in {mode_label}: {campaign.sent_count} sent, "
        f"{campaign.failed_count} failed, {campaign.skipped_count} skipped.",
        "success" if campaign.failed_count == 0 else "warning",
    )
    return redirect(url_for("campaigns.detail", campaign_id=campaign.id))


@campaigns_bp.route("/<int:campaign_id>/schedule", methods=["POST"])
@login_required
def schedule(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()

    if campaign.status not in {"draft", "paused"}:
        flash(f"Only draft or paused campaigns can be scheduled (current: {campaign.status}).", "warning")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    form = CampaignScheduleForm()
    if not form.validate_on_submit():
        for err in form.scheduled_at.errors:
            flash(err, "danger")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    scheduled_dt = form.scheduled_at.data
    if scheduled_dt <= utc_now():
        flash("Scheduled time must be in the future (UTC).", "warning")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    eligible, _ = resolve_audience_preview(
        current_user.id, campaign.audience_type, campaign.segment_id
    )
    if not eligible:
        flash("Cannot schedule a campaign with 0 eligible subscribers.", "warning")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))

    campaign.scheduled_at = scheduled_dt
    campaign.status = "scheduled"
    db.session.commit()
    flash(f"Campaign scheduled for {scheduled_dt.strftime('%Y-%m-%d %H:%M UTC')}.", "success")
    return redirect(url_for("campaigns.detail", campaign_id=campaign.id))


@campaigns_bp.route("/<int:campaign_id>/pause", methods=["POST"])
@login_required
def pause(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()
    if campaign.status != "scheduled":
        flash("Only scheduled campaigns can be paused.", "warning")
    else:
        campaign.status = "paused"
        db.session.commit()
        flash("Scheduled campaign paused.", "info")
    return redirect(url_for("campaigns.detail", campaign_id=campaign.id))


@campaigns_bp.route("/<int:campaign_id>/resume", methods=["POST"])
@login_required
def resume_draft(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()
    if campaign.status != "paused":
        flash("Only paused campaigns can be returned to draft.", "warning")
    else:
        campaign.status = "draft"
        campaign.scheduled_at = None
        db.session.commit()
        flash("Campaign moved back to draft.", "info")
    return redirect(url_for("campaigns.detail", campaign_id=campaign.id))


@campaigns_bp.route("/<int:campaign_id>/cancel", methods=["POST"])
@login_required
def cancel(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()
    if campaign.status not in {"draft", "scheduled", "paused"}:
        flash("Only draft, scheduled, or paused campaigns can be cancelled.", "warning")
    else:
        campaign.status = "cancelled"
        db.session.commit()
        flash("Campaign cancelled.", "info")
    return redirect(url_for("campaigns.detail", campaign_id=campaign.id))


@campaigns_bp.route("/<int:campaign_id>/delete", methods=["POST"])
@login_required
def delete(campaign_id: int):
    campaign = Campaign.query.filter_by(
        id=campaign_id, user_id=current_user.id
    ).first_or_404()
    if campaign.status == "sending":
        flash("Cannot delete a campaign while delivery is in progress.", "danger")
        return redirect(url_for("campaigns.detail", campaign_id=campaign.id))
    name = campaign.name
    db.session.delete(campaign)
    db.session.commit()
    flash(f"Deleted campaign '{name}'.", "info")
    return redirect(url_for("campaigns.index"))


@campaigns_bp.route("/run-scheduler", methods=["POST"])
@login_required
def trigger_scheduler():
    run = run_due_jobs(trigger_source="manual_ui", user_id=current_user.id)
    flash(
        f"Scheduler run #{run.id} completed: {run.campaigns_processed} campaign(s) processed, "
        f"{run.errors_count} error(s). {run.notes or ''}",
        "success" if run.errors_count == 0 else "warning",
    )
    return redirect(url_for("campaigns.index"))
