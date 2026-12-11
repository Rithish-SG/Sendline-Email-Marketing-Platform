from sqlalchemy.dialects import mysql

from app.extensions import db
from app.models.base import PKType, TimestampMixin, utc_now

RichTextType = db.Text().with_variant(mysql.MEDIUMTEXT(), "mysql")


class AutomationSequence(TimestampMixin, db.Model):
    """Multi-step automated email sequence triggered by subscriber lifecycle events."""

    __tablename__ = "automation_sequences"
    __table_args__ = (db.Index("ix_seq_user_status", "user_id", "status"),)

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    user_id = db.Column(
        PKType,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.String(500), nullable=True)
    trigger_type = db.Column(
        db.Enum(
            "subscriber_added",
            "segment_joined",
            "manual_enroll",
            name="sequence_trigger_type",
        ),
        nullable=False,
        default="subscriber_added",
    )
    trigger_segment_id = db.Column(
        PKType,
        db.ForeignKey("segments.id", ondelete="SET NULL"),
        nullable=True,
    )
    status = db.Column(
        db.Enum("draft", "active", "paused", name="sequence_status"),
        nullable=False,
        default="draft",
    )
    is_sample_data = db.Column(db.Boolean, nullable=False, default=False)

    owner = db.relationship("User", back_populates="automation_sequences")
    trigger_segment = db.relationship("Segment")
    steps = db.relationship(
        "SequenceEmail",
        back_populates="sequence",
        order_by="SequenceEmail.step_order.asc()",
        cascade="all, delete-orphan",
    )
    enrollments = db.relationship(
        "SequenceEnrollment",
        back_populates="sequence",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<AutomationSequence id={self.id} name={self.name!r} status={self.status!r}>"


class SequenceEmail(TimestampMixin, db.Model):
    """Ordered email step with delay inside an AutomationSequence."""

    __tablename__ = "sequence_emails"
    __table_args__ = (
        db.UniqueConstraint("sequence_id", "step_order", name="uq_seq_step_order"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    sequence_id = db.Column(
        PKType,
        db.ForeignKey("automation_sequences.id", ondelete="CASCADE"),
        nullable=False,
    )
    template_id = db.Column(
        PKType,
        db.ForeignKey("email_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    step_order = db.Column(db.Integer, nullable=False)
    delay_value = db.Column(db.Integer, nullable=False, default=0)
    delay_unit = db.Column(
        db.Enum("minutes", "hours", "days", name="sequence_delay_unit"),
        nullable=False,
        default="days",
    )
    subject = db.Column(db.String(255), nullable=False)
    html_body = db.Column(RichTextType, nullable=False)
    text_body = db.Column(RichTextType, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    sequence = db.relationship("AutomationSequence", back_populates="steps")
    template = db.relationship("EmailTemplate")

    @property
    def delay_label(self) -> str:
        if self.delay_value == 0:
            return "Immediately"
        unit = self.delay_unit[:-1] if self.delay_value == 1 else self.delay_unit
        return f"After {self.delay_value} {unit}"


class SequenceEnrollment(db.Model):
    """Tracks each subscriber's step progress inside an automation sequence."""

    __tablename__ = "sequence_enrollments"
    __table_args__ = (
        db.UniqueConstraint("sequence_id", "subscriber_id", name="uq_seq_enrollment"),
        db.Index("ix_seq_enroll_due", "status", "next_run_at"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    sequence_id = db.Column(
        PKType,
        db.ForeignKey("automation_sequences.id", ondelete="CASCADE"),
        nullable=False,
    )
    subscriber_id = db.Column(
        PKType,
        db.ForeignKey("subscribers.id", ondelete="CASCADE"),
        nullable=False,
    )
    current_step_order = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(
        db.Enum(
            "active",
            "completed",
            "paused",
            "exited_unsubscribed",
            "failed",
            name="sequence_enrollment_status",
        ),
        nullable=False,
        default="active",
    )
    next_run_at = db.Column(db.DateTime, nullable=True)
    enrolled_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    completed_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.Text, nullable=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    sequence = db.relationship("AutomationSequence", back_populates="enrollments")
    subscriber = db.relationship("Subscriber")
    logs = db.relationship(
        "SequenceExecutionLog",
        back_populates="enrollment",
        cascade="all, delete-orphan",
    )


class SequenceExecutionLog(db.Model):
    """Auditable execution history for every automation step attempt."""

    __tablename__ = "sequence_execution_logs"
    __table_args__ = (
        db.Index("ix_seq_log_enrollment", "enrollment_id", "executed_at"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    enrollment_id = db.Column(
        PKType,
        db.ForeignKey("sequence_enrollments.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence_email_id = db.Column(
        PKType,
        db.ForeignKey("sequence_emails.id", ondelete="CASCADE"),
        nullable=False,
    )
    status = db.Column(
        db.Enum(
            "sent",
            "failed",
            "skipped_unsubscribed",
            "skipped_inactive",
            name="sequence_log_status",
        ),
        nullable=False,
    )
    delivered_to_email = db.Column(db.String(255), nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    executed_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    enrollment = db.relationship("SequenceEnrollment", back_populates="logs")
    sequence_email = db.relationship("SequenceEmail")
