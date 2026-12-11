import re

import pytest

from app import create_app
from app.extensions import db as _db


@pytest.fixture()
def app():
    """Create and configure a fresh isolated Flask app per test."""
    flask_app = create_app("testing")
    with flask_app.app_context():
        _db.create_all()
        yield flask_app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def extract_csrf_token(html_bytes: bytes, prefix: str = "") -> str:
    """Extract CSRF token from rendered HTML form."""
    html = html_bytes.decode("utf-8", errors="ignore")
    field_name = f"{prefix}-csrf_token" if prefix else "csrf_token"
    match = re.search(
        rf'name="{re.escape(field_name)}"[^>]*value="([^"]+)"',
        html,
    )
    if not match:
        match = re.search(
            rf'value="([^"]+)"[^>]*name="{re.escape(field_name)}"',
            html,
        )
    assert match is not None, f"Could not find CSRF token field {field_name!r}"
    return match.group(1)
