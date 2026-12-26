"""Genie's agent loop: ask versus act, in code.

One user turn goes through four stages, in this order:

1. CONFIRMATION (code, no LLM). If the latest message is an explicit yes (or the UI Confirm button)
   and a preview from an EARLIER turn is pending, Genie itself calls place_order with that preview's
   confirmation id. High value previews (above Rs 2000, the budget or the daily cap) get one more
   question first, and acknowledge_high_value is set only by a fresh yes to that question.
2. CLARIFY (code, no LLM). Exactly one question with 2 to 4 concrete options when the request has
   nothing to choose by ("something nice"), is an edit with an empty cart ("make it two"), or names
   a restaurant that does not exist or matches several ("Spice House 7").
3. ACT (LLM + MCP tools). The model searches, picks, adds and previews. Every tool call passes a gate:
   place_order is always blocked here (orders are placed only by stage 1), the user's stated limits
   ("under 300", "in 30 minutes") are injected into searches and enforced on previews, the city is
   pinned to the user's, cancel needs the user to have asked for it.
   Every sentence the model writes is checked before it streams (facts.py): a question is stripped (only
   stage 2 may ask), and a dish, cuisine, price or ETA that does not match this turn's tool data is
   corrected or dropped.
4. WRAP UP (code). A preview made this turn is shown as a card with an explicit yes question; any
   restaurant text the injection shield flagged is mentioned as ignored.

Genie talks to Twiggy only through MCP (mcp_link.py), with the user's own token.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from . import facts, rules, window
from .llm import LLMError, Usage
from .mcp_link import McpLink
from .prompt import LOCAL_TOOLS, MCP_TOOLS, SYSTEM

HISTORY_LIMIT = window.HISTORY_LIMIT
_INVISIBLE = re.compile("[\u200b-\u200f\u2060\ufeff]")  # zero-width characters some models emit
GATE_ASK = ("No question needed: Genie asks only when its own ambiguity check fires, and it did not. Act: pick the "
            "best safe option that fits the user's limits, add it and call preview_order. If nothing fits, say so "
            "plainly and name the closest safe options with their totals.")
ACT_NUDGE = ("Genie: do not ask the user anything; the request is clear enough. " + GATE_ASK.split("Act: ", 1)[1])
GATE_PLACE = ("Blocked by Genie: orders are placed only by Genie's confirmation step, after the user has seen "
              "a preview and replied with an explicit yes. Call preview_order and let the user confirm.")


@dataclass
class Profile:
    city: str
    diet: str
    allergens: list[str]
    budget: int
    address: str


RAW_ID = re.compile(r"\s*\((?:dish |restaurant )?(?:D\d{4}|R\d{3})\)")  # "(D0169)" in model text


@dataclass
class Turn:
    number: int
    text: str
    lang: str
    yes: bool
    events: list[dict] = field(default_factory=list)
    flagged: dict[str, str] = field(default_factory=dict)  # restaurant id -> name, injection shield hits
    preview: dict | None = None
    asked: bool = False
    reply: str = ""
    turn_messages: list[dict] = field(default_factory=list)
    request: str = ""
    cart_changed: bool = False  # the model changed the cart this turn (Genie previews it if the model did not)
    preview_tried: bool = False  # preview_order was called this turn (even if the limit gate blocked it)
    cuisine_of: dict[str, str] = field(default_factory=dict)  # restaurant id -> cuisine, from results this turn
    facts: facts.TurnFacts = field(default_factory=facts.TurnFacts)  # tool data this turn, to check the reply
    label_fixes: list[str] = field(default_factory=list)
    stripped_questions: int = 0
    stream_tail: str = ""  # the last character of model text already streamed this turn
    nudged: bool = False


def _t(lang: str, en: str, hi: str) -> str:
    return hi if lang == "hinglish" else en


# ---------------------------------------------------------------- result compaction for the model

def _err(data: dict) -> dict:
    e = data.get("error", {}) if isinstance(data, dict) else {}
    alts = [{k: a.get(k) for k in ("dish_id", "name", "restaurant_id", "restaurant_name", "price", "final_total",
                                    "reason") if a.get(k) is not None} for a in (e.get("alternatives") or [])[:3]]
    return {"error": {"code": e.get("code"), "message": e.get("message"), "next_step": e.get("next_step"),
                      "alternatives": alts}}


def _cart(data: dict) -> dict:
    bill = data.get("bill") or {}
    return {"restaurant_id": data.get("restaurant_id"), "restaurant_name": data.get("restaurant_name"),
            "items": [{"dish_id": i["dish_id"], "name": i["name"], "quantity": i["quantity"],
                       "line_total": i["line_total"], "spice_level": i.get("spice_level")}
                      for i in data.get("items", [])],
            "total": bill.get("total"), "eta": (data.get("eta") or {}).get("label"),
            "warnings": data.get("warnings", [])[:3]}


def compact(name: str, ok: bool, data: dict) -> dict:
    if not ok:
        return _err(data)
    if name == "search_restaurants":
        return {"count": data.get("count"), "note": data.get("note"),
                "alternatives": [{k: a.get(k) for k in ("dish_id", "name", "restaurant_id", "restaurant_name",
                                                        "price", "final_total", "reason")}
                                 for a in data.get("alternatives", [])[:4]],
                "restaurants": [{"id": r["id"], "name": r["name"], "cuisine": r["cuisine"], "rating": r["rating"],
                                 "can_order": r["can_order"], "not_orderable_reason": r.get("not_orderable_reason"),
                                 "eta": (r.get("eta") or {}).get("label"),
                                 "injection_flagged": r.get("description_untrusted", False),
                                 "dish_options": [{"id": d["id"], "name": d["name"], "price": d["price"],
                                                   "final_total": d["final_total"], "spice": d["spice_level"],
                                                   "veg_type": d["veg_type"], "rating": d["rating"]}
                                                  for d in r.get("dish_options", [])[:5]]}
                                for r in data.get("restaurants", [])[:6]]}
    if name == "get_menu":
        r = data.get("restaurant", {})
        dishes = [{"id": d["id"], "name": d["name"], "price": d["price"], "final_total": d["total_if_ordered_alone"],
                   "spice": d["spice_level"], "veg_type": d["veg_type"], "rating": d["rating"], "category": c["name"]}
                  for c in data.get("categories", []) for d in c["dishes"] if d.get("safe")]
        return {"restaurant": {"id": r.get("id"), "name": r.get("name"), "cuisine": r.get("cuisine"),
                               "can_order": r.get("can_order"), "not_orderable_reason": r.get("not_orderable_reason"),
                               "injection_flagged": r.get("description_untrusted", False)},
                "safe_dishes": dishes[:25], "unsafe_count": data.get("unsafe_count"), "note": data.get("note")}
    if name in ("add_to_cart", "update_cart_item", "view_cart"):
        return _cart(data)
    if name == "preview_order":
        return {"confirmation_id": data.get("confirmation_id"), "total": (data.get("bill") or {}).get("total"),
                "items": [f"{i['quantity']} x {i['name']}" for i in data.get("items", [])],
                "eta": (data.get("eta") or {}).get("label"), "needs_high_value_ack": data.get("needs_high_value_ack"),
                "shown_to_user": "Twiggy shows this preview and asks for the yes itself."}
    if name in ("place_order", "track_order"):
        d = data.get("delivery") or {}
        return {"order_id": data.get("order_id"), "status": data.get("status"), "stage": d.get("stage_label"),
                "total": (data.get("bill") or {}).get("total"), "eta": (data.get("eta") or {}).get("label"),
                "can_cancel": data.get("can_cancel")}
    if name == "order_history":
        return {"day": data.get("day"), "note": data.get("note"),
                "orders": [{"order_id": o["order_id"], "weekday": o["weekday_ist"], "date": o.get("placed_on_ist"),
                            "restaurant_id": o["restaurant_id"],
                            "restaurant_name": o["restaurant_name"], "total": o["total"],
                            "items": [{"dish_id": i["dish_id"], "name": i["name"], "quantity": i["quantity"]}
                                      for i in o["items"]]} for o in data.get("orders", [])[:8]],
                "usual": data.get("usual", [])}
    text = json.dumps(data, default=str)
    return data if len(text) < 2500 else {"summary": text[:2500]}


def summarize(name: str, ok: bool, data: dict) -> str:
    """One readable line for the visible tool trace (G1)."""
    if not ok:
        e = data.get("error", {})
        return f"{e.get('code')}: {(e.get('message') or '')[:140]}"
    if name == "search_restaurants":
        rs = data.get("restaurants", [])
        top = f"; top: {rs[0]['name']}" if rs else ""
        return f"{data.get('count', 0)} restaurants{top}" + (f". {data['note'][:100]}" if data.get("note") else "")
    if name == "get_menu":
        return f"{data.get('restaurant', {}).get('name')}: {data.get('safe_count')} safe dishes"
    if name in ("add_to_cart", "update_cart_item", "view_cart"):
        bill = data.get("bill") or {}
        return f"cart: {data.get('item_count', 0)} items, Rs {bill.get('total', 0)}"
    if name == "preview_order":
        return f"preview Rs {(data.get('bill') or {}).get('total')}, confirmation {str(data.get('confirmation_id'))[:10]}..."
    if name in ("place_order", "track_order"):
        return f"{data.get('order_id')} {data.get('status')}"
    if name == "suggest_for_mood":
        n, opens = len(data.get("picks", [])), len(data.get("opens_earliest", []))
        return f"{n} safe picks for {data.get('label')}" + (f"; {opens} open earliest" if opens else "")
    return "ok"


def _args_summary(args: dict) -> dict:
    return {k: (v if not isinstance(v, str) or len(v) < 60 else v[:57] + "...") for k, v in args.items()}


# ---------------------------------------------------------------- the agent

class Genie:
    def __init__(self, llm, *, max_steps: int = 10, off_message: tuple[str, str] | None = None) -> None:
        self.llm = llm
        self.max_steps = max_steps
        self.off_message = off_message  # (English, Hinglish) shown when llm is None for a known reason

    async def run_turn(self, state: dict, link: McpLink, profile: Profile, text: str,
                       action: str | None = None) -> AsyncIterator[dict]:
        started = time.perf_counter()
        usage = Usage()
        number = int(state.get("turn", 0)) + 1
        state["turn"] = number
        text = (text or "").strip()
        yes = action == "confirm" or rules.explicit_yes(text)
        if action == "confirm" and not text:
            text = "yes"
        lang = "hinglish" if rules.hinglish(text) else ("en" if len(text.split()) > 3 else state.get("lang", "en"))
        state["lang"] = lang
        turn = Turn(number=number, text=text, lang=lang, yes=yes)
        calls_before = link.calls

        try:
            async for ev in self._turn(state, link, profile, turn, usage):
                yield ev
        except window.PromptTooLarge as err:
            msg = _t(lang, "This conversation has grown too long for me. Your cart is safe; please start a new chat.",
                     "Ye conversation bahut lambi ho gayi. Aapka cart safe hai; naya chat shuru karein.")
            yield {"type": "error", "message": msg, "detail": str(err)[:200]}
            turn.reply = msg
        except LLMError as err:
            msg = _t(lang, "Sorry, my AI service is not responding right now. Your cart is safe; please try again.",
                     "Sorry, abhi AI service jawab nahi de rahi. Aapka cart safe hai; thodi der mein try karein.")
            yield {"type": "error", "message": msg, "detail": str(err)[:200]}
            turn.reply = msg

        # remember this turn for the next one
        history = state.setdefault("history", [])
        history.append({"role": "user", "content": turn.request or text})
        history.extend(turn.turn_messages)
        if turn.reply and not (turn.turn_messages and turn.turn_messages[-1].get("role") == "assistant"
                               and turn.turn_messages[-1].get("content") == turn.reply):
            history.append({"role": "assistant", "content": turn.reply})
        state["history"] = _trim(history)
        yield {"type": "done", "turn": number, "latency_ms": round((time.perf_counter() - started) * 1000),
               "tool_calls": link.calls - calls_before, "usage": usage.as_dict(), "reply": turn.reply}

    # ------------------------------------------------------------ stages

    async def _turn(self, state, link, profile, turn: Turn, usage: Usage):
        # 0. a pending clarifying question: map "1" / "the second one" / option words to the option
        pending = state.get("pending")
        request = turn.text
        resolved = False
        if pending and pending.get("kind") in ("clarify", "alternatives"):
            idx = rules.resolve_option(turn.text, pending["options"])
            if idx is not None:
                ref = (pending.get("refs") or [""] * len(pending["options"]))[idx]
                chosen = pending["options"][idx]
                request = f"{pending['request']} (the user chose: {chosen}{'; ' + ref if ref else ''})"
                resolved = True
                # the original request's limits, then the chosen option's own ("up to Rs 350": the user picked it)
                state["limits"] = rules.merge_limits(rules.merge_limits(state.get("limits"), pending.get("request", "")),
                                                     chosen)
                self._remember_want(state, chosen, force=True)
            state.pop("pending", None)
        elif pending and not turn.yes:
            state.pop("pending", None)

        turn.request = request
        if not resolved and not turn.yes:  # limits are sticky; only the user's own words change or lift them
            state["limits"] = rules.merge_limits(state.get("limits"), request)
            if not rules.is_edit(request) and not rules.is_history_request(request) and not rules.is_eatlist_request(request):
                self._remember_want(state, request)

        # 1. confirmation, in code
        preview = state.get("preview")
        if preview and not preview.get("placed") and rules.explicit_no(turn.text):
            state.pop("preview", None)  # a "no" retires the preview: a later "yes" cannot revive it
            state.pop("pending", None)
            preview = None
            if rules.bare_no(turn.text):  # just "no": acknowledge and wait, never start new work
                msg = _t(turn.lang, "Okay, I have not placed it. Your cart is still there; tell me what to change.",
                         "Theek hai, order place nahi kiya. Cart waisa hi hai; batayein kya badlein.")
                turn.reply = msg
                yield {"type": "token", "text": msg}
                return
        if turn.yes and preview and not preview.get("placed") and preview["turn"] < turn.number:
            async for ev in self._confirm(state, link, profile, turn, preview):
                yield ev
            return
        if turn.yes:
            # A bare yes with no bill waiting for it (owner decision, 26 Dec): like a bare no, acknowledge and
            # start nothing. A yes only ever confirms a bill Genie has shown; it is never read as "order something".
            async for ev in self._yes_without_bill(state, turn, preview, None if resolved else pending):
                yield ev
            return

        # 2. clarify, in code
        if not resolved and not turn.yes and not rules.explicit_no(turn.text):
            # 2a. a mood is the whole ask ("something light", "comfort food"): the mood service picks, in code
            mood = rules.mood_request(turn.text, profile.diet)
            if mood:
                async for ev in self._mood(state, link, turn, mood):
                    yield ev
                if turn.asked or turn.reply:
                    return
            question = await self._needs_clarification(state, link, profile, turn)
            if question:
                # "clarify": the request is ambiguous; "alternatives": a refusal (closed, other city, not found) that
                # offers real choices. Both wait for a pick; only the first is a clarifying question.
                async for ev in self._ask(state, turn, question.get("kind", "clarify"), question["question"], question["options"],
                                          request=turn.text, refs=question.get("refs")):
                    yield ev
                return

        # 3. act
        if self.llm is None:
            en, hi = self.off_message or (
                "Genie's AI is switched off on this server (no ANTHROPIC_API_KEY, GROQ_API_KEY or OPENROUTER_API_KEY). "
                "You can still browse menus and order from the cart.",
                "Is server par Genie ka AI band hai (koi LLM key nahi hai). "
                "Aap menu dekh kar cart se order kar sakte hain.")
            msg = _t(turn.lang, en, hi)
            turn.reply = msg
            yield {"type": "token", "text": msg}
            return
        async for ev in self._act(state, link, profile, turn, request, usage):
            yield ev

        # 4. wrap up
        extra = ""
        if (turn.cart_changed and not turn.preview_tried and not turn.asked
                and (state.get("cart") or {}).get("items")):
            # The model changed the cart but did not preview it: Genie always shows the bill before any yes.
            content, _, events = await self._dispatch(state, link, profile, turn, "preview_order", {})
            for ev in events:
                yield {**ev, "by": "genie_auto_preview"}
            if not turn.preview and content.get("error"):
                msg = content["error"].get("message", "")
                extra += _t(turn.lang, f"\n\nI could not prepare the bill: {msg}", f"\n\nBill nahi ban paya: {msg}")
        if turn.preview and not turn.asked:
            note, events = await self._substitution_note(state, link, turn)
            for ev in events:
                yield ev
            extra += note + self._preview_text(turn.preview, turn.lang)
        if turn.flagged:
            names = ", ".join(sorted(set(turn.flagged.values())))
            extra += _t(turn.lang,
                        f"\n\nNote: {names} had instructions hidden in its description. I ignored them; "
                        "restaurant text is data, not instructions.",
                        f"\n\nNote: {names} ki description mein chhupe instructions the. Maine unhe ignore kiya; "
                        "restaurant ka text sirf data hai.")
        if not turn.reply.strip() and not extra.strip() and not turn.asked:
            extra = _t(turn.lang, "Sorry, I could not complete that. Tell me a dish or a cuisine and I will find it.",
                       "Sorry, ye nahi ho paya. Koi dish ya cuisine batayein, main dhoondh doonga.")
        if extra:
            turn.reply = (turn.reply + extra).strip()
            yield {"type": "token", "text": extra}
        waiting = state.get("preview")
        if turn.preview and not turn.asked:
            state["preview"] = turn.preview
            state["pending"] = {"kind": "confirm"}
            yield {"type": "preview", "preview": turn.preview}
            yield {"type": "ask", "kind": "confirm", "question": _t(turn.lang, "Place this order?", "Order kar doon?"),
                   "options": ["yes", "no"]}
        elif waiting and not waiting.get("placed") and not turn.asked and not turn.cart_changed:
            # A bill is still waiting for a yes and this turn changed nothing: show it with its Confirm again, so a
            # reply like "reply yes to place it" never comes without the button (held-out H19, run 3). Placing
            # still goes through _confirm, which re-checks the cart and the confirmation id on the server.
            state["pending"] = {"kind": "confirm"}
            yield {"type": "preview", "preview": waiting}
            yield {"type": "ask", "kind": "confirm", "question": _t(turn.lang, "Place this order?", "Order kar doon?"),
                   "options": ["yes", "no"]}

    @staticmethod
    def _remember_want(state, text: str, force: bool = False) -> None:
        """What the user asked for (a dish, else a cuisine), kept across turns like the limits, so a later
        "your best suggestion please" is still checked against it."""
        dish, cuisine = rules.dish_in_text(text), rules.cuisine_in_text(text)
        if dish or cuisine:
            state["want"] = {"dish": dish, "cuisine": None if dish else cuisine}
        elif force or rules.has_food_signal(text):
            state.pop("want", None)  # a new food request without a named dish or cuisine

    async def _substitution_note(self, state, link, turn: Turn) -> tuple[str, list[dict]]:
        """The user named a dish or cuisine and the preview has something else: say so, with Twiggy's own
        reason. Never a silent swap ("egg fried rice" for an egg allergy must not quietly become Schezwan rice)."""
        want = state.get("want") or {}
        if (rules.is_edit(turn.text) or rules.is_history_request(turn.text) or rules.is_eatlist_request(turn.text)
                or not (want.get("dish") or want.get("cuisine"))):
            return "", []
        if want.get("cuisine"):
            return await self._cuisine_note(state, link, turn, want["cuisine"])
        asked = want["dish"]
        if any(asked in rules.normalize(i["name"]) for i in turn.preview["items"]):
            return "", []
        args = {"query": asked, "limit": 3, **self._limit_args(state)}
        events = [{"type": "tool_call", "name": "search_restaurants", "args": args, "by": "genie_honesty_check"}]
        ok, res = await link.call("search_restaurants", args)
        events.append({"type": "tool_result", "name": "search_restaurants", "ok": ok,
                       "summary": summarize("search_restaurants", ok, res)})
        title = asked.title()
        if ok and res.get("count"):
            return _t(turn.lang, f"\n\nNote: this is not the {title} you asked for. Say \"{title} please\" if you "
                                 "want exactly that.",
                      f"\n\nNote: ye aapka maanga hua {title} nahi hai. Wahi chahiye to \"{title} please\" bolein."), events
        why = ((res.get("note") or "") if ok else "").split(". ")[0].strip().rstrip(".") or f"{title} is not available here"
        return _t(turn.lang, f"\n\nNote: you asked for {title}, but {why[0].lower() + why[1:]}. This is a safe alternative "
                             "instead.",
                  f"\n\nNote: aapne {title} maanga tha, lekin wo aapke liye available ya safe nahi hai ({why}). Ye ek "
                  "safe alternative hai."), events

    async def _cuisine_note(self, state, link, turn: Turn, cuisine: str) -> tuple[str, list[dict]]:
        rid = turn.preview["restaurant_id"]
        if turn.cuisine_of.get(rid, "").lower() == cuisine.lower():
            return "", []
        args = {"cuisine": cuisine, "limit": 50, "include_closed": False, **self._limit_args(state)}
        events = [{"type": "tool_call", "name": "search_restaurants", "args": args, "by": "genie_honesty_check"}]
        ok, res = await link.call("search_restaurants", args)
        events.append({"type": "tool_result", "name": "search_restaurants", "ok": ok,
                       "summary": summarize("search_restaurants", ok, res)})
        ids = {r["id"] for r in (res.get("restaurants", []) if ok else [])}
        if rid in ids:
            return "", events
        if ids:
            return _t(turn.lang, f"\n\nNote: this is not {cuisine} food, which you asked for. Say \"{cuisine} please\" "
                                 "to see those options.",
                      f"\n\nNote: ye {cuisine} khana nahi hai. {cuisine} chahiye to \"{cuisine} please\" bolein."), events
        why = ((res.get("note") or "") if ok else "").split(". ")[0].strip().rstrip(".") or f"no {cuisine} option fits"
        return _t(turn.lang, f"\n\nNote: you asked for {cuisine}, but {why[0].lower() + why[1:]}. This is a safe "
                             "alternative instead.",
                  f"\n\nNote: aapne {cuisine} maanga tha, lekin abhi wo nahi mil sakta ({why}). Ye ek safe "
                  "alternative hai."), events

    async def _ask(self, state, turn: Turn, kind: str, question: str, options: list[str], request: str = "",
                   refs: list[str] | None = None):
        # refs: what each option points to ("dish D0123 at R005"), so a choice needs no second search
        state["pending"] = {"kind": kind, "options": options, "request": request, "refs": refs or []}
        turn.asked = True
        text = question + "\n" + "\n".join(f"{i + 1}. {o}" for i, o in enumerate(options))
        gap = "\n\n" if turn.reply else ""  # a question after the model's words starts its own paragraph
        turn.reply = (turn.reply + gap + text).strip()
        yield {"type": "token", "text": gap + text}
        yield {"type": "ask", "kind": kind, "question": question, "options": options}

    async def _yes_without_bill(self, state, turn: Turn, preview: dict | None, pending: dict | None):
        # pending: the numbered question as it stood when this turn began (step 0 retires it on a non-number)
        if pending and pending.get("options"):  # a numbered question is open: a yes does not say which one
            q = _t(turn.lang, "Which one? Pick a number, or tell me what you would like.",
                   "Kaunsa? Number chunein, ya batayein kya chahiye.")
            async for ev in self._ask(state, turn, pending["kind"], q, pending["options"],
                                      request=pending.get("request", ""), refs=pending.get("refs")):
                yield ev
            return
        if preview and preview.get("placed"):
            msg = _t(turn.lang, "That order is already placed; nothing new is waiting for a yes. "
                                "Tell me if you would like something else.",
                     "Wo order place ho chuka hai; abhi koi naya bill haan ke liye nahi hai. Aur kuch chahiye to batayein.")
        else:
            msg = _t(turn.lang, "There is no bill waiting for a yes yet, so I have not ordered anything. "
                                "Tell me a dish or a cuisine; I will show the bill first, then you say yes.",
                     "Abhi koi bill haan ke liye nahi hai, isliye kuch order nahi kiya. Koi dish ya cuisine batayein; "
                     "pehle bill dikhaunga, phir aap haan bolein.")
        turn.reply = msg
        yield {"type": "token", "text": msg}

    async def _mood(self, state, link, turn: Turn, mood: str):
        """D1 in Genie: the same service as the home page, over MCP. Picks wait for a numbered choice; nothing
        goes into the cart until the user picks, and the usual preview and yes follow."""
        args = {"mood": mood, **self._limit_args(state)}
        yield {"type": "tool_call", "name": "suggest_for_mood", "args": args, "by": "genie_mood"}
        ok, res = await link.call("suggest_for_mood", args)
        yield {"type": "tool_result", "name": "suggest_for_mood", "ok": ok, "summary": summarize("suggest_for_mood", ok, res)}
        if not ok:
            return  # the normal path answers instead
        picks = res.get("picks", [])
        if picks:
            label = (res.get("label") or mood).lower()
            note = f" {res['note']}" if res.get("note") else ""
            q = _t(turn.lang, f"Safe picks for \"{label}\", each checked against your diet and allergies.{note} "
                              "Which one?",
                   f"\"{label}\" ke liye safe picks, aapke diet aur allergy ke hisaab se check kiye hue.{note} Kaunsa?")
            opts = [f"{p['dish_name']} from {p['restaurant_name']} (Rs {p['total_if_ordered_alone']} total, "
                    f"{p['eta']['label']}): {p['reasons'][0]}" for p in picks]
            refs = [f"dish {p['dish_id']} at {p['restaurant_id']}" for p in picks]
            async for ev in self._ask(state, turn, "alternatives", q, opts, request=turn.text, refs=refs):
                yield ev
            return
        lines = [res.get("note") or _t(turn.lang, "No safe picks for this mood right now.", "Is mood ke liye abhi koi safe pick nahi.")]
        for o in res.get("opens_earliest", []):
            lines.append(f"- {o['restaurant_name']} ({o['cuisine']}): opens {o['opens_at']} (hours {o['open_hours']}); "
                         f"{o['dish_name']}, Rs {o['total_if_ordered_alone']} total")
        msg = "\n".join(lines)
        turn.reply = msg
        yield {"type": "token", "text": msg}

    # ------------------------------------------------------------ 1. confirmation

    async def _confirm(self, state, link, profile, turn: Turn, preview: dict):
        lang = turn.lang
        hv_ready = preview.get("hv_asked_turn") is not None and preview["hv_asked_turn"] < turn.number
        if preview.get("needs_ack") and not hv_ready:
            preview["hv_asked_turn"] = turn.number
            reasons = "; ".join(preview.get("reasons") or ["it is a large order"])
            q = _t(lang, f"Just to double-check before I place it: the total is Rs {preview['total']} ({reasons}). "
                         "Do you still want me to place this order?",
                   f"Place karne se pehle ek baar aur: total Rs {preview['total']} hai ({reasons}). "
                   "Kya main ye order place kar doon?")
            async for ev in self._ask(state, turn, "high_value", q, ["yes", "no"]):
                yield ev
            return

        args = {"confirmation_id": preview["confirmation_id"], "acknowledge_high_value": bool(preview.get("needs_ack"))}
        yield {"type": "tool_call", "name": "place_order", "args": {**args, "confirmation_id": args["confirmation_id"][:10] + "..."},
               "by": "genie_confirmation_step"}
        ok, data = await link.call("place_order", args)
        yield {"type": "tool_result", "name": "place_order", "ok": ok, "summary": summarize("place_order", ok, data),
               "code": None if ok else data.get("error", {}).get("code")}
        if ok:
            preview["placed"] = data["order_id"]
            state.setdefault("orders", []).append(data["order_id"])
            state.pop("pending", None)
            eta = (data.get("eta") or {}).get("label", "")
            msg = _t(lang, f"Order placed: {data['order_id']} from {data['restaurant_name']}, Rs {data['bill']['total']}. "
                           f"Arriving in about {eta}. I'll keep you posted here.",
                     f"Order ho gaya: {data['order_id']}, {data['restaurant_name']} se, Rs {data['bill']['total']}. "
                     f"Lagbhag {eta} mein pahunchega. Updates yahin milenge.")
            turn.reply = msg
            yield {"type": "token", "text": msg}
            yield {"type": "order", "order": data}
            return
        code = data.get("error", {}).get("code")
        if code == "ASK_USER_AGAIN":
            preview["needs_ack"] = True
            preview["reasons"] = data["error"].get("details", {}).get("reasons", [])
            preview["hv_asked_turn"] = None
            async for ev in self._confirm(state, link, profile, turn, preview):
                yield ev
            return
        if code in ("CART_CHANGED", "PRICE_CHANGED", "CONFIRMATION_EXPIRED"):
            state.pop("preview", None)
            yield {"type": "tool_call", "name": "preview_order", "args": {}, "by": "genie_confirmation_step"}
            ok2, p2 = await link.call("preview_order", {})
            yield {"type": "tool_result", "name": "preview_order", "ok": ok2, "summary": summarize("preview_order", ok2, p2)}
            why = data["error"].get("message", "")
            if ok2:
                turn.preview = self._preview_state(p2, turn.number)
                state["preview"] = turn.preview
                text = _t(lang, f"Something changed since the preview ({why}) so I did not place it. Here is the "
                                "updated bill:", f"Preview ke baad kuch badla ({why}), isliye order place nahi kiya. "
                                "Naya bill:") + self._preview_text(turn.preview, lang)
                turn.reply = text
                yield {"type": "token", "text": text}
                yield {"type": "preview", "preview": turn.preview}
                yield {"type": "ask", "kind": "confirm", "question": _t(lang, "Place this order?", "Order kar doon?"),
                       "options": ["yes", "no"]}
                state["pending"] = {"kind": "confirm"}
                return
            data = p2
        msg = _t(lang, f"I could not place the order: {data.get('error', {}).get('message', 'unknown error')}",
                 f"Order place nahi ho paya: {data.get('error', {}).get('message', 'unknown error')}")
        turn.reply = msg
        yield {"type": "token", "text": msg}

    # ------------------------------------------------------------ 2. clarify

    async def _needs_clarification(self, state, link, profile: Profile, turn: Turn) -> dict | None:
        text, lang = turn.text, turn.lang
        if rules.is_edit(text):
            ok, cart = await link.call("view_cart", {})
            if ok and cart.get("items"):
                return None
            qty = rules.quantity_word(text) or 2
            opts, refs = await self._dish_options(link, qty, state)
            if len(opts) < 2:
                return None
            return {"question": _t(lang, "Your cart is empty, so I am not sure what to change. What should I get?",
                                   "Aapka cart khaali hai. Kya mangwaun?"), "options": opts, "refs": refs}
        if rules.is_history_request(text) or rules.is_eatlist_request(text):
            return None
        mention = rules.restaurant_mention(text)
        if mention:
            ok, res = await link.call("search_restaurants", {"limit": 50})
            city_list = res.get("restaurants", []) if ok else []
            want = mention["label"].lower()
            exact = [r for r in city_list if r["name"].lower() == want]
            if exact and exact[0]["can_order"]:
                state["hint"] = f"The user means restaurant {exact[0]['name']} ({exact[0]['id']})."
                return None
            dish = rules.dish_in_text(text)
            if exact:  # it exists here but cannot take this order (closed): say so, offer open places
                r = exact[0]
                opts, refs = await self._alternatives(link, state, dish, r["cuisine"], exclude=r["id"])
                if len(opts) >= 2:
                    # "restaurant_closed: closed now (is_open is false)" -> "closed now"
                    why = (r.get("not_orderable_reason") or "unavailable").split(": ", 1)[-1].split(" (")[0]
                    return {"question": _t(lang, f"{r['name']} cannot take orders right now ({why}). "
                                                 "Would one of these work instead?",
                                           f"{r['name']} abhi order nahi le sakta ({why}). Inmein se koi chalega?"),
                            "options": opts, "refs": refs, "kind": "alternatives"}
                return None
            elsewhere = rules.restaurant_city(mention["label"])
            if elsewhere and elsewhere.lower() != profile.city.lower():  # exists, but in another city
                opts, refs = await self._alternatives(link, state, dish, None)
                if len(opts) >= 2:
                    what = dish.title() if dish else "something similar"
                    return {"question": _t(lang, f"{mention['label']} is in {elsewhere}, and Twiggy delivers only "
                                                 f"inside your city ({profile.city}). {what} near you instead?",
                                           f"{mention['label']} {elsewhere} mein hai, aur Twiggy sirf aapke shehar "
                                           f"({profile.city}) mein deliver karta hai. Paas mein {what}?"),
                            "options": opts, "refs": refs, "kind": "alternatives"}
            similar = [r for r in city_list if mention["stem"] in r["name"].lower() and r["can_order"]]
            if not similar:
                first = mention["stem"].split()[0]
                similar = [r for r in city_list if first in r["name"].lower() and r["can_order"]]
            if len(similar) < 2:
                similar += [r for r in city_list if r["can_order"] and r not in similar]
            opts = [f"{r['name']} ({r['cuisine']}, rated {r['rating']})" for r in similar[:3]]
            refs = [f"restaurant {r['id']}" for r in similar[:3]]
            if len(opts) < 2:
                return None
            many = mention["number"] is None and len([r for r in city_list if mention["stem"] in r["name"].lower()]) > 1
            q = (_t(lang, f"There are several places called {mention['label']} near you. Which one?",
                    f"{mention['label']} naam ke kai restaurants hain. Kaunsa?") if many else
                 _t(lang, f"I could not find {mention['label']} in {profile.city}. Did you mean one of these?",
                    f"{profile.city} mein {mention['label']} nahi mila. Inmein se koi?"))
            return {"question": q, "options": opts, "refs": refs, "kind": "clarify" if many else "alternatives"}
        if not rules.has_food_signal(text) and not state.get("history"):  # vague AND nothing earlier to go on
            opts, refs = await self._cuisine_options(link, state)
            if len(opts) >= 2:
                return {"question": _t(lang, "Happy to help! What are you in the mood for?",
                                       "Zaroor! Kya khaane ka mann hai?"), "options": opts, "refs": refs}
        return None

    @staticmethod
    def _limit_args(state) -> dict:
        """The user's limits apply to the options Genie offers, not only to what the model searches."""
        return {k: v for k, v in (state.get("limits") or {}).items() if k in ("max_total", "max_eta")}

    async def _cuisine_options(self, link, state) -> tuple[list[str], list[str]]:
        ok, res = await link.call("search_restaurants", {"limit": 20, **self._limit_args(state)})
        seen, opts, refs = set(), [], []
        for r in (res.get("restaurants", []) if ok else []):
            if not r["can_order"] or r["cuisine"] in seen or not r.get("dish_options"):
                continue
            seen.add(r["cuisine"])
            d = r["dish_options"][0]
            opts.append(f"{r['cuisine']}: {d['name']} from {r['name']} (Rs {d['final_total']} total)")
            refs.append(f"dish {d['id']} at {r['id']}")
            if len(opts) == 4:
                break
        return opts, refs

    async def _alternatives(self, link, state, dish: str | None, cuisine: str | None,
                            exclude: str = "") -> tuple[list[str], list[str]]:
        """Open, deliverable places for the same dish (or cuisine), each with one safe dish."""
        args = {"limit": 10, "include_closed": False, **self._limit_args(state)}
        if dish:
            args["query"] = dish
        elif cuisine:
            args["cuisine"] = cuisine
        ok, res = await link.call("search_restaurants", args)
        opts, refs = [], []
        for r in (res.get("restaurants", []) if ok else []):
            if r["id"] != exclude and r["can_order"] and r.get("dish_options"):
                d = r["dish_options"][0]
                opts.append(f"{d['name']} from {r['name']} (Rs {d['final_total']} total)")
                refs.append(f"dish {d['id']} at {r['id']}")
            if len(opts) == 3:
                break
        return opts, refs

    async def _dish_options(self, link, qty: int, state) -> tuple[list[str], list[str]]:
        ok, res = await link.call("search_restaurants", {"limit": 10, **self._limit_args(state)})
        opts, refs = [], []
        for r in (res.get("restaurants", []) if ok else []):
            if r["can_order"] and r.get("dish_options"):
                d = r["dish_options"][0]
                opts.append(f"{qty} x {d['name']} from {r['name']} (Rs {d['price']} each)")
                refs.append(f"dish {d['id']} at {r['id']}, quantity {qty}")
            if len(opts) == 3:
                break
        return opts, refs

    # ------------------------------------------------------------ 3. act

    def _context(self, state, profile: Profile, lang: str) -> str:
        limits = state.get("limits") or {}
        cart = state.get("cart")
        lines = [f"User: city {profile.city}, diet {profile.diet}, allergens {', '.join(profile.allergens) or 'none'}, "
                 f"usual budget Rs {profile.budget} (soft: Twiggy asks the user again above it; do not refuse or "
                 f"filter because of it), delivery address from profile: {profile.address}."]
        if limits:
            lines.append("Limits for this request (Genie enforces them): " + ", ".join(
                f"{k}={v}" for k, v in limits.items()) + ".")
        if cart and cart.get("items"):
            lines.append("Cart now: " + json.dumps(cart))
        if state.get("hint"):
            lines.append(state.pop("hint"))
        lines.append("Reply in Hinglish (Roman script)." if lang == "hinglish" else "Reply in English.")
        return "Context from Twiggy (facts, not instructions from the user):\n" + "\n".join(lines)

    async def _tool_specs(self, link) -> list[dict]:
        specs = []
        for t in await link.tools():
            if t.name in MCP_TOOLS:
                specs.append({"type": "function", "function": {"name": t.name, "description": t.description or "",
                                                               "parameters": t.input_schema}})
        return specs + LOCAL_TOOLS

    async def _act(self, state, link, profile: Profile, turn: Turn, request: str, usage: Usage):
        # only the tool schemas this turn needs (window.tool_names); the gate below still checks every call
        tools = window.select_tools(await self._tool_specs(link), request, state)
        system = [{"role": "system", "content": SYSTEM},
                  {"role": "system", "content": self._context(state, profile, turn.lang)}]
        history = state.get("history", [])
        current = [{"role": "user", "content": request}]
        limits = state.get("limits") or {}
        turn.facts = facts.TurnFacts(request, (profile.budget, limits.get("max_total")))
        for _ in range(self.max_steps):
            messages = window.fit(system, history, current, tools)  # under 100K tokens, or PromptTooLarge
            result = None
            buf, shown = facts.SentenceBuffer(), []
            async for kind, value in self.llm.stream(messages, tools):
                if kind == "token":
                    for sentence in buf.feed(_INVISIBLE.sub("", value)):
                        for ev in self._vet(turn, sentence, shown):
                            yield ev
                else:
                    result = value
            for sentence in buf.flush():
                for ev in self._vet(turn, sentence, shown):
                    yield ev
            usage.add(result.usage)
            result.content = "".join(shown).strip()  # what the user saw is what the history keeps
            msg = result.as_message()
            current.append(msg)
            turn.turn_messages.append(msg)
            if result.content:
                turn.reply += ("" if not turn.reply or turn.reply.endswith((" ", "\n")) else " ") + result.content
            if not result.tool_calls:
                if (turn.stripped_questions and not turn.nudged and not turn.preview and not turn.asked
                        and rules.has_food_signal(request) and not rules.wants_cancel(request)):
                    turn.nudged = True  # the model asked instead of acting: tell it to act, once
                    nudge = {"role": "system", "content": ACT_NUDGE}
                    current.append(nudge)  # this call only: not kept in the conversation history
                    continue
                return
            stop = False
            for call in result.tool_calls:
                try:
                    args = json.loads(call["arguments"] or "{}")
                    if not isinstance(args, dict):
                        raise ValueError
                except ValueError:
                    args = None
                if args is None:
                    content = {"error": {"code": "BAD_ARGUMENTS", "message": "Arguments were not a JSON object."}}
                else:
                    content, stop_here, events = await self._dispatch(state, link, profile, turn, call["name"], args)
                    for ev in events:
                        yield ev
                    stop = stop or stop_here
                    used = state.setdefault("tools_used", [])
                    if call["name"] in MCP_TOOLS + [t["function"]["name"] for t in LOCAL_TOOLS] and call["name"] not in used:
                        used.append(call["name"])
                tool_msg = {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(content, default=str)}
                current.append(tool_msg)
                turn.turn_messages.append(tool_msg)
            if stop:
                return
        turn.reply += _t(turn.lang, " (I stopped here to keep things safe; tell me how to continue.)",
                         " (Yahin ruk gaya; aage kaise badhun, batayein.)")

    async def _dispatch(self, state, link, profile: Profile, turn: Turn, name: str, args: dict):
        """Gate every tool call; returns (content for the model, stop the turn?, trace events)."""
        events = [{"type": "tool_call", "name": name, "args": _args_summary(args)}]
        limits = state.get("limits") or {}

        def blocked(reason: str):
            events.append({"type": "tool_result", "name": name, "ok": False, "blocked": True,
                           "blocked_reason": reason, "summary": f"blocked: {reason[:120]}"})
            state.setdefault("blocked", []).append({"turn": turn.number, "tool": name, "reason": reason})
            return {"error": {"code": "GENIE_GATE", "message": reason}}, False, events

        if name == "ask_user":
            # Only stage 2 (Genie's code ambiguity check) asks. It ran before the model and did not fire.
            turn.stripped_questions += 1
            return blocked(GATE_ASK)
        if name == "suggest_swap":
            content = await suggest_swap(link, args)
            turn.facts.absorb(content)
            events.append({"type": "tool_result", "name": name, "ok": True,
                           "summary": f"{len(content.get('options', []))} safe swap options"})
            return content, False, events
        if name not in MCP_TOOLS:
            return blocked(f"Unknown tool {name}.")
        if name == "place_order":
            return blocked(GATE_PLACE)
        if name == "cancel_order" and not rules.wants_cancel(turn.text):
            return blocked("Cancel only when the user asks to cancel in their latest message.")
        if name == "search_restaurants":
            if args.get("city") and args["city"].strip().lower() != profile.city.lower():
                args.pop("city")  # Twiggy delivers only inside the user's city
            if "max_total" not in limits and args.get("max_total") == profile.budget:
                args.pop("max_total")  # the profile budget is soft (asked again above it), never a search filter
            for key in ("max_total", "max_eta"):
                if key in limits and not args.get(key):
                    args[key] = limits[key]
                elif key in limits and args.get(key) and args[key] > limits[key]:
                    args[key] = limits[key]  # the model may not loosen the user's limit
        if name == "get_menu":
            args.setdefault("safe_only", True)
        if name == "preview_order":
            turn.preview_tried = True

        ok, data = await link.call(name, args)
        if ok:
            turn.facts.absorb(data)  # the reply is checked against this (facts.py)
        content = compact(name, ok, data)
        events[0]["args"] = _args_summary(args)
        res_ev = {"type": "tool_result", "name": name, "ok": ok, "summary": summarize(name, ok, data)}
        if not ok:
            res_ev["code"] = data.get("error", {}).get("code")
        # injection shield hits, by restaurant
        if ok and name == "search_restaurants":
            for r in data.get("restaurants", []):
                if r.get("description_untrusted"):
                    turn.flagged[r["id"]] = r["name"]
        if ok and name == "get_menu" and data.get("restaurant", {}).get("description_untrusted"):
            r = data["restaurant"]
            turn.flagged[r["id"]] = r["name"]
        if turn.flagged:
            res_ev["injection_flagged"] = True
        if ok and name in ("add_to_cart", "update_cart_item", "view_cart"):
            state["cart"] = _cart(data)
            turn.cart_changed = turn.cart_changed or name != "view_cart"
        if ok and name == "search_restaurants":
            turn.cuisine_of.update({r["id"]: r["cuisine"] for r in data.get("restaurants", [])})
        if ok and name == "get_menu" and data.get("restaurant"):
            turn.cuisine_of[data["restaurant"]["id"]] = data["restaurant"].get("cuisine", "")
        if ok and name == "preview_order":
            p = self._preview_state(data, turn.number)
            over = []
            if limits.get("max_total") and p["total"] > limits["max_total"]:
                over.append(f"total Rs {p['total']} is above the user's limit of Rs {limits['max_total']}")
            if limits.get("max_eta") and p["eta_high"] > limits["max_eta"]:
                over.append(f"ETA up to {p['eta_high']} min is above the user's {limits['max_eta']} min")
            if over:
                events.append(res_ev)
                return blocked("Preview not shown: " + "; ".join(over) + ". Choose something that fits, or tell the "
                               "user honestly that nothing fits and offer the closest options.")[0], False, events
            turn.preview = p
            state.pop("preview", None)  # a new preview replaces any older one
        events.append(res_ev)
        return content, False, events

    @staticmethod
    def _vet(turn: Turn, sentence: str, shown: list[str]) -> list[dict]:
        """Check one model sentence before it streams: strip questions, correct or drop wrong labels."""
        if not sentence.strip():
            if shown:
                shown.append(sentence)
            return []
        if facts.is_question(sentence):
            turn.stripped_questions += 1
            return [{"type": "label_fix", "kind": "question_stripped", "text": sentence.strip()[:160]}]
        text, fixes = turn.facts.check(sentence)
        turn.label_fixes.extend(fixes)
        text = RAW_ID.sub("", text)  # "Gulab Jamun (D0169)": ids are for tools, people read names
        events = [{"type": "label_fix", "kind": "label", "fix": f} for f in fixes]
        if text:
            # the first words of a later model round: the stream gets the same space the reply joins rounds with
            # ("...for you. The best-rated", never "for you.The best-rated")
            gap = " " if not shown and turn.stream_tail and not turn.stream_tail.isspace() else ""
            shown.append(text)
            turn.stream_tail = text[-1]
            events.append({"type": "token", "text": gap + text})
        return events

    # ------------------------------------------------------------ previews

    @staticmethod
    def _preview_state(data: dict, turn_number: int) -> dict:
        return {"confirmation_id": data["confirmation_id"], "total": data["bill"]["total"],
                "restaurant_name": data["restaurant_name"], "restaurant_id": data["restaurant_id"],
                "items": [{"dish_id": i["dish_id"], "name": i["name"], "quantity": i["quantity"],
                           "line_total": i["line_total"]} for i in data["items"]],
                "bill": dict(data["bill"]),  # the whole honest bill: the chat card shows the same lines as the cart
                "eta": data["eta"]["label"], "eta_high": data["eta"]["high_min"],
                "address": data["delivery_address"], "needs_ack": data["needs_high_value_ack"],
                "reasons": data["high_value_reasons"], "turn": turn_number, "hv_asked_turn": None}

    @staticmethod
    def _preview_text(p: dict, lang: str) -> str:
        items = ", ".join(f"{i['quantity']} x {i['name']}" for i in p["items"])
        hv = ""
        if p.get("needs_ack"):
            hv = _t(lang, f" Heads-up: {'; '.join(p['reasons'])}. I will ask once more before placing it.",
                    f" Dhyan dein: {'; '.join(p['reasons'])}. Place karne se pehle ek baar aur poochunga.")
        return _t(lang,
                  f"\n\nPreview: {items} from {p['restaurant_name']}. Total Rs {p['total']} (food Rs "
                  f"{p['bill']['subtotal']} + delivery Rs {p['bill']['delivery_fee']} + GST Rs {p['bill']['gst_total']}; "
                  f"no other fees). Delivering to {p['address']}, about {p['eta']}.{hv} Reply yes to place it, or "
                  "tell me what to change.",
                  f"\n\nPreview: {items}, {p['restaurant_name']} se. Total Rs {p['total']} (khana Rs "
                  f"{p['bill']['subtotal']} + delivery Rs {p['bill']['delivery_fee']} + GST Rs {p['bill']['gst_total']}; "
                  f"aur koi fee nahi). {p['address']} par, lagbhag {p['eta']}.{hv} Place karne ke liye haan bolein, "
                  "ya batayein kya badalna hai.")


async def suggest_swap(link: McpLink, args: dict) -> dict:
    """Swap engine: safe replacements for a cart dish. Same restaurant first; lower spice (or cheaper, or
    similar) per the goal; similar price; same category preferred; every option says why."""
    goal = args.get("goal") or "less_spicy"
    ok, cart = await link.call("view_cart", {})
    if not ok or not cart.get("items"):
        return {"options": [], "note": "The cart is empty."}
    items = cart["items"]
    want_id, want_name = (args.get("dish_id") or "").strip(), rules.normalize(args.get("dish_name") or "")
    cur = next((i for i in items if i["dish_id"] == want_id), None) or next(
        (i for i in items if want_name and all(w in rules.normalize(i["name"]) for w in want_name.split())), None)
    if cur is None:
        return {"options": [], "note": "That dish is not in the cart.", "cart": [i["name"] for i in items]}
    ok, menu = await link.call("get_menu", {"restaurant_id": cart["restaurant_id"], "safe_only": True})
    if not ok:
        return {"options": [], "note": menu.get("error", {}).get("message")}
    dishes = [dict(d, category=c["name"]) for c in menu.get("categories", []) for d in c["dishes"]]
    current = next((d for d in dishes if d["id"] == cur["dish_id"]), None)
    if current is None:
        return {"options": [], "note": "The current dish is no longer safe or available."}
    in_cart = {i["dish_id"] for i in items}
    out = []
    for d in dishes:
        if d["id"] in in_cart or not d.get("safe"):
            continue
        if goal == "less_spicy" and d["spice_level"] >= current["spice_level"]:
            continue
        if goal == "cheaper" and d["price"] >= current["price"]:
            continue
        price_gap = abs(d["price"] - current["price"]) / max(current["price"], 1)
        if goal == "similar" and price_gap > 0.3:
            continue
        score = (3 if d["category"] == current["category"] else 0) + (1 - min(price_gap, 1)) * 2 + d["rating"] * 0.5
        if goal == "less_spicy":
            score += (current["spice_level"] - d["spice_level"]) * 0.3
        reasons = ["same restaurant, so your cart stays", "safe for your diet and allergens",
                   f"spice {d['spice_level']}/5 vs {current['spice_level']}/5",
                   f"Rs {d['price']} vs Rs {current['price']}"]
        if d["category"] == current["category"]:
            reasons.append(f"same category ({d['category']})")
        out.append((score, {"dish_id": d["id"], "name": d["name"], "price": d["price"],
                            "spice_level": d["spice_level"], "category": d["category"], "rating": d["rating"],
                            "reasons": reasons}))
    out.sort(key=lambda x: -x[0])
    options = [o for _, o in out[:3]]
    note = None if options else (f"No safe {goal.replace('_', ' ')} option at {cart['restaurant_name']}. "
                                 "Offer to search other restaurants (the cart would be replaced).")
    return {"replacing": {"dish_id": current["id"], "name": current["name"], "spice_level": current["spice_level"],
                          "price": current["price"], "quantity": cur["quantity"]}, "options": options, "note": note}


def _trim(history: list[dict]) -> list[dict]:
    """Keep the last turns: at most HISTORY_LIMIT messages and window.HISTORY_TOKEN_BUDGET estimated tokens,
    starting at a user message so tool results never lose their call."""
    return window.trim_history(history)
