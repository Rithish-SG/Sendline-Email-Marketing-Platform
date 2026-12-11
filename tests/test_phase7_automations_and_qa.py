from datetime import timedelta

from app.extensions import db, mail
from app.models.automation import (
    AutomationSequence,
    SequenceEnrollment,
    SequenceExecutionLog,
)
from app.models.base import utc_now
from app.models.subscriber import Segment, Subscriber
from app.models.user import User
from app.services.scheduler import run_due_jobs
from scripts.seed_demo import seed_demo_data
from tests.conftest import extract_csrf_token


def _register_and_login(client, username="auto_owner", email="auto@example.com"):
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


def test_sequence_creation_auto_enrollment_multi_step_execution_and_unsubscribe_exit(app, client):
    _register_and_login(client)

    # Create sequence with trigger subscriber_added
    new_seq = client.get("/automations/new")
    assert new_seq.status_code == 200
    resp = client.post(
        "/automations/new",
        data={
            "csrf_token": extract_csrf_token(new_seq.data),
            "name": "Welcome Drip",
            "description": "Two-step onboarding",
            "trigger_type": "subscriber_added",
            "trigger_segment_id": "0",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Welcome Drip" in resp.data

    with app.app_context():
        seq_id = AutomationSequence.query.filter_by(name="Welcome Drip").first().id

    # Cannot activate with 0 steps
    detail_page = client.get(f"/automations/{seq_id}")
    token = extract_csrf_token(detail_page.data)
    no_steps_resp = client.post(
        f"/automations/{seq_id}/toggle",
        data={"csrf_token": token},
        follow_redirects=True,
    )
    assert b"Add at least one email step" in no_steps_resp.data

    # Add Step 1 (immediate) and Step 2 (1 day delay)
    client.post(
        f"/automations/{seq_id}/steps/add",
        data={
            "csrf_token": token,
            "template_id": "0",
            "delay_value": "0",
            "delay_unit": "minutes",
            "subject": "Step 1 Welcome {{first_name}}",
            "html_body": "<p>Welcome {{first_name}}!</p>",
            "text_body": "",
        },
    )
    client.post(
        f"/automations/{seq_id}/steps/add",
        data={
            "csrf_token": token,
            "template_id": "0",
            "delay_value": "1",
            "delay_unit": "days",
            "subject": "Step 2 Follow-up {{first_name}}",
            "html_body": "<p>Checking in, {{first_name}}.</p>",
            "text_body": "",
        },
    )

    # Activate sequence
    client.post(f"/automations/{seq_id}/toggle", data={"csrf_token": token})
    with app.app_context():
        assert db.session.get(AutomationSequence, seq_id).status == "active"

    # Adding two subscribers triggers automatic enrollment
    sub_page = client.get("/subscribers/new")
    sub_token = extract_csrf_token(sub_page.data)
    client.post(
        "/subscribers/new",
        data={
            "csrf_token": sub_token,
            "email": "alice.auto@example.com",
            "first_name": "Alice",
            "consent_source": "signup_form",
            "consent_confirmed": "y",
        },
    )
    client.post(
        "/subscribers/new",
        data={
            "csrf_token": sub_token,
            "email": "bob.auto@example.com",
            "first_name": "Bob",
            "consent_source": "signup_form",
            "consent_confirmed": "y",
        },
    )

    with app.app_context():
        enrs = SequenceEnrollment.query.filter_by(sequence_id=seq_id).all()
        assert len(enrs) == 2
        # Make both due immediately for deterministic test execution
        for e in enrs:
            e.next_run_at = utc_now() - timedelta(seconds=10)
        db.session.commit()

    # Run due automation steps via UI endpoint -> Step 1 sends to both in Test Mode
    with mail.record_messages() as outbox:
        run_resp = client.post(
            "/automations/run-due",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        assert run_resp.status_code == 200
        assert b"2 sequence step(s) executed" in run_resp.data
        assert len(outbox) == 2
        assert all("[Automation] Step 1 Welcome" in m.subject for m in outbox)
        assert all(m.recipients == ["auto@example.com"] for m in outbox)

    # Bob unsubscribes before Step 2 becomes due
    with app.app_context():
        bob = Subscriber.query.filter_by(email="bob.auto@example.com").first()
        bob_token = bob.unsubscribe_token
    unsub_page = client.get(f"/unsubscribe/{bob_token}")
    client.post(
        f"/unsubscribe/{bob_token}",
        data={"csrf_token": extract_csrf_token(unsub_page.data)},
    )

    # Advance Step 2 next_run_at into past -> Alice completes Step 2, Bob exits safely
    with app.app_context():
        for enr in SequenceEnrollment.query.filter_by(sequence_id=seq_id).all():
            enr.next_run_at = utc_now() - timedelta(seconds=10)
        db.session.commit()

        with mail.record_messages() as step2_outbox:
            run_due_jobs(trigger_source="cli_worker")
            assert len(step2_outbox) == 1
            assert "Step 2 Follow-up Alice" in step2_outbox[0].subject

        alice_sub = Subscriber.query.filter_by(email="alice.auto@example.com").first()
        bob_sub = Subscriber.query.filter_by(email="bob.auto@example.com").first()
        alice_enr = SequenceEnrollment.query.filter_by(
            sequence_id=seq_id, subscriber_id=alice_sub.id
        ).first()
        bob_enr = SequenceEnrollment.query.filter_by(
            sequence_id=seq_id, subscriber_id=bob_sub.id
        ).first()
        assert alice_enr.status == "completed"
        assert alice_enr.current_step_order == 2
        assert bob_enr.status == "exited_unsubscribed"
        assert (
            SequenceExecutionLog.query.filter_by(
                enrollment_id=bob_enr.id, status="skipped_unsubscribed"
            ).count()
            == 1
        )


def test_segment_joined_trigger_and_cross_account_isolation(app, client):
    _register_and_login(client, username="seg_auto", email="segauto@example.com")

    seg_page = client.get("/segments/new")
    client.post(
        "/segments/new",
        data={"csrf_token": extract_csrf_token(seg_page.data), "name": "VIP Club"},
    )
    sub_page = client.get("/subscribers/new")
    client.post(
        "/subscribers/new",
        data={
            "csrf_token": extract_csrf_token(sub_page.data),
            "email": "vip@example.com",
            "consent_source": "manual_verified",
            "consent_confirmed": "y",
        },
    )

    with app.app_context():
        seg_id = Segment.query.filter_by(name="VIP Club").first().id
        sub_id = Subscriber.query.filter_by(email="vip@example.com").first().id

    new_seq = client.get("/automations/new")
    client.post(
        "/automations/new",
        data={
            "csrf_token": extract_csrf_token(new_seq.data),
            "name": "VIP Onboarding",
            "trigger_type": "segment_joined",
            "trigger_segment_id": str(seg_id),
        },
    )
    with app.app_context():
        seq_id = AutomationSequence.query.filter_by(name="VIP Onboarding").first().id

    detail_seq = client.get(f"/automations/{seq_id}")
    seq_token = extract_csrf_token(detail_seq.data)
    client.post(
        f"/automations/{seq_id}/steps/add",
        data={
            "csrf_token": seq_token,
            "template_id": "0",
            "delay_value": "0",
            "delay_unit": "minutes",
            "subject": "VIP Step 1",
            "html_body": "<p>VIP Access</p>",
        },
    )
    client.post(f"/automations/{seq_id}/toggle", data={"csrf_token": seq_token})

    # Assign vip@example.com to VIP Club segment -> triggers enrollment automatically
    seg_detail = client.get(f"/segments/{seg_id}")
    client.post(
        f"/segments/{seg_id}/members/add",
        data={
            "csrf_token": extract_csrf_token(seg_detail.data),
            "subscriber_ids": [str(sub_id)],
        },
    )
    with app.app_context():
        assert (
            SequenceEnrollment.query.filter_by(
                sequence_id=seq_id, subscriber_id=sub_id
            ).count()
            == 1
        )

    # Sidebar has zero remaining placeholder links
    overview = client.get("/")
    assert b"is-upcoming" not in overview.data

    # Cross-account isolation
    client.post("/auth/logout", data={"csrf_token": extract_csrf_token(overview.data)})
    _register_and_login(client, username="other_auto", email="otherauto@example.com")
    assert client.get(f"/automations/{seq_id}").status_code == 404


def test_seed_demo_data_is_idempotent_and_uses_safe_sample_flags(app):
    with app.app_context():
        assert seed_demo_data() is True
        assert seed_demo_data() is False  # idempotent
        demo_user = User.query.filter_by(username="demo_user").first()
        assert demo_user is not None
        assert demo_user.settings.test_mode_enabled is True
        assert Subscriber.query.filter_by(user_id=demo_user.id, is_sample_data=True).count() == 8
        assert AutomationSequence.query.filter_by(user_id=demo_user.id, is_sample_data=True).count() == 1
