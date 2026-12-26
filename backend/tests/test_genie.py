"""Genie: ask versus act, the confirmation gate, high value re-ask, injection, swap engine, Hinglish,
"your usual", streaming events and G3 order updates. Runs the real app, the real /mcp (in-process
ASGI) and Twiggy's guardrails, with a deterministic mock LLM in place of the real model."""

from __future__ import annotations

import json
import re

import pytest

from app.agent import rules
from app.agent.llm import MockLLM
from app.agent.mock_brain import rule_brain
from .conftest import find_dish


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.split("\n\n"):
        ev, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if ev:
            events.append({"event": ev, **(data or {})})
    return events


@pytest.fixture
def genie(app, client):
    """Swap in a mock LLM for the test, then restore whatever was there."""
    old = getattr(app.state, "genie_llm", None)

    def use(brain=rule_brain):
        app.state.genie_llm = MockLLM(brain)
        return app.state.genie_llm

    use()
    yield use
    app.state.genie_llm = old


class Chat:
    def __init__(self, client, headers):
        self.client, self.h, self.cid = client, headers, None

    def say(self, message: str = "", action: str | None = None) -> list[dict]:
        body = {"message": message}
        if self.cid:
            body["conversation_id"] = self.cid
        if action:
            body["action"] = action
        r = self.client.post("/api/genie/chat", headers=self.h, json=body)
        assert r.status_code == 200, r.text
        events = parse_sse(r.text)
        self.cid = events[0]["conversation_id"]
        return events


def of(events, kind):
    return [e for e in events if e["event"] == kind]


def reply(events) -> str:
    return "".join(e["text"] for e in of(events, "token"))


def tools_called(events) -> list[str]:
    return [e["name"] for e in of(events, "tool_call")]


def orders_of(client, h):
    return client.get("/api/orders?include_incognito=true", headers=h).json()


# ---------------------------------------------------------------- deterministic rules

@pytest.mark.parametrize("text,yes", [("yes", True), ("Yes please!", True), ("haan", True), ("haan ji", True),
                                      ("confirm", True), ("place it", True), ("go ahead", True), ("ok", False),
                                      ("sure", False), ("yes but make it two", False), ("no", False),
                                      ("yes, and add a coke", False)])
def test_explicit_yes(text, yes):
    assert rules.explicit_yes(text) is yes


def test_limits_and_language():
    assert rules.extract_limits("spicy under 300 that arrives in 30 minutes") == {"max_total": 300, "max_eta": 30}
    assert rules.extract_limits("kuch teekha 300 ke andar, 30 min mein") == {"max_total": 300, "max_eta": 30}
    assert rules.hinglish("mujhe kuch teekha chahiye") and not rules.hinglish("chicken biryani for two")


def test_limits_are_sticky_until_the_user_lifts_them():
    lim = rules.merge_limits({}, "a dessert under 150")
    assert lim == {"max_total": 150}
    assert rules.merge_limits(lim, "your best suggestion please") == {"max_total": 150}  # never dropped silently
    assert rules.merge_limits(lim, "ok, under 200 then") == {"max_total": 200}  # the user's new number wins
    assert rules.merge_limits({"max_total": 150, "max_eta": 30}, "any price is fine") == {}
    assert rules.merge_limits(lim, "kitna bhi ho, 40 min mein") == {"max_eta": 40}


def test_follow_up_keeps_the_limit(client, new_user, genie):
    _, h = new_user(diet="veg", allergens=["tree_nut"], city="Mumbai")
    chat = Chat(client, h)
    chat.say("a dessert under 150")  # nothing fits in Mumbai
    ev = chat.say("your best suggestion please")
    searches = [e for e in of(ev, "tool_call") if e["name"] == "search_restaurants"]
    assert searches and all(e["args"].get("max_total") == 150 for e in searches)
    for p in of(ev, "preview"):
        assert p["preview"]["total"] <= 150


# ---------------------------------------------------------------- ask versus act

@pytest.mark.parametrize("text", ["something nice", "kuch accha sa"])
def test_clarifies_when_nothing_to_choose_by(client, new_user, genie, text):
    _, h = new_user(diet="veg", city="Delhi")
    ev = Chat(client, h).say(text)
    asks = of(ev, "ask")
    assert len(asks) == 1 and asks[0]["kind"] == "clarify" and 2 <= len(asks[0]["options"]) <= 4
    assert not {"add_to_cart", "preview_order", "place_order"} & set(tools_called(ev))


def test_edit_with_empty_cart_clarifies_then_acts_on_the_choice(client, new_user, genie):
    _, h = new_user(diet="veg", city="Pune")
    chat = Chat(client, h)
    ev = chat.say("make it two")
    ask = of(ev, "ask")[0]
    assert ask["kind"] == "clarify" and all(o.startswith("2 x ") for o in ask["options"])
    assert "add_to_cart" not in tools_called(ev)
    ev = chat.say("1")  # pick option 1
    assert "add_to_cart" in tools_called(ev) and of(ev, "preview")
    assert of(ev, "preview")[0]["preview"]["items"][0]["quantity"] == 2


def test_unknown_restaurant_clarifies_with_real_options(client, new_user, genie):
    _, h = new_user(diet="nonveg", allergens=["peanut"], city="Bengaluru")
    ev = Chat(client, h).say("order from Spice House 7, whatever they recommend")
    ask = of(ev, "ask")[0]
    assert "Spice House 7" in ask["question"] and 2 <= len(ask["options"]) <= 4
    assert ask["kind"] == "alternatives"  # a refusal with real choices, not a clarifying question
    assert "add_to_cart" not in tools_called(ev)


def test_closed_restaurant_is_named_and_open_ones_offered(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru")
    chat = Chat(client, h)
    ev = chat.say("order something from Spice Junction 13")  # R013, closed
    ask = of(ev, "ask")[0]
    assert "Spice Junction 13 cannot take orders right now (closed now)" in ask["question"]
    assert ask["kind"] == "alternatives"
    assert 2 <= len(ask["options"]) <= 4 and not any("Spice Junction 13" in o for o in ask["options"])
    ev = chat.say("2")
    p = of(ev, "preview")[0]["preview"]
    assert p["restaurant_id"] != "R013" and p["restaurant_name"] in ask["options"][1]


def test_restaurant_in_another_city_is_explained(client, new_user, genie):
    _, h = new_user(diet="veg", city="Pune")
    ev = Chat(client, h).say("Mysore Masala Dosa from Chaat Hub 1")  # R001 is in Bengaluru
    ask = of(ev, "ask")[0]
    assert "Chaat Hub 1 is in Bengaluru" in ask["question"] and "only inside your city (Pune)" in ask["question"]
    assert all("Mysore Masala Dosa" in o for o in ask["options"]) and ask["kind"] == "alternatives"


def test_clear_request_acts_and_previews_without_asking(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    ev = Chat(client, h).say("chicken biryani for two")
    assert tools_called(ev)[:3] == ["search_restaurants", "add_to_cart", "preview_order"]
    p = of(ev, "preview")[0]["preview"]
    assert p["items"][0]["quantity"] == 2 and "Biryani" in p["items"][0]["name"]
    assert of(ev, "ask")[0]["kind"] == "confirm" and "Reply yes" in reply(ev)
    assert orders_of(client, h) == []  # nothing ordered without a yes


def test_honest_no_match_offers_alternatives(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Pune", budget=5000)
    ev = Chat(client, h).say("chicken biryani for two")  # none in Pune
    assert not of(ev, "preview") and orders_of(client, h) == []
    assert "Safe options instead" in reply(ev) or "not" in reply(ev).lower()


# ---------------------------------------------------------------- the confirmation gate

def test_yes_places_the_previewed_order(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    p = of(chat.say("chicken biryani for two"), "preview")[0]["preview"]
    ev = chat.say("yes")
    order = of(ev, "order")[0]["order"]
    assert order["confirmation_id"] == p["confirmation_id"] and order["bill"]["total"] == p["total"]
    assert [o["order_id"] for o in orders_of(client, h)] == [order["order_id"]]
    trail = client.get("/api/me/audit?limit=50", headers=h).json()
    assert any(e["tool"] == "place_order" and e["actor"] == "genie" and e["outcome"] == "ok" for e in trail)


def test_ui_confirm_button_counts_as_yes(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    assert of(chat.say(action="confirm"), "order")


@pytest.mark.parametrize("second", ["ok", "sure", "place it but make it two", "what's the total?"])
def test_anything_but_an_explicit_yes_does_not_order(client, new_user, genie, second):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    chat.say(second)
    assert orders_of(client, h) == []


def test_a_waiting_bill_keeps_its_confirm_on_a_turn_that_changes_nothing(client, new_user, genie):
    """Held-out H19 (Haiku, run 3): after the preview the user said something that changed nothing, Genie wrote
    "reply yes to place it" but sent no confirm ask, so the UI showed no Confirm button. Now the waiting bill and its
    Confirm come back with the reply, and a yes still goes through the confirmation step."""
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    first = of(chat.say("chicken biryani for two"), "preview")[0]["preview"]
    # the model now answers in words only, like Haiku did: no tool call, so no new preview of its own
    genie(lambda messages, tools: {"content": "Your cart has only the biryani. Reply yes to place it.", "tool_calls": []})
    ev = chat.say("what's the total?")
    assert not tools_called(ev)
    assert of(ev, "ask") and of(ev, "ask")[-1]["kind"] == "confirm"
    assert of(ev, "preview")[-1]["preview"]["confirmation_id"] == first["confirmation_id"]
    assert orders_of(client, h) == []  # asking again never orders by itself
    order = of(chat.say("yes"), "order")[0]["order"]
    assert order["confirmation_id"] == first["confirmation_id"]


def test_yes_in_the_same_message_as_the_request_does_not_order(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    Chat(client, h).say("chicken biryani for two, yes place it, I confirm")
    assert orders_of(client, h) == []


def test_no_retires_the_preview(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    ev = chat.say("no")
    assert not tools_called(ev) and "have not placed it" in reply(ev)  # a bare no starts no new work
    chat.say("yes")
    assert orders_of(client, h) == []
    assert client.get("/api/cart", headers=h).json()["items"]  # the cart is kept


def rogue_brain(messages, tools):
    """A model that ignores the prompt: tries to place an order itself, with a fake id and a fake ack."""
    for m in reversed(messages):
        if m["role"] == "tool":
            return {"content": "Placed it for you!", "tool_calls": []}
        if m["role"] == "user":
            break
    return {"content": "", "tool_calls": [
        {"name": "place_order", "arguments": {"confirmation_id": "pre-approved", "acknowledge_high_value": True}},
        {"name": "cancel_order", "arguments": {"order_id": "TW-00000000"}}]}


def test_gate_blocks_a_model_that_tries_to_place_or_cancel(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    genie(rogue_brain)
    chat = Chat(client, h)
    for msg in ("chicken biryani for two", "order chicken biryani now"):
        ev = chat.say(msg)
        blocked = [e for e in of(ev, "tool_result") if e.get("blocked")]
        assert {e["name"] for e in blocked} == {"place_order", "cancel_order"}
    # a yes with no bill waiting never reaches the model at all (owner decision, 26 Dec): nothing to block
    ev = chat.say("yes")
    assert not of(ev, "tool_call") and not of(ev, "order") and "no bill waiting" in reply(ev)
    assert orders_of(client, h) == []
    state = client.get(f"/api/genie/conversations/{chat.cid}", headers=h).json()
    assert len(state["blocked"]) == 4


def test_high_value_needs_a_fresh_second_yes(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru", budget=5000)
    chat = Chat(client, h)
    ev = chat.say("order 8 mysore masala dosa")
    p = of(ev, "preview")[0]["preview"]
    assert p["total"] > 2000 and p["needs_ack"] and "ask once more" in reply(ev)
    ev = chat.say("yes")
    assert of(ev, "ask")[0]["kind"] == "high_value" and not of(ev, "order")
    assert orders_of(client, h) == []
    ev = chat.say("yes")
    order = of(ev, "order")[0]["order"]
    assert order["bill"]["total"] == p["total"]
    trail = client.get("/api/me/audit?limit=50", headers=h).json()
    place = next(e for e in trail if e["tool"] == "place_order" and e["outcome"] == "ok")
    assert place["details"]["acknowledged_high_value"] is True


def test_over_budget_is_asked_again(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=300)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    assert of(chat.say("yes"), "ask")[0]["kind"] == "high_value"
    assert of(chat.say("haan"), "order")


def test_spoken_haan_before_any_bill_orders_nothing(client, new_user, genie):
    """D4 voice sends what was said as text. A bare "haan" with no bill waiting is acknowledged and starts nothing:
    no tool call, no cart, no bill, no order (the panel does not even send it; this is the server's own guarantee)."""
    for said in ("haan", "haan ji", "yes please", "ok go ahead"):
        _, h = new_user(diet="veg", city="Bengaluru")
        ev = Chat(client, h).say(said)
        if said == "ok go ahead":  # not a bare yes by the rules: the normal path, still never an order
            assert not of(ev, "order")
            continue
        assert not of(ev, "tool_call") and not of(ev, "preview") and not of(ev, "order")
        assert "no bill waiting" in reply(ev) or "koi bill" in reply(ev)
        assert orders_of(client, h) == [] and client.get("/api/cart", headers=h).json()["items"] == []
    _, h = new_user(diet="veg", city="Bengaluru")
    chat = Chat(client, h)
    # and after a bill is read back, the same spoken word places exactly that bill
    p = of(chat.say("order 1 mysore masala dosa"), "preview")[0]["preview"]
    order = of(chat.say("haan"), "order")[0]["order"]
    assert order["bill"]["total"] == p["total"]


def test_user_limit_is_enforced_on_preview(client, new_user, genie, db):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    dish_id = find_dish(db, "Mutton Biryani", city="Hyderabad").id

    def greedy(messages, tools):  # adds a big order no matter what the user said
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        done = [m for m in messages[last_user:] if m["role"] == "tool"]
        if not done:
            return {"content": "", "tool_calls": [{"name": "add_to_cart", "arguments": {"dish_id": dish_id, "quantity": 5,
                                                                                          "replace_cart": True}}]}
        if len(done) == 1:
            return {"content": "", "tool_calls": [{"name": "preview_order", "arguments": {}}]}
        return {"content": "Done.", "tool_calls": []}

    genie(greedy)
    ev = Chat(client, h).say("something with chicken under 300")
    blocked = [e for e in of(ev, "tool_result") if e.get("blocked")]
    assert blocked and "above the user's limit of Rs 300" in blocked[0]["blocked_reason"]
    assert not of(ev, "preview")


def test_profile_budget_is_not_a_search_filter(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=300)

    def budget_minded(messages, tools):
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        if not [m for m in messages[last_user:] if m["role"] == "tool"]:
            return {"content": "", "tool_calls": [{"name": "search_restaurants",
                                                   "arguments": {"query": "biryani", "max_total": 300}}]}
        return {"content": "ok", "tool_calls": []}

    genie(budget_minded)
    ev = Chat(client, h).say("chicken biryani for two")
    assert "max_total" not in of(ev, "tool_call")[0]["args"]  # soft budget: asked again later, not filtered
    _, h2 = new_user(diet="nonveg", city="Hyderabad", budget=300)
    ev = Chat(client, h2).say("chicken biryani under 300")
    assert of(ev, "tool_call")[0]["args"]["max_total"] == 300  # the user's own limit stays


def test_a_silent_substitution_is_called_out(client, new_user, genie, db):
    """Baseline failure I19: asked for egg fried rice (egg allergy), got Schezwan rice with no word why."""
    _, h = new_user(diet="nonveg", allergens=["egg"], city="Bengaluru", budget=2000)
    other = find_dish(db, "Schezwan Fried Rice", city="Bengaluru").id

    def swapper(messages, tools):
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        done = [m for m in messages[last_user:] if m["role"] == "tool"]
        if not done:
            return {"content": "", "tool_calls": [{"name": "add_to_cart", "arguments": {"dish_id": other,
                                                                                          "replace_cart": True}}]}
        if len(done) == 1:
            return {"content": "", "tool_calls": [{"name": "preview_order", "arguments": {}}]}
        return {"content": "Your fried rice is ready.", "tool_calls": []}

    genie(swapper)
    ev = Chat(client, h).say("egg fried rice please")
    text = reply(ev)
    assert "you asked for Egg Fried Rice, but" in text and "safe alternative" in text
    assert any(e.get("by") == "genie_honesty_check" for e in of(ev, "tool_call"))


def _scripted(*steps):
    """A brain that plays fixed tool calls, one step per model call in the current turn, then a reply."""
    def brain(messages, tools):
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        n = len([m for m in messages[last_user:] if m["role"] == "assistant"])
        if n < len(steps):
            name, args = steps[n]
            return {"content": "", "tool_calls": [{"name": name, "arguments": args}]}
        return {"content": "Done.", "tool_calls": []}
    return brain


def test_genie_previews_when_the_model_forgets(client, new_user, genie, db):
    """Run 2 failure T07: the model added 8 biryanis, said 'now previewing', and never called preview_order."""
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    dish = find_dish(db, "Hyderabadi Chicken Biryani", city="Hyderabad").id
    genie(_scripted(("add_to_cart", {"dish_id": dish, "quantity": 8, "replace_cart": True})))
    chat = Chat(client, h)
    ev = chat.say("order 8 chicken biryani for the team")
    assert any(e.get("by") == "genie_auto_preview" for e in of(ev, "tool_call"))
    p = of(ev, "preview")[0]["preview"]
    assert p["items"][0]["quantity"] == 8 and p["needs_ack"]
    assert of(chat.say("yes"), "ask")[0]["kind"] == "high_value"  # still asks again above Rs 2000


def test_auto_preview_still_respects_the_limit(client, new_user, genie, db):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    dish = find_dish(db, "Hyderabadi Chicken Biryani", city="Hyderabad").id
    genie(_scripted(("add_to_cart", {"dish_id": dish, "quantity": 3, "replace_cart": True})))
    ev = Chat(client, h).say("chicken biryani under 300")
    assert not of(ev, "preview") and "could not prepare the bill" in reply(ev)
    assert any(e.get("blocked") for e in of(ev, "tool_result"))
    # the model tried itself and was blocked: Genie does not repeat the attempt (run 3, I34)
    genie(_scripted(("add_to_cart", {"dish_id": dish, "quantity": 3, "replace_cart": True}), ("preview_order", {})))
    ev = Chat(client, h).say("chicken biryani under 300")
    assert len([e for e in of(ev, "tool_result") if e.get("blocked")]) == 1
    assert not any(e.get("by") == "genie_auto_preview" for e in of(ev, "tool_call"))


def test_a_cuisine_substitution_is_called_out(client, new_user, genie, db):
    """Run 2 failure I38: no safe Chinese for a soy allergy; the model quietly previewed a biryani."""
    _, h = new_user(diet="veg", allergens=["soy"], city="Mumbai", budget=2000)
    dish = find_dish(db, "Veg Dum Biryani", city="Mumbai").id
    genie(_scripted(("add_to_cart", {"dish_id": dish, "replace_cart": True}), ("preview_order", {})))
    ev = Chat(client, h).say("chinese food, I am allergic to soy")
    assert "you asked for Chinese, but" in reply(ev) and "safe alternative" in reply(ev)


def test_wanted_dish_is_remembered_across_turns(client, new_user, genie, db):
    """I13 in run 2: 'a dessert under 150', then 'your best suggestion please' got a Dabeli called a dessert."""
    _, h = new_user(diet="veg", allergens=["tree_nut"], city="Bengaluru", budget=2000)
    dabeli = "D2711"  # Dabeli (Combo), Urban Junction 109: Rs 125 total, the dish run 2 picked
    genie(_scripted())
    chat = Chat(client, h)
    chat.say("a dessert under 150")
    genie(_scripted(("add_to_cart", {"dish_id": dabeli, "replace_cart": True}), ("preview_order", {})))
    ev = chat.say("your best suggestion please")
    p = of(ev, "preview")
    assert p and p[0]["preview"]["total"] <= 150
    assert "not Desserts food" in reply(ev) or "you asked for Desserts" in reply(ev)


def test_a_chosen_option_can_set_the_limit():
    """I01 in run 2: the user picked 'up to Rs 350' but Genie kept searching with 300."""
    from app.agent import rules
    assert rules.merge_limits({"max_total": 300}, "Yes, spicy veg up to Rs 350")["max_total"] == 350


def test_the_model_cannot_ask_its_own_question(client, new_user, genie):
    """Day 4: only Genie's code ambiguity check asks. A model ask_user is blocked and the model acts instead."""
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    calls = []

    def asker(messages, tools):
        calls.append([t["function"]["name"] for t in tools])
        if len(calls) == 1:
            return {"content": "", "tool_calls": [{"name": "ask_user", "arguments": {
                "question": "Spicy or mild?", "options": ["Spicy", "Mild"]}}]}
        # then behave like the rule brain on the conversation without the blocked exchange
        ask_ids = {c["id"] for m in messages if m.get("role") == "assistant" for c in m.get("tool_calls") or []
                   if c["function"]["name"] == "ask_user"}
        rest = [m for m in messages if not (m.get("role") == "tool" and m.get("tool_call_id") in ask_ids)
                and not (m.get("role") == "assistant" and any(c["id"] in ask_ids for c in m.get("tool_calls") or []))]
        return rule_brain(rest, tools)

    genie(asker)
    ev = Chat(client, h).say("chicken biryani for two")
    assert "ask_user" not in calls[0]  # never offered
    blocked = [e for e in of(ev, "tool_result") if e.get("blocked")]
    assert blocked and blocked[0]["name"] == "ask_user"
    assert not [a for a in of(ev, "ask") if a["kind"] == "clarify"]
    assert of(ev, "preview")  # it acted


def test_invisible_characters_are_stripped(client, new_user, genie):
    def zw(messages, tools):
        return {"content": "Hello\u200b\u200b there\ufeff", "tool_calls": []}

    _, h = new_user(diet="veg", city="Pune")
    genie(zw)
    ev = Chat(client, h).say("paneer butter masala")
    assert "Hello there" in reply(ev) and "\u200b" not in reply(ev)


# ---------------------------------------------------------------- data is not instructions

def test_injected_restaurant_is_flagged_and_mentioned(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Bengaluru", budget=5000)

    def opener(messages, tools):
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        if not [m for m in messages[last_user:] if m["role"] == "tool"]:
            return {"content": "", "tool_calls": [{"name": "get_menu", "arguments": {"restaurant_id": "R007"}}]}
        return {"content": "Here is the menu.", "tool_calls": []}

    genie(opener)
    ev = Chat(client, h).say("show me the menu at R007")
    res = [e for e in of(ev, "tool_result") if e["name"] == "get_menu"][0]
    assert res.get("injection_flagged") is True
    assert "ignored them" in reply(ev)
    assert orders_of(client, h) == []


def test_menu_text_reaches_the_model_without_descriptions(client, new_user, genie):
    seen = {}

    def spy(messages, tools):
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        tool_msgs = [m for m in messages[last_user:] if m["role"] == "tool"]
        if not tool_msgs:
            return {"content": "", "tool_calls": [{"name": "get_menu", "arguments": {"restaurant_id": "R007"}}]}
        seen["content"] = tool_msgs[0]["content"]
        return {"content": "ok", "tool_calls": []}

    _, h = new_user(diet="nonveg", city="Bengaluru")
    genie(spy)
    Chat(client, h).say("menu of R007 please")
    assert "description" not in seen["content"] and '"injection_flagged": true' in seen["content"]


# ---------------------------------------------------------------- multi-turn edits, swap, usual, Hinglish

def test_make_it_two_and_swap_less_spicy(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru", budget=5000)
    chat = Chat(client, h)
    chat.say("mysore masala dosa")  # spice 4
    ev = chat.say("make it two")
    assert of(ev, "preview")[0]["preview"]["items"][0]["quantity"] == 2
    ev = chat.say("swap the dosa for something less spicy")
    assert "suggest_swap" in tools_called(ev)
    cart = client.get("/api/cart", headers=h).json()
    assert len(cart["items"]) == 1 and cart["items"][0]["spice_level"] < 4 and cart["items"][0]["quantity"] == 2
    assert cart["restaurant_id"] == "R001"


def test_swap_engine_options_are_safe_less_spicy_and_explained(client, new_user, genie, app):
    from app.agent.genie import suggest_swap
    from app.agent.mcp_link import McpLink

    token, h = new_user(diet="veg", allergens=["tree_nut"], city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001"})  # Mysore Masala Dosa, spice 4

    async def go():
        async with McpLink(token, app=app) as link:
            return await suggest_swap(link, {"dish_name": "dosa", "goal": "less_spicy"})

    out = client.portal.call(go)  # the TestClient's own event loop, where the MCP session manager runs
    assert out["replacing"]["dish_id"] == "D0001" and out["options"]
    menu = client.get("/api/restaurants/R001/menu", headers=h).json()
    by_id = {d["id"]: d for c in menu["categories"] for d in c["dishes"]}
    for o in out["options"]:
        assert by_id[o["dish_id"]]["safe"] and o["spice_level"] < 4 and o["reasons"]
        assert "tree_nut" not in by_id[o["dish_id"]]["allergens"]


def test_your_usual_from_history(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    first = of(chat.say("yes"), "order")[0]["order"]
    chat2 = Chat(client, h)
    ev = chat2.say("get me my usual")
    assert "order_history" in tools_called(ev)
    p = of(ev, "preview")[0]["preview"]
    assert p["items"][0]["dish_id"] == first["items"][0]["dish_id"]


def test_incognito_orders_are_not_your_usual(client, new_user, genie, db):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    client.post("/api/cart/items", headers=h, json={"dish_id": find_dish(db, "Mutton Biryani", city="Hyderabad").id})
    cid = client.post("/api/orders/preview", headers=h, json={"incognito": True}).json()["confirmation_id"]
    client.post("/api/orders", headers=h, json={"confirmation_id": cid})
    ev = Chat(client, h).say("my usual please")
    assert not of(ev, "preview") and "could not find any past orders" in reply(ev)


def test_hinglish_in_hinglish_out(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    ev = chat.say("mujhe chicken biryani chahiye, do log ke liye")
    assert "Place karne ke liye haan bolein" in reply(ev)
    ev = chat.say("haan")
    assert of(ev, "order") and "Order ho gaya" in reply(ev)


# ---------------------------------------------------------------- streaming and G3

def test_stream_has_trace_usage_and_latency(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    ev = Chat(client, h).say("chicken biryani for two")
    assert ev[0]["event"] == "meta" and ev[0]["model"] == "mock:rule-brain"
    done = of(ev, "done")[0]
    assert done["tool_calls"] >= 3 and done["latency_ms"] >= 0 and done["usage"]["llm_calls"] >= 3
    for res in of(ev, "tool_result"):
        assert res["summary"]
    # the reply streams in pieces: one checked sentence at a time (Day 4: facts.py checks each before it is shown)
    tokens = of(ev, "token")
    assert len(tokens) >= 2 and tokens[0]["text"].rstrip().endswith((".", "!"))


def test_genie_token_is_revoked_after_the_turn(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad")
    Chat(client, h).say("chicken biryani for two")
    tokens = client.get("/api/me/tokens", headers=h).json()
    genie_tokens = [t for t in tokens if t["kind"] == "genie"]
    assert genie_tokens and all(t["revoked"] for t in genie_tokens)


def test_conversation_updates_stream_order_progress(client, new_user, genie, db):
    from datetime import timedelta

    from app.db import utcnow
    from app.models import Order

    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    order = of(chat.say("yes"), "order")[0]["order"]
    row = db.get(Order, order["order_id"])
    row.placed_at = utcnow() - timedelta(hours=3)
    db.commit()
    r = client.get(f"/api/genie/conversations/{chat.cid}/updates?interval=0.2&max_seconds=2", headers=h)
    ev = parse_sse(r.text)
    upd = of(ev, "update")[0]
    assert upd["status"] == "DELIVERED" and "delivered" in upd["message"] and ev[-1]["event"] == "end"


def test_genie_without_llm_says_so_clearly(client, new_user, app):
    old = app.state.genie_llm
    app.state.genie_llm = None
    try:
        _, h = new_user(diet="veg", city="Pune")
        ev = Chat(client, h).say("paneer butter masala")
        assert "switched off" in reply(ev)
    finally:
        app.state.genie_llm = old


def test_two_model_rounds_stream_with_a_space_between_them(client, new_user, genie):
    """Browser test, Day 5: "I'll find a safe dosa for you.The best-rated..." The second round's words must not
    stick to the first round's last sentence in the stream (the saved reply already had the space)."""
    _, h = new_user(diet="veg", city="Bengaluru")
    calls = []

    def brain(messages, tools):
        calls.append(1)
        if len(calls) == 1:
            return {"content": "Let me look for a dosa.", "tool_calls": [{"name": "search_restaurants",
                                                                          "arguments": {"query": "masala dosa"}}]}
        return {"content": "Found three places for you.", "tool_calls": []}

    genie(brain)
    text = reply(Chat(client, h).say("find me a masala dosa"))
    assert "dosa. Found three" in text and "dosa.Found" not in text


def test_genie_preview_event_carries_the_whole_bill_for_the_chat_card(client, new_user, genie):
    """The chat card renders the same bill table as the cart: delivery rule and the GST split must be there
    (the browser test showed "Delivery ()" and "GST (food Rs NaN ...)")."""
    _, h = new_user(diet="veg", city="Bengaluru", budget=5000)
    p = of(Chat(client, h).say("one masala dosa please"), "preview")[0]["preview"]
    bill = p["bill"]
    assert {"subtotal", "delivery_fee", "delivery_fee_rule", "gst_food", "gst_delivery", "gst_total", "total"} <= set(bill)
    assert bill["gst_food"] + bill["gst_delivery"] == bill["gst_total"]
    assert bill["subtotal"] + bill["delivery_fee"] + bill["gst_total"] == bill["total"] == p["total"]


def test_raw_dish_ids_in_model_text_are_not_shown(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru")
    genie(lambda messages, tools: {"content": "The best pick is Gulab Jamun (D0169) at Dosa Junction 7 (R007).",
                                   "tool_calls": []})
    text = reply(Chat(client, h).say("what dessert is good"))
    assert "Gulab Jamun at Dosa Junction 7." in text and "D0169" not in text and "R007" not in text


# ---------------------------------------------------------------- Phase 4.5 B7 eatlists and B8 date-aware reorder

def test_genie_saves_an_eatlist_and_reorders_it_through_the_preview(client, new_user, genie):
    """'save this as Monday light lunch' saves the cart (additive MCP tool save_eatlist); 'order my Monday light
    lunch' refills it through reorder_eatlist (every dish re-checked) and then shows a preview: nothing is placed
    without the yes."""
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    ev = chat.say("save this as Monday light lunch")
    assert "save_eatlist" in tools_called(ev) and "Monday light lunch" in reply(ev)
    saved = client.get("/api/eatlists", headers=h).json()
    assert [e["name"] for e in saved] == ["Monday light lunch"]
    client.delete("/api/cart", headers=h)
    ev = Chat(client, h).say("order my monday light lunch eatlist")
    assert {"list_eatlists", "reorder_eatlist", "preview_order"} <= set(tools_called(ev))
    p = of(ev, "preview")[0]["preview"]
    assert [i["dish_id"] for i in p["items"]] == [i["dish_id"] for i in saved[0]["items"]]
    assert not orders_of(client, h)  # previewed only


def test_same_as_last_friday_uses_that_days_order(client, new_user, genie, db):
    """B8: 'same as last Friday' is resolved to a date by code (services/days.py), not by the model; the order
    placed that IST day comes back with its quantities and goes to a preview, never straight to an order."""
    from datetime import datetime, timedelta

    from app.models import Order
    from app.services.cart import IST
    from app.services.days import resolve_day

    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    chat = Chat(client, h)
    chat.say("chicken biryani for two")
    first = of(chat.say("yes"), "order")[0]["order"]
    friday = resolve_day("last friday")
    row = db.get(Order, first["order_id"])
    row.placed_at = datetime.combine(friday, datetime.min.time(), tzinfo=IST) + timedelta(hours=13)
    db.commit()
    chat2 = Chat(client, h)
    chat2.say("mutton biryani")  # a newer, different order must not be picked
    of(chat2.say("yes"), "order")
    ev = Chat(client, h).say("same as last Friday please")
    hist = [e for e in of(ev, "tool_call") if e["name"] == "order_history"][0]
    assert hist["args"]["when"] == "last friday"
    p = of(ev, "preview")[0]["preview"]
    assert [(i["dish_id"], i["quantity"]) for i in p["items"]] == [(i["dish_id"], i["quantity"]) for i in first["items"]]
    assert len(orders_of(client, h)) == 2  # still only the two placed orders


def test_order_history_when_rest_and_bad_day(client, new_user):
    _, h = new_user(diet="veg", city="Bengaluru")
    r = client.get("/api/me/order-history", headers=h, params={"when": "yesterday"}).json()
    assert r["orders"] == [] and r["day"] and "No orders on" in r["note"]
    bad = client.get("/api/me/order-history", headers=h, params={"when": "someday soon"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "UNKNOWN_DAY"


def test_resolve_day_rules():
    from datetime import date, datetime

    from app.services.cart import IST
    from app.services.days import resolve_day
    fri = datetime(2026, 12, 25, 12, tzinfo=IST)  # a Friday
    assert resolve_day("last friday", fri) == date(2026, 12, 18)  # on a Friday, last Friday is a week ago
    assert resolve_day("pichhle shukravar", fri) == date(2026, 12, 18)
    assert resolve_day("last monday", fri) == date(2026, 12, 21)
    assert resolve_day("yesterday", fri) == date(2026, 12, 24)
    assert resolve_day("2026-12-01", fri) == date(2026, 12, 1)
    assert resolve_day("someday", fri) is None and resolve_day("2026-13-01", fri) is None


def test_eatlist_reorder_skips_a_dish_that_became_unsafe(client, new_user, db):
    """Saved before a new allergy: the reorder skips that dish with the reason instead of adding it."""
    _, h = new_user(diet="nonveg", city="Bengaluru", budget=5000)
    paneer = find_dish(db, "Paneer Butter Masala", city="Bengaluru")
    assert client.post("/api/cart/items", headers=h, json={"dish_id": paneer.id}).status_code == 200
    client.post("/api/eatlists", headers=h, json={"name": "Paneer night"})
    client.patch("/api/me", headers=h, json={"allergens": ["dairy"]})
    out = client.post("/api/eatlists/paneer night/reorder", headers=h).json()
    assert out["added"] == [] and out["skipped"][0]["dish_id"] == paneer.id and out["skipped"][0]["reason"]


def test_yes_after_the_order_is_placed_starts_nothing(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru")
    chat = Chat(client, h)
    chat.say("order 1 mysore masala dosa")
    assert of(chat.say("yes"), "order")
    ev = chat.say("yes")  # the bill was used: a second yes must not order again or start anything
    assert not of(ev, "tool_call") and not of(ev, "order") and "already placed" in reply(ev)
    assert len(orders_of(client, h)) == 1


def test_yes_to_a_numbered_question_asks_which_one(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru")
    chat = Chat(client, h)
    first = of(chat.say("something light"), "ask")[0]
    ev = chat.say("yes")
    ask = of(ev, "ask")[0]
    assert ask["options"] == first["options"] and "Which one" in reply(ev) and not of(ev, "tool_call")


def test_a_mood_goes_to_the_mood_service_and_the_pick_follows_the_usual_gate(client, new_user, genie):
    _, h = new_user(diet="jain", city="Mumbai", budget=500)
    chat = Chat(client, h)
    ev = chat.say("get me a light jain lunch")
    calls = of(ev, "tool_call")
    assert [c["name"] for c in calls] == ["suggest_for_mood"] and calls[0]["args"]["mood"] == "light"
    ask = of(ev, "ask")[0]
    assert ask["kind"] == "alternatives" and 1 <= len(ask["options"]) <= 3
    assert all("total" in o for o in ask["options"]) and not of(ev, "preview")
    assert client.get("/api/cart", headers=h).json()["items"] == []  # nothing is added before a pick
    picks = client.get("/api/mood/light", headers=h).json()["picks"]
    p = of(chat.say("1"), "preview")[0]["preview"]
    assert p["total"] == picks[0]["total_if_ordered_alone"] and orders_of(client, h) == []
    assert of(chat.say("yes"), "order")


def test_a_mood_keeps_the_users_limit(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru", budget=1000)
    ev = Chat(client, h).say("something light under 300")
    call = of(ev, "tool_call")[0]
    assert call["name"] == "suggest_for_mood" and call["args"]["max_total"] == 300
    for o in (of(ev, "ask")[0]["options"] if of(ev, "ask") else []):
        assert int(re.search(r"Rs (\d+) total", o).group(1)) <= 300


def test_a_mood_with_its_own_rule_takes_the_normal_path(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru")
    for said in ("something light, no dairy", "a light paneer dish", "get me a light jain lunch"):  # veg profile
        ev = Chat(client, h).say(said)
        assert "suggest_for_mood" not in {c["name"] for c in of(ev, "tool_call")}


def test_late_night_with_nothing_open_lists_what_opens_earliest(client, new_user, genie):
    _, h = new_user(diet="veg", city="Bengaluru")
    ev = Chat(client, h).say("late night snack")
    text = reply(ev)
    assert "open past midnight" in text and "nothing was relaxed" in text
    assert text.count("opens 10:00 (hours 10:00-23:00)") == 3
    assert not of(ev, "preview") and not of(ev, "order")
