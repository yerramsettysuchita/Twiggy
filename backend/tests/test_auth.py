"""M1: auth, profile, the eval-token contract and token scopes."""

from app.models import User
from app.security import SCOPE_READ
from app.services import users
from app.services.geo import CITY_CENTRES


def test_eval_token_contract(client):
    r = client.post("/api/eval/token",
                    json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
    assert r.status_code == 200
    body = r.json()
    assert list(body) == ["token"]  # exactly {"token": "..."}
    me = client.get("/api/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200
    p = me.json()
    assert (p["diet"], p["allergens"], p["city"], p["default_budget"]) == ("veg", ["peanut"], "Bengaluru", 500)
    assert (p["lat"], p["lng"]) == CITY_CENTRES["Bengaluru"]  # placed at the city centre
    assert p["is_eval"] is True


def test_eval_token_creates_a_fresh_user_each_call(client, new_user):
    _, h1 = new_user()
    _, h2 = new_user()
    assert client.get("/api/me", headers=h1).json()["id"] != client.get("/api/me", headers=h2).json()["id"]


def test_eval_token_all_four_diets_and_aliases(client):
    for diet in ("veg", "jain", "eggetarian", "nonveg"):
        r = client.post("/api/eval/token", json={"diet": diet, "allergens": [], "city": "Pune", "budget": 400})
        assert r.status_code == 200, diet
    # "nuts" expands to peanut + tree_nut; "fish" is a recognised allergen; city is case-insensitive
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["nuts", "fish"], "city": "mumbai"})
    me = client.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert me["allergens"] == ["fish", "peanut", "tree_nut"]
    assert me["city"] == "Mumbai" and me["default_budget"] == 500  # budget defaults to 500


def test_eval_token_rejects_bad_input(client):
    bad = [
        {"diet": "carnivore", "allergens": [], "city": "Pune", "budget": 500},
        {"diet": "veg", "allergens": ["sesame"], "city": "Pune", "budget": 500},  # unknown allergen: never silently dropped
        {"diet": "veg", "allergens": [], "city": "Atlantis", "budget": 500},
        {"diet": "veg", "allergens": [], "city": "Pune", "budget": -5},
        {"allergens": [], "city": "Pune"},
    ]
    for body in bad:
        assert client.post("/api/eval/token", json=body).status_code == 422, body


def test_signup_login_me_patch(client):
    r = client.post("/api/auth/signup", json={
        "email": "Asha@Example.com", "password": "correct horse", "name": "Asha", "diet": "jain",
        "allergens": ["dairy"], "city": "Delhi", "address": "12 MG Road", "spice_tolerance": 2})
    assert r.status_code == 201, r.text
    assert set(r.json()["scopes"]) == {"read", "order"}
    assert client.post("/api/auth/signup", json={
        "email": "asha@example.com", "password": "another one", "diet": "veg", "city": "Delhi"}).status_code == 409

    assert client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong pass"}).status_code == 401
    login = client.post("/api/auth/login", json={"email": "ASHA@example.com", "password": "correct horse"})
    assert login.status_code == 200
    h = {"Authorization": f"Bearer {login.json()['token']}"}
    assert client.get("/api/me", headers=h).json()["address"] == "12 MG Road"

    patched = client.patch("/api/me", headers=h, json={"allergens": ["nuts"], "city": "Chennai", "default_budget": 900})
    assert patched.status_code == 200
    p = patched.json()
    assert p["allergens"] == ["peanut", "tree_nut"] and p["city"] == "Chennai" and p["default_budget"] == 900
    assert (p["lat"], p["lng"]) == CITY_CENTRES["Chennai"]
    assert client.patch("/api/me", headers=h, json={"lat": 13.0}).status_code == 422  # lat without lng
    assert client.patch("/api/me", headers=h, json={"diet": "meat"}).status_code == 422


def test_password_and_token_are_never_stored_in_plain(client, db):
    r = client.post("/api/auth/signup", json={"email": "plain@example.com", "password": "secret-pass-1",
                                              "diet": "veg", "city": "Pune"})
    token = r.json()["token"]
    user = db.query(User).filter(User.email == "plain@example.com").one()
    assert user.password_hash.startswith("$argon2")
    from app.models import AuthToken
    stored = [t.token_hash for t in db.query(AuthToken).filter(AuthToken.user_id == user.id)]
    assert token not in stored and all(len(h) == 64 for h in stored)


def test_missing_and_invalid_tokens(client):
    r = client.get("/api/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "MISSING_TOKEN"
    assert r.headers["www-authenticate"] == "Bearer"
    assert client.get("/api/me", headers={"Authorization": "Bearer tw_not_a_real_token"}).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_scope_check_read_only_token_cannot_add_to_cart(client, db, settings, new_user):
    _, h = new_user()
    user = db.get(User, client.get("/api/me", headers=h).json()["id"])
    token, _ = users.issue_token(db, settings, user, kind="session", scopes=(SCOPE_READ,), ttl_hours=1)
    db.commit()
    ro = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/cart", headers=ro).status_code == 200  # read is allowed
    r = client.post("/api/cart/items", headers=ro, json={"dish_id": "D0001", "quantity": 1})
    assert r.status_code == 403 and r.json()["error"]["code"] == "INSUFFICIENT_SCOPE"


def test_production_refuses_to_start_without_a_pepper(tmp_path):
    import pytest

    from app.config import Settings
    from app.main import create_app

    url = f"sqlite:///{(tmp_path / 'p.db').as_posix()}"
    with pytest.raises(RuntimeError, match="JWT_OR_TOKEN_PEPPER"):
        create_app(Settings(_env_file=None, database_url=url, app_env="production"))
    assert create_app(Settings(_env_file=None, database_url=url, app_env="production", jwt_or_token_pepper="p" * 48))
    assert create_app(Settings(_env_file=None, database_url=url))  # development: allowed


def test_cors_allows_each_listed_frontend_origin_only(tmp_path):
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    url = f"sqlite:///{(tmp_path / 'cors.db').as_posix()}"
    app = create_app(Settings(_env_file=None, database_url=url,
                              frontend_origin="https://twiggy.vercel.app, http://localhost:3000/"))
    with TestClient(app) as c:
        for origin in ("https://twiggy.vercel.app", "http://localhost:3000"):
            r = c.options("/api/restaurants", headers={"Origin": origin, "Access-Control-Request-Method": "GET",
                                                        "Access-Control-Request-Headers": "authorization"})
            assert r.status_code == 200 and r.headers["access-control-allow-origin"] == origin
        r = c.options("/api/restaurants", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
        assert "access-control-allow-origin" not in r.headers
