"""Phone number (free mode, no SMS provider): Indian number validation, sign-up and adding a number later (saved as
not verified, never a code screen: the owner's 25 Dec test got stuck waiting for a code that could not arrive),
phone sign-in only for the judges' test number, the email code screen (where the code went, change the email), the
number on each order, and who may change it."""

from __future__ import annotations

import re
import uuid

import pytest

from app.models import User
from app.services import email_auth, phone_auth
from app.services.errors import InvalidInput


@pytest.fixture(autouse=True)
def _no_send_limits(monkeypatch):
    monkeypatch.setattr(email_auth, "SENDS_PER_IP", 10_000)


def _num() -> str:
    return "9" + str(uuid.uuid4().int)[:9]


@pytest.mark.parametrize("raw", ["98765 43210", "+91 98765 43210", "+91-98765-43210", "09876543210", "919876543210",
                                 "(987) 654-3210"])
def test_indian_numbers_normalize(raw):
    assert phone_auth.normalize(raw) == "+919876543210"


@pytest.mark.parametrize("raw", ["12345 67890", "5876543210", "98765 4321", "+1 415 555 0100", "abcdefghij", ""])
def test_non_indian_or_short_numbers_are_refused(raw):
    with pytest.raises(InvalidInput):
        phone_auth.normalize(raw)


def test_signup_with_phone_is_saved_not_verified_and_no_code_is_asked(client, web_user):
    phone = _num()
    email = f"ph.{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/signup", json={"email": email, "password": "correct horse 9", "name": "P",
                                              "diet": "veg", "city": "Pune", "phone": phone})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    me = client.get("/api/me", headers=h).json()
    assert me["phone"] == "+91" + phone and me["phone_verified"] is False
    saved = client.put("/api/me/phone", headers=h, json={"phone": phone}).json()
    assert saved["sent"] is False and saved["verified"] is False and saved["message"] == phone_auth.NOT_VERIFIED
    assert client.get("/api/dev/mailbox", params={"email": "+91" + phone}).json() == []  # nothing "texted" anywhere
    refused = client.post("/api/me/phone/verify", headers=h, json={"code": "123456"})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "SMS_OFF"
    assert client.get("/api/me", headers=h).json()["phone_verified"] is False


def test_a_bad_or_taken_number_creates_no_account(client, web_user):
    phone = _num()
    _, h = web_user()
    client.put("/api/me/phone", headers=h, json={"phone": phone})
    for number, code in ((phone, "PHONE_TAKEN"), ("12345", "PHONE_INVALID"), ("+91 90000 00001", "PHONE_TAKEN")):
        email = f"x.{uuid.uuid4().hex[:8]}@example.com"
        r = client.post("/api/auth/signup", json={"email": email, "password": "correct horse 9", "diet": "veg",
                                                  "city": "Pune", "phone": number})
        assert r.status_code in (409, 422) and r.json()["error"]["code"] == code, r.text
        assert client.post("/api/auth/login", json={"email": email, "password": "correct horse 9"}).status_code == 401


def test_existing_account_adds_a_phone_and_phone_sign_in_says_texting_is_off(client, web_user):
    phone = "+91" + _num()
    _, h = web_user()
    assert client.get("/api/me", headers=h).json()["phone"] is None  # the web app asks for it at this login
    assert client.put("/api/me/phone", headers=h, json={"phone": phone}).json()["phone"] == phone
    asked = client.post("/api/auth/phone/request", json={"phone": phone}).json()
    assert asked == {"sent": False, "test_number": False, "message": phone_auth.SMS_OFF}
    # an unknown number gets exactly the same answer (no account probing)
    assert client.post("/api/auth/phone/request", json={"phone": _num()}).json() == asked
    refused = client.post("/api/auth/phone/verify", json={"phone": phone, "code": "123456"})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "SMS_OFF"


def test_judges_test_number_signs_in_to_the_sample_account(client):
    pub = client.get("/api/auth/phone/test").json()
    assert pub["phone"] == "+91 90000 00001" and pub["code"] == "246810"
    asked = client.post("/api/auth/phone/request", json={"phone": pub["phone"]}).json()
    assert asked["sent"] is False and asked["test_number"] is True
    assert "No text is sent" in asked["message"] and "246810" in asked["message"]  # says where the code is
    assert client.get("/api/dev/mailbox", params={"email": "+919000000001"}).json() == []  # never texted
    assert client.post("/api/auth/phone/verify", json={"phone": pub["phone"], "code": "111111"}).status_code == 401
    out = client.post("/api/auth/phone/verify", json={"phone": pub["phone"], "code": pub["code"]})
    me = client.get("/api/me", headers={"Authorization": f"Bearer {out.json()['token']}"}).json()
    assert me["email"] == "sample@twiggy.example" and me["phone"] == "+919000000001"


def test_no_sms_anywhere_not_even_in_development(settings):
    assert settings.is_production is False and phone_auth.sms_available(settings) is False


def test_email_code_screen_says_where_the_code_went_and_can_change_the_email(client):
    email = f"wrong.{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/signup", json={"email": email, "password": "correct horse 9", "diet": "veg",
                                              "city": "Pune", "phone": _num()})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    st = client.get("/api/auth/email/status", headers=h).json()
    assert st["email"] == email and st["via"] == "dev_outbox" and "dev outbox" in st["message"]
    taken = client.post("/api/auth/email/change", headers=h, json={"email": "sample@twiggy.example"})
    assert taken.status_code == 409 and taken.json()["error"]["code"] == "EMAIL_TAKEN"
    right = f"right.{uuid.uuid4().hex[:8]}@example.com"
    moved = client.post("/api/auth/email/change", headers=h, json={"email": right.upper()}).json()
    assert moved["email"] == right and moved["sent"] is True
    code = re.search(r"\b(\d{6})\b", client.get("/api/dev/mailbox", params={"email": right}).json()[0]["body"]).group(1)
    assert client.post("/api/auth/email/verify", headers=h, json={"code": code}).json()["verified"] is True
    me = client.get("/api/me", headers=h).json()
    assert me["email"] == right and me["email_verified"] is True
    again = client.post("/api/auth/email/change", headers=h, json={"email": f"late.{uuid.uuid4().hex[:6]}@example.com"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "EMAIL_ALREADY_VERIFIED"


def test_order_carries_the_phone_and_apps_cannot_change_it(client, db, settings, web_user):
    from app.services import users
    phone = "+91" + _num()
    _, h = web_user(budget=5000)
    client.put("/api/me/phone", headers=h, json={"phone": phone})
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})
    cid = client.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
    order = client.post("/api/orders", headers=h, json={"confirmation_id": cid}).json()
    assert order["contact_phone"] == phone
    user = db.get(User, client.get("/api/me", headers=h).json()["id"])
    token, _ = users.issue_token(db, settings, user, kind="mcp", scopes=["read", "order"], ttl_hours=1, client_name="App")
    db.commit()
    app_h = {"Authorization": f"Bearer {token}"}
    assert client.put("/api/me/phone", headers=app_h, json={"phone": _num()}).status_code == 403
    assert client.patch("/api/me", headers=app_h, json={"allergens": []}).status_code == 403
    assert client.get("/api/me", headers=h).json()["phone"] == phone
