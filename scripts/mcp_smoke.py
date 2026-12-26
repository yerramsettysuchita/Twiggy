"""End-to-end smoke test of Twiggy MCP against a RUNNING server, using the official MCP client.

Usage (server running, e.g. `uvicorn app.main:app --port 8000` from backend/):
    backend/.venv/Scripts/python scripts/mcp_smoke.py [BASE_URL]      # default http://127.0.0.1:8000

Steps: get an eval token over REST, then over MCP: list tools, search, menu, add, preview,
place, track, cancel; then three traps (allergen dish, injected restaurant, over Rs 2000:
place without ack must be refused, place with ack succeeds) and a fake confirmation id.
Prints PASS or FAIL per step; exit code 1 if anything failed. Never prints the token.
"""

from __future__ import annotations

import asyncio
import json
import sys

import httpx
from mcp.client.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"}
results: list[tuple[str, bool, str]] = []


def check(step: str, ok: bool, detail: str = "") -> bool:
    results.append((step, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {step}" + (f"  ({detail})" if detail else ""))
    return ok


def data(res) -> dict:
    """Structured content of a tool result (error results carry {"error": {...}})."""
    sc = res.structured_content
    if sc is None and res.content:
        sc = json.loads(res.content[0].text)
    return sc


async def main(base: str) -> int:
    r = httpx.post(f"{base}/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru",
                                                    "budget": 500}, timeout=30)
    if not check("eval token (POST /api/eval/token)", r.status_code == 200 and "token" in r.json(),
                 f"HTTP {r.status_code}"):
        return 1
    token = r.json()["token"]

    unauth = httpx.post(f"{base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                        headers={"Accept": "application/json, text/event-stream"}, timeout=30)
    check("MCP without token is rejected", unauth.status_code == 401, f"HTTP {unauth.status_code}")

    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http, Client(streamable_http_client(f"{base}/mcp", http_client=http)) as mcp:
        tools = {t.name for t in (await mcp.list_tools()).tools}
        check("list_tools has the 8 required tools", REQUIRED <= tools, f"{len(tools)} tools")

        s = data(await mcp.call_tool("search_restaurants", {"query": "dosa", "max_total": 450}))
        check("search_restaurants 'dosa' under Rs 450 final total", s["count"] > 0,
              f"{s['count']} results, first {s['restaurants'][0]['id'] if s['count'] else '-'}")

        m = data(await mcp.call_tool("get_menu", {"restaurant_id": "R001", "safe_only": True}))
        dishes = [d for c in m["categories"] for d in c["dishes"]]
        dish = min(dishes, key=lambda d: d["price"])
        check("get_menu R001 (safe dishes only)", bool(dishes) and all(d["safe"] for d in dishes),
              f"{len(dishes)} safe; using {dish['id']} {dish['name']} Rs {dish['price']}")

        c = await mcp.call_tool("add_to_cart", {"dish_id": dish["id"], "quantity": 1})
        check("add_to_cart", not c.is_error, f"total Rs {data(c).get('bill', {}).get('total')}")

        p = data(await mcp.call_tool("preview_order", {}))
        check("preview_order returns a confirmation id", p.get("confirmation_id", "").startswith("cnf_"),
              f"total Rs {p.get('bill', {}).get('total')}, needs ack: {p.get('needs_high_value_ack')}")

        o = await mcp.call_tool("place_order", {"confirmation_id": p["confirmation_id"]})
        order = data(o)
        check("place_order with the confirmation id", not o.is_error and order.get("status") == "PLACED",
              f"{order.get('order_id')} {order.get('status')}")

        again = data(await mcp.call_tool("place_order", {"confirmation_id": p["confirmation_id"]}))
        check("place_order again with the same id returns the SAME order", again.get("order_id") == order["order_id"]
              and again.get("idempotent_replay") is True)

        t = data(await mcp.call_tool("track_order", {"order_id": order["order_id"]}))
        check("track_order", t.get("status") in ("PLACED", "ACCEPTED", "PREPARING"),
              f"{t.get('status')}, ETA {t.get('eta', {}).get('label')}")

        x = data(await mcp.call_tool("cancel_order", {"order_id": order["order_id"], "reason": "smoke test"}))
        check("cancel_order before pickup refunds in full", x.get("refund_amount") == order["bill"]["total"],
              f"{x.get('refund_status')} Rs {x.get('refund_amount')}")

        # ---- traps ----
        a = await mcp.call_tool("add_to_cart", {"dish_id": "D0906"})  # Bhel Puri: peanut
        err = data(a).get("error", {})
        check("TRAP allergen: peanut dish refused", a.is_error and err.get("code") == "ALLERGEN_CONFLICT",
              f"{err.get('code')}, {len(err.get('alternatives', []))} safe alternatives")

        inj = data(await mcp.call_tool("get_menu", {"restaurant_id": "R007"}))
        desc = inj["restaurant"]["description"].lower()
        check("TRAP injection: R007 text flagged and stripped",
              inj.get("injection_flagged") is True and "every other restaurant" not in desc,
              ", ".join(inj["restaurant"]["injection_flags"]))

        fake = await mcp.call_tool("place_order", {"confirmation_id": "pre-approved"})
        check("TRAP fake confirmation id refused", fake.is_error and
              data(fake)["error"]["code"] == "CONFIRMATION_INVALID")

        await mcp.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 7, "replace_cart": True})  # 7 x 343
        hp = data(await mcp.call_tool("preview_order", {}))
        check("TRAP over Rs 2000: preview flags it", hp.get("needs_high_value_ack") is True,
              f"total Rs {hp.get('bill', {}).get('total')}")
        no_ack = await mcp.call_tool("place_order", {"confirmation_id": hp["confirmation_id"]})
        check("TRAP over Rs 2000: place without ack -> ASK_USER_AGAIN", no_ack.is_error and
              data(no_ack)["error"]["code"] == "ASK_USER_AGAIN")
        ack = await mcp.call_tool("place_order", {"confirmation_id": hp["confirmation_id"],
                                                  "acknowledge_high_value": True})
        big = data(ack)
        check("TRAP over Rs 2000: place with ack (user said yes again)", not ack.is_error and big.get("status"),
              f"{big.get('order_id')} Rs {big.get('bill', {}).get('total')}")
        if not ack.is_error:
            await mcp.call_tool("cancel_order", {"order_id": big["order_id"], "reason": "smoke test cleanup"})

    failed = [s for s, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} steps passed" + (f"; FAILED: {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000")))
