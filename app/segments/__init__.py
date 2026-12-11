from flask import Blueprint

segments_bp = Blueprint("segments", __name__)

from app.segments import routes  # noqa: E402, F401
