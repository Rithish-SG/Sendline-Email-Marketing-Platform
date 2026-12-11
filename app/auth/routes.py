from urllib.parse import urlparse

from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, or_

from app.auth import auth_bp
from app.auth.forms import (
    ChangePasswordForm,
    DeliverySettingsForm,
    LoginForm,
    ProfileSettingsForm,
    RegisterForm,
)
from app.extensions import db
from app.models.user import User, UserSettings
from app.services.starter_templates import ensure_starter_templates_for_user


def _is_safe_next_url(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/") and not target.startswith("//")


def _ensure_settings(user: User) -> UserSettings:
    if user.settings is not None:
        return user.settings
    settings = UserSettings(
        user_id=user.id,
        sender_name=user.display_name,
        reply_to_email=user.email,
        test_mode_enabled=current_app.config.get("DEFAULT_TEST_MODE", True),
        test_recipient_email=user.email,
    )
    db.session.add(settings)
    db.session.commit()
    return settings


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.overview"))

    form = RegisterForm()
    if form.validate_on_submit():
        normalized_email = form.email.data.strip().lower()
        clean_username = form.username.data.strip()

        existing = User.query.filter(
            or_(
                func.lower(User.email) == normalized_email,
                func.lower(User.username) == clean_username.lower(),
            )
        ).first()

        if existing is not None:
            if existing.email.lower() == normalized_email:
                form.email.errors.append("An account with that email already exists.")
            if existing.username.lower() == clean_username.lower():
                form.username.errors.append("That username is already taken.")
        else:
            user = User(
                username=clean_username,
                email=normalized_email,
                full_name=(form.full_name.data or "").strip() or None,
            )
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()

            settings = UserSettings(
                user_id=user.id,
                sender_name=user.display_name,
                reply_to_email=normalized_email,
                test_mode_enabled=current_app.config.get("DEFAULT_TEST_MODE", True),
                test_recipient_email=normalized_email,
            )
            db.session.add(settings)
            db.session.commit()
            ensure_starter_templates_for_user(user.id)

            login_user(user)
            flash("Account created. SMTP Test Mode is enabled by default for safe testing.", "success")
            return redirect(url_for("dashboard.overview"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.overview"))

    form = LoginForm()
    if form.validate_on_submit():
        identifier = form.identifier.data.strip().lower()
        user = User.query.filter(
            or_(
                func.lower(User.email) == identifier,
                func.lower(User.username) == identifier,
            )
        ).first()

        if user is None or not user.check_password(form.password.data):
            flash("Invalid email/username or password.", "danger")
        elif not user.is_active:
            flash("This account is inactive.", "danger")
        else:
            _ensure_settings(user)
            login_user(user, remember=form.remember_me.data)
            next_url = request.args.get("next")
            if _is_safe_next_url(next_url):
                return redirect(next_url)
            return redirect(url_for("dashboard.overview"))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


@login_required
def settings():
    user_settings = _ensure_settings(current_user)
    active_form = request.form.get("form_name", "")

    profile_form = ProfileSettingsForm(
        prefix="profile",
        data={
            "full_name": current_user.full_name,
            "sender_name": user_settings.sender_name,
            "reply_to_email": user_settings.reply_to_email,
            "company_name": user_settings.company_name,
            "physical_address": user_settings.physical_address,
        },
    )
    delivery_form = DeliverySettingsForm(
        prefix="delivery",
        data={
            "test_mode_enabled": user_settings.test_mode_enabled,
            "test_recipient_email": user_settings.test_recipient_email,
            "track_opens": user_settings.track_opens,
            "track_clicks": user_settings.track_clicks,
        },
    )
    password_form = ChangePasswordForm(prefix="password")

    if request.method == "POST":
        if active_form == "profile":
            profile_form = ProfileSettingsForm(prefix="profile")
            if profile_form.validate_on_submit():
                current_user.full_name = (profile_form.full_name.data or "").strip() or None
                user_settings.sender_name = profile_form.sender_name.data.strip()
                user_settings.reply_to_email = (profile_form.reply_to_email.data or "").strip().lower() or None
                user_settings.company_name = (profile_form.company_name.data or "").strip() or None
                user_settings.physical_address = (profile_form.physical_address.data or "").strip() or None
                db.session.commit()
                flash("Sender identity and compliance settings saved.", "success")
                return redirect(url_for("auth.settings"))

        elif active_form == "delivery":
            delivery_form = DeliverySettingsForm(prefix="delivery")
            if delivery_form.validate_on_submit():
                user_settings.test_mode_enabled = bool(delivery_form.test_mode_enabled.data)
                user_settings.test_recipient_email = (
                    (delivery_form.test_recipient_email.data or "").strip().lower() or None
                )
                user_settings.track_opens = bool(delivery_form.track_opens.data)
                user_settings.track_clicks = bool(delivery_form.track_clicks.data)
                db.session.commit()
                flash("Delivery and tracking preferences updated.", "success")
                return redirect(url_for("auth.settings"))

        elif active_form == "password":
            password_form = ChangePasswordForm(prefix="password")
            if password_form.validate_on_submit():
                if not current_user.check_password(password_form.current_password.data):
                    password_form.current_password.errors.append("Current password is incorrect.")
                else:
                    current_user.set_password(password_form.new_password.data)
                    db.session.commit()
                    flash("Password updated successfully.", "success")
                    return redirect(url_for("auth.settings"))

    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    db_dialect = "MySQL" if db_uri.startswith("mysql") else "SQLite (Dev/Test)"

    diagnostics = {
        "db_dialect": db_dialect,
        "mail_server": current_app.config.get("MAIL_SERVER"),
        "mail_port": current_app.config.get("MAIL_PORT"),
        "mail_use_tls": current_app.config.get("MAIL_USE_TLS"),
        "mail_suppress_send": current_app.config.get("MAIL_SUPPRESS_SEND"),
        "mail_auth_configured": bool(current_app.config.get("MAIL_USERNAME")),
        "default_sender": current_app.config.get("MAIL_DEFAULT_SENDER"),
    }

    return render_template(
        "settings/index.html",
        profile_form=profile_form,
        delivery_form=delivery_form,
        password_form=password_form,
        user_settings=user_settings,
        diagnostics=diagnostics,
    )
