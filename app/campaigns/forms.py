from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateTimeLocalField,
    SelectField,
    StringField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, Length, Optional, ValidationError


def _strip_text(value: str | None) -> str | None:
    return value.strip() if isinstance(value, str) else value


class CampaignForm(FlaskForm):
    """Create or edit an email campaign draft."""

    name = StringField(
        "Campaign Name",
        filters=[_strip_text],
        validators=[
            DataRequired(message="Campaign name is required."),
            Length(max=180),
        ],
    )
    template_id = SelectField("Base Template (Optional)", coerce=int, default=0)
    audience_type = SelectField(
        "Target Audience",
        choices=[
            ("segment", "Specific Subscriber Segment"),
            ("all_subscribed", "All Active Opted-In Subscribers"),
        ],
        default="segment",
    )
    segment_id = SelectField("Select Segment", coerce=int, default=0)
    subject = StringField(
        "Email Subject Line",
        filters=[_strip_text],
        validators=[
            DataRequired(message="Subject line is required."),
            Length(max=255),
        ],
    )
    preheader = StringField(
        "Preheader Snippet",
        filters=[_strip_text],
        validators=[Optional(), Length(max=255)],
    )
    sender_name = StringField(
        "Sender Display Name (Optional Override)",
        filters=[_strip_text],
        validators=[Optional(), Length(max=120)],
    )
    reply_to = StringField(
        "Reply-To Email (Optional Override)",
        filters=[_strip_text],
        validators=[Optional(), Email(message="Enter a valid reply-to email."), Length(max=255)],
    )
    html_body = TextAreaField(
        "HTML Email Body",
        validators=[DataRequired(message="HTML content is required.")],
    )
    text_body = TextAreaField("Plain-Text Email Body", validators=[Optional()])

    def validate_segment_id(self, field):
        if self.audience_type.data == "segment" and (not field.data or field.data <= 0):
            raise ValidationError("Select a target segment or switch audience to All Active Subscribers.")


class CampaignTestSendForm(FlaskForm):
    """Send a single test email preview."""

    test_email = StringField(
        "Send Test Email To",
        filters=[_strip_text],
        validators=[
            DataRequired(message="Enter a test recipient email address."),
            Email(message="Enter a valid email address."),
            Length(max=255),
        ],
    )


class CampaignConfirmSendForm(FlaskForm):
    """Explicit operator confirmation before delivering a campaign."""

    confirm_send = BooleanField(
        "I have previewed the audience and compliance footer and confirm this delivery."
    )

    def validate_confirm_send(self, field):
        if not field.data:
            raise ValidationError("Confirm delivery by checking the confirmation box.")


class CampaignScheduleForm(FlaskForm):
    """Schedule a campaign for future UTC delivery."""

    scheduled_at = DateTimeLocalField(
        "Schedule Date & Time (UTC)",
        format="%Y-%m-%dT%H:%M",
        validators=[DataRequired(message="Select a valid date and time.")],
    )
