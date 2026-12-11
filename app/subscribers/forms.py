from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import (
    BooleanField,
    SelectField,
    SelectMultipleField,
    StringField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, Length, Optional, ValidationError


def _strip_text(value: str | None) -> str | None:
    return value.strip() if isinstance(value, str) else value


class SubscriberForm(FlaskForm):
    """Create or edit an opted-in subscriber owned by the authenticated user."""

    email = StringField(
        "Email Address",
        filters=[_strip_text],
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Enter a valid email address."),
            Length(max=255),
        ],
    )
    first_name = StringField("First Name", validators=[Optional(), Length(max=100)])
    last_name = StringField("Last Name", validators=[Optional(), Length(max=100)])
    company = StringField("Company", validators=[Optional(), Length(max=150)])
    status = SelectField(
        "Subscription Status",
        choices=[
            ("subscribed", "Subscribed"),
            ("inactive", "Inactive"),
            ("unsubscribed", "Unsubscribed"),
            ("bounced", "Bounced"),
        ],
        default="subscribed",
    )
    consent_source = StringField(
        "Opt-in Consent Source",
        validators=[
            DataRequired(message="Document the opt-in source before adding a subscriber."),
            Length(max=150),
        ],
        default="manual_verified",
    )
    consent_confirmed = BooleanField(
        "I confirm this contact explicitly opted in to receive communications."
    )
    segment_ids = SelectMultipleField(
        "Assign to Segments",
        coerce=int,
        validators=[Optional()],
    )
    notes = TextAreaField("Internal Notes", validators=[Optional(), Length(max=2000)])

    def __init__(self, *args, require_consent_checkbox: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        self._require_consent_checkbox = require_consent_checkbox

    def validate_consent_confirmed(self, field):
        if self._require_consent_checkbox and not field.data:
            raise ValidationError("Explicit opt-in confirmation is required before adding contacts.")


class CsvImportForm(FlaskForm):
    """Bounded CSV upload form with anti-spam attestation."""

    csv_file = FileField(
        "CSV File",
        validators=[
            FileRequired(message="Select a CSV file to upload."),
            FileAllowed(["csv"], message="Only .csv files are accepted."),
        ],
    )
    default_consent_source = StringField(
        "Default Consent Source",
        validators=[
            DataRequired(message="Specify the documented opt-in source for this upload."),
            Length(max=150),
        ],
        default="csv_import_opted_in",
    )
    duplicate_mode = SelectField(
        "When Email Already Exists",
        choices=[
            ("skip", "Skip duplicate addresses"),
            ("update", "Update profile fields (never re-subscribes unsubscribed contacts)"),
        ],
        default="skip",
    )
    segment_id = SelectField(
        "Assign Imported Contacts to Segment (Optional)",
        coerce=int,
        default=0,
    )
    opt_in_attested = BooleanField(
        "I attest that these contacts explicitly opted in (not scraped or purchased lists)."
    )

    def validate_opt_in_attested(self, field):
        if not field.data:
            raise ValidationError("You must attest opt-in permission before importing subscribers.")


class PublicUnsubscribeForm(FlaskForm):
    """Public login-free unsubscribe confirmation form."""

    reason = StringField(
        "Optional reason for unsubscribing",
        validators=[Optional(), Length(max=255)],
    )
