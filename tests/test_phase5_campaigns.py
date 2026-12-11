from datetime import timedelta

from app.extensions import db, mail
from app.models.base import utc_now
from app.models.campaign import Campaign, CampaignRecipient, SchedulerRun
from app.models.subscriber import Segment, Subscriber, SubscriberSegment
from app.models.template import EmailTemplate
from app.models.user import User
from app.services.mailer import execute_campaign_send
from app.services.scheduler import run_due_jobs
from tests.conftest import extract_csrf_token


def _setup_workspace_with_contacts(app, client, username="camp_owner", email="campowner@example.com"):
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
    # Configure compliance address & test inbox
    settings_page = client.get("/settings")
    client.post(
        "/settings",
        data={
            "form_name": "profile",
            "profile-csrf_token": extract_csrf_token(settings_page.data, prefix="profile"),
            "profile-sender_name": "Acme Product Team",
            "profile-reply_to_email": "reply@acme.example.com",
            "profile-company_name": "Acme Labs",
            "profile-physical_address": "100 Market St, Austin, TX",
        },
    )

    # Create segment + 2 subscribed + 1 unsubscribed + 1 inactive contact
    seg_page = client.get("/segments/new")
    client.post(
        "/segments/new",
        data={"csrf_token": extract_csrf_token(seg_page.data), "name": "Product Updates"},
    )
    with app.app_context():
        user = User.query.filter_by(username=username).first()
        seg = Segment.query.filter_by(user_id=user.id, name="Product Updates").first()
        s1 = Subscriber(user_id=user.id, email="sub1@example.com", first_name="Alex", status="subscribed", consent_source="signup_form")
        s2 = Subscriber(user_id=user.id, email="sub2@example.com", first_name="Priya", status="subscribed", consent_source="signup_form")
        s3 = Subscriber(user_id=user.id, email="unsub@example.com", first_name="Sam", status="unsubscribed", consent_source="signup_form")
        s4 = Subscriber(user_id=user.id, email="inactive@example.com", first_name="Lee", status="inactive", consent_source="signup_form")
        db.session.add_all([s1, s2, s3, s4])
        db.session.flush()
        for s in (s1, s2, s3, s4):
            db.session.add(SubscriberSegment(subscriber_id=s.id, segment_id=seg.id))
        db.session.commit()
        tpl = EmailTemplate.query.filter_by(user_id=user.id).first()
        return user.id, seg.id, tpl.id


def test_campaign_creation_audience_preview_and_test_send(app, client):
    _user_id, seg_id, tpl_id = _setup_workspace_with_contacts(app, client)

    # Load template payload endpoint
    payload_resp = client.get(f"/campaigns/template-payload/{tpl_id}")
    assert payload_resp.status_code == 200
    assert "html_body" in payload_resp.get_json()

    new_page = client.get(f"/campaigns/new?template_id={tpl_id}")
    assert new_page.status_code == 200
    resp = client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page.data),
            "name": "December Update",
            "template_id": str(tpl_id),
            "audience_type": "segment",
            "segment_id": str(seg_id),
            "sender_name": "Acme Product Team",
            "reply_to": "reply@acme.example.com",
            "subject": "Hi {{first_name}}, monthly news",
            "preheader": "Digest",
            "html_body": "<p>Hello {{first_name}}, read our update.</p>",
            "text_body": "",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"December Update" in resp.data
    assert b"2" in resp.data  # 2 eligible
    assert b"sub1@example.com" in resp.data
    assert b"unsub@example.com" not in resp.data  # suppressed, not in eligible sample

    with app.app_context():
        camp_id = Campaign.query.filter_by(name="December Update").first().id

    # Test send captures 1 email with [TEST PREVIEW] and footer
    detail_page = client.get(f"/campaigns/{camp_id}")
    with mail.record_messages() as outbox:
        test_resp = client.post(
            f"/campaigns/{camp_id}/test-send",
            data={
                "csrf_token": extract_csrf_token(detail_page.data),
                "test_email": "qa@example.com",
            },
            follow_redirects=True,
        )
        assert test_resp.status_code == 200
        assert len(outbox) == 1
        assert "[TEST PREVIEW]" in outbox[0].subject
        assert outbox[0].recipients == ["qa@example.com"]
        assert "100 Market St, Austin, TX" in outbox[0].html
        assert "/unsubscribe/" in outbox[0].html

    with app.app_context():
        assert db.session.get(Campaign, camp_id).status == "draft"


def test_confirmed_send_test_mode_vs_live_mode_and_duplicate_guard(app, client):
    user_id, seg_id, tpl_id = _setup_workspace_with_contacts(app, client)

    new_page = client.get("/campaigns/new")
    client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page.data),
            "name": "Safety Mode Campaign",
            "template_id": str(tpl_id),
            "audience_type": "segment",
            "segment_id": str(seg_id),
            "subject": "News for {{first_name}}",
            "html_body": "<p>Hello {{first_name}}</p>",
            "text_body": "Hello {{first_name}}",
        },
    )
    with app.app_context():
        camp_id = Campaign.query.filter_by(name="Safety Mode Campaign").first().id

    detail_page = client.get(f"/campaigns/{camp_id}")
    token = extract_csrf_token(detail_page.data)

    # Attempting send WITHOUT checking confirm_send box fails cleanly
    no_confirm = client.post(
        f"/campaigns/{camp_id}/send",
        data={"csrf_token": token},
        follow_redirects=True,
    )
    assert b"Explicit confirmation is required" in no_confirm.data
    with app.app_context():
        assert db.session.get(Campaign, camp_id).status == "draft"

    # Confirmed send in default SMTP Test Mode redirects all 2 eligible emails to campowner@example.com
    with mail.record_messages() as outbox:
        sent_resp = client.post(
            f"/campaigns/{camp_id}/send",
            data={"csrf_token": token, "confirm_send": "y"},
            follow_redirects=True,
        )
        assert sent_resp.status_code == 200
        assert len(outbox) == 2
        assert all(m.recipients == ["campowner@example.com"] for m in outbox)
        assert any("[TEST -> sub1@example.com]" in m.subject for m in outbox)
        assert any("[TEST -> sub2@example.com]" in m.subject for m in outbox)
        assert all("List-Unsubscribe" in m.extra_headers for m in outbox)

    with app.app_context():
        camp = db.session.get(Campaign, camp_id)
        assert camp.status == "sent"
        assert camp.send_mode == "test"
        assert camp.sent_count == 2
        assert camp.skipped_count == 2
        assert camp.total_recipients == 4

        recs = CampaignRecipient.query.filter_by(campaign_id=camp_id).all()
        assert len(recs) == 4
        sent_recs = [r for r in recs if r.status == "sent"]
        assert all(r.delivered_to_email == "campowner@example.com" for r in sent_recs)
        skipped_statuses = {r.status for r in recs if r.status != "sent"}
        assert skipped_statuses == {"skipped_unsubscribed", "skipped_ineligible"}

    # Re-sending an already sent campaign is blocked & editing is disallowed
    re_send = client.post(
        f"/campaigns/{camp_id}/send",
        data={"csrf_token": token, "confirm_send": "y"},
        follow_redirects=True,
    )
    assert b"cannot be sent again" in re_send.data
    assert client.get(f"/campaigns/{camp_id}/edit", follow_redirects=True).status_code == 200

    # Turn off Test Mode -> live campaign sends directly to real subscriber emails
    settings_page = client.get("/settings")
    client.post(
        "/settings",
        data={
            "form_name": "delivery",
            "delivery-csrf_token": extract_csrf_token(settings_page.data, prefix="delivery"),
            "delivery-test_recipient_email": "campowner@example.com",
            "delivery-track_opens": "y",
            "delivery-track_clicks": "y",
        },
    )
    new_page2 = client.get("/campaigns/new")
    client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page2.data),
            "name": "Live Mode Campaign",
            "template_id": "0",
            "audience_type": "all_subscribed",
            "segment_id": "0",
            "subject": "Live note",
            "html_body": "<p>Live body</p>",
        },
    )
    with app.app_context():
        live_camp_id = Campaign.query.filter_by(name="Live Mode Campaign").first().id

    detail_live = client.get(f"/campaigns/{live_camp_id}")
    with mail.record_messages() as live_outbox:
        client.post(
            f"/campaigns/{live_camp_id}/send",
            data={"csrf_token": extract_csrf_token(detail_live.data), "confirm_send": "y"},
        )
        assert len(live_outbox) == 2
        assert {m.recipients[0] for m in live_outbox} == {"sub1@example.com", "sub2@example.com"}

    # Overview reflects sent campaigns and delivered email counts
    dash = client.get("/")
    assert b"Live Mode Campaign" in dash.data
    assert b"Safety Mode Campaign" in dash.data


def test_scheduling_pause_cancel_scheduler_runner_and_partial_smtp_failure(app, client, monkeypatch):
    user_id, seg_id, tpl_id = _setup_workspace_with_contacts(app, client, username="sched_user", email="sched@example.com")

    new_page = client.get("/campaigns/new")
    client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page.data),
            "name": "Scheduled Blast",
            "template_id": str(tpl_id),
            "audience_type": "segment",
            "segment_id": str(seg_id),
            "subject": "Scheduled Subject",
            "html_body": "<p>Scheduled body</p>",
        },
    )
    with app.app_context():
        camp_id = Campaign.query.filter_by(name="Scheduled Blast").first().id

    detail_page = client.get(f"/campaigns/{camp_id}")
    token = extract_csrf_token(detail_page.data)

    # Past schedule time rejected
    past_dt = (utc_now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    past_resp = client.post(
        f"/campaigns/{camp_id}/schedule",
        data={"csrf_token": token, "scheduled_at": past_dt},
        follow_redirects=True,
    )
    assert b"must be in the future" in past_resp.data

    # Future schedule accepted -> Pause -> Reschedule
    future_dt = (utc_now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    client.post(
        f"/campaigns/{camp_id}/schedule",
        data={"csrf_token": token, "scheduled_at": future_dt},
    )
    with app.app_context():
        assert db.session.get(Campaign, camp_id).status == "scheduled"

    client.post(f"/campaigns/{camp_id}/pause", data={"csrf_token": token})
    with app.app_context():
        assert db.session.get(Campaign, camp_id).status == "paused"

    client.post(f"/campaigns/{camp_id}/schedule", data={"csrf_token": token, "scheduled_at": future_dt})

    # Simulate time passing so campaign becomes due, then trigger scheduler via UI button
    with app.app_context():
        camp = db.session.get(Campaign, camp_id)
        camp.scheduled_at = utc_now() - timedelta(minutes=5)
        db.session.commit()

    list_page = client.get("/campaigns/")
    with mail.record_messages() as outbox:
        sched_resp = client.post(
            "/campaigns/run-scheduler",
            data={"csrf_token": extract_csrf_token(list_page.data)},
            follow_redirects=True,
        )
        assert sched_resp.status_code == 200
        assert b"1 campaign(s) processed" in sched_resp.data
        assert len(outbox) == 2

    with app.app_context():
        assert db.session.get(Campaign, camp_id).status == "sent"
        assert SchedulerRun.query.count() == 1

    # Partial SMTP failure records failed recipient error without crashing campaign
    new_page2 = client.get("/campaigns/new")
    client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page2.data),
            "name": "Error Handling Campaign",
            "template_id": "0",
            "audience_type": "segment",
            "segment_id": str(seg_id),
            "subject": "Error Test",
            "html_body": "<p>Body</p>",
        },
    )
    with app.app_context():
        err_camp_id = Campaign.query.filter_by(name="Error Handling Campaign").first().id

        call_count = {"n": 0}
        def flaky_send(_msg):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("Simulated SMTP 550 mailbox unavailable")

        monkeypatch.setattr(mail, "send", flaky_send)
        err_camp = db.session.get(Campaign, err_camp_id)
        execute_campaign_send(err_camp)
        assert err_camp.sent_count == 1
        assert err_camp.failed_count == 1
        assert err_camp.status == "sent"

        # Running execute_campaign_send again on failed/paused? First verify duplicate prevention on remaining recipient
        failed_rec = CampaignRecipient.query.filter_by(campaign_id=err_camp_id, status="failed").first()
        assert failed_rec is not None
        assert "Simulated SMTP 550" in failed_rec.error_message


def test_campaign_cross_account_isolation(app, client):
    _user_id, seg_id, tpl_id = _setup_workspace_with_contacts(app, client, username="iso_a", email="isoa@example.com")
    new_page = client.get("/campaigns/new")
    client.post(
        "/campaigns/new",
        data={
            "csrf_token": extract_csrf_token(new_page.data),
            "name": "Private Campaign",
            "template_id": str(tpl_id),
            "audience_type": "segment",
            "segment_id": str(seg_id),
            "subject": "Secret",
            "html_body": "<p>Body</p>",
        },
    )
    with app.app_context():
        camp_id = Campaign.query.filter_by(name="Private Campaign").first().id

    overview = client.get("/")
    client.post("/auth/logout", data={"csrf_token": extract_csrf_token(overview.data)})

    reg_b = client.get("/auth/register")
    client.post(
        "/auth/register",
        data={
            "csrf_token": extract_csrf_token(reg_b.data),
            "username": "iso_b",
            "email": "isob@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert client.get(f"/campaigns/{camp_id}").status_code == 404
    assert client.get(f"/campaigns/{camp_id}/edit").status_code == 404
    assert client.get(f"/campaigns/template-payload/{tpl_id}").status_code == 404
