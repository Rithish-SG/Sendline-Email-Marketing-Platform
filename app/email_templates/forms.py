from flask_wtf import FlaskForm
from wtforms import SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional


class EmailTemplateForm(FlaskForm):
    """Create or edit a reusable email template."""

    name = StringField(
        "Template Name",
        validators=[
            DataRequired(message="Template name is required."),
            Length(max=150),
        ],
    )
    category = SelectField(
        "Category",
        choices=[
            ("newsletter", "Newsletter"),
            ("onboarding", "Onboarding"),
            ("announcement", "Announcement"),
            ("promotion", "Promotion"),
            ("general", "General"),
        ],
        default="general",
    )
    subject = StringField(
        "Default Subject Line",
        validators=[
            DataRequired(message="Subject line is required."),
            Length(max=255),
        ],
    )
    preheader = StringField(
        "Preheader Text",
        validators=[Optional(), Length(max=255)],
    )
    html_body = TextAreaField(
        "HTML Content",
        validators=[DataRequired(message="HTML content is required.")],
    )
    text_body = TextAreaField(
        "Plain-Text Content",
        validators=[Optional()],
    )
