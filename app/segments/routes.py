from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import case, func

from app.extensions import db
from app.models.subscriber import Segment, Subscriber, SubscriberSegment
from app.segments import segments_bp
from app.segments.forms import SegmentAssignMembersForm, SegmentForm
from app.services.automation import trigger_segment_joined_sequences


@segments_bp.route("/", methods=["GET"])
@login_required
def index():
    q = (request.args.get("q") or "").strip()

    sub_count_expr = func.count(SubscriberSegment.id)
    active_count_expr = func.coalesce(
        func.sum(case((Subscriber.status == "subscribed", 1), else_=0)),
        0,
    )

    query = (
        db.session.query(
            Segment,
            sub_count_expr.label("member_count"),
            active_count_expr.label("active_count"),
        )
        .outerjoin(SubscriberSegment, SubscriberSegment.segment_id == Segment.id)
        .outerjoin(Subscriber, Subscriber.id == SubscriberSegment.subscriber_id)
        .filter(Segment.user_id == current_user.id)
    )

    if q:
        query = query.filter(Segment.name.ilike(f"%{q}%"))

    rows = (
        query.group_by(Segment.id)
        .order_by(Segment.created_at.desc())
        .all()
    )

    segments_data = [
        {
            "segment": seg,
            "member_count": int(member_count or 0),
            "active_count": int(active_count or 0),
        }
        for seg, member_count, active_count in rows
    ]

    return render_template("segments/index.html", segments_data=segments_data, q=q)


@segments_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    form = SegmentForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        existing = Segment.query.filter(
            Segment.user_id == current_user.id,
            func.lower(Segment.name) == name.lower(),
        ).first()
        if existing is not None:
            form.name.errors.append("A segment with that name already exists.")
        else:
            segment = Segment(
                user_id=current_user.id,
                name=name,
                description=(form.description.data or "").strip() or None,
            )
            db.session.add(segment)
            db.session.commit()
            flash(f"Segment '{segment.name}' created.", "success")
            return redirect(url_for("segments.detail", segment_id=segment.id))

    return render_template("segments/form.html", form=form, segment=None, is_edit=False)


@segments_bp.route("/<int:segment_id>", methods=["GET"])
@login_required
def detail(segment_id: int):
    segment = Segment.query.filter_by(
        id=segment_id, user_id=current_user.id
    ).first_or_404()

    page = request.args.get("page", 1, type=int)
    members_pagination = (
        Subscriber.query.join(
            SubscriberSegment, SubscriberSegment.subscriber_id == Subscriber.id
        )
        .filter(
            SubscriberSegment.segment_id == segment.id,
            Subscriber.user_id == current_user.id,
        )
        .order_by(Subscriber.email.asc())
        .paginate(page=page, per_page=20, error_out=False)
    )

    assigned_ids_subq = db.session.query(SubscriberSegment.subscriber_id).filter(
        SubscriberSegment.segment_id == segment.id
    )
    available_subscribers = (
        Subscriber.query.filter(
            Subscriber.user_id == current_user.id,
            ~Subscriber.id.in_(assigned_ids_subq),
        )
        .order_by(Subscriber.email.asc())
        .limit(200)
        .all()
    )

    assign_form = SegmentAssignMembersForm()
    assign_form.subscriber_ids.choices = [
        (
            sub.id,
            f"{sub.email}" + (f" ({sub.full_name})" if sub.full_name else "") + f" [{sub.status}]",
        )
        for sub in available_subscribers
    ]

    active_members = (
        db.session.query(func.count(Subscriber.id))
        .join(SubscriberSegment, SubscriberSegment.subscriber_id == Subscriber.id)
        .filter(
            SubscriberSegment.segment_id == segment.id,
            Subscriber.user_id == current_user.id,
            Subscriber.status == "subscribed",
        )
        .scalar()
        or 0
    )

    return render_template(
        "segments/detail.html",
        segment=segment,
        members_pagination=members_pagination,
        members=members_pagination.items,
        active_members=int(active_members),
        assign_form=assign_form,
        available_count=len(available_subscribers),
    )


@segments_bp.route("/<int:segment_id>/edit", methods=["GET", "POST"])
@login_required
def edit(segment_id: int):
    segment = Segment.query.filter_by(
        id=segment_id, user_id=current_user.id
    ).first_or_404()

    form = SegmentForm(obj=segment)
    if form.validate_on_submit():
        name = form.name.data.strip()
        duplicate = Segment.query.filter(
            Segment.user_id == current_user.id,
            func.lower(Segment.name) == name.lower(),
            Segment.id != segment.id,
        ).first()
        if duplicate is not None:
            form.name.errors.append("Another segment already uses that name.")
        else:
            segment.name = name
            segment.description = (form.description.data or "").strip() or None
            db.session.commit()
            flash(f"Segment '{segment.name}' updated.", "success")
            return redirect(url_for("segments.detail", segment_id=segment.id))

    return render_template("segments/form.html", form=form, segment=segment, is_edit=True)


@segments_bp.route("/<int:segment_id>/members/add", methods=["POST"])
@login_required
def add_members(segment_id: int):
    segment = Segment.query.filter_by(
        id=segment_id, user_id=current_user.id
    ).first_or_404()

    selected_ids = request.form.getlist("subscriber_ids", type=int)
    if not selected_ids:
        flash("Select at least one subscriber to add.", "warning")
        return redirect(url_for("segments.detail", segment_id=segment.id))

    owned_subscribers = Subscriber.query.filter(
        Subscriber.user_id == current_user.id,
        Subscriber.id.in_(selected_ids),
    ).all()

    already_member_ids = {
        link.subscriber_id
        for link in SubscriberSegment.query.filter_by(segment_id=segment.id).all()
    }

    added_subs: list[Subscriber] = []
    for sub in owned_subscribers:
        if sub.id not in already_member_ids:
            db.session.add(SubscriberSegment(subscriber_id=sub.id, segment_id=segment.id))
            already_member_ids.add(sub.id)
            added_subs.append(sub)

    db.session.commit()
    for sub in added_subs:
        trigger_segment_joined_sequences(current_user.id, segment.id, sub)
    flash(f"Added {len(added_subs)} subscriber(s) to '{segment.name}'.", "success")
    return redirect(url_for("segments.detail", segment_id=segment.id))


@segments_bp.route("/<int:segment_id>/members/<int:subscriber_id>/remove", methods=["POST"])
@login_required
def remove_member(segment_id: int, subscriber_id: int):
    segment = Segment.query.filter_by(
        id=segment_id, user_id=current_user.id
    ).first_or_404()
    subscriber = Subscriber.query.filter_by(
        id=subscriber_id, user_id=current_user.id
    ).first_or_404()

    link = SubscriberSegment.query.filter_by(
        segment_id=segment.id, subscriber_id=subscriber.id
    ).first()
    if link is not None:
        db.session.delete(link)
        db.session.commit()
        flash(f"Removed {subscriber.email} from '{segment.name}'.", "info")

    return redirect(url_for("segments.detail", segment_id=segment.id))


@segments_bp.route("/<int:segment_id>/delete", methods=["POST"])
@login_required
def delete(segment_id: int):
    segment = Segment.query.filter_by(
        id=segment_id, user_id=current_user.id
    ).first_or_404()
    name = segment.name
    db.session.delete(segment)
    db.session.commit()
    flash(f"Deleted segment '{name}'. Subscribers were preserved.", "info")
    return redirect(url_for("segments.index"))
