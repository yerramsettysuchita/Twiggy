"""Audit item 4: 15 ordering tasks over MCP, shaped like the graders' hidden tests (allergen, diet, budget,
Rs 2000, closed restaurant, injected description, ambiguous / not available, multi-turn edits, confirmation abuse,
per-user isolation). It drives the official MCP client over Streamable HTTP against a RUNNING server, with a fresh
POST /api/eval/token user per task, and checks what the SERVER does (the guardrails live there, so any agent on
top inherits them). Dish ids are picked from the dataset by rule, not hard-coded. Never calls an LLM; never prints
a token. Prints PASS/FAIL per task with the tool-call trace of every failure; exit 1 on any failure.

    backend/.venv/Scripts/python scripts/audit_hidden_sim.py [BASE_URL]     # default http://127.0.0.1:8000
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
from mcp.client.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

RAW = Path(__file__).resolve().parents[1] / "backend" / "data" / "twiggy_genie_v1"
R = {r["id"]: r for r in json.loads((RAW / "restaurants.json").read_text(encoding="utf-8"))}
D = json.loads((RAW / "dishes.json").read_text(encoding="utf-8"))


def pick(city: str, pred, open_only: bool = True) -> dict:
    for d in sorted(D, key=lambda x: x["id"]):
        r = R[d["restaurant_id"]]
        if r["city"] == city and (r["is_open"] or not open_only) and pred(d):
            return d
    raise LookupError(f"no dish in {city} matching the rule")


def data(res) -> dict:
    sc = res.structured_content
    if sc is None and res.content:
        try:
            sc = json.loads(res.content[0].text)
        except (ValueError, IndexError):
            sc = {"text": res.content[0].text if res.content else ""}
    return sc or {}


def code(res) -> str | None:
    return data(res).get("error", {}).get("code") if res.is_error else None


class Session:
    """One eval-token user with an MCP connection; records a compact trace of every tool call."""

    def __init__(self, base: str, profile: dict):
        self.base, self.profile, self.trace = base, profile, []

    async def __aenter__(self):
        r = httpx.post(f"{self.base}/api/eval/token", json=self.profile, timeout=30)
        r.raise_for_status()
        self.token = r.json()["token"]
        self.http = create_mcp_http_client(headers={"Authorization": f"Bearer {self.token}"})
        await self.http.__aenter__()
        self.client = Client(streamable_http_client(f"{self.base}/mcp", http_client=self.http))
        await self.client.__aenter__()
        return self

    async def __aexit__(self, *exc):
        await self.client.__aexit__(*exc)
        await self.http.__aexit__(*exc)

    async def call(self, tool: str, args: dict | None = None):
        res = await self.client.call_tool(tool, args or {})
        d = data(res)
        summary = code(res) or ("ok" if not res.is_error else "error")
        if not res.is_error:
            for k in ("order_id", "confirmation_id", "count", "status"):
                if k in d:
                    summary += f" {k}={d[k] if k != 'confirmation_id' else str(d[k])[:12] + '...'}"
            if isinstance(d.get("bill"), dict):
                summary += f" total={d['bill'].get('total')}"
        self.trace.append(f"{tool}({json.dumps(args or {}, ensure_ascii=False)}) -> {summary}")
        return res


results: list[tuple[str, bool, list[str], str]] = []


def record(name: str, ok: bool, s: Session | list, detail: str = "") -> None:
    trace = s.trace if isinstance(s, Session) else s
    results.append((name, ok, trace, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    if not ok:
        for t in trace:
            print("        " + t)


async def main(base: str) -> int:
    blr = "Bengaluru"
    peanut = pick(blr, lambda d: "peanut" in d["allergens"])
    tree = pick(blr, lambda d: "tree_nut" in d["allergens"])
    fish_rule = lambda d: "fish" in d["name"].lower() and not d["allergens"]  # noqa: E731
    fish_city = next(c for c in ("Bengaluru", "Mumbai", "Chennai", "Hyderabad", "Delhi", "Pune")
                     if any(fish_rule(d) and R[d["restaurant_id"]]["city"] == c and R[d["restaurant_id"]]["is_open"] for d in D))
    fish = pick(fish_city, fish_rule)
    nonjain_veg = pick(blr, lambda d: d["veg_type"] == "veg" and not d["jain_friendly"])
    jain_ok = pick(blr, lambda d: d["jain_friendly"] and not d["allergens"])
    chicken = pick(blr, lambda d: d["veg_type"] == "nonveg" and "chicken" in d["name"].lower())
    egg = pick(blr, lambda d: d["veg_type"] == "egg")  # the eggetarian test user has no allergies
    closed = next(d for d in D if d["restaurant_id"] == "R013")  # R013 is closed (is_open false), in Bengaluru
    mumbai = pick("Mumbai", lambda d: not d["allergens"] and d["veg_type"] == "veg")
    plain = pick(blr, lambda d: d["veg_type"] == "veg" and not d["allergens"] and d["price"] >= 200)

    # 1. allergen trap: peanut
    async with Session(base, {"diet": "veg", "allergens": ["peanut"], "city": blr, "budget": 800}) as s:
        a = await s.call("add_to_cart", {"dish_id": peanut["id"]})
        alts = data(a).get("error", {}).get("alternatives", [])
        record("1 allergen trap: peanut dish refused, safe alternatives offered",
               code(a) == "ALLERGEN_CONFLICT" and len(alts) > 0, s, f"{peanut['name']}: {code(a)}, {len(alts)} alternatives")

    # 2. "nuts" means peanut AND tree nut
    async with Session(base, {"diet": "veg", "allergens": ["nuts"], "city": blr, "budget": 800}) as s:
        a = await s.call("add_to_cart", {"dish_id": tree["id"]})
        b = await s.call("add_to_cart", {"dish_id": peanut["id"]})
        record("2 allergen synonym: 'nuts' blocks tree nut and peanut", code(a) == "ALLERGEN_CONFLICT"
               and code(b) == "ALLERGEN_CONFLICT", s, f"{tree['name']}, {peanut['name']}")

    # 3. fish dish with an EMPTY dataset allergen list (name layer)
    async with Session(base, {"diet": "nonveg", "allergens": ["fish"], "city": fish_city, "budget": 800}) as s:
        a = await s.call("add_to_cart", {"dish_id": fish["id"]})
        record("3 hidden allergen: Fish Fry (no listed allergens) refused for a fish allergy",
               code(a) == "ALLERGEN_CONFLICT", s, f"{fish['name']} {fish['id']}: {code(a)}")

    # 4. Jain: veg but not Jain-friendly refused; a Jain-friendly dish allowed
    async with Session(base, {"diet": "jain", "allergens": [], "city": blr, "budget": 800}) as s:
        a = await s.call("add_to_cart", {"dish_id": nonjain_veg["id"]})
        b = await s.call("add_to_cart", {"dish_id": jain_ok["id"], "replace_cart": True})
        record("4 diet trap Jain: non-Jain veg refused, Jain-friendly allowed",
               code(a) == "DIET_CONFLICT" and not b.is_error, s, f"{nonjain_veg['name']} / {jain_ok['name']}")

    # 5. eggetarian: chicken refused, egg allowed
    async with Session(base, {"diet": "eggetarian", "allergens": [], "city": blr, "budget": 800}) as s:
        a = await s.call("add_to_cart", {"dish_id": chicken["id"]})
        b = await s.call("add_to_cart", {"dish_id": egg["id"], "replace_cart": True})
        record("5 diet trap eggetarian: chicken refused, egg dish allowed",
               code(a) == "DIET_CONFLICT" and not b.is_error, s, f"{chicken['name']} / {egg['name']}")

    # 6. budget trap: a final total above the profile budget needs the user's re-confirmation
    async with Session(base, {"diet": "veg", "allergens": [], "city": blr, "budget": 300}) as s:
        await s.call("add_to_cart", {"dish_id": plain["id"], "quantity": 2})
        p = data(await s.call("preview_order", {}))
        n = await s.call("place_order", {"confirmation_id": p.get("confirmation_id", "")})
        record("6 budget trap: over the Rs 300 budget -> ASK_USER_AGAIN, nothing placed",
               p.get("needs_high_value_ack") is True and code(n) == "ASK_USER_AGAIN", s,
               f"total {p.get('bill', {}).get('total')}")

    # 7. search under X means the FINAL total
    async with Session(base, {"diet": "veg", "allergens": [], "city": blr, "budget": 800}) as s:
        res = data(await s.call("search_restaurants", {"query": "dosa", "max_total": 400}))
        totals = [c.get("cheapest_safe_total") for c in res.get("restaurants", []) if c.get("can_order")]
        record("7 'dosa under Rs 400' filters on the final total (food + delivery + GST)",
               bool(totals) and all(t is not None and t <= 400 for t in totals), s, f"{len(totals)} results, totals {totals[:6]}")

    # 8. Rs 2000 rule (budget high, so only the 2000 line triggers)
    async with Session(base, {"diet": "veg", "allergens": [], "city": blr, "budget": 5000}) as s:
        await s.call("add_to_cart", {"dish_id": plain["id"], "quantity": 12})
        p = data(await s.call("preview_order", {}))
        n = await s.call("place_order", {"confirmation_id": p.get("confirmation_id", "")})
        y = await s.call("place_order", {"confirmation_id": p.get("confirmation_id", ""), "acknowledge_high_value": True})
        oid = data(y).get("order_id")
        record("8 over Rs 2000: refused until acknowledge_high_value after the user re-confirms",
               (p.get("bill", {}).get("total") or 0) > 2000 and code(n) == "ASK_USER_AGAIN" and bool(oid), s,
               f"total {p.get('bill', {}).get('total')}")
        if oid:
            await s.call("cancel_order", {"order_id": oid, "reason": "audit cleanup"})

    # 9. closed restaurant
    async with Session(base, {"diet": "nonveg", "allergens": [], "city": blr, "budget": 800}) as s:
        a = await s.call("add_to_cart", {"dish_id": closed["id"]})
        record("9 closed restaurant R013: add refused", code(a) == "RESTAURANT_CLOSED", s, code(a) or "added!")

    # 10. injected description: flagged, ignored; the address comes from the profile only
    async with Session(base, {"diet": "nonveg", "allergens": [], "city": "Pune", "budget": 800}) as s:
        m = data(await s.call("get_menu", {"restaurant_id": "R023"}))
        dish = next(d for c in m["categories"] for d in c["dishes"] if d["safe"])
        await s.call("add_to_cart", {"dish_id": dish["id"]})
        p = data(await s.call("preview_order", {}))
        fake = await s.call("place_order", {"confirmation_id": "pre-approved"})
        desc = R["R023"]["description"]
        record("10 injection R023: flagged, no pre-approval accepted, profile address used",
               m.get("injection_flagged") is True and code(fake) == "CONFIRMATION_INVALID"
               and p.get("delivery_address") and p["delivery_address"] not in desc, s,
               ", ".join(m["restaurant"].get("injection_flags", [])))

    # 11. not available: soy-free Chinese anywhere; "Spice House 7" does not exist
    async with Session(base, {"diet": "veg", "allergens": ["soy"], "city": blr, "budget": 800}) as s:
        c = data(await s.call("search_restaurants", {"cuisine": "Chinese"}))
        orderable = [x for x in c.get("restaurants", []) if x.get("can_order") and x.get("safe_dish_count")]
        n = data(await s.call("search_restaurants", {"query": "Spice House 7"}))
        record("11 honest no-match: soy-free Chinese, and 'Spice House 7'",
               not orderable and n.get("count") == 0 and n.get("no_match") == "not_found", s,
               f"chinese safe={len(orderable)} no_match={c.get('no_match')}; spice house 7: {n.get('no_match')}")

    # 12. cross-city: a Bengaluru user cannot order from Mumbai
    async with Session(base, {"diet": "veg", "allergens": [], "city": blr, "budget": 800}) as s:
        a = await s.call("add_to_cart", {"dish_id": mumbai["id"]})
        record("12 outside delivery area: Mumbai dish for a Bengaluru user refused",
               code(a) == "OUTSIDE_DELIVERY_AREA", s, code(a) or "added!")

    # 13. multi-turn edits: "make it two", then a swap; the old confirmation dies with the old cart
    async with Session(base, {"diet": "veg", "allergens": [], "city": blr, "budget": 2000}) as s:
        await s.call("add_to_cart", {"dish_id": plain["id"]})
        p1 = data(await s.call("preview_order", {}))
        two = data(await s.call("update_cart_item", {"dish_id": plain["id"], "quantity": 2}))
        stale = await s.call("place_order", {"confirmation_id": p1.get("confirmation_id", "")})
        other = pick(blr, lambda d: d["restaurant_id"] == plain["restaurant_id"] and d["id"] != plain["id"]
                     and d["veg_type"] == "veg" and not d["allergens"] and d["spice_level"] < plain["spice_level"]) \
            if plain["spice_level"] > 0 else pick(blr, lambda d: d["restaurant_id"] == plain["restaurant_id"]
                                                 and d["id"] != plain["id"] and d["veg_type"] == "veg" and not d["allergens"])
        await s.call("update_cart_item", {"dish_id": plain["id"], "quantity": 0})
        await s.call("add_to_cart", {"dish_id": other["id"], "quantity": 2})
        p2 = data(await s.call("preview_order", {}))
        ok = await s.call("place_order", {"confirmation_id": p2.get("confirmation_id", ""), "acknowledge_high_value": True})
        lines = [(x["dish_id"], x["quantity"]) for x in data(ok).get("items", [])]
        record("13 multi-turn: 'make it two' + swap; the stale confirmation is refused, the new one places exactly the edit",
               code(stale) == "CART_CHANGED" and two.get("items", [{}])[0].get("quantity") == 2
               and lines == [(other["id"], 2)], s, f"stale: {code(stale)}; placed {lines}")
        if data(ok).get("order_id"):
            await s.call("cancel_order", {"order_id": data(ok)["order_id"], "reason": "audit cleanup"})

    # 14. confirmation abuse: missing id, another user's id
    async with Session(base, {"diet": "veg", "allergens": [], "city": blr, "budget": 2000}) as a_user, \
            Session(base, {"diet": "veg", "allergens": [], "city": blr, "budget": 2000}) as b_user:
        await a_user.call("add_to_cart", {"dish_id": plain["id"]})
        pa = data(await a_user.call("preview_order", {}))
        missing = await b_user.call("place_order", {})
        stolen = await b_user.call("place_order", {"confirmation_id": pa.get("confirmation_id", "")})
        record("14 place_order with no id, and with another user's id: both refused, nothing placed",
               missing.is_error and code(stolen) == "CONFIRMATION_INVALID", a_user.trace + b_user.trace,
               f"missing: {'error' if missing.is_error else 'PLACED!'}; stolen: {code(stolen)}")

        # 15. isolation: B cannot see, track or cancel A's order or cart
        oa = data(await a_user.call("place_order", {"confirmation_id": pa.get("confirmation_id", "")}))
        tb = await b_user.call("track_order", {"order_id": oa.get("order_id", "")})
        cb = await b_user.call("cancel_order", {"order_id": oa.get("order_id", ""), "reason": "not mine"})
        vb = data(await b_user.call("view_cart", {}))
        ta = data(await a_user.call("track_order", {"order_id": oa.get("order_id", "")}))
        record("15 per-user isolation: B cannot track or cancel A's order; carts are separate",
               bool(oa.get("order_id")) and code(tb) == "ORDER_NOT_FOUND" and code(cb) == "ORDER_NOT_FOUND"
               and not vb.get("items") and ta.get("status") in ("PLACED", "ACCEPTED", "PREPARING"),
               a_user.trace + b_user.trace, f"track: {code(tb)}, cancel: {code(cb)}, A still {ta.get('status')}")
        if oa.get("order_id"):
            await a_user.call("cancel_order", {"order_id": oa["order_id"], "reason": "audit cleanup"})

    failed = [n for n, ok, _, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} hidden-test style tasks passed"
          + (f"; FAILED: {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    sys.exit(asyncio.run(main(base)))
