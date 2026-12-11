from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app.automations import automations_bp
from app.automations.forms import ManualEnrollForm, SequenceForm, SequenceStepForm
from app.extensions import db
from app.models.automation import (
    AutomationSequence,
    SequenceEmail,
    SequenceEnrollment,
    SequenceExecutionLog,
)
from app.models.campaign import SchedulerRun
from app.models.subscriber import Segment, Subscriber
from app.models.template import EmailTemplate
from app.services.automation import enroll_subscriber_in_sequence
from app.services.sanitizer import html_to_plain_text, sanitize_email_html
from app.services.scheduler import run_due_jobs


def _populate_sequence_segments(form: SequenceForm) -> list[Segment]:
    segments = (
        Segment.query.filter_by(user_id=current_user.id)
        .order_by(Segment.name.asc())
        .all()
    )
    form.trigger_segment_id.choices = [(0, "— Select segment —")] + [
        (seg.id, seg.name) for seg in segments
    ]
    return segments


@automations_bp.route("/", methods=["GET"])
@login_required
def index():
    sequences = (
        AutomationSequence.query.filter_by(user_id=current_user.id)
        .order_by(AutomationSequence.updated_at.desc())
        .all()
    )

    seq_ids = [s.id for s in sequences]
    step_counts: dict[int, int] = {}
    active_counts: dict[int, int] = {}
    completed_counts: dict[int, int] = {}

    if seq_ids:
        for seq_id, cnt in (
            db.session.query(SequenceEmail.sequence_id, func.count(SequenceEmail.id))
            .filter(SequenceEmail.sequence_id.in_(seq_ids))
            .group_by(SequenceEmail.sequence_id)
            .all()
        ):
            step_counts[seq_id] = int(cnt)

        for seq_id, status, cnt in (
            db.session.query(
                SequenceEnrollment.sequence_id,
                SequenceEnrollment.status,
                func.count(SequenceEnrollment.id),
            )
            .filter(SequenceEnrollment.sequence_id.in_(seq_ids))
            .group_by(SequenceEnrollment.sequence_id, SequenceEnrollment.status)
            .all()
        ):
            if status == "active":
                active_counts[seq_id] = int(cnt)
            elif status == "completed":
                completed_counts[seq_id] = int(cnt)

    last_run = (
        SchedulerRun.query.filter(
            or_(SchedulerRun.user_id == current_user.id, SchedulerRun.user_id.is_(None))
        )
        .order_by(SchedulerRun.started_at.desc())
        .first()
    )

    return render_template(
        "automations/index.html",
        sequences=sequences,
        step_counts=step_counts,
        active_counts=active_counts,
        completed_counts=completed_counts,
        last_run=last_run,
    )


@automations_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    form = SequenceForm()
    segments = _populate_sequence_segments(form)

    if form.validate_on_submit():
        seg_id = (
            form.trigger_segment_id.data
            if form.trigger_type.data == "segment_joined"
            else None
        )
        if form.trigger_type.data == "segment_joined" and not any(
            s.id == seg_id for s in segments
        ):
            form.trigger_segment_id.errors.append("Selected trigger segment was not found.")
        else:
            seq = AutomationSequence(
                user_id=current_user.id,
                name=form.name.data.strip(),
                description=(form.description.data or "").strip() or None,
                trigger_type=form.trigger_type.data,
                trigger_segment_id=seg_id,
                status="draft",
            )
            db.session.add(seq)
            db.session.commit()
            flash(f"Sequence '{seq.name}' created. Add email steps and activate it when ready.", "success")
            return redirect(url_for("automations.detail", sequence_id=seq.id))

    return render_template("automations/form.html", form=form, sequence=None, is_edit=False)


@automations_bp.route("/<int:sequence_id>", methods=["GET"])
@login_required
def detail(sequence_id: int):
    sequence = AutomationSequence.query.filter_by(
        id=sequence_id, user_id=current_user.id
    ).first_or_404()

    templates = (
        EmailTemplate.query.filter_by(user_id=current_user.id)
        .order_by(EmailTemplate.name.asc())
        .all()
    )
    step_form = SequenceStepForm()
    step_form.template_id.choices = [(0, "— Compose custom step —")] + [
        (tpl.id, f"{tpl.name} ({tpl.category})") for tpl in templates
    ]

    enrolled_sub_ids = db.session.query(SequenceEnrollment.subscriber_id).filter(
        SequenceEnrollment.sequence_id == sequence.id
    )
    available_subs = (
        Subscriber.query.filter(
            Subscriber.user_id == current_user.id,
            Subscriber.status == "subscribed",
            Subscriber.consent_granted.is_(True),
            ~Subscriber.id.in_(enrolled_sub_ids),
        )
        .order_by(Subscriber.email.asc())
        .limit(200)
        .all()
    )
    enroll_form = ManualEnrollForm()
    enroll_form.subscriber_id.choices = [
        (sub.id, f"{sub.email}" + (f" ({sub.full_name})" if sub.full_name else ""))
        for sub in available_subs
    ]

    enrollments = (
        SequenceEnrollment.query.filter_by(sequence_id=sequence.id)
        .order_by(SequenceEnrollment.enrolled_at.desc())
        .limit(100)
        .all()
    )

    logs = (
        SequenceExecutionLog.query.join(
            SequenceEnrollment, SequenceEnrollment.id == SequenceExecutionLog.enrollment_id
        )
        .filter(SequenceEnrollment.sequence_id == sequence.id)
        .order_by(SequenceExecutionLog.executed_at.desc())
        .limit(50)
        .all()
    )

    return render_template(
        "automations/detail.html",
        sequence=sequence,
        step_form=step_form,
        enroll_form=enroll_form,
        available_subs_count=len(available_subs),
        enrollments=enrollments,
        logs=logs,
    )


@automations_bp.route("/<int:sequence_id>/edit", methods=["GET", "POST"])
@login_required
def edit(sequence_id: int):
    sequence = AutomationSequence.query.filter_by(
        id=sequence_id, user_id=current_user.id
    ).first_or_404()

    if request.method == "GET":
        form = SequenceForm(obj=sequence)
        form.trigger_segment_id.data = sequence.trigger_segment_id or 0
    else:
        form = SequenceForm()
    segments = _populate_sequence_segments(form)

    if form.validate_on_submit():
        seg_id = (
            form.trigger_segment_id.data
            if form.trigger_type.data == "segment_joined"
            else None
        )
        if form.trigger_type.data == "segment_joined" and not any(
            s.id == seg_id for s in segments
        ):
            form.trigger_segment_id.errors.append("Selected trigger segment was not found.")
        else:
            sequence.name = form.name.data.strip()
            sequence.description = (form.description.data or "").strip() or None
            sequence.trigger_type = form.trigger_type.data
            sequence.trigger_segment_id = seg_id
            db.session.commit()
            flash(f"Sequence '{sequence.name}' updated.", "success")
            return redirect(url_for("automations.detail", sequence_id=sequence.id))

    return render_template("automations/form.html", form=form, sequence=sequence, is_edit=True)


@automations_bp.route("/<int:sequence_id>/toggle", methods=["POST"])
@login_required
def toggle_status(sequence_id: int):
    sequence = AutomationSequence.query.filter_by(
        id=sequence_id, user_id=current_user.id
    ).first_or_404()

    if sequence.status == "active":
        sequence.status = "paused"
        db.session.commit()
        flash(f"Sequence '{sequence.name}' paused.", "info")
    else:
        active_steps = SequenceEmail.query.filter_by(
            sequence_id=sequence.id, is_active=True
        ).count()
        if active_steps == 0:
            flash("Add at least one email step before activating this sequence.", "warning")
        else:
            sequence.status = "active"
            db.session.commit()
            flash(f"Sequence '{sequence.name}' is now active.", "success")

    return redirect(url_for("automations.detail", sequence_id=sequence.id))


@automations_bp.route("/<int:sequence_id>/steps/add", methods=["POST"])
@login_required
def add_step(sequence_id: int):
    sequence = AutomationSequence.query.filter_by(
        id=sequence_id, user_id=current_user.id
    ).first_or_404()

    templates = EmailTemplate.query.filter_by(user_id=current_user.id).all()
    form = SequenceStepForm()
    form.template_id.choices = [(0, "— Compose custom step —")] + [
        (tpl.id, tpl.name) for tpl in templates
    ]

    if not form.validate_on_submit():
        for field_errors in form.errors.values():
            for err in field_errors:
                flash(err, "danger")
        return redirect(url_for("automations.detail", sequence_id=sequence.id))

    tpl_id = form.template_id.data or None
    if tpl_id and not any(t.id == tpl_id for t in templates):
        tpl_id = None

    max_order = (
        db.session.query(func.coalesce(func.max(SequenceEmail.step_order), 0))
        .filter(SequenceEmail.sequence_id == sequence.id)
        .scalar()
        or 0
    )

    clean_html = sanitize_email_html(form.html_body.data)
    plain = (form.text_body.data or "").strip() or html_to_plain_text(clean_html)

    step = SequenceEmail(
        sequence_id=sequence.id,
        template_id=tpl_id,
        step_order=int(max_order) + 1,
        delay_value=int(form.delay_value.data or 0),
        delay_unit=form.delay_unit.data,
        subject=form.subject.data.strip(),
        html_body=clean_html,
        text_body=plain,
        is_active=True,
    )
    db.session.add(step)
    db.session.commit()
    flash(f"Added step {step.step_order}: '{step.subject}'.", "success")
    return redirect(url_for("automations.detail", sequence_id=sequence.id))


@automations_bp.route("/<int:sequence_id>/steps/<int:step_id>/delete", methods=["POST"])
@login_required
def delete_step(sequence_id: int, step_id: int):
    sequence = AutomationSequence.query.filter_by(
        id=sequence_id, user_id=current_user.id
    ).first_or_404()
    step = SequenceEmail.query.filter_by(
        id=step_id, sequence_id=sequence.id
    ).first_or_404()

    db.session.delete(step)
    db.session.flush()

    remaining = (
        SequenceEmail.query.filter_by(sequence_id=sequence.id)
        .order_by(SequenceEmail.step_order.asc())
        .all()
    )
    for idx, item in enumerate(remaining, start=1):
        item.step_order = idx

    db.session.commit()
    flash("Removed step and re-ordered sequence.", "info")
    return redirect(url_for("automations.detail", sequence_id=sequence.id))


@automations_bp.route("/<int:sequence_id>/enroll", methods=["POST"])
@login_required
def enroll(sequence_id: int):
    sequence = AutomationSequence.query.filter_by(
        id=sequence_id, user_id=current_user.id
    ).first_or_404()

    if sequence.status != "active":
        flash("Activate this sequence before enrolling subscribers.", "warning")
        return redirect(url_for("automations.detail", sequence_id=sequence.id))

    sub_id = request.form.get("subscriber_id", type=int)
    subscriber = (
        Subscriber.query.filter_by(id=sub_id, user_id=current_user.id).first()
        if sub_id
        else None
    )
    if subscriber is None:
        flash("Selected subscriber was not found.", "danger")
        return redirect(url_for("automations.detail", sequence_id=sequence.id))

    enrollment = enroll_subscriber_in_sequence(sequence, subscriber)
    if enrollment is None:
        flash("Subscriber could not be enrolled (already enrolled, unsubscribed, or no active steps).", "warning")
    else:
        flash(f"Enrolled {subscriber.email} in '{sequence.name}'.", "success")

    return redirect(url_for("automations.detail", sequence_id=sequence.id))


@automations_bp.route("/<int:sequence_id>/delete", methods=["POST"])
@login_required
def delete(sequence_id: int):
    sequence = AutomationSequence.query.filter_by(
        id=sequence_id, user_id=current_user.id
    ).first_or_404()
    name = sequence.name
    db.session.delete(sequence)
    db.session.commit()
    flash(f"Deleted automation sequence '{name}'.", "info")
    return redirect(url_for("automations.index"))


@automations_bp.route("/run-due", methods=["POST"])
@login_required
def run_due():
    run = run_due_jobs(trigger_source="manual_ui", user_id=current_user.id)
    flash(
        f"Scheduler run #{run.id}: {run.sequence_steps_processed} sequence step(s) executed, "
        f"{run.campaigns_processed} campaign(s) sent, {run.errors_count} error(s).",
        "success" if run.errors_count == 0 else "warning",
    )
    return redirect(url_for("automations.index"))
