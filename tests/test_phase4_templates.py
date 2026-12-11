from app.models.template import EmailTemplate
from app.services.sanitizer import render_safe_placeholders, sanitize_email_html
from tests.conftest import extract_csrf_token


def _register_and_login(client, username="tpl_owner", email="tplowner@example.com"):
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


def _logout(client):
    page = client.get("/")
    client.post("/auth/logout", data={"csrf_token": extract_csrf_token(page.data)})


def test_starter_templates_seeded_on_register_and_restorable(app, client):
    _register_and_login(client)

    list_page = client.get("/templates/")
    assert list_page.status_code == 200
    assert b"Product Monthly Digest" in list_page.data
    assert b"Welcome &amp; Onboarding Note" in list_page.data
    assert b"Simple Customer Announcement" in list_page.data

    with app.app_context():
        assert EmailTemplate.query.count() == 3
        first_id = EmailTemplate.query.first().id

    # Delete one starter, then restore starters idempotently
    client.post(
        f"/templates/{first_id}/delete",
        data={"csrf_token": extract_csrf_token(list_page.data)},
    )
    with app.app_context():
        assert EmailTemplate.query.count() == 2

    restore = client.post(
        "/templates/load-starters",
        data={"csrf_token": extract_csrf_token(list_page.data)},
        follow_redirects=True,
    )
    assert b"Added 1 starter template" in restore.data
    with app.app_context():
        assert EmailTemplate.query.count() == 3


def test_template_crud_auto_plaintext_duplicate_and_isolation(app, client):
    _register_and_login(client, username="tpl_user_a", email="tpla@example.com")

    new_page = client.get("/templates/new")
    assert new_page.status_code == 200
    resp = client.post(
        "/templates/new",
        data={
            "csrf_token": extract_csrf_token(new_page.data),
            "name": "Q4 Launch Note",
            "category": "announcement",
            "subject": "Hello {{first_name}}",
            "preheader": "Launch details inside",
            "html_body": "<h1>Launch</h1><p>Check <a href='https://example.com/docs'>the docs</a>.</p>",
            "text_body": "",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Q4 Launch Note" in resp.data
    assert b"https://example.com/docs" in resp.data

    with app.app_context():
        tpl = EmailTemplate.query.filter_by(name="Q4 Launch Note").first()
        assert tpl is not None
        assert "Launch" in tpl.text_body
        assert "the docs (https://example.com/docs)" in tpl.text_body
        tpl_id = tpl.id

    # Duplicate creates unique copy
    preview_page = client.get(f"/templates/{tpl_id}")
    assert b'sandbox=""' in preview_page.data
    dup_resp = client.post(
        f"/templates/{tpl_id}/duplicate",
        data={"csrf_token": extract_csrf_token(preview_page.data)},
        follow_redirects=True,
    )
    assert dup_resp.status_code == 200
    assert b"Q4 Launch Note (Copy)" in dup_resp.data

    # Edit template updates content & enforces name uniqueness
    edit_page = client.get(f"/templates/{tpl_id}/edit")
    assert edit_page.status_code == 200
    edit_resp = client.post(
        f"/templates/{tpl_id}/edit",
        data={
            "csrf_token": extract_csrf_token(edit_page.data),
            "name": "Q4 Launch Note Updated",
            "category": "newsletter",
            "subject": "Updated {{first_name}}",
            "preheader": "Revised",
            "html_body": "<p>Updated paragraph.</p>",
            "text_body": "",
        },
        follow_redirects=True,
    )
    assert edit_resp.status_code == 200
    assert b"Q4 Launch Note Updated" in edit_resp.data
    with app.app_context():
        from app.extensions import db
        updated_tpl = db.session.get(EmailTemplate, tpl_id)
        assert updated_tpl.text_body == "Updated paragraph."

    # Filter by category
    filtered = client.get("/templates/?category=announcement&q=Launch")
    assert b"Q4 Launch Note" in filtered.data
    assert b"Product Monthly Digest" not in filtered.data

    # Cross-account isolation
    _logout(client)
    _register_and_login(client, username="tpl_user_b", email="tplb@example.com")
    assert client.get(f"/templates/{tpl_id}").status_code == 404
    assert client.get(f"/templates/{tpl_id}/edit").status_code == 404


def test_html_sanitization_strips_xss_and_blocks_ssti(app, client):
    dirty = (
        '<p style="color: #0f172a; background: url(javascript:alert(1));" onclick="alert(1)">'
        'Hi {{first_name}} {{ 7*7 }} {{ config.SECRET_KEY }}'
        '</p>'
        '<script>alert("xss")</script>'
        '<img src="https://example.com/logo.png" onerror="fetch(\'http://evil\')" />'
        '<a href="javascript:alert(2)">Bad Link</a>'
        '<a href="{{unsubscribe_url}}">Unsubscribe</a>'
    )
    cleaned = sanitize_email_html(dirty)
    assert "<script" not in cleaned.lower()
    assert "alert(" not in cleaned.lower()
    assert "onerror" not in cleaned.lower()
    assert "onclick" not in cleaned.lower()
    assert "javascript:" not in cleaned.lower()
    assert "color: #0f172a" in cleaned
    assert "{{unsubscribe_url}}" in cleaned

    rendered = render_safe_placeholders(
        cleaned,
        {"first_name": "<script>Bob</script>", "unsubscribe_url": "https://app.test/u/abc"},
        escape_html=True,
    )
    assert "&lt;script&gt;Bob&lt;/script&gt;" in rendered
    assert "{{ 7*7 }}" in rendered  # never evaluated by Jinja
    assert "{{ config.SECRET_KEY }}" in rendered

    # Test /templates/preview-render endpoint & sandboxed iframe
    _register_and_login(client)
    new_page = client.get("/templates/new")
    token = extract_csrf_token(new_page.data)
    preview_json = client.post(
        "/templates/preview-render",
        json={"html_body": dirty, "subject": "Hi {{first_name}} {{ 7*7 }}"},
        headers={"X-CSRFToken": token},
    )
    assert preview_json.status_code == 200
    data = preview_json.get_json()
    assert data["subject"] == "Hi Alex {{ 7*7 }}"
    assert "<script" not in data["srcdoc"].lower()
    assert "javascript:" not in data["srcdoc"].lower()
