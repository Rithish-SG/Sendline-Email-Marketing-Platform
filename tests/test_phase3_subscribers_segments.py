import io

from app.models.subscriber import Segment, Subscriber, SubscriberSegment
from tests.conftest import extract_csrf_token


def _register_and_login(client, username="owner1", email="owner1@example.com"):
    reg_page = client.get("/auth/register")
    token = extract_csrf_token(reg_page.data)
    resp = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "username": username,
            "email": email,
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302


def _logout(client):
    overview = client.get("/")
    token = extract_csrf_token(overview.data)
    client.post("/auth/logout", data={"csrf_token": token})


def test_subscriber_crud_search_filter_and_dashboard_count(app, client):
    _register_and_login(client)

    # Create requires explicit consent confirmation
    new_page = client.get("/subscribers/new")
    assert new_page.status_code == 200
    token = extract_csrf_token(new_page.data)
    no_consent = client.post(
        "/subscribers/new",
        data={
            "csrf_token": token,
            "email": "nocheck@example.com",
            "consent_source": "signup_form",
        },
    )
    assert no_consent.status_code == 200
    assert b"Explicit opt-in confirmation is required" in no_consent.data

    # Create valid subscriber
    ok = client.post(
        "/subscribers/new",
        data={
            "csrf_token": token,
            "email": "Alex.Rivera@Example.com ",
            "first_name": "Alex",
            "last_name": "Rivera",
            "company": "Northwind",
            "consent_source": "signup_form",
            "consent_confirmed": "y",
        },
        follow_redirects=True,
    )
    assert ok.status_code == 200
    assert b"alex.rivera@example.com" in ok.data

    # Dashboard reflects live DB count
    dash = client.get("/")
    assert dash.status_code == 200
    assert b"1 total" in dash.data

    # Edit subscriber and toggle deactivate/reactivate
    with app.app_context():
        sub = Subscriber.query.filter_by(email="alex.rivera@example.com").first()
        assert sub is not None
        sub_id = sub.id

    edit_page = client.get(f"/subscribers/{sub_id}/edit")
    edit_token = extract_csrf_token(edit_page.data)
    edit_resp = client.post(
        f"/subscribers/{sub_id}/edit",
        data={
            "csrf_token": edit_token,
            "email": "alex.rivera@example.com",
            "first_name": "Alexander",
            "last_name": "Rivera",
            "company": "Northwind Labs",
            "status": "subscribed",
            "consent_source": "signup_form",
        },
        follow_redirects=True,
    )
    assert b"Alexander" in edit_resp.data

    # Deactivate & filter
    list_page = client.get("/subscribers/")
    status_token = extract_csrf_token(list_page.data)
    client.post(
        f"/subscribers/{sub_id}/status",
        data={"csrf_token": status_token, "action": "deactivate"},
        follow_redirects=True,
    )
    inactive_list = client.get("/subscribers/?status=inactive&q=Alexander")
    assert b"alex.rivera@example.com" in inactive_list.data
    subscribed_list = client.get("/subscribers/?status=subscribed")
    assert b"alex.rivera@example.com" not in subscribed_list.data


def test_multi_account_isolation_and_scoped_uniqueness(app, client):
    # User A creates contact shared@example.com and segment VIP
    _register_and_login(client, username="user_a", email="usera@example.com")
    sub_page = client.get("/subscribers/new")
    client.post(
        "/subscribers/new",
        data={
            "csrf_token": extract_csrf_token(sub_page.data),
            "email": "shared@example.com",
            "consent_source": "signup_form",
            "consent_confirmed": "y",
        },
    )
    seg_page = client.get("/segments/new")
    client.post(
        "/segments/new",
        data={
            "csrf_token": extract_csrf_token(seg_page.data),
            "name": "VIP List",
        },
    )
    with app.app_context():
        sub_a_id = Subscriber.query.filter_by(email="shared@example.com").first().id
        seg_a_id = Segment.query.filter_by(name="VIP List").first().id

    _logout(client)

    # User B registers and can independently add shared@example.com
    _register_and_login(client, username="user_b", email="userb@example.com")
    sub_page_b = client.get("/subscribers/new")
    resp_b = client.post(
        "/subscribers/new",
        data={
            "csrf_token": extract_csrf_token(sub_page_b.data),
            "email": "shared@example.com",
            "consent_source": "manual_verified",
            "consent_confirmed": "y",
        },
        follow_redirects=True,
    )
    assert resp_b.status_code == 200
    assert b"Subscriber shared@example.com added." in resp_b.data

    # User B cannot access or modify User A's subscriber or segment
    assert client.get(f"/subscribers/{sub_a_id}/edit").status_code == 404
    assert client.get(f"/segments/{seg_a_id}").status_code == 404

    seg_page_b = client.get("/segments/new")
    client.post(
        "/segments/new",
        data={
            "csrf_token": extract_csrf_token(seg_page_b.data),
            "name": "User B Segment",
        },
    )
    with app.app_context():
        seg_b_id = Segment.query.filter_by(name="User B Segment").first().id

    # Attempt to attach User A's subscriber ID into User B's segment
    detail_b = client.get(f"/segments/{seg_b_id}")
    client.post(
        f"/segments/{seg_b_id}/members/add",
        data={
            "csrf_token": extract_csrf_token(detail_b.data),
            "subscriber_ids": [str(sub_a_id)],
        },
        follow_redirects=True,
    )
    with app.app_context():
        cross_link = SubscriberSegment.query.filter_by(
            segment_id=seg_b_id, subscriber_id=sub_a_id
        ).first()
        assert cross_link is None


def test_csv_import_validation_dedup_unsubscribed_preservation_and_export_safety(app, client):
    _register_and_login(client, username="csv_owner", email="csvowner@example.com")

    # Pre-create an unsubscribed contact and a segment
    sub_page = client.get("/subscribers/new")
    client.post(
        "/subscribers/new",
        data={
            "csrf_token": extract_csrf_token(sub_page.data),
            "email": "optedout@example.com",
            "consent_source": "signup_form",
            "consent_confirmed": "y",
        },
    )
    with app.app_context():
        opted_out = Subscriber.query.filter_by(email="optedout@example.com").first()
        opted_out.mark_unsubscribed("Previous opt out")
        from app.extensions import db
        db.session.commit()

    seg_page = client.get("/segments/new")
    client.post(
        "/segments/new",
        data={"csrf_token": extract_csrf_token(seg_page.data), "name": "Imported Batch"},
    )
    with app.app_context():
        seg_id = Segment.query.filter_by(name="Imported Batch").first().id

    # CSV with valid rows, duplicate in file, unsubscribed contact, invalid email, and formula payload in first_name
    csv_content = (
        "email,first_name,last_name,company\n"
        "good1@example.com,=CMD|'/C calc'!A0,Doe,Acme\n"
        "GOOD1@example.com,Dup,Doe,Acme\n"
        "optedout@example.com,ShouldNot,Resubscribe,Beta\n"
        "not-an-email,Bad,Row,Gamma\n"
        "good2@example.com,Priya,Nair,Beacon\n"
    ).encode("utf-8")

    import_page = client.get("/subscribers/import")
    token = extract_csrf_token(import_page.data)
    resp = client.post(
        "/subscribers/import",
        data={
            "csrf_token": token,
            "csv_file": (io.BytesIO(csv_content), "contacts.csv"),
            "default_consent_source": "csv_import_opted_in",
            "duplicate_mode": "update",
            "segment_id": str(seg_id),
            "opt_in_attested": "y",
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"2 added" in resp.data
    assert b"1 duplicates skipped" in resp.data
    assert b"1 unsubscribed preserved" in resp.data
    assert b"1 invalid" in resp.data

    with app.app_context():
        assert Subscriber.query.filter_by(email="good1@example.com").first() is not None
        assert Subscriber.query.filter_by(email="good2@example.com").first() is not None
        still_unsub = Subscriber.query.filter_by(email="optedout@example.com").first()
        assert still_unsub.status == "unsubscribed"
        assert SubscriberSegment.query.filter_by(segment_id=seg_id).count() == 2

    # Export CSV neutralizes formula injection
    export_resp = client.get("/subscribers/export.csv")
    assert export_resp.status_code == 200
    assert b"'=CMD|" in export_resp.data


def test_public_login_free_unsubscribe_and_segments_delete_preserves_contacts(app, client):
    _register_and_login(client, username="seg_owner", email="segowner@example.com")
    sub_page = client.get("/subscribers/new")
    client.post(
        "/subscribers/new",
        data={
            "csrf_token": extract_csrf_token(sub_page.data),
            "email": "reader@example.com",
            "consent_source": "newsletter_widget",
            "consent_confirmed": "y",
        },
    )
    seg_page = client.get("/segments/new")
    client.post(
        "/segments/new",
        data={"csrf_token": extract_csrf_token(seg_page.data), "name": "Newsletter"},
    )

    with app.app_context():
        sub = Subscriber.query.filter_by(email="reader@example.com").first()
        seg = Segment.query.filter_by(name="Newsletter").first()
        sub_id, seg_id, unsub_token = sub.id, seg.id, sub.unsubscribe_token

    # Assign member via segment detail page, then delete segment
    detail_page = client.get(f"/segments/{seg_id}")
    client.post(
        f"/segments/{seg_id}/members/add",
        data={
            "csrf_token": extract_csrf_token(detail_page.data),
            "subscriber_ids": [str(sub_id)],
        },
        follow_redirects=True,
    )
    seg_list = client.get("/segments/")
    client.post(
        f"/segments/{seg_id}/delete",
        data={"csrf_token": extract_csrf_token(seg_list.data)},
        follow_redirects=True,
    )
    with app.app_context():
        from app.extensions import db
        assert db.session.get(Segment, seg_id) is None
        assert db.session.get(Subscriber, sub_id) is not None

    # Logout and test public unsubscribe without authentication
    _logout(client)
    unsub_get = client.get(f"/unsubscribe/{unsub_token}")
    assert unsub_get.status_code == 200
    assert b"reader@example.com" in unsub_get.data

    unsub_post = client.post(
        f"/unsubscribe/{unsub_token}",
        data={
            "csrf_token": extract_csrf_token(unsub_get.data),
            "reason": "Too frequent",
        },
    )
    assert unsub_post.status_code == 200
    assert b"You are unsubscribed" in unsub_post.data

    with app.app_context():
        from app.extensions import db
        updated = db.session.get(Subscriber, sub_id)
        assert updated.status == "unsubscribed"
        assert updated.unsubscribed_at is not None
        assert updated.unsubscribe_reason == "Too frequent"
        assert updated.is_eligible_for_send is False

    # Invalid unsubscribe token returns 404
    assert client.get("/unsubscribe/nonexistent-token-123").status_code == 404


def test_csv_import_rejects_bad_files_and_segment_member_removal(app, client):
    _register_and_login(client, username="edge_owner", email="edge@example.com")

    # Reject CSV without email column
    import_page = client.get("/subscribers/import")
    token = extract_csrf_token(import_page.data)
    missing_col = client.post(
        "/subscribers/import",
        data={
            "csrf_token": token,
            "csv_file": (io.BytesIO(b"name,company\nAlex,Acme\n"), "bad.csv"),
            "default_consent_source": "csv_import_opted_in",
            "duplicate_mode": "skip",
            "segment_id": "0",
            "opt_in_attested": "y",
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"must include an &#39;email&#39; column" in missing_col.data or b"must include an 'email' column" in missing_col.data

    # Reject CSV without attestation
    no_attest = client.post(
        "/subscribers/import",
        data={
            "csrf_token": token,
            "csv_file": (io.BytesIO(b"email\nx@example.com\n"), "ok.csv"),
            "default_consent_source": "csv_import_opted_in",
            "duplicate_mode": "skip",
            "segment_id": "0",
        },
        content_type="multipart/form-data",
    )
    assert b"must attest opt-in permission" in no_attest.data

    # Reject oversized CSV directly via service boundary
    from app.services.csv_import import CsvImportError, import_subscribers_from_csv
    import pytest
    with app.app_context():
        with pytest.raises(CsvImportError, match="size limit"):
            import_subscribers_from_csv(
                user_id=1,
                raw_bytes=b"email\n" + b"a@example.com\n" * 100,
                default_consent_source="csv_import_opted_in",
                max_bytes=64,
            )

    # Create subscriber + segment, assign then remove member, then delete subscriber
    sub_page = client.get("/subscribers/new")
    client.post(
        "/subscribers/new",
        data={
            "csrf_token": extract_csrf_token(sub_page.data),
            "email": "member@example.com",
            "consent_source": "manual_verified",
            "consent_confirmed": "y",
        },
    )
    seg_page = client.get("/segments/new")
    client.post(
        "/segments/new",
        data={"csrf_token": extract_csrf_token(seg_page.data), "name": "Beta"},
    )
    with app.app_context():
        sub_id = Subscriber.query.filter_by(email="member@example.com").first().id
        seg_id = Segment.query.filter_by(name="Beta").first().id

    detail_page = client.get(f"/segments/{seg_id}")
    client.post(
        f"/segments/{seg_id}/members/add",
        data={
            "csrf_token": extract_csrf_token(detail_page.data),
            "subscriber_ids": [str(sub_id)],
        },
    )
    detail_after_add = client.get(f"/segments/{seg_id}")
    assert b"member@example.com" in detail_after_add.data

    client.post(
        f"/segments/{seg_id}/members/{sub_id}/remove",
        data={"csrf_token": extract_csrf_token(detail_after_add.data)},
        follow_redirects=True,
    )
    with app.app_context():
        assert SubscriberSegment.query.filter_by(segment_id=seg_id, subscriber_id=sub_id).count() == 0

    sub_list = client.get("/subscribers/")
    client.post(
        f"/subscribers/{sub_id}/delete",
        data={"csrf_token": extract_csrf_token(sub_list.data)},
        follow_redirects=True,
    )
    with app.app_context():
        from app.extensions import db
        assert db.session.get(Subscriber, sub_id) is None

