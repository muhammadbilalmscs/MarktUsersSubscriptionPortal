from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.models import Customer
from app.phone import normalize_phone
from tests.conftest import make_settings, register


def customers(app) -> list[Customer]:
    with app.state.session_factory() as db:
        return list(db.scalars(select(Customer)))


# 1. Customer can register successfully
def test_register_success(client, app):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "created"
    assert body["redirect"] == "/success"
    assert "whatsapp" not in str(body).lower()  # no customer data leaked back

    rows = customers(app)
    assert len(rows) == 1
    c = rows[0]
    assert c.full_name == "Ayesha Khan"
    assert c.whatsapp_number == "+49 151 23456789"
    assert c.whatsapp_number_normalized == "+4915123456789"
    assert c.privacy_consent is True
    assert c.membership_status == "pending"
    assert c.added_to_group_at is None


# 2. Empty name is rejected
@pytest.mark.parametrize("name", ["", "   ", "A", "1234", "<script>"])
def test_invalid_name_rejected(client, app, name):
    response = register(client, name=name)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "full_name" in error["fields"]
    assert customers(app) == []


def test_missing_fields_rejected_with_friendly_messages(client):
    response = client.post("/api/register", json={})
    assert response.status_code == 422
    fields = response.json()["error"]["fields"]
    assert fields["full_name"] == "Please enter your full name."
    assert fields["whatsapp_number"] == "Please enter your WhatsApp number."
    assert "privacy_consent" in fields


# 3. Invalid WhatsApp number is rejected
@pytest.mark.parametrize("number", ["", "abc", "12345", "+49 151 2345678901234567", "+49-151-ABC", "++49151234567", "+999 1234567"])
def test_invalid_number_rejected(client, app, number):
    response = register(client, number=number)
    assert response.status_code == 422
    assert "whatsapp_number" in response.json()["error"]["fields"]
    assert customers(app) == []


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("+49 151 23456789", "+4915123456789"),
        ("0049 151 23456789", "+4915123456789"),
        ("0151 23456789", "+4915123456789"),
        ("+49 (0)151 / 234-567-89", "+4915123456789"),
        ("+92 300 1234567", "+923001234567"),
        ("0092 300 1234567", "+923001234567"),
        ("92 300 1234567", "+923001234567"),
        ("+923001234567", "+923001234567"),
    ],
)
def test_phone_normalization(raw, expected):
    assert normalize_phone(raw, "DE") == expected


# 4. Missing privacy consent is rejected
def test_missing_consent_rejected(client, app):
    response = register(client, consent=False)
    assert response.status_code == 422
    assert "privacy_consent" in response.json()["error"]["fields"]
    assert customers(app) == []


# 5. Duplicate WhatsApp number is rejected gracefully (also in a different format)
def test_duplicate_number_rejected(client, app):
    assert register(client, number="+49 151 23456789").status_code == 201
    response = register(client, name="Someone Else", number="0151 2345 6789")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "already_registered"
    assert "already registered" in error["message"]
    assert len(customers(app)) == 1


# 6. Registration timestamp is stored correctly (UTC, timezone-aware)
def test_registration_timestamp(client, app):
    before = datetime.now(timezone.utc) - timedelta(seconds=1)
    register(client)
    after = datetime.now(timezone.utc) + timedelta(seconds=1)
    c = customers(app)[0]
    assert c.registration_timestamp.tzinfo is not None
    assert c.registration_timestamp.utcoffset() == timedelta(0)
    assert before <= c.registration_timestamp <= after
    assert c.consent_timestamp == c.registration_timestamp


def test_html_form_fallback_without_javascript(client, app):
    response = client.post(
        "/register",
        data={"full_name": "Jonas Müller", "whatsapp_number": "0176 12345678", "privacy_consent": "on"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/success"
    assert customers(app)[0].whatsapp_number_normalized == "+4917612345678"

    bad = client.post("/register", data={"full_name": "", "whatsapp_number": "x"})
    assert bad.status_code == 422
    assert "Please enter your full name." in bad.text


def test_registration_rate_limited(tmp_path):
    app = create_app(make_settings(tmp_path, register_rate_limit=3))
    with TestClient(app) as c:
        for i in range(3):
            assert register(c, number=f"+49 151 2345678{i}").status_code == 201
        blocked = register(c, number="+49 151 23456785")
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "rate_limited"
        assert "Retry-After" in blocked.headers
    app.state.engine.dispose()


def test_public_pages_render(client):
    for path, text in [
        ("/success", "Thank You for Shopping at Masala Markt!"),
        ("/privacy", "Privacy Policy"),
        ("/healthz", "ok"),
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert text in response.text
    assert client.get("/", follow_redirects=False).headers["location"] == "/register"
    # uptime monitors often use HEAD
    assert client.head("/register").status_code == 200
    assert client.head("/healthz").status_code == 200


# 16. Mobile page renders correctly (markup-level checks; visual check done in a real browser)
def test_register_page_mobile_ready(client):
    response = client.get("/register")
    assert response.status_code == 200
    html = response.text
    assert '<meta name="viewport" content="width=device-width, initial-scale=1' in html
    assert "Join the Masala Markt WhatsApp Community!" in html
    assert "Stay connected with us and never miss our special grocery offers" in html
    assert 'id="full_name"' in html and 'id="whatsapp_number"' in html
    assert 'type="tel"' in html and 'inputmode="tel"' in html
    assert 'name="privacy_consent"' in html and 'href="/privacy"' in html
    assert "MASALA MARKT" in html
    assert "/static/css/app.css" in html
    # exactly two text inputs (name + number) plus the consent checkbox
    assert html.count("<input") == 3
    css = client.get("/static/css/app.css")
    assert css.status_code == 200
    assert "255 217 40" in css.text  # brand yellow #FFD928
    assert "215 25 32" in css.text  # brand red #D71920
    assert "Content-Security-Policy" in response.headers
    # customers get no cookies
    assert "set-cookie" not in response.headers


# 15. Database persists after application restart
def test_database_persists_after_restart(tmp_path):
    settings = make_settings(tmp_path)
    app1 = create_app(settings)
    with TestClient(app1) as c:
        assert register(c, name="Persist Test", number="+92 300 1234567").status_code == 201
    app1.state.engine.dispose()

    app2 = create_app(settings)  # fresh engine, same SQLite file
    with TestClient(app2) as c:
        assert register(c, name="Persist Test", number="+92 300 1234567").status_code == 409
    rows = customers(app2)
    assert [r.full_name for r in rows] == ["Persist Test"]
    assert rows[0].whatsapp_number_normalized == "+923001234567"
    app2.state.engine.dispose()
