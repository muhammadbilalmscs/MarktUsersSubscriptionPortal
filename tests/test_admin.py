import csv
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Admin
from app.auth import create_or_update_admin, verify_password
from app.main import create_app
from tests.conftest import ADMIN_PASS, ADMIN_USER, extract_csrf, login, make_settings, register


def seed(client, n=3):
    data = [
        ("Ayesha Khan", "+49 151 23456789"),
        ("Jonas Müller", "+49 176 12345678"),
        ("Bilal Ahmed", "+92 300 1234567"),
    ]
    for name, number in data[:n]:
        assert register(client, name=name, number=number).status_code == 201


def customer_list(client, **params):
    response = client.get("/api/admin/customers", params=params)
    assert response.status_code == 200
    return response.json()


# 7. Admin can log in
def test_admin_login(client):
    response = login(client)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/dashboard"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    dashboard = client.get("/admin/dashboard")
    assert dashboard.status_code == 200
    assert "WhatsApp Registrations" in dashboard.text


def test_password_is_hashed(app):
    with app.state.session_factory() as db:
        admin = db.scalar(select(Admin).where(Admin.username == ADMIN_USER))
    assert admin.password_hash != ADMIN_PASS
    assert admin.password_hash.startswith("$2")
    assert verify_password(ADMIN_PASS, admin.password_hash)


# 8. Incorrect admin password is rejected
def test_wrong_password_rejected(client):
    response = login(client, password="wrong-password-123")
    assert response.status_code == 401
    assert "Incorrect username or password" in response.text
    assert client.get("/admin/dashboard", follow_redirects=False).status_code == 303
    assert login(client, username="nobody").status_code == 401


def test_login_requires_csrf(client):
    client.get("/admin/login")
    response = client.post(
        "/admin/login", data={"username": ADMIN_USER, "password": ADMIN_PASS, "csrf_token": "forged"}
    )
    assert response.status_code == 403


def test_login_rate_limited(tmp_path):
    app = create_app(make_settings(tmp_path, login_rate_limit=3))
    with app.state.session_factory() as db:
        create_or_update_admin(db, ADMIN_USER, ADMIN_PASS, allow_update=False)
    with TestClient(app) as c:
        for _ in range(3):
            assert login(c, password="wrong-password-123").status_code == 401
        # Even the correct password is refused while blocked.
        assert login(c).status_code == 429
    app.state.engine.dispose()


# 9. Unauthenticated users cannot access the dashboard or admin API
@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/admin/dashboard"),
        ("get", "/admin/qr"),
        ("get", "/admin/qr.png"),
        ("get", "/admin/poster"),
    ],
)
def test_admin_pages_require_login(client, method, path):
    response = getattr(client, method)(path, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("get", "/api/admin/customers", None),
        ("get", "/api/admin/export/csv", None),
        ("patch", "/api/admin/customers/1/status", {"status": "added"}),
        ("patch", "/api/admin/customers/1/notes", {"admin_notes": "x"}),
        ("delete", "/api/admin/customers/1", None),
    ],
)
def test_admin_api_requires_login(client, method, path, body):
    seed(client, 1)
    kwargs = {"json": body} if body is not None else {}
    response = client.request(method.upper(), path, **kwargs)
    assert response.status_code in (401, 403)
    assert "error" in response.json()
    assert "Ayesha" not in response.text


def test_logout(admin_client):
    page = admin_client.get("/admin/dashboard")
    response = admin_client.post(
        "/admin/logout", data={"csrf_token": extract_csrf(page.text)}, follow_redirects=False
    )
    assert response.headers["location"] == "/admin/login"
    assert admin_client.get("/admin/dashboard", follow_redirects=False).status_code == 303


def test_password_change_invalidates_sessions(admin_client, app):
    with app.state.session_factory() as db:
        create_or_update_admin(db, ADMIN_USER, "A-brand-new-password-1", allow_update=True)
    assert admin_client.get("/admin/dashboard", follow_redirects=False).status_code == 303


# 10. Admin can see registered customers
def test_admin_sees_customers(admin_client):
    seed(admin_client)
    data = customer_list(admin_client)
    assert data["total"] == 3
    names = [c["full_name"] for c in data["items"]]
    assert names == ["Bilal Ahmed", "Jonas Müller", "Ayesha Khan"]  # newest first
    first = data["items"][0]
    assert first["whatsapp_chat_url"] == "https://wa.me/923001234567"
    assert first["membership_status"] == "pending"
    assert first["registration_date"] and first["registration_time"]

    html = admin_client.get("/admin/dashboard").text
    for name in names:
        assert name in html
    assert "https://wa.me/4915123456789" in html
    assert 'data-stat="total">3<' in html
    assert 'data-stat="pending">3<' in html


# 11. Admin can change membership status
def test_admin_changes_status(admin_client):
    seed(admin_client, 1)
    cid = customer_list(admin_client)["items"][0]["id"]

    response = admin_client.patch(f"/api/admin/customers/{cid}/status", json={"status": "added"})
    assert response.status_code == 200
    body = response.json()
    assert body["membership_status"] == "added"
    assert body["membership_status_label"] == "Added to WhatsApp Group"
    assert body["added_to_group_at"] is not None

    response = admin_client.patch(f"/api/admin/customers/{cid}/status", json={"status": "pending"})
    assert response.json()["membership_status"] == "pending"
    assert response.json()["added_to_group_at"] is None

    bad = admin_client.patch(f"/api/admin/customers/{cid}/status", json={"status": "deleted"})
    assert bad.status_code == 422
    missing = admin_client.patch("/api/admin/customers/9999/status", json={"status": "added"})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_status_change_requires_csrf(admin_client):
    seed(admin_client, 1)
    cid = customer_list(admin_client)["items"][0]["id"]
    response = admin_client.patch(
        f"/api/admin/customers/{cid}/status", json={"status": "added"}, headers={"X-CSRF-Token": "bad"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_notes_and_delete(admin_client):
    seed(admin_client, 2)
    cid = customer_list(admin_client)["items"][0]["id"]
    response = admin_client.patch(f"/api/admin/customers/{cid}/notes", json={"admin_notes": "  Prefers Urdu  "})
    assert response.json()["admin_notes"] == "Prefers Urdu"
    assert admin_client.delete(f"/api/admin/customers/{cid}").status_code == 204
    assert customer_list(admin_client)["total"] == 1


# 12. Admin can search and filter customers
def test_admin_search_and_filters(admin_client):
    seed(admin_client)
    assert [c["full_name"] for c in customer_list(admin_client, q="khan")["items"]] == ["Ayesha Khan"]
    assert [c["full_name"] for c in customer_list(admin_client, q="müller")["items"]] == ["Jonas Müller"]
    # search by number, with or without spaces/prefix
    assert [c["full_name"] for c in customer_list(admin_client, q="300 123")["items"]] == ["Bilal Ahmed"]
    assert [c["full_name"] for c in customer_list(admin_client, q="0176 123")["items"]] == ["Jonas Müller"]
    assert [c["full_name"] for c in customer_list(admin_client, q="17612")["items"]] == ["Jonas Müller"]
    assert customer_list(admin_client, q="Nobody")["total"] == 0
    # LIKE wildcards are treated literally
    assert customer_list(admin_client, q="%")["total"] == 0

    cid = customer_list(admin_client, q="Bilal")["items"][0]["id"]
    admin_client.patch(f"/api/admin/customers/{cid}/status", json={"status": "added"})
    assert customer_list(admin_client, status="added")["total"] == 1
    assert customer_list(admin_client, status="pending")["total"] == 2

    today = customer_list(admin_client)["items"][0]["registration_date"]  # dd.mm.yyyy (Berlin)
    d, m, y = today.split(".")
    assert customer_list(admin_client, date_from=f"{y}-{m}-{d}", date_to=f"{y}-{m}-{d}")["total"] == 3
    assert customer_list(admin_client, date_to="2000-01-01")["total"] == 0
    assert customer_list(admin_client, sort="oldest")["items"][0]["full_name"] == "Ayesha Khan"

    html = admin_client.get("/admin/dashboard", params={"q": "Khan"}).text
    assert 'data-name="Ayesha Khan"' in html
    assert 'data-name="Jonas Müller"' not in html


def test_pagination(admin_client):
    for i in range(30):
        assert register(admin_client, name=f"Customer {chr(65 + i % 26)}", number=f"+49 151 234567{i:02d}").status_code == 201
    page1 = customer_list(admin_client, page=1, page_size=25)
    page2 = customer_list(admin_client, page=2, page_size=25)
    assert page1["total"] == 30 and page1["pages"] == 2
    assert len(page1["items"]) == 25 and len(page2["items"]) == 5
    assert not {c["id"] for c in page1["items"]} & {c["id"] for c in page2["items"]}
    html = admin_client.get("/admin/dashboard", params={"page": 2}).text
    assert 'aria-current="page">2<' in html


# 13. CSV export works
def test_csv_export(admin_client):
    seed(admin_client)
    register(admin_client, name="Eve Formula", number="+49 160 1234567")
    response = admin_client.get("/api/admin/export/csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][:4] == ["ID", "Full name", "WhatsApp number (as entered)", "WhatsApp number (normalized)"]
    assert len(rows) == 5
    names = {r[1] for r in rows[1:]}
    assert {"Ayesha Khan", "Jonas Müller", "Bilal Ahmed"} <= names
    # numbers starting with "+" are escaped against spreadsheet formula injection
    assert all(r[3].startswith("'+") for r in rows[1:])


# 14. QR code is generated successfully
def test_qr_code(admin_client, settings):
    response = admin_client.get("/admin/qr.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"

    download = admin_client.get("/admin/qr.png", params={"download": "true"})
    assert "attachment" in download.headers["content-disposition"]

    page = admin_client.get("/admin/qr")
    assert "https://masala-markt.example/register" in page.text
    poster = admin_client.get("/admin/poster")
    for text in ["MASALA MARKT", "Join Our WhatsApp Community!", "Scan Here to Receive Exclusive Offers!", "Ollenhauerstraße 138"]:
        assert text in poster.text


def test_qr_code_decodes_to_registration_url(admin_client):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    png = admin_client.get("/admin/qr.png").content
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
    assert decoded == "https://masala-markt.example/register"


def test_bootstrap_admin_from_env(tmp_path):
    settings = make_settings(tmp_path, admin_username="owner", admin_password="Bootstrap-Pass-2026")
    app = create_app(settings)
    with TestClient(app) as c:
        assert login(c, "owner", "Bootstrap-Pass-2026").status_code == 303
    app.state.engine.dispose()


def test_short_password_rejected(app):
    with app.state.session_factory() as db, pytest.raises(ValueError):
        create_or_update_admin(db, "another", "short", allow_update=False)
