from flask import Blueprint

subscribers_bp = Blueprint("subscribers", __name__)

from app.subscribers import routes  # noqa: E402, F401
