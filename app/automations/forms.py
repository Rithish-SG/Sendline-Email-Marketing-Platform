from flask_wtf import FlaskForm
from wtforms import IntegerField, SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional, ValidationError


def _strip_text(value: str | None) -> str | None:
    return value.strip() if isinstance(value, str) else value


class SequenceForm(FlaskForm):
    """Create or edit an automation sequence."""

    name = StringField(
        "Sequence Name",
        filters=[_strip_text],
        validators=[DataRequired(message="Sequence name is required."), Length(max=150)],
    )
    description = TextAreaField(
        "Description",
        filters=[_strip_text],
        validators=[Optional(), Length(max=500)],
    )
    trigger_type = SelectField(
        "Enrollment Trigger",
        choices=[
            ("subscriber_added", "When a new subscriber is added"),
            ("segment_joined", "When a subscriber joins a specific segment"),
            ("manual_enroll", "Manual enrollment only"),
        ],
        default="subscriber_added",
    )
    trigger_segment_id = SelectField("Trigger Segment", coerce=int, default=0)

    def validate_trigger_segment_id(self, field):
        if self.trigger_type.data == "segment_joined" and (not field.data or field.data <= 0):
            raise ValidationError("Select a segment for the 'segment joined' trigger.")


class SequenceStepForm(FlaskForm):
    """Add an ordered email step with delay to an automation sequence."""

    template_id = SelectField("Load from Template (Optional)", coerce=int, default=0)
    delay_value = IntegerField(
        "Delay Before Sending",
        default=0,
        validators=[NumberRange(min=0, max=365, message="Delay must be between 0 and 365.")],
    )
    delay_unit = SelectField(
        "Delay Unit",
        choices=[
            ("minutes", "Minutes"),
            ("hours", "Hours"),
            ("days", "Days"),
        ],
        default="days",
    )
    subject = StringField(
        "Email Subject",
        filters=[_strip_text],
        validators=[DataRequired(message="Step subject is required."), Length(max=255)],
    )
    html_body = TextAreaField(
        "HTML Email Body",
        validators=[DataRequired(message="Step HTML body is required.")],
    )
    text_body = TextAreaField("Plain-Text Body", validators=[Optional()])


class ManualEnrollForm(FlaskForm):
    """Manually enroll an eligible subscriber into a sequence."""

    subscriber_id = SelectField(
        "Eligible Subscriber",
        coerce=int,
        validators=[DataRequired(message="Select a subscriber to enroll.")],
    )
