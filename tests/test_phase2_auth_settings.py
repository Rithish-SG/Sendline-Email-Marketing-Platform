from app.models.user import User, UserSettings
from tests.conftest import extract_csrf_token


def _register_user(client, username="alice_dev", email="alice@example.com", password="Password123!", full_name="Alice Dev"):
    page = client.get("/auth/register")
    assert page.status_code == 200
    token = extract_csrf_token(page.data)
    return client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "username": username,
            "email": email,
            "full_name": full_name,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=False,
    )


def test_protected_routes_require_login(client):
    for path in ["/", "/settings"]:
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert "/auth/login" in resp.headers["Location"]


def test_register_hashes_password_and_creates_default_settings(app, client):
    resp = _register_user(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")

    with app.app_context():
        user = User.query.filter_by(username="alice_dev").first()
        assert user is not None
        assert user.email == "alice@example.com"
        assert user.password_hash != "Password123!"
        assert user.check_password("Password123!") is True
        assert user.check_password("WrongPassword") is False

        settings = UserSettings.query.filter_by(user_id=user.id).first()
        assert settings is not None
        assert settings.test_mode_enabled is True
        assert settings.test_recipient_email == "alice@example.com"


def test_duplicate_username_or_email_rejected(client):
    _register_user(client, username="AliceOne", email="alice@example.com")
    # Logout first
    overview = client.get("/")
    logout_token = extract_csrf_token(overview.data)
    client.post("/auth/logout", data={"csrf_token": logout_token})

    page = client.get("/auth/register")
    token = extract_csrf_token(page.data)
    dup_resp = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "username": "aliceone",
            "email": "ALICE@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert dup_resp.status_code == 200
    assert b"already exists" in dup_resp.data
    assert b"already taken" in dup_resp.data


def test_login_supports_username_or_email_and_blocks_open_redirect(client):
    _register_user(client, username="bob_user", email="bob@example.com")
    overview = client.get("/")
    logout_token = extract_csrf_token(overview.data)
    client.post("/auth/logout", data={"csrf_token": logout_token})

    # Attempt login with external open redirect
    login_page = client.get("/auth/login?next=https://evil.example/phish")
    token = extract_csrf_token(login_page.data)
    resp = client.post(
        "/auth/login?next=https://evil.example/phish",
        data={
            "csrf_token": token,
            "identifier": "bob_user",
            "password": "Password123!",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert "evil.example" not in resp.headers["Location"]
    assert resp.headers["Location"].endswith("/")


def test_logout_requires_post_and_clears_session(client):
    _register_user(client)
    get_logout = client.get("/auth/logout")
    assert get_logout.status_code == 405

    overview = client.get("/")
    logout_token = extract_csrf_token(overview.data)
    post_logout = client.post("/auth/logout", data={"csrf_token": logout_token}, follow_redirects=False)
    assert post_logout.status_code == 302
    assert "/auth/login" in post_logout.headers["Location"]

    after_logout = client.get("/", follow_redirects=False)
    assert after_logout.status_code == 302
    assert "/auth/login" in after_logout.headers["Location"]


def test_settings_forms_update_and_validate(app, client):
    _register_user(client, username="carol_mkt", email="carol@example.com")
    settings_page = client.get("/settings")
    assert settings_page.status_code == 200

    # 1. Update sender profile & physical mailing address
    profile_token = extract_csrf_token(settings_page.data, prefix="profile")
    resp = client.post(
        "/settings",
        data={
            "form_name": "profile",
            "profile-csrf_token": profile_token,
            "profile-full_name": "Carol Marketing",
            "profile-sender_name": "Acme Newsletter",
            "profile-reply_to_email": "hello@acme.example.com",
            "profile-company_name": "Acme Labs",
            "profile-physical_address": "100 Main St, Suite 200, Austin, TX",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Sender identity and compliance settings saved." in resp.data

    # 2. Verify Overview readiness reflects physical address
    overview_resp = client.get("/")
    assert overview_resp.status_code == 200
    assert b"Acme Newsletter" in overview_resp.data
    assert b"Ready" in overview_resp.data

    # 3. Validation: test mode enabled with missing test inbox fails cleanly
    settings_page = client.get("/settings")
    delivery_token = extract_csrf_token(settings_page.data, prefix="delivery")
    invalid_delivery = client.post(
        "/settings",
        data={
            "form_name": "delivery",
            "delivery-csrf_token": delivery_token,
            "delivery-test_mode_enabled": "y",
            "delivery-test_recipient_email": "",
            "delivery-track_opens": "y",
            "delivery-track_clicks": "y",
        },
    )
    assert invalid_delivery.status_code == 200
    assert b"Provide a test redirect inbox" in invalid_delivery.data

    # 4. Change password and re-verify hash
    pw_token = extract_csrf_token(settings_page.data, prefix="password")
    pw_resp = client.post(
        "/settings",
        data={
            "form_name": "password",
            "password-csrf_token": pw_token,
            "password-current_password": "Password123!",
            "password-new_password": "NewStrongPassword456!",
            "password-confirm_new_password": "NewStrongPassword456!",
        },
        follow_redirects=True,
    )
    assert pw_resp.status_code == 200
    assert b"Password updated successfully." in pw_resp.data

    with app.app_context():
        user = User.query.filter_by(username="carol_mkt").first()
        assert user.check_password("NewStrongPassword456!") is True


def test_csrf_enforced_and_secrets_never_rendered(app, client):
    app.config["MAIL_PASSWORD"] = "super-secret-smtp-token"
    _register_user(client)

    settings_page = client.get("/settings")
    assert b"super-secret-smtp-token" not in settings_page.data
    assert app.config["SECRET_KEY"].encode("utf-8") not in settings_page.data

    csrf_fail = client.post(
        "/auth/logout",
        data={},
        follow_redirects=False,
    )
    assert csrf_fail.status_code == 400


def test_static_assets_and_404_page_render(client):
    for asset in [
        "/static/css/tokens.css",
        "/static/css/components.css",
        "/static/css/app.css",
        "/static/js/app.js",
    ]:
        resp = client.get(asset)
        assert resp.status_code == 200

    missing = client.get("/nonexistent-route")
    assert missing.status_code == 404
    assert b"Page not found" in missing.data

