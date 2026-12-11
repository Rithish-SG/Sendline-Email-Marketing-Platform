from app.extensions import db, mail
from app.models.campaign import Campaign, CampaignRecipient
from app.models.subscriber import Subscriber
from app.models.tracking import CampaignClick, CampaignOpen, CampaignTrackedLink
from app.models.user import User
from tests.conftest import extract_csrf_token


def _setup_and_send_campaign(app, client, username="trk_user", email="trk@example.com"):
    reg = client.get("/auth/register")
    client.post(
        "/auth/register",
        data={
            "csrf_token": extract_csrf_token(reg.data),
            "username": username,
            "email": email,
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    with app.app_context():
        user = User.query.filter_by(username=username).first()
        s1 = Subscriber(
            user_id=user.id,
            email="r1@example.com",
            first_name="R1",
            status="subscribed",
            consent_source="signup_form",
        )
        s2 = Subscriber(
            user_id=user.id,
            email="r2@example.com",
            first_name="R2",
            status="subscribed",
            consent_source="signup_form",
        )
        db.session.add_all([s1, s2])
        db.session.commit()

    new_page = client.get("/campaigns/new")
    client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page.data),
            "name": "Tracked Newsletter",
            "template_id": "0",
            "audience_type": "all_subscribed",
            "segment_id": "0",
            "subject": "Release =CMD|Test",
            "html_body": '<p>Read <a href="https://example.com/blog?a=1&b=2">our blog</a>.</p>',
        },
    )
    with app.app_context():
        camp_id = Campaign.query.filter_by(name="Tracked Newsletter").first().id

    detail_page = client.get(f"/campaigns/{camp_id}")
    with mail.record_messages() as outbox:
        client.post(
            f"/campaigns/{camp_id}/send",
            data={"csrf_token": extract_csrf_token(detail_page.data), "confirm_send": "y"},
        )
        assert len(outbox) == 2

    return camp_id, outbox


def test_tracking_pixel_click_redirect_and_report_calculations(app, client):
    camp_id, outbox = _setup_and_send_campaign(app, client)

    with app.app_context():
        recs = CampaignRecipient.query.filter_by(campaign_id=camp_id).order_by(CampaignRecipient.id.asc()).all()
        links = CampaignTrackedLink.query.filter_by(campaign_id=camp_id).all()
        assert len(recs) == 2
        assert len(links) == 1
        assert links[0].original_url == "https://example.com/blog?a=1&b=2"
        r1_token = recs[0].tracking_token
        r2_token = recs[1].tracking_token
        link_token = links[0].link_token

    # Outgoing HTML contains tracking pixel & tracked click URL, while preserving /unsubscribe/ direct URL
    assert f"/t/o/{r1_token}.gif" in outbox[0].html
    assert f"/t/c/{r1_token}/{link_token}" in outbox[0].html
    assert "/unsubscribe/" in outbox[0].html

    # Simulate recipient 1 opening twice (one via Gmail proxy UA) -> unique_opens=1, total_opens=2
    open1 = client.get(
        f"/t/o/{r1_token}.gif",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) GoogleImageProxy"},
    )
    assert open1.status_code == 200
    assert open1.mimetype == "image/gif"
    assert open1.data.startswith(b"GIF89a")

    open2 = client.get(f"/t/o/{r1_token}.gif")
    assert open2.status_code == 200

    # Simulate recipient 1 clicking twice -> unique_clicks=1, total_clicks=2
    click1 = client.get(f"/t/c/{r1_token}/{link_token}", follow_redirects=False)
    assert click1.status_code == 302
    assert click1.headers["Location"] == "https://example.com/blog?a=1&b=2"

    click2 = client.get(f"/t/c/{r1_token}/{link_token}", follow_redirects=False)
    assert click2.status_code == 302

    # Invalid link token returns 404 (open-redirect protection)
    assert client.get(f"/t/c/{r1_token}/bad-link-token").status_code == 404
    assert client.get(f"/t/c/bad-rec-token/{link_token}").status_code == 404

    with app.app_context():
        camp = db.session.get(Campaign, camp_id)
        assert camp.sent_count == 2
        assert camp.unique_opens == 1
        assert camp.total_opens == 2
        assert camp.unique_clicks == 1
        assert camp.total_clicks == 2
        assert camp.estimated_open_rate == 50.0
        assert camp.click_rate == 50.0
        assert CampaignOpen.query.filter_by(campaign_id=camp_id, is_proxy_suspected=True).count() == 1
        assert CampaignClick.query.filter_by(campaign_id=camp_id).count() == 2

    # Verify Dashboard KPIs & JSON API return real calculated metrics
    dash = client.get("/")
    assert dash.status_code == 200
    assert b"50.0%" in dash.data

    perf_json = client.get("/api/dashboard/performance?range=30d").get_json()
    assert len(perf_json["labels"]) == 1
    assert perf_json["sent"] == [2]
    assert perf_json["unique_opens"] == [1]
    assert perf_json["unique_clicks"] == [1]

    # Verify Reports Index, Campaign Report Detail, & CSV Export
    reports_index = client.get("/reports/")
    assert reports_index.status_code == 200
    assert b"Tracked Newsletter" in reports_index.data
    assert b"50.0%" in reports_index.data

    detail_report = client.get(f"/reports/campaigns/{camp_id}")
    assert detail_report.status_code == 200
    assert b"https://example.com/blog?a=1&amp;b=2" in detail_report.data or b"https://example.com/blog?a=1&b=2" in detail_report.data
    assert b"proxy signatures" in detail_report.data

    # Filter clicked recipients only
    clicked_only = client.get(f"/reports/campaigns/{camp_id}?filter=clicked")
    assert b"r1@example.com" in clicked_only.data
    assert b"r2@example.com" not in clicked_only.data

    # CSV export includes recipient rows and serves charts.js cleanly
    csv_resp = client.get(f"/reports/campaigns/{camp_id}/export.csv")
    assert csv_resp.status_code == 200
    assert b"r1@example.com" in csv_resp.data
    assert b",2," in csv_resp.data
    assert client.get("/static/js/charts.js").status_code == 200


def test_tracking_respects_settings_toggles_and_report_isolation(app, client):
    reg = client.get("/auth/register")
    client.post(
        "/auth/register",
        data={
            "csrf_token": extract_csrf_token(reg.data),
            "username": "notrk_user",
            "email": "notrk@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    # Disable open & click tracking in Settings
    settings_page = client.get("/settings")
    client.post(
        "/settings",
        data={
            "form_name": "delivery",
            "delivery-csrf_token": extract_csrf_token(settings_page.data, prefix="delivery"),
            "delivery-test_mode_enabled": "y",
            "delivery-test_recipient_email": "notrk@example.com",
        },
    )
    with app.app_context():
        user = User.query.filter_by(username="notrk_user").first()
        db.session.add(
            Subscriber(
                user_id=user.id,
                email="sub@example.com",
                status="subscribed",
                consent_source="signup_form",
            )
        )
        db.session.commit()

    new_page = client.get("/campaigns/new")
    client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page.data),
            "name": "Untracked Campaign",
            "template_id": "0",
            "audience_type": "all_subscribed",
            "segment_id": "0",
            "subject": "Plain Note",
            "html_body": '<p>Visit <a href="https://example.com/plain">site</a>.</p>',
        },
    )
    with app.app_context():
        camp_id = Campaign.query.filter_by(name="Untracked Campaign").first().id

    detail_page = client.get(f"/campaigns/{camp_id}")
    with mail.record_messages() as outbox:
        client.post(
            f"/campaigns/{camp_id}/send",
            data={"csrf_token": extract_csrf_token(detail_page.data), "confirm_send": "y"},
        )
        assert "/t/o/" not in outbox[0].html
        assert "/t/c/" not in outbox[0].html
        assert "https://example.com/plain" in outbox[0].html

    # Cross-account isolation on reports & CSV export
    overview = client.get("/")
    client.post("/auth/logout", data={"csrf_token": extract_csrf_token(overview.data)})
    reg_b = client.get("/auth/register")
    client.post(
        "/auth/register",
        data={
            "csrf_token": extract_csrf_token(reg_b.data),
            "username": "other_rep",
            "email": "otherrep@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert client.get(f"/reports/campaigns/{camp_id}").status_code == 404
    assert client.get(f"/reports/campaigns/{camp_id}/export.csv").status_code == 404
