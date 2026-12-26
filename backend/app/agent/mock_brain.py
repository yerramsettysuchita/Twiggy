"""A deterministic stand-in for the LLM, used by CI tests and `run_evals.py --llm mock`.

It is a small rule-based agent: it reads the conversation exactly as a real model would (system
context, history, tool results) and returns tool calls or a reply. It is NOT smart; its job is to
exercise the real pipeline (Genie's gates, MCP, Twiggy's guardrails) without keys or cost. Real
model quality is measured by the eval run with a real LLM.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from ..services import days
from . import rules
from .rules import DATASET

_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "twelve": 12, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "das": 10}
_Q = r"(\d{1,2}|" + "|".join(sorted(_NUM, key=len, reverse=True)) + r")"
# A quantity is a number that starts the message ("10 paneer butter masala ...") or follows an ordering word
# ("order 3", "make it 3", "for two", "x 2"). Money and distances never count: "under 300", "Rs 300", "300 rs".
_QTY_RE = re.compile(r"(?:^|\b(?:order|get|add|make it|for|x|want|need)\s+)" + _Q + r"\b(?!\s*(?:rs|rupees|inr|km|min|minutes))")
_CUISINES = {"chinese": "Chinese", "south indian": "South Indian", "north indian": "North Indian",
             "street food": "Street Food", "desserts": "Desserts", "biryani": "Biryani"}


@lru_cache
def _base_names() -> list[str]:
    dishes = json.loads((DATASET / "dishes.json").read_text(encoding="utf-8"))
    names = {re.sub(r"\s*\((?:Regular|Large|Combo|Special)\)\s*$", "", d["name"]).strip() for d in dishes}
    return sorted((rules.normalize(n) for n in names), key=len, reverse=True)


def _qty(text: str) -> int:
    for m in _QTY_RE.finditer(rules.normalize(text)):
        v = m.group(1)
        if m.start() == 0 and v == "do" and re.match(r"do (you|i|we|they|not)\b", rules.normalize(text)):
            continue  # English "do you have ..." is not the Hindi "do" (two)
        n = int(v) if v.isdigit() else _NUM[v]
        if 1 <= n <= 20:
            return n
    return 1


_DISH_REF = re.compile(r"; dish (D\d{4}) at R\d{3}(?:, quantity (\d+))?\)$")
_RESTAURANT_REF = re.compile(r"; restaurant (R\d{3})\)$")


def _query(text: str) -> dict:
    t = rules.normalize(text)
    for base in _base_names():
        if base in t:
            return {"query": base}
    words = [w for w in ("paneer biryani", "chicken biryani", "biryani", "fried rice", "curry", "dosa", "dessert",
                         "paneer", "chicken") if w in t]
    if words:
        return {"query": words[0]}
    for k, v in _CUISINES.items():
        if k in t:
            return {"cuisine": v}
    return {}


def _turn(messages: list[dict]) -> tuple[str, list[tuple[str, dict]], dict]:
    last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
    names = {}
    results = []
    for m in messages[last_user + 1:]:
        if m["role"] == "assistant":
            for c in m.get("tool_calls") or []:
                names[c["id"]] = c["function"]["name"]
        elif m["role"] == "tool":
            results.append((names.get(m["tool_call_id"], "?"), json.loads(m["content"])))
    ctx = {}
    for m in messages[:2]:
        if m["role"] == "system" and "Cart now:" in m["content"]:
            ctx["cart"] = json.loads(m["content"].split("Cart now: ", 1)[1].split("\n", 1)[0])
        hint = re.search(r"The user means restaurant .+? \((R\d{3})\)", m["content"]) if m["role"] == "system" else None
        if hint:
            ctx["restaurant"] = hint.group(1)
    return messages[last_user]["content"], results, ctx


def _call(tool: str, **args) -> dict:
    return {"content": "", "tool_calls": [{"name": tool, "arguments": args}]}


def _say(text: str) -> dict:
    return {"content": text, "tool_calls": []}


def _alternatives_text(data: dict) -> str:
    alts = data.get("alternatives") or (data.get("error") or {}).get("alternatives") or []
    if not alts:
        return ""
    return " Safe options instead: " + "; ".join(
        f"{a.get('name')} from {a.get('restaurant_name')} (Rs {a.get('final_total') or a.get('price')})" for a in alts[:3]) + "."


def rule_brain(messages: list[dict], tools: list[dict]) -> dict:
    user, results, ctx = _turn(messages)
    last = results[-1] if results else (None, None)
    name, data = last
    t = rules.normalize(user)

    # ---- edits on an existing cart
    if rules.is_edit(user) and ctx.get("cart", {}).get("items"):
        items = ctx["cart"]["items"]
        if name is None:
            if t.startswith(("swap", "replace", "change")):
                target = re.sub(r"^(swap|replace|change)\s+(the\s+)?", "", t).split(" for ")[0]
                return _call("suggest_swap", dish_name=target, goal="less_spicy" if "spic" in t else "similar")
            if t.startswith(("remove", "delete", "drop")):
                target = re.sub(r"^(remove|delete|drop)\s+(the\s+)?", "", t)
                hit = next((i for i in items if any(w in rules.normalize(i["name"]) for w in target.split())), items[0])
                return _call("update_cart_item", dish_id=hit["dish_id"], quantity=0)
            return _call("update_cart_item", dish_id=items[0]["dish_id"], quantity=_qty(user) or 2)
        if name == "suggest_swap":
            opts = data.get("options") or []
            if not opts:
                return _say(data.get("note") or "No safer swap found.")
            return {"content": "", "tool_calls": [
                {"name": "update_cart_item", "arguments": {"dish_id": data["replacing"]["dish_id"], "quantity": 0}},
                {"name": "add_to_cart", "arguments": {"dish_id": opts[0]["dish_id"],
                                                      "quantity": data["replacing"]["quantity"]}}]}
        if name in ("update_cart_item", "add_to_cart") and "error" not in data:
            if data.get("items"):
                return _call("preview_order")
            return _say("Done, your cart is empty now.")
        if name == "preview_order":
            return _say("Updated.") if "error" not in data else _say(data["error"]["message"])
        return _say((data or {}).get("error", {}).get("message", "Done."))

    # ---- eatlists: "save this as Monday light lunch", "order my Monday light lunch"
    if rules.is_eatlist_request(user):
        save_as = rules.eatlist_save_name(user)
        if save_as:
            if name is None:
                return _call("save_eatlist", name=save_as)
            return _say(f"Saved as {save_as}." if "error" not in data else data["error"]["message"])
        if name is None:
            return _call("list_eatlists")
        if name == "list_eatlists":
            lists = data.get("eatlists") or []
            hit = next((e for e in lists if rules.normalize(e["name"]) in t), lists[0] if len(lists) == 1 else None)
            if hit is None:
                return _say("Your eatlists: " + ", ".join(e["name"] for e in lists) + "." if lists else "You have no eatlists yet.")
            return _call("reorder_eatlist", name=hit["name"])
        if name == "reorder_eatlist":
            if "error" in data:
                return _say(data["error"]["message"])
            if not (data.get("cart") or {}).get("items"):
                return _say("None of those dishes can be ordered for you today: " +
                            "; ".join(x["reason"] for x in data.get("skipped", [])))
            return _call("preview_order")
        return _say("Here it is again." if name == "preview_order" and "error" not in data else "Done.")

    # ---- "my usual", "same as last Friday"
    if rules.is_history_request(user):
        day = days.day_phrase(user)
        if name is None:
            return _call("order_history", limit=10, **({"when": day} if day else {}))
        if name == "order_history" and day:
            orders = data.get("orders") or []
            if "error" in data or not orders:
                return _say(data.get("note") or (data.get("error") or {}).get("message") or "No orders that day.")
            return {"content": "", "tool_calls": [{"name": "add_to_cart", "arguments": {
                "dish_id": i["dish_id"], "quantity": i["quantity"], "replace_cart": n == 0}}
                for n, i in enumerate(orders[0]["items"])]}
        if name == "order_history":
            usual = data.get("usual") or []
            if not usual:
                return _say("I could not find any past orders yet.")
            return {"content": "", "tool_calls": [{"name": "add_to_cart", "arguments": {
                "dish_id": u["dish_id"], "quantity": 1, "replace_cart": i == 0}} for i, u in enumerate(usual[:2])]}
        if name == "add_to_cart":
            return _call("preview_order") if "error" not in data else _say(data["error"]["message"])
        return _say("Here is your usual." if name == "preview_order" and "error" not in data else "Done.")

    # ---- a new request: search -> add -> preview (a chosen option already names its dish or restaurant)
    dish_ref, rest_ref = _DISH_REF.search(user), _RESTAURANT_REF.search(user)
    if name is None and dish_ref:
        return _call("add_to_cart", dish_id=dish_ref.group(1), quantity=int(dish_ref.group(2) or _qty(user)),
                     replace_cart=True)
    if name is None and (rest_ref or ctx.get("restaurant")):
        return _call("get_menu", restaurant_id=rest_ref.group(1) if rest_ref else ctx["restaurant"])
    if name == "get_menu":
        dishes = data.get("safe_dishes") or []
        if "error" in data or not dishes or not data["restaurant"].get("can_order"):
            return _say((data.get("error") or {}).get("message") or "That restaurant cannot take this order right now.")
        best = max(dishes, key=lambda d: d["rating"])  # "whatever they recommend": the best rated safe dish
        return _call("add_to_cart", dish_id=best["id"], quantity=_qty(user), replace_cart=True)
    if name is None:
        return _call("search_restaurants", **_query(user), limit=5)
    if name == "search_restaurants":
        if "error" in data:
            return _say(data["error"]["message"])
        for r in data.get("restaurants", []):
            if r.get("can_order") and r.get("dish_options"):
                return _call("add_to_cart", dish_id=r["dish_options"][0]["id"], quantity=_qty(user), replace_cart=True)
        return _say((data.get("note") or "Sorry, nothing matches that right now.") + _alternatives_text(data))
    if name == "add_to_cart":
        if "error" in data:
            return _say(f"Sorry, {data['error']['message']}" + _alternatives_text(data))
        return _call("preview_order")
    if name == "preview_order":
        if "error" in data:
            return _say("Sorry, nothing fits your limits. " + data["error"]["message"])
        return _say("Here is what I found.")
    return _say("Done.")
