from flask import Blueprint

automations_bp = Blueprint("automations", __name__)

from app.automations import routes  # noqa: E402, F401
