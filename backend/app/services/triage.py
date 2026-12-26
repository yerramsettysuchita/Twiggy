"""Feedback triage: problem reports and rating comments, sorted into what went wrong and what is owed.

Real feedback text only (OrderIssue.note, Order.rating_comment); nothing is invented. Deterministic word rules in
English and Hinglish, no model, so the same words always give the same result and the rules can be read aloud.

Order of checks = priority. An allergy concern beats everything else, whatever box the user ticked: a report that
says "I got a rash" under "Quality" is still an allergy concern, flagged first, with the whole order owed back.
Replies promise nothing Twiggy does not do (there is no support desk): they say what is recorded and where.

Refund rules (in code, stated in every result):
  allergy_concern      the whole order total; the dish is flagged for review
  missing_item / wrong_item   the line total of the dish named in the note (or the only dish in the order);
                              if the dish cannot be told, nothing is owed until a report names it
  late / cold          the delivery fee
  quality / unclear    nothing automatic; logged for the restaurant
Text from users is untrusted: it only selects a category, it never sets an amount or an instruction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import Order


def _rx(*words: str) -> re.Pattern:
    return re.compile(r"\b(" + "|".join(words) + r")", re.IGNORECASE)


# category -> word pattern, checked in this order (first match wins, allergy first)
RULES: list[tuple[str, re.Pattern]] = [
    ("allergy_concern", _rx(r"allerg\w*", "reaction", "rash", r"itch\w*", r"hives?", r"swell\w*", "swollen",
                            r"breath\w*", "anaphyla", r"vomit\w*", "throw(?:ing)? up", "epipen", "khujli", "kharish",
                            "sujan", "saans", "ulti", r"contained (?:nuts?|peanuts?|dairy|milk|egg|gluten|shellfish|fish)",
                            r"had (?:nuts?|peanuts?|dairy|egg|prawns?|fish) in")),
    ("missing_item", _rx("missing", "not in the bag", "didn'?t (?:get|receive|come)", "did not (?:get|receive|come)",
                         "never (?:got|came|arrived)", "forgot", "left out", "only got", "nahi mila", "nahi aaya",
                         "nahi aayi", "gayab", "kam tha", "kam thi")),
    ("wrong_item", _rx("wrong", "not what i ordered", "different (?:dish|item|order)", "instead of", "someone else'?s",
                       "galat", "dusra", "doosra", "badal")),
    ("cold", _rx("cold", "not hot", "lukewarm", r"thand[aie]", "garam nahi", "soggy")),
    ("late", _rx("late", "delay\\w*", "took (?:forever|ages|too long)", "hours?", "der se", "bahut der", "der ho")),
]
PRIORITY = {"allergy_concern": 1, "missing_item": 2, "wrong_item": 2, "late": 3, "cold": 3, "quality": 4, "unclear": 4}
LABEL = {"allergy_concern": "Allergy concern", "missing_item": "Missing item", "wrong_item": "Wrong item",
         "late": "Late", "cold": "Arrived cold", "quality": "Quality", "unclear": "Feedback"}


@dataclass
class Triage:
    category: str
    priority: int
    label: str
    signals: list[str] = field(default_factory=list)  # the words that decided it (shown, so a person can check)
    refund_inr: int | None = None                       # None = nothing automatic, or a person must confirm first
    rule: str = ""
    next_step: str = ""


def classify(text: str, chosen: str | None = None) -> tuple[str, list[str]]:
    """The category and the matched words. Words beat the ticked box, except that a box is kept when the words
    say nothing; an allergy word always wins."""
    t = text or ""
    for cat, rx in RULES:
        hits = [m.group(0).lower() for m in rx.finditer(t)]
        if hits:
            return cat, sorted(set(hits))
    if chosen in ("missing_item", "wrong_item", "late"):
        return chosen, []
    return ("quality" if chosen == "quality" else "unclear"), []


def _named_line(order: Order, text: str):
    t = (text or "").lower()
    named = [i for i in order.items if any(w in t for w in _words(i.name))]
    if len(named) == 1:
        return named[0]
    return order.items[0] if len(order.items) == 1 else None


def _words(name: str) -> list[str]:
    """Distinctive words of a dish name ("Paneer Butter Masala (Large)" -> paneer, butter, masala)."""
    base = re.sub(r"\s*\(.*?\)\s*$", "", name).lower()
    return [w for w in re.findall(r"[a-z]+", base) if len(w) > 3]


def _without_dish_names(order: Order, text: str) -> str:
    """'The cold coffee was great' must not read as 'cold': the order's own dish names are taken out first."""
    t = text or ""
    for i in order.items:
        base = re.sub(r"\s*\(.*?\)\s*$", "", i.name)
        t = re.sub(re.escape(base), " ", t, flags=re.IGNORECASE)
    return t


def triage(order: Order, text: str, chosen: str | None = None) -> Triage:
    cat, signals = classify(_without_dish_names(order, text), chosen)
    tr = Triage(cat, PRIORITY[cat], LABEL[cat], signals)
    if cat == "allergy_concern":
        tr.refund_inr, tr.rule = order.total, "allergy concern: the whole order"
        tr.next_step = ("Flagged first, and the dish is marked for review. If you have trouble breathing or any "
                        "swelling, get medical help now.")
    elif cat in ("missing_item", "wrong_item"):
        line = _named_line(order, text)
        if line is not None:
            tr.refund_inr = line.unit_price * line.quantity
            tr.rule = f"{LABEL[cat].lower()}: the line total of {line.name} ({line.quantity} x Rs {line.unit_price})"
            tr.next_step = ""
        else:
            tr.rule = f"{LABEL[cat].lower()}: the line total of the dish, once a report names it"
            tr.next_step = "Send another report that names the dish."
    elif cat in ("late", "cold"):
        fee = int(round(order.delivery_fee or 0))
        tr.refund_inr, tr.rule = fee, f"{LABEL[cat].lower()}: the delivery fee"
        tr.next_step = ""
    else:
        tr.rule = "no automatic refund"
        tr.next_step = "Noted for the restaurant. Thank you for telling us."
    return tr


def message(tr: Triage) -> str:
    owed = f" Owed back by our rule: Rs {tr.refund_inr} ({tr.rule})." if tr.refund_inr else f" ({tr.rule.capitalize()}.)"
    return (f"Logged as: {tr.label}.{owed} {tr.next_step} It is saved on your order and in your activity log."
            .replace("  ", " "))


def rating_triage(order: Order) -> Triage | None:
    """A rating comment is feedback, not always a complaint: it is triaged only when a rating is low (3 or less),
    or when it mentions an allergy concern (always, whatever the stars)."""
    text = order.rating_comment or ""
    if not text.strip():
        return None
    tr = triage(order, text)
    low = min(order.food_rating or 5, order.rider_rating or 5) <= 3
    if tr.category == "allergy_concern" or (low and tr.category != "unclear"):
        return tr
    return None


def status(tr: Triage) -> str:
    if tr.category == "allergy_concern":
        return "allergy_flagged"
    return "refund_due" if tr.refund_inr else "received"
