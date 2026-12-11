from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app.email_templates import email_templates_bp
from app.email_templates.forms import EmailTemplateForm
from app.extensions import db
from app.models.template import EmailTemplate
from app.services.sanitizer import (
    build_sample_preview_context,
    html_to_plain_text,
    render_safe_placeholders,
    sanitize_email_html,
)
from app.services.starter_templates import ensure_starter_templates_for_user


def _build_preview_document(html_content: str, context: dict[str, str]) -> str:
    """Wrap sanitized, placeholder-rendered email HTML with a sample footer for iframe srcdoc."""
    rendered_body = render_safe_placeholders(html_content, context, escape_html=True)
    rendered_footer = (
        '<div style="margin-top:24px;padding:16px;border-top:1px solid #e2e5e9;'
        'font-family:Arial,sans-serif;font-size:12px;color:#64748b;text-align:center;">'
        f"Sent by {context['sender_name']} · {context['physical_address']}<br />"
        '<a href="#unsubscribe-preview" style="color:#475569;">Unsubscribe</a>'
        "</div>"
    )
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<style>body{margin:0;padding:12px;background:#ffffff;color:#0f172a;font-family:Arial,sans-serif;}</style>"
        f"</head><body>{rendered_body}{rendered_footer}</body></html>"
    )


@email_templates_bp.route("/", methods=["GET"])
@login_required
def index():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "all").strip().lower()

    query = EmailTemplate.query.filter_by(user_id=current_user.id)
    if q:
        like_term = f"%{q}%"
        query = query.filter(
            or_(
                EmailTemplate.name.ilike(like_term),
                EmailTemplate.subject.ilike(like_term),
            )
        )
    if category in {"newsletter", "onboarding", "announcement", "promotion", "general"}:
        query = query.filter(EmailTemplate.category == category)

    templates = query.order_by(EmailTemplate.updated_at.desc()).all()
    return render_template(
        "email_templates/index.html",
        templates=templates,
        q=q,
        category=category,
    )


@email_templates_bp.route("/load-starters", methods=["POST"])
@login_required
def load_starters():
    added = ensure_starter_templates_for_user(current_user.id)
    if added:
        flash(f"Added {added} starter template(s) to your library.", "success")
    else:
        flash("All starter templates are already present in your library.", "info")
    return redirect(url_for("email_templates.index"))


@email_templates_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    form = EmailTemplateForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        existing = EmailTemplate.query.filter(
            EmailTemplate.user_id == current_user.id,
            func.lower(EmailTemplate.name) == name.lower(),
        ).first()
        if existing is not None:
            form.name.errors.append("A template with that name already exists.")
        else:
            clean_html = sanitize_email_html(form.html_body.data)
            plain = (form.text_body.data or "").strip() or html_to_plain_text(clean_html)
            template = EmailTemplate(
                user_id=current_user.id,
                name=name,
                category=form.category.data,
                subject=form.subject.data.strip(),
                preheader=(form.preheader.data or "").strip() or None,
                html_body=clean_html,
                text_body=plain,
                is_starter=False,
            )
            db.session.add(template)
            db.session.commit()
            flash(f"Template '{template.name}' created.", "success")
            return redirect(url_for("email_templates.preview", template_id=template.id))

    context = build_sample_preview_context(current_user.settings, current_user)
    sample_srcdoc = _build_preview_document(form.html_body.data or "", context)
    return render_template(
        "email_templates/form.html",
        form=form,
        template=None,
        is_edit=False,
        sample_srcdoc=sample_srcdoc,
    )


@email_templates_bp.route("/<int:template_id>", methods=["GET"])
@login_required
def preview(template_id: int):
    template = EmailTemplate.query.filter_by(
        id=template_id, user_id=current_user.id
    ).first_or_404()

    context = build_sample_preview_context(current_user.settings, current_user)
    rendered_subject = render_safe_placeholders(template.subject, context, escape_html=False)
    rendered_preheader = render_safe_placeholders(template.preheader or "", context, escape_html=False)
    rendered_text = render_safe_placeholders(template.text_body, context, escape_html=False)
    preview_srcdoc = _build_preview_document(template.html_body, context)

    return render_template(
        "email_templates/preview.html",
        template=template,
        rendered_subject=rendered_subject,
        rendered_preheader=rendered_preheader,
        rendered_text=rendered_text,
        preview_srcdoc=preview_srcdoc,
    )


@email_templates_bp.route("/<int:template_id>/edit", methods=["GET", "POST"])
@login_required
def edit(template_id: int):
    template = EmailTemplate.query.filter_by(
        id=template_id, user_id=current_user.id
    ).first_or_404()

    form = EmailTemplateForm(obj=template)
    if form.validate_on_submit():
        name = form.name.data.strip()
        duplicate = EmailTemplate.query.filter(
            EmailTemplate.user_id == current_user.id,
            func.lower(EmailTemplate.name) == name.lower(),
            EmailTemplate.id != template.id,
        ).first()
        if duplicate is not None:
            form.name.errors.append("Another template already uses that name.")
        else:
            clean_html = sanitize_email_html(form.html_body.data)
            plain = (form.text_body.data or "").strip() or html_to_plain_text(clean_html)
            template.name = name
            template.category = form.category.data
            template.subject = form.subject.data.strip()
            template.preheader = (form.preheader.data or "").strip() or None
            template.html_body = clean_html
            template.text_body = plain
            db.session.commit()
            flash(f"Template '{template.name}' saved.", "success")
            return redirect(url_for("email_templates.preview", template_id=template.id))

    context = build_sample_preview_context(current_user.settings, current_user)
    sample_srcdoc = _build_preview_document(form.html_body.data or "", context)
    return render_template(
        "email_templates/form.html",
        form=form,
        template=template,
        is_edit=True,
        sample_srcdoc=sample_srcdoc,
    )


@email_templates_bp.route("/preview-render", methods=["POST"])
@login_required
def preview_render():
    """Server-side sanitization + placeholder rendering endpoint for live template editor preview."""
    payload = request.get_json(silent=True) or {}
    raw_html = str(payload.get("html_body") or "")
    raw_subject = str(payload.get("subject") or "")
    clean_html = sanitize_email_html(raw_html)
    context = build_sample_preview_context(current_user.settings, current_user)
    return jsonify(
        {
            "subject": render_safe_placeholders(raw_subject, context, escape_html=False),
            "srcdoc": _build_preview_document(clean_html, context),
            "plain_text": render_safe_placeholders(
                html_to_plain_text(clean_html), context, escape_html=False
            ),
        }
    )


@email_templates_bp.route("/<int:template_id>/duplicate", methods=["POST"])
@login_required
def duplicate(template_id: int):
    source = EmailTemplate.query.filter_by(
        id=template_id, user_id=current_user.id
    ).first_or_404()

    base_name = f"{source.name} (Copy)"
    candidate = base_name[:150]
    suffix = 2
    while (
        EmailTemplate.query.filter(
            EmailTemplate.user_id == current_user.id,
            func.lower(EmailTemplate.name) == candidate.lower(),
        ).first()
        is not None
    ):
        candidate = f"{source.name[:130]} (Copy {suffix})"
        suffix += 1

    clone = EmailTemplate(
        user_id=current_user.id,
        name=candidate,
        category=source.category,
        subject=source.subject,
        preheader=source.preheader,
        html_body=source.html_body,
        text_body=source.text_body,
        is_starter=False,
    )
    db.session.add(clone)
    db.session.commit()
    flash(f"Duplicated template as '{clone.name}'.", "success")
    return redirect(url_for("email_templates.edit", template_id=clone.id))


@email_templates_bp.route("/<int:template_id>/delete", methods=["POST"])
@login_required
def delete(template_id: int):
    template = EmailTemplate.query.filter_by(
        id=template_id, user_id=current_user.id
    ).first_or_404()
    name = template.name
    db.session.delete(template)
    db.session.commit()
    flash(f"Deleted template '{name}'.", "info")
    return redirect(url_for("email_templates.index"))
