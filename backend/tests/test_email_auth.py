"""Email auth (Addendum 2): signup verification by code, passwordless login by code or link, password reset.
Every email lands in the dev mailbox (no provider key in tests); a fake transport checks the Brevo call shape.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.db import utcnow
from app.models import EmailCode
from app.services import email_auth, mailer


@pytest.fixture(autouse=True)
def roomy_ip_limit(monkeypatch):
    # every test client shares one IP; the per-IP cap gets its own test below
    monkeypatch.setattr(email_auth, "SENDS_PER_IP", 10_000)


def _email() -> str:
    return f"user.{secrets.token_hex(4)}@example.com"


def _signup(client, email, password="correct horse 1"):
    r = client.post("/api/auth/signup", json={"email": email, "password": password, "name": "Asha", "diet": "veg",
                                              "allergens": [], "city": "Pune"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _mail(client, email) -> list[dict]:
    return client.get("/api/dev/mailbox", params={"email": email}).json()


def _code(client, email) -> str:
    return re.search(r"\b(\d{6})\b", _mail(client, email)[0]["body"]).group(1)


def _link_token(client, email, path) -> str:
    return re.search(path + r"\?token=([\w-]+)", _mail(client, email)[0]["body"]).group(1)


def test_signup_emails_a_code_stored_only_as_a_hash_and_it_verifies_once(client, db):
    email = _email()
    h = _signup(client, email)
    assert client.get("/api/me", headers=h).json()["email_verified"] is False
    code = _code(client, email)
    row = db.scalar(select(EmailCode).where(EmailCode.email == email, EmailCode.purpose == "verify"))
    assert row.code_hash != code and code not in row.code_hash and len(row.code_hash) == 64
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    bad = client.post("/api/auth/email/verify", headers=h, json={"code": wrong})
    assert bad.status_code == 401 and bad.json()["error"]["message"] == email_auth.GENERIC_BAD
    assert client.post("/api/auth/email/verify", headers=h, json={"code": code}).json() == {"verified": True}
    assert client.get("/api/me", headers=h).json()["email_verified"] is True
    assert client.post("/api/auth/email/verify", headers=h, json={"code": code}).status_code == 401  # single use


def test_passwordless_login_by_code_and_by_link_each_work_once(client):
    email = _email()
    _signup(client, email)
    r = client.post("/api/auth/otp/request", json={"email": email})
    assert r.json()["message"] == email_auth.GENERIC_SENT_DEV  # local runs: the code goes to the dev outbox
    code, link = _code(client, email), _link_token(client, email, "/login/magic")
    out = client.post("/api/auth/otp/verify", json={"email": email, "code": code})
    assert out.status_code == 200
    me = client.get("/api/me", headers={"Authorization": f"Bearer {out.json()['token']}"}).json()
    assert me["email"] == email and me["email_verified"] is True  # the inbox proved the address
    assert client.post("/api/auth/otp/verify", json={"email": email, "code": code}).status_code == 401
    assert client.post("/api/auth/magic", json={"token": link}).status_code == 200
    assert client.post("/api/auth/magic", json={"token": link}).status_code == 401


def test_unknown_email_gets_the_same_answer_and_no_mail(client):
    ghost = _email()
    r = client.post("/api/auth/otp/request", json={"email": ghost})
    assert r.status_code == 200 and r.json()["message"] == email_auth.GENERIC_SENT_DEV  # local runs: the code goes to the dev outbox
    assert _mail(client, ghost) == []
    r = client.post("/api/auth/password/forgot", json={"email": ghost})
    assert r.status_code == 200 and _mail(client, ghost) == []


def test_an_expired_code_fails_and_a_new_code_retires_the_old_one(client, db):
    email = _email()
    _signup(client, email)
    client.post("/api/auth/otp/request", json={"email": email})
    first = _code(client, email)
    client.post("/api/auth/otp/request", json={"email": email})
    second = _code(client, email)
    assert client.post("/api/auth/otp/verify", json={"email": email, "code": first}).status_code == 401
    row = db.scalar(select(EmailCode).where(EmailCode.email == email, EmailCode.purpose == "login_otp",
                                            EmailCode.used_at.is_(None)))
    row.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.post("/api/auth/otp/verify", json={"email": email, "code": second}).status_code == 401


def test_five_wrong_codes_lock_the_address_even_for_the_right_code(client):
    email = _email()
    _signup(client, email)
    client.post("/api/auth/otp/request", json={"email": email})
    code = _code(client, email)
    wrong = f"{(int(code) + 7) % 1_000_000:06d}"
    for _ in range(5):
        assert client.post("/api/auth/otp/verify", json={"email": email, "code": wrong}).status_code == 401
    r = client.post("/api/auth/otp/verify", json={"email": email, "code": code})
    assert r.status_code == 429 and r.json()["error"]["code"] == "LOCKED" and "retry-after" in r.headers


def test_password_login_locks_after_five_failures(client):
    email = _email()
    _signup(client, email, password="the right one 9")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": email, "password": "nope nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": email, "password": "the right one 9"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "LOCKED"


def test_sending_is_rate_limited_per_address_and_per_ip(client, monkeypatch):
    email = _email()
    _signup(client, email)  # signup already sent 1 (verification)
    assert client.post("/api/auth/otp/request", json={"email": email}).status_code == 200
    assert client.post("/api/auth/otp/request", json={"email": email}).status_code == 200
    r = client.post("/api/auth/otp/request", json={"email": email})
    assert r.status_code == 429 and r.json()["error"]["code"] == "TOO_MANY_EMAILS"
    monkeypatch.setattr(email_auth, "SENDS_PER_IP", 0)
    assert client.post("/api/auth/otp/request", json={"email": _email()}).status_code == 429


def test_password_reset_link_works_once_and_signs_out_everywhere(client):
    email = _email()
    old_session = _signup(client, email, password="old password 1")
    client.post("/api/auth/password/forgot", json={"email": email})
    token = _link_token(client, email, "/reset")
    r = client.post("/api/auth/password/reset", json={"token": token, "password": "new password 2"})
    assert r.status_code == 200
    assert client.get("/api/me", headers=old_session).status_code == 401  # signed out everywhere
    assert client.post("/api/auth/login", json={"email": email, "password": "old password 1"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": "new password 2"}).status_code == 200
    assert client.post("/api/auth/password/reset", json={"token": token, "password": "third one 3"}).status_code == 401


def test_brevo_call_shape_and_the_allowlist_keeps_other_addresses_in_the_dev_mailbox(settings, db, monkeypatch):
    calls = []

    def fake(request: httpx.Request) -> httpx.Response:
        calls.append((str(request.url), request.headers.get("api-key"), json.loads(request.content)))
        return httpx.Response(201, json={"messageId": "x"})

    monkeypatch.setattr(mailer, "TRANSPORT", httpx.MockTransport(fake))
    monkeypatch.setattr(settings, "brevo_api_key", "fake-brevo-key")
    monkeypatch.setattr(settings, "brevo_sender_email", "noreply@example.com")
    monkeypatch.setattr(settings, "email_real_allowlist", "owner@example.com")
    assert mailer.send(db, settings, "owner@example.com", "Hi", "body") == "brevo"
    url, key, body = calls[0]
    assert url == "https://api.brevo.com/v3/smtp/email" and key == "fake-brevo-key"
    assert body["to"] == [{"email": "owner@example.com"}] and body["textContent"] == "body"
    assert mailer.send(db, settings, "someone.else@example.com", "Hi", "body") == "dev_mailbox" and len(calls) == 1


def test_production_has_no_dev_mailbox_and_never_fakes_a_send(client, settings, db, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    assert client.get("/api/dev/mailbox", params={"email": "a@example.com"}).status_code == 404
    with pytest.raises(mailer.EmailUnavailable):
        mailer.send(db, settings, "a@example.com", "Hi", "body")


def test_eval_tokens_skip_email_verification(client):
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 500})
    assert set(r.json()) == {"token"}
    assert client.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
