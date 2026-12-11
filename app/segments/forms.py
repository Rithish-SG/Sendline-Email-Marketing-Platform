from flask_wtf import FlaskForm
from wtforms import SelectMultipleField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional


class SegmentForm(FlaskForm):
    """Create or rename an audience segment."""

    name = StringField(
        "Segment Name",
        validators=[
            DataRequired(message="Segment name is required."),
            Length(max=120, message="Segment name must be 120 characters or fewer."),
        ],
    )
    description = TextAreaField(
        "Description",
        validators=[Optional(), Length(max=500)],
    )


class SegmentAssignMembersForm(FlaskForm):
    """Assign one or more owned subscribers to a segment."""

    subscriber_ids = SelectMultipleField(
        "Select Subscribers to Add",
        coerce=int,
        validators=[DataRequired(message="Select at least one subscriber.")],
    )
