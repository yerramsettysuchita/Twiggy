"""The MCP contract is frozen (owner audit, 26 Dec 2026): the hidden tests run 15 ordering tasks against our MCP
server, so a web-app feature must never change what an MCP tool accepts or returns.

tests/mcp_contract.json holds every tool's input and output JSON schema, taken from tools/list over real
Streamable HTTP. Any difference fails here. To change the contract on purpose (a new additive tool, approved by the
owner), regenerate it with TWIGGY_WRITE_MCP_CONTRACT=1 and say so in the commit message.

The second test proves the web app's extra fields (kitchen notes, payment id, gate note, delivery fee) stay out of
MCP results at runtime too, not only out of the schema."""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

from .test_mcp import _data, _token, base_url, run  # noqa: F401 (base_url is a fixture)

CONTRACT = Path(__file__).with_name("mcp_contract.json")
REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"}


def _schemas(base) -> dict:
    async def fn(mcp):
        return (await mcp.list_tools()).tools
    return {t.name: {"input": t.input_schema, "output": t.output_schema} for t in run(base, _token(base), fn)}


def test_mcp_tool_schemas_match_the_frozen_contract(base_url):  # noqa: F811
    now = _schemas(base_url)
    if os.environ.get("TWIGGY_WRITE_MCP_CONTRACT") == "1" or not CONTRACT.exists():
        CONTRACT.write_text(json.dumps(now, indent=1, sort_keys=True), encoding="utf-8")
    frozen = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert REQUIRED <= set(frozen)
    changed = sorted(n for n in frozen if json.dumps(frozen[n], sort_keys=True) != json.dumps(now.get(n), sort_keys=True))
    assert not changed, f"MCP schemas changed for {changed}; the contract is frozen (see this file's docstring)"
    assert set(now) == set(frozen), f"tools added or removed: {set(now) ^ set(frozen)}"


def test_web_only_fields_never_reach_mcp_results(base_url):  # noqa: F811
    token = _token(base_url)
    h = {"Authorization": f"Bearer {token}"}
    r = httpx.post(f"{base_url}/api/cart/items", headers=h, timeout=30,
                   json={"dish_id": "D0001", "quantity": 1, "replace_cart": True, "spice_pref": "milder",
                         "cooking_note": "less oil"})
    assert r.status_code == 200 and r.json()["items"][0]["cooking_note"] == "less oil"  # the web app sees it

    async def fn(mcp):
        cart = _data(await mcp.call_tool("view_cart", {}))
        menu = _data(await mcp.call_tool("get_menu", {"restaurant_id": "R001"}))
        search = _data(await mcp.call_tool("search_restaurants", {"query": "dosa"}))
        p = _data(await mcp.call_tool("preview_order", {}))
        order = _data(await mcp.call_tool("place_order", {"confirmation_id": p["confirmation_id"]}))
        track = _data(await mcp.call_tool("track_order", {"order_id": order["order_id"]}))
        return cart, menu, search, order, track

    cart, menu, search, order, track = run(base_url, token, fn)
    assert set(cart["items"][0]) & {"spice_pref", "cooking_note"} == set()
    assert "delivery_fee" not in menu["restaurant"]
    assert all("delivery_fee" not in c for c in search["restaurants"])
    for o in (order, track):
        assert set(o) & {"payment_reference", "payment_note", "item_notes", "scheduled_for"} == set()
        assert "gate_note" not in (o.get("delivery") or {})
