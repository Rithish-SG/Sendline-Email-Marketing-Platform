from sqlalchemy.dialects import mysql

from app.extensions import db
from app.models.base import PKType, TimestampMixin

# MySQL 8.x supports MEDIUMTEXT (16 MB) for HTML emails; SQLite uses TEXT.
RichTextType = db.Text().with_variant(mysql.MEDIUMTEXT(), "mysql")


class EmailTemplate(TimestampMixin, db.Model):
    """Reusable sanitized email template owned by an authenticated user."""

    __tablename__ = "email_templates"
    __table_args__ = (
        db.UniqueConstraint("user_id", "name", name="uq_templates_user_name"),
        db.Index("ix_templates_user_category", "user_id", "category"),
    )

    id = db.Column(PKType, primary_key=True, autoincrement=True)
    user_id = db.Column(
        PKType,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="general")
    subject = db.Column(db.String(255), nullable=False)
    preheader = db.Column(db.String(255), nullable=True)
    html_body = db.Column(RichTextType, nullable=False)
    text_body = db.Column(RichTextType, nullable=False)
    is_starter = db.Column(db.Boolean, nullable=False, default=False)
    is_sample_data = db.Column(db.Boolean, nullable=False, default=False)

    owner = db.relationship("User", back_populates="email_templates")

    def __repr__(self) -> str:
        return f"<EmailTemplate id={self.id} user_id={self.user_id} name={self.name!r}>"
