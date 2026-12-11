from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    Optional,
    Regexp,
    ValidationError,
)


def _strip_text(value: str | None) -> str | None:
    return value.strip() if isinstance(value, str) else value


class RegisterForm(FlaskForm):
    """Account registration form with username, email, and password policy."""

    username = StringField(
        "Username",
        filters=[_strip_text],
        validators=[
            DataRequired(message="Username is required."),
            Length(min=3, max=80, message="Username must be between 3 and 80 characters."),
            Regexp(
                r"^[A-Za-z0-9_-]+$",
                message="Use letters, numbers, hyphens, or underscores only.",
            ),
        ],
    )
    email = StringField(
        "Work Email",
        filters=[_strip_text],
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Enter a valid email address."),
            Length(max=255),
        ],
    )
    full_name = StringField(
        "Full Name",
        validators=[Optional(), Length(max=120)],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, max=128, message="Password must be at least 8 characters."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )


class LoginForm(FlaskForm):
    """User sign-in form accepting username or email."""

    identifier = StringField(
        "Email or Username",
        validators=[DataRequired(message="Enter your email or username.")],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Enter your password.")],
    )
    remember_me = BooleanField("Keep me signed in")


class ProfileSettingsForm(FlaskForm):
    """Sender identity and physical mailing address configuration."""

    full_name = StringField("Account Display Name", validators=[Optional(), Length(max=120)])
    sender_name = StringField(
        "Default Sender Name",
        validators=[
            DataRequired(message="Sender name is required."),
            Length(max=120),
        ],
    )
    reply_to_email = StringField(
        "Reply-To Email",
        validators=[Optional(), Email(message="Enter a valid reply-to email."), Length(max=255)],
    )
    company_name = StringField("Organization / Sender Brand", validators=[Optional(), Length(max=150)])
    physical_address = StringField(
        "Physical Mailing Address",
        validators=[Optional(), Length(max=255)],
    )


class DeliverySettingsForm(FlaskForm):
    """SMTP test-mode safeguard and engagement tracking toggles."""

    test_mode_enabled = BooleanField("Enable SMTP Test Mode (recommended for dev/demo)")
    test_recipient_email = StringField(
        "Test Redirect Inbox",
        validators=[Length(max=255)],
    )
    track_opens = BooleanField("Record estimated email opens via tracking pixel")
    track_clicks = BooleanField("Record tracked link clicks in campaigns")

    def validate_test_recipient_email(self, field):
        value = (field.data or "").strip()
        if self.test_mode_enabled.data and not value:
            raise ValidationError("Provide a test redirect inbox when SMTP Test Mode is active.")
        if value:
            Email(message="Enter a valid test inbox email.")(self, field)


class ChangePasswordForm(FlaskForm):
    """Authenticated password update form."""

    current_password = PasswordField(
        "Current Password",
        validators=[DataRequired(message="Enter your current password.")],
    )
    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="Enter a new password."),
            Length(min=8, max=128, message="New password must be at least 8 characters."),
        ],
    )
    confirm_new_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Confirm your new password."),
            EqualTo("new_password", message="New passwords do not match."),
        ],
    )
