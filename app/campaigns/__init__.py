from flask import Blueprint

campaigns_bp = Blueprint("campaigns", __name__)

from app.campaigns import routes  # noqa: E402, F401
