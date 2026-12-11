import csv
import io

from flask import (
    Response,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app.extensions import db
from app.models.base import utc_now
from app.models.subscriber import Segment, Subscriber, SubscriberSegment
from app.services.automation import (
    trigger_segment_joined_sequences,
    trigger_subscriber_added_sequences,
)
from app.services.csv_import import CsvImportError, import_subscribers_from_csv
from app.services.sanitizer import neutralize_csv_cell, normalize_email
from app.subscribers import subscribers_bp
from app.subscribers.forms import CsvImportForm, PublicUnsubscribeForm, SubscriberForm


def _owned_segments() -> list[Segment]:
    return (
        Segment.query.filter_by(user_id=current_user.id)
        .order_by(Segment.name.asc())
        .all()
    )


def _filtered_subscribers_query():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "all").strip().lower()
    segment_id = request.args.get("segment_id", type=int)
    sort = (request.args.get("sort") or "created_desc").strip()

    query = Subscriber.query.filter_by(user_id=current_user.id)

    if q:
        like_term = f"%{q}%"
        query = query.filter(
            or_(
                Subscriber.email.ilike(like_term),
                Subscriber.first_name.ilike(like_term),
                Subscriber.last_name.ilike(like_term),
                Subscriber.company.ilike(like_term),
            )
        )

    if status in {"subscribed", "unsubscribed", "inactive", "bounced"}:
        query = query.filter(Subscriber.status == status)

    if segment_id:
        query = query.join(
            SubscriberSegment, SubscriberSegment.subscriber_id == Subscriber.id
        ).filter(SubscriberSegment.segment_id == segment_id)

    sort_map = {
        "created_desc": Subscriber.created_at.desc(),
        "created_asc": Subscriber.created_at.asc(),
        "email_asc": Subscriber.email.asc(),
        "email_desc": Subscriber.email.desc(),
    }
    query = query.order_by(sort_map.get(sort, Subscriber.created_at.desc()))
    return query, q, status, segment_id, sort


@subscribers_bp.route("/", methods=["GET"])
@login_required
def index():
    query, q, status, segment_id, sort = _filtered_subscribers_query()
    page = request.args.get("page", 1, type=int)
    pagination = query.paginate(page=page, per_page=20, error_out=False)

    # Real account-scoped status counts
    raw_counts = (
        db.session.query(Subscriber.status, func.count(Subscriber.id))
        .filter(Subscriber.user_id == current_user.id)
        .group_by(Subscriber.status)
        .all()
    )
    status_counts = {key: count for key, count in raw_counts}
    counts = {
        "total": sum(status_counts.values()),
        "subscribed": status_counts.get("subscribed", 0),
        "unsubscribed": status_counts.get("unsubscribed", 0),
        "inactive": status_counts.get("inactive", 0) + status_counts.get("bounced", 0),
    }

    return render_template(
        "subscribers/index.html",
        pagination=pagination,
        subscribers=pagination.items,
        segments=_owned_segments(),
        counts=counts,
        q=q,
        status=status,
        selected_segment_id=segment_id,
        sort=sort,
    )


@subscribers_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    segments = _owned_segments()
    form = SubscriberForm(require_consent_checkbox=True)
    form.segment_ids.choices = [(seg.id, seg.name) for seg in segments]

    if form.validate_on_submit():
        clean_email = normalize_email(form.email.data)
        existing = Subscriber.query.filter_by(
            user_id=current_user.id, email=clean_email
        ).first()
        if existing is not None:
            form.email.errors.append("A subscriber with this email already exists in your list.")
        else:
            now = utc_now()
            subscriber = Subscriber(
                user_id=current_user.id,
                email=clean_email,
                first_name=(form.first_name.data or "").strip() or None,
                last_name=(form.last_name.data or "").strip() or None,
                company=(form.company.data or "").strip() or None,
                status="subscribed",
                consent_source=form.consent_source.data.strip(),
                consent_granted=True,
                consent_at=now,
                subscribed_at=now,
                notes=(form.notes.data or "").strip() or None,
            )
            db.session.add(subscriber)
            db.session.flush()

            owned_ids = {seg.id for seg in segments}
            for seg_id in form.segment_ids.data or []:
                if seg_id in owned_ids:
                    db.session.add(
                        SubscriberSegment(subscriber_id=subscriber.id, segment_id=seg_id)
                    )

            db.session.commit()
            trigger_subscriber_added_sequences(current_user.id, subscriber)
            for seg_id in form.segment_ids.data or []:
                if seg_id in owned_ids:
                    trigger_segment_joined_sequences(current_user.id, seg_id, subscriber)
            flash(f"Subscriber {clean_email} added.", "success")
            return redirect(url_for("subscribers.index"))

    return render_template(
        "subscribers/form.html",
        form=form,
        subscriber=None,
        segments=segments,
        is_edit=False,
    )


@subscribers_bp.route("/<int:subscriber_id>/edit", methods=["GET", "POST"])
@login_required
def edit(subscriber_id: int):
    subscriber = Subscriber.query.filter_by(
        id=subscriber_id, user_id=current_user.id
    ).first_or_404()
    segments = _owned_segments()

    if request.method == "GET":
        form = SubscriberForm(
            require_consent_checkbox=False,
            obj=subscriber,
        )
        form.segment_ids.choices = [(seg.id, seg.name) for seg in segments]
        form.segment_ids.data = [link.segment_id for link in subscriber.segment_links]
    else:
        form = SubscriberForm(require_consent_checkbox=False)
        form.segment_ids.choices = [(seg.id, seg.name) for seg in segments]

    if form.validate_on_submit():
        clean_email = normalize_email(form.email.data)
        duplicate = Subscriber.query.filter(
            Subscriber.user_id == current_user.id,
            Subscriber.email == clean_email,
            Subscriber.id != subscriber.id,
        ).first()
        if duplicate is not None:
            form.email.errors.append("Another subscriber in your workspace already uses this email.")
        else:
            subscriber.email = clean_email
            subscriber.first_name = (form.first_name.data or "").strip() or None
            subscriber.last_name = (form.last_name.data or "").strip() or None
            subscriber.company = (form.company.data or "").strip() or None
            subscriber.consent_source = form.consent_source.data.strip()
            subscriber.notes = (form.notes.data or "").strip() or None

            new_status = form.status.data
            if new_status == "unsubscribed" and subscriber.status != "unsubscribed":
                subscriber.mark_unsubscribed()
            elif new_status == "subscribed":
                subscriber.mark_subscribed()
            else:
                subscriber.status = new_status

            # Sync owned segment memberships safely
            owned_ids = {seg.id for seg in segments}
            desired_ids = {sid for sid in (form.segment_ids.data or []) if sid in owned_ids}
            current_links = {link.segment_id: link for link in subscriber.segment_links}

            for seg_id, link in current_links.items():
                if seg_id not in desired_ids:
                    db.session.delete(link)
            for seg_id in desired_ids:
                if seg_id not in current_links:
                    db.session.add(
                        SubscriberSegment(subscriber_id=subscriber.id, segment_id=seg_id)
                    )

            db.session.commit()
            for seg_id in desired_ids:
                if seg_id not in current_links:
                    trigger_segment_joined_sequences(current_user.id, seg_id, subscriber)
            flash(f"Updated subscriber {subscriber.email}.", "success")
            return redirect(url_for("subscribers.index"))

    return render_template(
        "subscribers/form.html",
        form=form,
        subscriber=subscriber,
        segments=segments,
        is_edit=True,
    )


@subscribers_bp.route("/<int:subscriber_id>/status", methods=["POST"])
@login_required
def toggle_status(subscriber_id: int):
    subscriber = Subscriber.query.filter_by(
        id=subscriber_id, user_id=current_user.id
    ).first_or_404()
    action = (request.form.get("action") or "").strip().lower()

    if action == "deactivate":
        subscriber.status = "inactive"
        db.session.commit()
        flash(f"{subscriber.email} marked inactive and excluded from sends.", "info")
    elif action == "unsubscribe":
        subscriber.mark_unsubscribed("Marked unsubscribed by workspace owner")
        db.session.commit()
        flash(f"{subscriber.email} unsubscribed.", "info")
    elif action == "reactivate":
        if not subscriber.consent_granted:
            flash("Cannot reactivate without documented opt-in consent.", "danger")
        else:
            subscriber.mark_subscribed()
            db.session.commit()
            flash(f"{subscriber.email} reactivated.", "success")
    else:
        flash("Unsupported status action.", "warning")

    return redirect(url_for("subscribers.index"))


@subscribers_bp.route("/<int:subscriber_id>/delete", methods=["POST"])
@login_required
def delete(subscriber_id: int):
    subscriber = Subscriber.query.filter_by(
        id=subscriber_id, user_id=current_user.id
    ).first_or_404()
    email = subscriber.email
    db.session.delete(subscriber)
    db.session.commit()
    flash(f"Deleted subscriber {email}.", "info")
    return redirect(url_for("subscribers.index"))


@subscribers_bp.route("/import", methods=["GET", "POST"])
@login_required
def import_csv():
    segments = _owned_segments()
    form = CsvImportForm()
    form.segment_id.choices = [(0, "— Do not assign to a segment —")] + [
        (seg.id, seg.name) for seg in segments
    ]

    summary = None
    if form.validate_on_submit():
        selected_segment = None
        if form.segment_id.data and form.segment_id.data > 0:
            selected_segment = Segment.query.filter_by(
                id=form.segment_id.data, user_id=current_user.id
            ).first()
            if selected_segment is None:
                flash("Selected segment was not found.", "danger")
                return redirect(url_for("subscribers.import_csv"))

        max_mb = int(current_app.config.get("MAX_CSV_UPLOAD_MB", 5))
        raw_bytes = form.csv_file.data.read()
        try:
            summary = import_subscribers_from_csv(
                user_id=current_user.id,
                raw_bytes=raw_bytes,
                default_consent_source=form.default_consent_source.data.strip(),
                duplicate_mode=form.duplicate_mode.data,
                segment=selected_segment,
                max_bytes=max_mb * 1024 * 1024,
            )
            flash(
                f"CSV processed: {summary.created} added, {summary.updated} updated, "
                f"{summary.skipped_duplicate} duplicates skipped, "
                f"{summary.skipped_unsubscribed} unsubscribed preserved, "
                f"{summary.invalid_count} invalid.",
                "success" if summary.invalid_count == 0 else "warning",
            )
        except CsvImportError as exc:
            flash(str(exc), "danger")

    return render_template("subscribers/import.html", form=form, summary=summary)


@subscribers_bp.route("/import/sample.csv", methods=["GET"])
@login_required
def download_sample_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["email", "first_name", "last_name", "company", "consent_source"])
    writer.writerow(["alex.rivera@example.com", "Alex", "Rivera", "Northwind Labs", "signup_form"])
    writer.writerow(["priya.nair@example.com", "Priya", "Nair", "Beacon Systems", "product_waitlist"])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=sample_subscribers.csv"},
    )


@subscribers_bp.route("/export.csv", methods=["GET"])
@login_required
def export_csv():
    query, *_ = _filtered_subscribers_query()
    subscribers = query.all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["email", "first_name", "last_name", "company", "status", "consent_source", "consent_at"]
    )
    for sub in subscribers:
        writer.writerow(
            [
                neutralize_csv_cell(sub.email),
                neutralize_csv_cell(sub.first_name),
                neutralize_csv_cell(sub.last_name),
                neutralize_csv_cell(sub.company),
                neutralize_csv_cell(sub.status),
                neutralize_csv_cell(sub.consent_source),
                neutralize_csv_cell(sub.consent_at.isoformat() if sub.consent_at else ""),
            ]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=subscribers_export.csv"},
    )


def public_unsubscribe(token: str):
    """Login-free public one-click unsubscribe endpoint for email recipients."""
    subscriber = Subscriber.query.filter_by(unsubscribe_token=token).first_or_404()
    form = PublicUnsubscribeForm()
    already_unsubscribed = subscriber.status == "unsubscribed"
    completed = False

    if request.method == "POST":
        if request.form.get("one_click") == "1" or form.validate_on_submit():
            subscriber.mark_unsubscribed(form.reason.data if form.reason.data else None)
            db.session.commit()
            completed = True
            already_unsubscribed = True

    return render_template(
        "subscribers/unsubscribe.html",
        subscriber=subscriber,
        form=form,
        already_unsubscribed=already_unsubscribed,
        completed=completed,
    )
