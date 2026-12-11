from datetime import timedelta

from flask_mail import Message

from app.extensions import db, mail
from app.models.automation import (
    AutomationSequence,
    SequenceEmail,
    SequenceEnrollment,
    SequenceExecutionLog,
)
from app.models.base import utc_now
from app.models.subscriber import Subscriber
from app.models.user import User
from app.services.mailer import (
    _format_sender,
    append_compliance_footer,
    build_external_unsubscribe_url,
    build_subscriber_context,
)
from app.services.sanitizer import render_safe_placeholders


def compute_delay_delta(delay_value: int, delay_unit: str) -> timedelta:
    """Convert step delay value and unit into a timedelta."""
    val = max(0, int(delay_value or 0))
    if delay_unit == "minutes":
        return timedelta(minutes=val)
    if delay_unit == "hours":
        return timedelta(hours=val)
    return timedelta(days=val)


def enroll_subscriber_in_sequence(
    sequence: AutomationSequence,
    subscriber: Subscriber,
    *,
    commit: bool = True,
) -> SequenceEnrollment | None:
    """Enroll an eligible subscriber in an active sequence if not already enrolled."""
    if sequence.status != "active":
        return None
    if not subscriber.is_eligible_for_send:
        return None

    first_step = (
        SequenceEmail.query.filter_by(sequence_id=sequence.id, is_active=True)
        .order_by(SequenceEmail.step_order.asc())
        .first()
    )
    if first_step is None:
        return None

    existing = SequenceEnrollment.query.filter_by(
        sequence_id=sequence.id, subscriber_id=subscriber.id
    ).first()
    if existing is not None:
        return None

    enrollment = SequenceEnrollment(
        sequence_id=sequence.id,
        subscriber_id=subscriber.id,
        current_step_order=0,
        status="active",
        next_run_at=utc_now() + compute_delay_delta(first_step.delay_value, first_step.delay_unit),
    )
    db.session.add(enrollment)
    if commit:
        db.session.commit()
    return enrollment


def trigger_subscriber_added_sequences(user_id: int, subscriber: Subscriber) -> int:
    """Auto-enroll a newly added subscriber into matching active sequences."""
    sequences = AutomationSequence.query.filter_by(
        user_id=user_id, trigger_type="subscriber_added", status="active"
    ).all()
    count = 0
    for seq in sequences:
        if enroll_subscriber_in_sequence(seq, subscriber, commit=False) is not None:
            count += 1
    if count:
        db.session.commit()
    return count


def trigger_segment_joined_sequences(
    user_id: int, segment_id: int, subscriber: Subscriber
) -> int:
    """Auto-enroll a subscriber added to a segment into matching active sequences."""
    sequences = AutomationSequence.query.filter_by(
        user_id=user_id,
        trigger_type="segment_joined",
        trigger_segment_id=segment_id,
        status="active",
    ).all()
    count = 0
    for seq in sequences:
        if enroll_subscriber_in_sequence(seq, subscriber, commit=False) is not None:
            count += 1
    if count:
        db.session.commit()
    return count


def process_due_sequence_enrollments(user_id: int | None = None) -> tuple[int, int]:
    """Execute all due active sequence steps; returns (steps_processed, errors_count)."""
    now = utc_now()
    query = (
        SequenceEnrollment.query.join(
            AutomationSequence, AutomationSequence.id == SequenceEnrollment.sequence_id
        )
        .filter(
            SequenceEnrollment.status == "active",
            AutomationSequence.status == "active",
            SequenceEnrollment.next_run_at.isnot(None),
            SequenceEnrollment.next_run_at <= now,
        )
    )
    if user_id is not None:
        query = query.filter(AutomationSequence.user_id == user_id)

    due_ids = [
        row[0]
        for row in query.with_entities(SequenceEnrollment.id)
        .order_by(SequenceEnrollment.next_run_at.asc())
        .all()
    ]

    processed = 0
    errors = 0

    for enroll_id in due_ids:
        enrollment = db.session.get(SequenceEnrollment, enroll_id)
        if enrollment is None or enrollment.status != "active":
            continue

        sequence = db.session.get(AutomationSequence, enrollment.sequence_id)
        subscriber = db.session.get(Subscriber, enrollment.subscriber_id)
        owner = db.session.get(User, sequence.user_id) if sequence else None
        if sequence is None or subscriber is None or owner is None:
            continue

        next_step = (
            SequenceEmail.query.filter(
                SequenceEmail.sequence_id == sequence.id,
                SequenceEmail.is_active.is_(True),
                SequenceEmail.step_order > enrollment.current_step_order,
            )
            .order_by(SequenceEmail.step_order.asc())
            .first()
        )
        if next_step is None:
            enrollment.status = "completed"
            enrollment.completed_at = utc_now()
            enrollment.next_run_at = None
            db.session.commit()
            continue

        # Re-verify subscriber opt-in eligibility at send time
        if not subscriber.is_eligible_for_send:
            is_unsub = subscriber.status == "unsubscribed"
            enrollment.status = "exited_unsubscribed" if is_unsub else "paused"
            enrollment.next_run_at = None
            db.session.add(
                SequenceExecutionLog(
                    enrollment_id=enrollment.id,
                    sequence_email_id=next_step.id,
                    status="skipped_unsubscribed" if is_unsub else "skipped_inactive",
                )
            )
            db.session.commit()
            continue

        user_settings = owner.settings
        test_mode = True if user_settings is None else bool(user_settings.test_mode_enabled)
        test_inbox = (
            (user_settings.test_recipient_email if user_settings else None) or owner.email
        )
        target_recipient = test_inbox if test_mode else subscriber.email

        unsub_url = build_external_unsubscribe_url(subscriber.unsubscribe_token)
        context = build_subscriber_context(subscriber, user_settings, owner, unsub_url)
        rendered_subject = render_safe_placeholders(
            next_step.subject, context, escape_html=False
        )
        if test_mode:
            rendered_subject = f"[TEST -> {subscriber.email}] [Automation] {rendered_subject}"

        html_body = render_safe_placeholders(next_step.html_body, context, escape_html=True)
        text_body = render_safe_placeholders(next_step.text_body, context, escape_html=False)
        sender_name = user_settings.sender_name if user_settings else owner.display_name
        reply_to = user_settings.reply_to_email if user_settings else owner.email

        html_full, text_full = append_compliance_footer(
            html_body,
            text_body,
            sender_name=sender_name,
            company_name=user_settings.company_name if user_settings else None,
            physical_address=user_settings.physical_address if user_settings else None,
            unsubscribe_url=unsub_url,
        )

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
            db.session.add(
                SequenceExecutionLog(
                    enrollment_id=enrollment.id,
                    sequence_email_id=next_step.id,
                    status="sent",
                    delivered_to_email=target_recipient,
                )
            )
            enrollment.current_step_order = next_step.step_order
            enrollment.last_error = None
            processed += 1

            subsequent = (
                SequenceEmail.query.filter(
                    SequenceEmail.sequence_id == sequence.id,
                    SequenceEmail.is_active.is_(True),
                    SequenceEmail.step_order > next_step.step_order,
                )
                .order_by(SequenceEmail.step_order.asc())
                .first()
            )
            if subsequent is None:
                enrollment.status = "completed"
                enrollment.completed_at = utc_now()
                enrollment.next_run_at = None
            else:
                enrollment.next_run_at = utc_now() + compute_delay_delta(
                    subsequent.delay_value, subsequent.delay_unit
                )
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            errors += 1
            err_msg = str(exc)[:1000]
            enrollment.status = "failed"
            enrollment.last_error = err_msg
            enrollment.next_run_at = None
            db.session.add(
                SequenceExecutionLog(
                    enrollment_id=enrollment.id,
                    sequence_email_id=next_step.id,
                    status="failed",
                    delivered_to_email=target_recipient,
                    error_message=err_msg,
                )
            )
            db.session.commit()

    return processed, errors
