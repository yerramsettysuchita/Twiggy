

def test_security_headers_on_json_and_on_the_genie_stream(client):
    """NFR: nosniff and no framing on every response, the SSE stream included (pure ASGI, nothing buffered)."""
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "strict-transport-security" not in r.headers  # HSTS only in production, over HTTPS
    tok = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}).json()["token"]
    s = client.post("/api/genie/chat", headers={"Authorization": f"Bearer {tok}"}, json={"message": "hello"})
    assert s.headers["content-type"].startswith("text/event-stream") and s.headers["x-content-type-options"] == "nosniff"


def test_hsts_is_sent_in_production(tmp_path):
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.main import create_app
    s = Settings(_env_file=None, app_env="production", jwt_or_token_pepper="test-pepper-only", auto_seed=False,
                 database_url=f"sqlite:///{(tmp_path / 'prod.db').as_posix()}")
    with TestClient(create_app(s)) as c:
        assert "max-age=31536000" in c.get("/openapi.json").headers.get("strict-transport-security", "")
