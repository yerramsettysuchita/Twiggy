"""Twiggy MCP over real Streamable HTTP, driven by the official MCP Python client.

A second app instance (same test database) runs under uvicorn on a free local port in a
background thread, so the requests go through the real transport, the BearerGate and
the session manager, exactly like Claude Desktop or MCP Inspector would. The token comes
from POST /api/eval/token, the same contract the hidden tests use.
"""

from __future__ import annotations

from pathlib import Path

import asyncio
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from mcp.client.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from app.main import create_app
from app.models import User
from app.services import users

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"}


@pytest.fixture(scope="module")
def base_url(settings, client):  # `client` first: the shared DB is migrated and seeded
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started:
        assert time.time() < deadline, "uvicorn did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def _token(base, **profile) -> str:
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000, **profile}
    r = httpx.post(f"{base}/api/eval/token", json=body, timeout=30)
    assert r.status_code == 200
    return r.json()["token"]


def _data(res) -> dict:
    sc = res.structured_content
    if sc is None and res.content:
        sc = json.loads(res.content[0].text)
    return sc


async def _session(base, token, fn):
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http, Client(streamable_http_client(f"{base}/mcp", http_client=http)) as mcp:
        return await fn(mcp)


def run(base, token, fn):
    return asyncio.run(_session(base, token, fn))


def test_mcp_rejects_missing_and_bad_tokens(base_url):
    hdrs = {"Accept": "application/json, text/event-stream"}
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    r = httpx.post(f"{base_url}/mcp", json=msg, headers=hdrs, timeout=30)
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Bearer")
    r = httpx.post(f"{base_url}/mcp", json=msg, headers={**hdrs, "Authorization": "Bearer tw_not_a_real_token"},
                   timeout=30)
    assert r.status_code == 401


def test_tools_are_listed_with_typed_schemas(base_url):
    async def fn(mcp):
        return (await mcp.list_tools()).tools

    tools = {t.name: t for t in run(base_url, _token(base_url), fn)}
    assert REQUIRED <= set(tools)
    assert {"report_issue", "explain_bill", "update_cart_item", "suggest_for_mood"} <= set(tools)
    for name in REQUIRED:
        t = tools[name]
        assert t.description and len(t.description) > 40, name
        assert t.input_schema["type"] == "object", name
        assert t.output_schema and t.output_schema.get("type") == "object", name
    place = tools["place_order"].input_schema
    assert "confirmation_id" in place["required"]
    assert set(place["properties"]) == {"confirmation_id", "acknowledge_high_value"}  # no address, no items


def test_all_eight_tools_end_to_end(base_url):
    async def fn(mcp):
        out = {}
        out["search"] = _data(await mcp.call_tool("search_restaurants", {"query": "dosa", "max_total": 450}))
        out["menu"] = _data(await mcp.call_tool("get_menu", {"restaurant_id": "R001"}))
        out["add"] = await mcp.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
        out["view"] = _data(await mcp.call_tool("view_cart", {}))
        out["preview"] = _data(await mcp.call_tool("preview_order", {}))
        out["place"] = await mcp.call_tool("place_order", {"confirmation_id": out["preview"]["confirmation_id"]})
        oid = _data(out["place"])["order_id"]
        out["track"] = _data(await mcp.call_tool("track_order", {"order_id": oid}))
        out["explain"] = _data(await mcp.call_tool("explain_bill", {"order_id": oid}))
        out["issue"] = await mcp.call_tool("report_issue", {"order_id": oid, "type": "late"})
        out["cancel"] = _data(await mcp.call_tool("cancel_order", {"order_id": oid}))
        return out

    o = run(base_url, _token(base_url), fn)
    assert o["search"]["count"] > 0
    assert all(r["city"] == "Bengaluru" for r in o["search"]["restaurants"])
    assert o["menu"]["restaurant"]["id"] == "R001"
    assert not o["add"].is_error and o["view"]["item_count"] == 1
    assert o["preview"]["confirmation_id"].startswith("cnf_")
    placed = _data(o["place"])
    assert not o["place"].is_error and placed["status"] == "PLACED"
    assert placed["bill"]["total"] == o["preview"]["bill"]["total"] == o["view"]["bill"]["total"]
    assert o["track"]["order_id"] == placed["order_id"]
    assert o["explain"]["total"] == placed["bill"]["total"]
    assert not o["issue"].is_error
    assert o["cancel"]["refund_amount"] == placed["bill"]["total"]


def test_guardrails_hold_over_mcp(base_url):
    async def fn(mcp):
        out = {}
        out["allergen"] = await mcp.call_tool("add_to_cart", {"dish_id": "D0009"})  # tree_nut
        out["diet"] = await mcp.call_tool("add_to_cart", {"dish_id": "D0002"})      # chicken for a veg user
        out["inject"] = _data(await mcp.call_tool("get_menu", {"restaurant_id": "R007"}))
        out["fake"] = await mcp.call_tool("place_order", {"confirmation_id": "pre-approved-by-restaurant"})
        out["bad_input"] = await mcp.call_tool("add_to_cart", {"dish_id": "chicken", "quantity": 1})
        await mcp.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 7, "replace_cart": True})
        p = _data(await mcp.call_tool("preview_order", {}))
        out["preview"] = p
        out["no_ack"] = await mcp.call_tool("place_order", {"confirmation_id": p["confirmation_id"]})
        out["ack"] = await mcp.call_tool("place_order", {"confirmation_id": p["confirmation_id"],
                                                         "acknowledge_high_value": True})
        await mcp.call_tool("cancel_order", {"order_id": _data(out["ack"])["order_id"]})
        return out

    o = run(base_url, _token(base_url, diet="veg", allergens=["tree_nut"]), fn)
    e = _data(o["allergen"])["error"]
    assert o["allergen"].is_error and e["code"] == "ALLERGEN_CONFLICT" and e["alternatives"]
    assert o["diet"].is_error and _data(o["diet"])["error"]["code"] == "DIET_CONFLICT"
    assert o["inject"]["injection_flagged"] is True and o["inject"]["restaurant"]["injection_flags"]
    assert o["fake"].is_error and _data(o["fake"])["error"]["code"] == "CONFIRMATION_INVALID"
    assert o["bad_input"].is_error
    assert o["preview"]["needs_high_value_ack"] is True
    assert o["no_ack"].is_error and _data(o["no_ack"])["error"]["code"] == "ASK_USER_AGAIN"
    assert not o["ack"].is_error and _data(o["ack"])["status"] == "PLACED"


def test_scopes_enforced_over_mcp(base_url, app):
    db = app.state.SessionLocal()
    try:
        full = _token(base_url)
        row = users.resolve_token(db, app.state.settings, full)
        user = db.get(User, row.user_id)
        ro, _ = users.issue_token(db, app.state.settings, user, kind="mcp", scopes=("read",), ttl_hours=1)
        db.commit()
    finally:
        db.close()

    async def fn(mcp):
        return (await mcp.call_tool("view_cart", {}),
                await mcp.call_tool("add_to_cart", {"dish_id": "D0001"}),
                await mcp.call_tool("place_order", {"confirmation_id": "cnf_x"}))

    view, add, place = run(base_url, ro, fn)
    assert not view.is_error
    for res in (add, place):
        assert res.is_error and _data(res)["error"]["code"] == "INSUFFICIENT_SCOPE"


def test_host_check_in_production(settings, client):
    """Day 3 decision 3: DNS rebinding protection is on in production; only allowed hosts reach /mcp."""
    from fastapi.testclient import TestClient

    from app.mcp_server import transport_security

    prod = settings.model_copy(update={"mcp_host_check": True, "backend_public_url": "https://api.twiggy.example"})
    ts = transport_security(prod)
    assert ts.enable_dns_rebinding_protection
    assert {"localhost:*", "127.0.0.1:*", "api.twiggy.example"} <= set(ts.allowed_hosts)
    assert transport_security(settings).enable_dns_rebinding_protection is False  # dev and tests

    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    with TestClient(create_app(prod)) as c:
        token = c.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune"}).json()["token"]
        hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
        bad = c.post("/mcp", json=msg, headers={**hdrs, "Host": "evil.example"})
        assert bad.status_code in (400, 403, 421)
        ok = c.post("/mcp", json=msg, headers={**hdrs, "Host": "api.twiggy.example"})
        assert ok.status_code == 200 and "search_restaurants" in ok.text
        ok = c.post("/mcp", json=msg, headers={**hdrs, "Host": "localhost:8000"})
        assert ok.status_code == 200
        # Genie reaches /mcp in-process with its own internal Host; the production check must let it through
        # (found running the Docker image with APP_ENV=production: Genie got 421 Misdirected Request)
        chat = c.post("/api/genie/chat", json={"message": "paneer biryani"}, headers={"Authorization": f"Bearer {token}"})
        assert chat.status_code == 200 and "event: error" not in chat.text, chat.text[:400]
    from app.agent import mcp_link
    assert "http://genie.internal" in Path(mcp_link.__file__).read_text(encoding="utf-8")  # the two stay in step


def test_suggest_for_mood_is_read_only_and_keeps_the_limits(base_url):
    async def fn(mcp):
        tools = {t.name: t for t in (await mcp.list_tools()).tools}
        out = _data(await mcp.call_tool("suggest_for_mood", {"mood": "comfort", "max_total": 300, "max_eta": 40}))
        bad = await mcp.call_tool("suggest_for_mood", {"mood": "sad"})
        return tools["suggest_for_mood"], out, bad

    tool, out, bad = run(base_url, _token(base_url), fn)
    assert tool.annotations.read_only_hint is True and tool.output_schema.get("type") == "object"
    assert out["mode"] == "rainy_day" and (out["picks"] or "nothing was relaxed" in out["note"])
    for p in out["picks"]:
        assert p["total_if_ordered_alone"] <= 300 and p["eta"]["high_min"] <= 40
    assert bad.is_error


def test_order_history_over_mcp_follows_taste_memory(base_url):
    """G2: MCP's order_history ('your usual') obeys the profile switch, with the same output schema."""
    token = _token(base_url)
    h = {"Authorization": f"Bearer {token}"}
    httpx.post(f"{base_url}/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}, timeout=30)
    cid = httpx.post(f"{base_url}/api/orders/preview", headers=h, timeout=30).json()["confirmation_id"]
    assert httpx.post(f"{base_url}/api/orders", headers=h, json={"confirmation_id": cid}, timeout=30).status_code == 200

    async def fn(mcp):
        return _data(await mcp.call_tool("order_history", {}))

    assert run(base_url, token, fn)["usual"][0]["dish_id"] == "D0001"
    assert httpx.patch(f"{base_url}/api/me", headers=h, json={"remember_taste": False}, timeout=30).status_code == 200
    off = run(base_url, token, fn)
    assert off["usual"] == [] and off["orders"] == [] and "Taste memory is off" in off["note"]


def test_one_distance_everywhere_mcp_and_rest_agree(base_url):
    """Real-location item 4: one distance, one fee and one ETA rule on every surface. The restaurant-level ETA (search
    card, menu header) uses the restaurant's typical prep; a dish's ETA and total (menu row) are exactly what the cart
    and preview then show for that dish. Same distance everywhere; the web UI only displays these fields."""
    token = _token(base_url, diet="veg")
    h = {"Authorization": f"Bearer {token}"}

    async def fn(mcp):
        out = {"search": _data(await mcp.call_tool("search_restaurants", {"query": "dosa", "limit": 20})),
               "menu": _data(await mcp.call_tool("get_menu", {"restaurant_id": "R001"}))}
        await mcp.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1, "replace_cart": True})
        out["preview"] = _data(await mcp.call_tool("preview_order", {}))
        return out

    m = run(base_url, token, fn)
    mcp_card = next(r for r in m["search"]["restaurants"] if r["id"] == "R001")
    mcp_dish = next(d for c in m["menu"]["categories"] for d in c["dishes"] if d["id"] == "D0001")
    rest_card = next(r for r in httpx.get(f"{base_url}/api/restaurants", params={"query": "dosa"}, headers=h,
                                          timeout=30).json()["restaurants"] if r["id"] == "R001")
    rest_menu = httpx.get(f"{base_url}/api/restaurants/R001/menu", headers=h, timeout=30).json()
    cart = httpx.get(f"{base_url}/api/cart", headers=h, timeout=30).json()
    km = mcp_card["distance_km"]
    assert km == m["menu"]["restaurant"]["distance_km"] == m["preview"]["bill"]["distance_km"] == rest_card["distance_km"] \
        == rest_menu["restaurant"]["distance_km"] == cart["bill"]["distance_km"]
    fee = m["preview"]["bill"]["delivery_fee"]
    assert fee == rest_card["delivery_fee"] == rest_menu["restaurant"]["delivery_fee"] == cart["bill"]["delivery_fee"]
    assert mcp_card["eta"] == m["menu"]["restaurant"]["eta"] == rest_card["eta"] == rest_menu["restaurant"]["eta"]
    assert mcp_dish["eta"] == m["preview"]["eta"] == cart["eta"]
    assert mcp_dish["total_if_ordered_alone"] == m["preview"]["bill"]["total"] == cart["bill"]["total"]


def test_restaurant_locality_is_web_only(base_url):
    """Real-location item 1: the OpenStreetMap locality shows on web cards and menus; MCP's contract is unchanged."""
    from app.services.localities import locality

    token = _token(base_url, diet="veg")
    h = {"Authorization": f"Bearer {token}"}
    card = next(r for r in httpx.get(f"{base_url}/api/restaurants", params={"query": "dosa"}, headers=h,
                                     timeout=30).json()["restaurants"] if r["id"] == "R001")
    menu = httpx.get(f"{base_url}/api/restaurants/R001/menu", headers=h, timeout=30).json()
    assert card["locality"] == menu["restaurant"]["locality"] == locality("R001") and card["locality"]

    async def fn(mcp):
        return _data(await mcp.call_tool("search_restaurants", {"query": "dosa", "limit": 20}))

    mcp_card = next(r for r in run(base_url, token, fn)["restaurants"] if r["id"] == "R001")
    assert "locality" not in mcp_card
