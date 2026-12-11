from flask import Blueprint

email_templates_bp = Blueprint("email_templates", __name__)

from app.email_templates import routes  # noqa: E402, F401
