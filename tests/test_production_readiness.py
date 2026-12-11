from datetime import timedelta

import pytest

from app import create_app
from app.extensions import db, mail
from app.models.base import utc_now
from app.models.campaign import Campaign, CampaignRecipient
from app.models.subscriber import Subscriber
from app.models.tracking import CampaignTrackedLink
from app.models.user import User, UserSettings
from app.services.mailer import build_external_unsubscribe_url
from app.services.scheduler import run_due_jobs
from app.services.tracking import (
    build_external_tracking_click_url,
    build_external_tracking_open_url,
)
from tests.conftest import extract_csrf_token


def test_production_rejects_missing_or_placeholder_secret_key(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("APP_BASE_URL", "https://mail.example.com")

    # Missing SECRET_KEY
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")

    # Known dev/placeholder secrets and short secrets
    bad_secrets = [
        "dev-only-insecure-change-in-env",
        "replace-with-a-long-random-secret-key",
        "too-short-secret",
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    ]
    for candidate in bad_secrets:
        monkeypatch.setenv("SECRET_KEY", candidate)
        with pytest.raises(RuntimeError) as exc_info:
            create_app("production")
        assert candidate not in str(exc_info.value)


def test_production_requires_valid_https_app_base_url(monkeypatch):
    valid_secret = "prod_K9xP2mQ8vR4wZ7nL3cT6yB1fH5jD0sA9"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("SECRET_KEY", valid_secret)

    for bad_url in [
        "",
        "http://mail.example.com",
        "https://localhost:5000",
        "https://127.0.0.1:5000",
        "not-a-url",
        "ftp://mail.example.com",
        "https://mail.example.com/path?query=1",
    ]:
        monkeypatch.setenv("APP_BASE_URL", bad_url)
        with pytest.raises(RuntimeError, match="APP_BASE_URL"):
            create_app("production")


def test_production_accepts_valid_secret_and_normalizes_https_base_url(monkeypatch):
    valid_secret = "prod_K9xP2mQ8vR4wZ7nL3cT6yB1fH5jD0sA9"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("SECRET_KEY", valid_secret)
    monkeypatch.setenv("APP_BASE_URL", "https://app.example.com///")

    prod_app = create_app("production")
    assert prod_app.config["SECRET_KEY"] == valid_secret
    assert prod_app.config["APP_BASE_URL"] == "https://app.example.com"
    assert prod_app.config["DEBUG"] is False


def test_external_urls_work_outside_http_request_and_respect_app_base_url(app):
    with app.app_context():
        assert (
            build_external_unsubscribe_url("tok-123")
            == "http://localhost:5000/unsubscribe/tok-123"
        )
        assert (
            build_external_tracking_open_url("rec-456")
            == "http://localhost:5000/t/o/rec-456.gif"
        )
        assert (
            build_external_tracking_click_url("rec-456", "lnk-789")
            == "http://localhost:5000/t/c/rec-456/lnk-789"
        )

        app.config["APP_BASE_URL"] = "https://mail.example.com/"
        assert (
            build_external_unsubscribe_url("tok-123")
            == "https://mail.example.com/unsubscribe/tok-123"
        )
        assert (
            build_external_tracking_open_url("rec-456")
            == "https://mail.example.com/t/o/rec-456.gif"
        )
        assert (
            build_external_tracking_click_url("rec-456", "lnk-789")
            == "https://mail.example.com/t/c/rec-456/lnk-789"
        )


def test_production_scheduler_never_emits_localhost_urls(monkeypatch):
    valid_secret = "prod_K9xP2mQ8vR4wZ7nL3cT6yB1fH5jD0sA9"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("SECRET_KEY", valid_secret)
    monkeypatch.setenv("APP_BASE_URL", "https://campaigns.example.org/")

    prod_app = create_app("production")
    prod_app.config["MAIL_SUPPRESS_SEND"] = True

    with prod_app.app_context():
        db.create_all()
        user = User(username="prod_owner", email="owner@example.org", is_active=True)
        user.set_password("StrongPass123!")
        db.session.add(user)
        db.session.flush()
        db.session.add(
            UserSettings(
                user_id=user.id,
                sender_name="Prod Sender",
                physical_address="100 Production Way",
                test_mode_enabled=True,
                test_recipient_email="qa@example.org",
                track_opens=True,
                track_clicks=True,
            )
        )
        sub = Subscriber(
            user_id=user.id,
            email="reader@example.org",
            first_name="Reader",
            status="subscribed",
            consent_source="signup_form",
        )
        db.session.add(sub)
        db.session.flush()

        camp = Campaign(
            user_id=user.id,
            audience_type="all_subscribed",
            name="Prod Scheduled Blast",
            subject="Production Digest",
            html_body='<p>Visit <a href="https://example.org/news">our news</a>.</p>',
            text_body="Visit https://example.org/news",
            status="scheduled",
            scheduled_at=utc_now() - timedelta(minutes=1),
        )
        db.session.add(camp)
        db.session.commit()

        with mail.record_messages() as outbox:
            run = run_due_jobs(trigger_source="cli_worker")
            assert run.campaigns_processed == 1
            assert len(outbox) == 1

            sent_msg = outbox[0]
            rec = CampaignRecipient.query.filter_by(campaign_id=camp.id).first()
            link = CampaignTrackedLink.query.filter_by(campaign_id=camp.id).first()

            assert "localhost" not in sent_msg.html.lower()
            assert "localhost" not in sent_msg.body.lower()
            assert f"https://campaigns.example.org/unsubscribe/{sub.unsubscribe_token}" in sent_msg.html
            assert f"https://campaigns.example.org/t/o/{rec.tracking_token}.gif" in sent_msg.html
            assert f"https://campaigns.example.org/t/c/{rec.tracking_token}/{link.link_token}" in sent_msg.html
            assert sent_msg.extra_headers["List-Unsubscribe"] == (
                f"<https://campaigns.example.org/unsubscribe/{sub.unsubscribe_token}>"
            )

        db.session.remove()
        db.drop_all()


def test_automations_run_due_redirects_to_automations_and_ignores_external_referrer(client):
    reg = client.get("/auth/register")
    client.post(
        "/auth/register",
        data={
            "csrf_token": extract_csrf_token(reg.data),
            "username": "redir_user",
            "email": "redir@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )

    automations_page = client.get("/automations/")
    assert automations_page.status_code == 200
    token = extract_csrf_token(automations_page.data)

    resp = client.post(
        "/automations/run-due",
        data={"csrf_token": token},
        headers={"Referer": "https://evil.example/phish"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/automations/")
    assert "evil.example" not in resp.headers["Location"]
