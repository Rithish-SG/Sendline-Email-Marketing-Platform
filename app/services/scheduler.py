from app.extensions import db
from app.models.base import utc_now
from app.models.campaign import Campaign, SchedulerRun
from app.services.automation import process_due_sequence_enrollments
from app.services.mailer import execute_campaign_send


def run_due_jobs(
    *,
    trigger_source: str = "cli_worker",
    user_id: int | None = None,
    body_transformer=None,
) -> SchedulerRun:
    """Execute due scheduled campaigns and due automation sequence steps."""
    started = utc_now()
    campaigns_processed = 0
    errors_count = 0
    notes_parts: list[str] = []

    campaign_query = Campaign.query.filter(
        Campaign.status == "scheduled",
        Campaign.scheduled_at.isnot(None),
        Campaign.scheduled_at <= started,
    )
    if user_id is not None:
        campaign_query = campaign_query.filter(Campaign.user_id == user_id)

    due_ids = [
        row[0]
        for row in campaign_query.with_entities(Campaign.id)
        .order_by(Campaign.scheduled_at.asc())
        .all()
    ]

    for cid in due_ids:
        campaign = db.session.get(Campaign, cid)
        if campaign is None or campaign.status != "scheduled":
            continue
        try:
            execute_campaign_send(campaign, body_transformer=body_transformer)
            campaigns_processed += 1
            if campaign.failed_count:
                errors_count += campaign.failed_count
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            errors_count += 1
            notes_parts.append(f"Campaign {cid}: {type(exc).__name__}")

    seq_steps_processed, seq_errors = process_due_sequence_enrollments(user_id=user_id)
    errors_count += seq_errors

    if notes_parts:
        summary_note = "; ".join(notes_parts)[:500]
    elif campaigns_processed == 0 and seq_steps_processed == 0:
        summary_note = "No due jobs at execution time."
    else:
        summary_note = (
            f"Processed {campaigns_processed} due campaign(s) and "
            f"{seq_steps_processed} sequence step(s)."
        )

    run = SchedulerRun(
        user_id=user_id,
        trigger_source=trigger_source,
        campaigns_processed=campaigns_processed,
        sequence_steps_processed=seq_steps_processed,
        errors_count=errors_count,
        notes=summary_note,
        started_at=started,
        finished_at=utc_now(),
    )
    db.session.add(run)
    db.session.commit()
    return run
