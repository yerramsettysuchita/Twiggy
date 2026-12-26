"""Auth-first entry (25 Dec 2026, revised the same day): nobody uses Twiggy without an account, and there is no
guest mode anywhere.

- Every API route except an explicit public list answers 401 without a token (checked over the app's own route
  table, so a route added later cannot slip through).
- A new account: the web app asks diet, allergies and city first and sends them with the signup; then the email
  code. An account that signed up without them finishes onboarding with PATCH /api/me. Until each step is done the
  API refuses catalogue, cart and order calls with a code that says what is missing.
- There is no guest endpoint in any environment, and a guest token left in a database is refused everywhere.
- The eval token keeps its exact contract and works at once, in production too.
- The judges' sample account is created on start, restored on every start, and its lockout is per network.
- In production the email allowlist is ignored: every person who signs up gets their code.
"""

import re

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import AuthToken, User
from app.services import mailer, sample_account as sample
from app.services.users import issue_token

# Routes anyone may call without an account: the contract, sign-in itself, public data and signed webhooks.
PUBLIC = {
    ("GET", "/api/health"), ("GET", "/api/meta"),
    ("GET", "/api/ping"),                   # keep-alive for an outside cron: no token, no data, no database
    ("POST", "/api/eval/token"),
    ("POST", "/api/auth/signup"), ("POST", "/api/auth/login"),
    ("POST", "/api/auth/otp/request"), ("POST", "/api/auth/otp/verify"), ("POST", "/api/auth/magic"),
    ("POST", "/api/auth/password/forgot"), ("POST", "/api/auth/password/reset"),
    ("GET", "/api/auth/phone/test"),         # the judges' test number and code, published on the login page
    ("POST", "/api/auth/phone/request"), ("POST", "/api/auth/phone/verify"),  # sign in by phone code
    ("GET", "/api/dev/mailbox"),            # development only: 404 in production
    ("GET", "/api/addresses/presets"),      # 30 public landmarks for the address picker
    ("GET", "/api/payments/config"),        # the public key id and the test-mode label, never a secret
    ("GET", "/api/push/key"),               # the VAPID PUBLIC key a browser needs to subscribe; public by design
    ("POST", "/api/payments/webhook"),      # Razorpay calls it; the signature is verified before anything changes
    # group order room: the unguessable room code is the invitation (the preview shows no allergens, joining
    # returns a member key, the event stream carries only a version number); 404 for an unknown or expired code
    ("GET", "/api/groups/{code}/preview"), ("POST", "/api/groups/{code}/join"), ("GET", "/api/groups/{code}/events"),
    ("GET", "/api/mood"),  # the list of moods only (no user data); the picks, GET /api/mood/{mood}, need a token
}


def _filled(path: str) -> str:
    return re.sub(r"\{[^}]+\}", lambda m: "D0001" if "dish" in m.group(0) else "R001" if "restaurant" in m.group(0)
                  else "x1", path)


def test_every_protected_api_route_answers_401_without_a_user(app, client):
    # the app's own route table, as published in its OpenAPI schema (only the signed webhook is left out of it,
    # and that one is public)
    checked = []
    for path, ops in app.openapi()["paths"].items():
        if not path.startswith("/api/"):
            continue
        for method in sorted(m.upper() for m in ops):
            if (method, path) in PUBLIC:
                continue
            r = client.request(method, _filled(path), json={})
            assert r.status_code == 401, f"{method} {path} answered {r.status_code} without a token"
            checked.append(f"{method} {path}")
    # the commerce, cart, order, Genie and notification families are all in the list
    for family in ("/api/restaurants", "/api/cart", "/api/orders", "/api/genie", "/api/notifications", "/api/me"):
        assert any(family in c for c in checked), family
    assert len(checked) >= 40


def _mail_code(client, email: str) -> str:
    body = client.get("/api/dev/mailbox", params={"email": email}).json()[0]["body"]
    return re.search(r"\b(\d{6})\b", body).group(1)


def test_new_account_must_verify_then_onboard_before_any_menu(client):
    email = "first.visit@example.com"
    r = client.post("/api/auth/signup", json={"email": email, "password": "correct horse 9", "name": "Meera"})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}

    me = client.get("/api/me", headers=h).json()  # the account itself is readable from the start
    assert me["email_verified"] is False and me["onboarded"] is False

    r = client.get("/api/restaurants", headers=h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"

    assert client.post("/api/auth/email/verify", headers=h, json={"code": _mail_code(client, email)}).status_code == 200
    r = client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    assert r.status_code == 403 and r.json()["error"]["code"] == "PROFILE_INCOMPLETE"

    # the onboarding must state the diet and city itself; the signup placeholders never count as a choice
    r = client.patch("/api/me", headers=h, json={"onboarded": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "ONBOARDING_INCOMPLETE"
    r = client.patch("/api/me", headers=h, json={"diet": "jain", "allergens": ["dairy"], "city": "Pune", "onboarded": True})
    assert r.status_code == 200 and r.json()["onboarded"] is True and r.json()["diet"] == "jain"

    r = client.get("/api/restaurants", headers=h)
    assert r.status_code == 200 and r.json()["city"] == "Pune"


def test_signup_with_a_full_profile_still_needs_the_email_code(client):
    r = client.post("/api/auth/signup", json={"email": "full.profile@example.com", "password": "correct horse 9",
                                              "diet": "veg", "city": "Delhi"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/me", headers=h).json()["onboarded"] is True
    assert client.get("/api/cart", headers=h).json()["error"]["code"] == "EMAIL_NOT_VERIFIED"


def _prod(tmp_path, **kw) -> Settings:
    return Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'prod.db').as_posix()}", app_env="production",
                    jwt_or_token_pepper="p" * 40, **kw)


@pytest.mark.parametrize("env", ["development", "production"])
def test_there_is_no_guest_mode_in_any_environment(tmp_path, env):
    s = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / f'{env}.db').as_posix()}", app_env=env,
                 jwt_or_token_pepper="p" * 40)
    app = create_app(s)
    assert not any("guest" in path for path in app.openapi()["paths"]), "a guest route exists"
    with TestClient(app) as c:
        assert c.post("/api/auth/guest", json={"diet": "veg", "city": "Pune"}).status_code in (404, 410)  # gone, not "method not allowed": the path itself must not exist
        # a guest token from before (one row in the database) works nowhere: REST answers 401 like any bad token
        db = app.state.SessionLocal()
        try:
            u = db.query(User).filter(User.email == sample.SAMPLE_EMAIL).one()
            old, _ = issue_token(db, s, u, kind="guest", ttl_hours=24)
            db.commit()
        finally:
            db.close()
        r = c.get("/api/restaurants", headers={"Authorization": f"Bearer {old}"})
        assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_TOKEN"
        # the eval contract is untouched: a fresh token works at once, with no email or onboarding
        tok = c.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
        assert tok.status_code == 200 and set(tok.json()) == {"token"}
        assert c.get("/api/restaurants", headers={"Authorization": f"Bearer {tok.json()['token']}"}).status_code == 200


def test_sample_account_signs_in_like_anyone_and_is_restored_on_start(client, app, db):
    r = client.post("/api/auth/login", json={"email": sample.SAMPLE_EMAIL, "password": sample.SAMPLE_PASSWORD})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    me = client.get("/api/me", headers=h).json()
    assert me["email_verified"] and me["onboarded"] and me["diet"] == "veg" and me["allergens"] == ["peanut"]
    assert me["city"] == "Bengaluru" and "Cubbon Park" in me["address"] and me["name"] == "Sam Taster"
    assert [a["label"] for a in me["addresses"]] == ["home"] and me["addresses"][0]["is_default"]
    assert me["default_address_id"] == me["addresses"][0]["id"] and me["delivery_eta"]["label"].endswith("min")
    assert client.get("/api/restaurants", headers=h).status_code == 200

    # a visitor changes the profile; the next start restores it
    client.patch("/api/me", headers=h, json={"diet": "nonveg", "allergens": [], "city": "Delhi"})
    db.expire_all()
    sample.ensure_sample_account(db, app.state.settings)
    u = db.query(User).filter(User.email == sample.SAMPLE_EMAIL).one()
    assert (u.diet, u.allergens, u.city) == ("veg", ["peanut"], "Bengaluru")
    assert u.default_address_id == u.addresses[0].id and "Cubbon Park" in u.address


def test_sample_account_lockout_is_per_network_so_one_visitor_cannot_lock_out_the_judges(tmp_path):
    s = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'lock.db').as_posix()}", trusted_proxy_hops=1)
    with TestClient(create_app(s)) as c:
        bad = {"X-Forwarded-For": "203.0.113.9"}
        for _ in range(5):
            assert c.post("/api/auth/login", headers=bad, json={"email": sample.SAMPLE_EMAIL, "password": "wrong guess"}).status_code == 401
        r = c.post("/api/auth/login", headers=bad, json={"email": sample.SAMPLE_EMAIL, "password": sample.SAMPLE_PASSWORD})
        assert r.status_code == 429  # that network is locked out (rate limits still apply)
        r = c.post("/api/auth/login", headers={"X-Forwarded-For": "198.51.100.4"},
                   json={"email": sample.SAMPLE_EMAIL, "password": sample.SAMPLE_PASSWORD})
        assert r.status_code == 200  # a judge elsewhere still gets in


def test_ordinary_accounts_keep_the_per_address_lockout(tmp_path):
    s = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'lock2.db').as_posix()}", trusted_proxy_hops=1)
    with TestClient(create_app(s)) as c:
        c.post("/api/auth/signup", json={"email": "lock.me@example.com", "password": "correct horse 9"})
        for _ in range(5):
            c.post("/api/auth/login", headers={"X-Forwarded-For": "203.0.113.9"},
                   json={"email": "lock.me@example.com", "password": "wrong guess"})
        r = c.post("/api/auth/login", headers={"X-Forwarded-For": "198.51.100.4"},
                   json={"email": "lock.me@example.com", "password": "correct horse 9"})
        assert r.status_code == 429


@pytest.mark.parametrize("env,expected", [("development", False), ("production", True)])
def test_email_allowlist_applies_to_local_runs_only(env, expected):
    s = Settings(_env_file=None, app_env=env, email_real_allowlist="owner@example.com", jwt_or_token_pepper="p" * 40)
    assert mailer._allowed_for_real(s, "owner@example.com") is True
    assert mailer._allowed_for_real(s, "judge@example.org") is expected


def test_logout_revokes_the_session_token_on_the_server(client):
    token = client.post("/api/auth/login", json={"email": sample.SAMPLE_EMAIL,
                                                 "password": sample.SAMPLE_PASSWORD}).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/me", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 204
    r = client.get("/api/me", headers=h)
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_TOKEN"
