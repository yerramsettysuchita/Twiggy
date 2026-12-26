"""Deterministic reading of the user's message. No LLM is involved here, so these decisions
are the same every time and can be unit tested:

- explicit_yes / explicit_no: what counts as consent (the confirmation gate depends on it)
- hinglish: reply in the user's style
- extract_limits: "under 300" (final total) and "in 30 minutes" (ETA) become hard limits
- has_food_signal: is there anything to choose by (dish, cuisine, mood, meal, diet)?
- is_edit: "make it two", "remove the naan", "swap the paneer" (needs a cart)
- restaurant_mention: "from Spice House 7" (must exist, exactly once)
- resolve_option: "1", "option 2", "the second one" or the option's own words

Vocabulary comes from the committed dataset files (static data, not services).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from ..config import DATA_DIR

DATASET = DATA_DIR / "twiggy_genie_v1"

_YES_HEAD = (r"(yes|yess|yeah|yep|yup|y|haan|han|haa|ha|haanji|haan ji|ji haan|confirm|confirmed|place it|"
             r"place the order|place my order|go ahead|kar do|order kar do|book it|do it)")
_YES_TAIL = r"(please|pls|plz|ji|bhai|sir|now|ok|okay|sure|go ahead|place it|place the order|confirm|kar do|do it|thanks)"
YES_RE = re.compile(rf"^{_YES_HEAD}(\s+{_YES_TAIL})*$")
NO_RE = re.compile(r"^(no|nope|nah|nahi|nahin|na|cancel|don'?t|dont|stop|not now|mat karo|rehne do)\b")

_HINGLISH = {"mujhe", "kuch", "chahiye", "karo", "haan", "nahi", "nahin", "bhai", "yaar", "accha", "acha",
             "thoda", "zyada", "wala", "wali", "khana", "dena", "bhook", "bhukh", "aaj", "abhi", "aur",
             "jaldi", "mast", "bas", "kya", "theek", "thik", "kar", "hai", "mein", "chahie", "dedo", "de",
             "do", "ke", "ka", "ki", "ko", "se", "tak", "andar", "kam", "sasta", "teekha", "meetha"}
_HINGLISH_STRONG = {"mujhe", "kuch", "chahiye", "chahie", "karo", "nahi", "nahin", "yaar", "accha", "acha", "thoda",
                    "zyada", "wala", "wali", "khana", "dena", "bhook", "bhukh", "jaldi", "theek", "thik", "dedo",
                    "teekha", "meetha", "sasta", "andar", "haan"}

_MOODS = {"spicy", "light", "healthy", "protein", "comfort", "sweet", "dessert", "desserts", "snack", "snacks",
          "lunch", "dinner", "breakfast", "brunch", "meal", "tiffin", "street", "veg", "vegetarian", "vegan",
          "jain", "nonveg", "non-veg", "eggetarian", "chicken", "mutton", "fish", "prawn", "prawns", "egg",
          "paneer", "biryani", "biryanis", "curry", "rice", "roti", "naan", "thali", "chinese", "indian",
          "south", "north", "noodles", "dosa", "idli", "chaat", "teekha", "meetha", "usual", "again",
          "reorder", "cheap", "cheapest", "filling", "salad", "soup", "rolls", "roll", "sweets", "mithai",
          "coastal", "seafood", "kebab", "tikka", "dal", "khichdi", "paratha", "gluten", "dairy", "soy"}
_EDIT_RE = re.compile(r"^(make it|make that|make them|make the|one more|another one|add one more|double|"
                      r"remove|delete|drop|swap|replace|change|instead|aur ek|ek aur|do kar do|teen kar do)\b")
_HISTORY_RE = re.compile(r"\b(my usual|the usual|your usual|same as (last|yesterday)|last (monday|tuesday|"
                         r"wednesday|thursday|friday|saturday|sunday|time|order)|order again|reorder|wahi)\b")
_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ek": 1, "do": 2, "teen": 3}


def normalize(text: str) -> str:
    t = (text or "").lower().replace("’", "'")
    t = re.sub(r"[^\w\s'₹-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def explicit_yes(text: str) -> bool:
    return bool(YES_RE.match(normalize(text)))


def explicit_no(text: str) -> bool:
    return bool(NO_RE.match(normalize(text)))


_BARE_NO_RE = re.compile(r"^(no|nope|nah|nahi|nahin|na|not now|mat karo|rehne do|dont|don't|leave it)"
                         r"( (thanks|thank you|please|ji|yaar|bhai|for now))*$")


def bare_no(text: str) -> bool:
    """The whole message is a no ("no", "no thanks", "rehne do"): nothing else to act on."""
    return bool(_BARE_NO_RE.match(normalize(text)))


# Mood words -> the mood service's keys (services/mood.py), checked in this order. Only a request that names no
# dish, cuisine or restaurant and adds no rule of its own is routed there (see mood_request).
_MOOD_WORDS = (
    ("late", re.compile(r"\blate[- ]night\b|\bmidnight\b")),
    ("hurry", re.compile(r"\b(in a hurry|hurry|asap|jaldi|quickest|fastest)\b|\bsomething quick\b"
                         r"|\bquick (bite|meal|lunch|dinner|food)\b")),
    ("protein", re.compile(r"\b(high protein|protein|post workout|post-workout)\b")),
    ("light", re.compile(r"\b(light|halka|halki)\b(?! (on|spice|spicy))")),
    ("comfort", re.compile(r"\bcomfort( food)?\b|\b(cosy|cozy)\b|\bghar (ka|jaisa) khana\b")),
    ("budget", re.compile(r"\b(cheap|cheapest|sasta|sasti|budget friendly|easy on the wallet|best value|"
                          r"value for money)\b")),
)
# words that add a rule the profile does not already enforce: allergies, "no X", spice, a diet
_OWN_RULE_RE = re.compile(r"\b(no|without|allergic|allergy|free|dairy|milk|gluten|soy|peanuts?|nuts?|eggs?|shellfish|"
                          r"fish|prawns?|crab|paneer|cheese|ghee|spicy|teekha|teekhi|mild|vegan)\b")
_DIET_WORDS = {"veg": "veg", "vegetarian": "veg", "jain": "jain", "eggetarian": "eggetarian",
               "nonveg": "nonveg", "non-veg": "nonveg"}


def mood_in_text(text: str) -> str | None:
    t = normalize(text)
    return next((key for key, rx in _MOOD_WORDS if rx.search(t)), None)


def mood_request(text: str, diet: str) -> str | None:
    """The mood to route to the mood service, or None. Routed only when the mood is the whole ask: no dish,
    cuisine, restaurant, edit, history or saved list, and no extra rule (an allergy, a spice level, a diet other
    than the profile's own), so the service's profile-based safety covers everything the user said."""
    mood = mood_in_text(text)
    if not mood or dish_in_text(text) or cuisine_in_text(text) or restaurant_mention(text):
        return None
    if is_edit(text) or is_history_request(text) or is_eatlist_request(text) or explicit_no(text):
        return None
    t = normalize(text)
    if _OWN_RULE_RE.search(t):
        return None
    if any(_DIET_WORDS[w] != diet for w in t.split() if w in _DIET_WORDS):
        return None
    return mood


def hinglish(text: str) -> bool:
    words = set(normalize(text).split())
    return bool(words & _HINGLISH_STRONG) or len(words & _HINGLISH) >= 3


_PRICE_RE = re.compile(
    r"(?:under|below|within|less than|upto|up to|max(?:imum)?|budget(?: of)?|not more than|no more than)\s*"
    r"(?:rs\.?|inr|₹)?\s*(\d{2,5})(?!\s*(?:min|mins|minute|minutes)\b)"
    r"|(?:rs\.?|₹)?\s*(\d{2,5})\s*(?:rs|rupees)?\s*(?:ke andar|se kam|tak)\b")
_ETA_RE = re.compile(r"(?:in|within|under|less than)\s*(\d{1,3})\s*(?:min|mins|minute|minutes)\b"
                     r"|(\d{1,3})\s*(?:min|mins|minute|minutes)\s*(?:mein|me|ke andar)\b")


def extract_limits(text: str) -> dict:
    t = normalize(text)
    out: dict = {}
    m = _PRICE_RE.search(t)
    if m:
        out["max_total"] = int(m.group(1) or m.group(2))
    m = _ETA_RE.search(t)
    if m:
        out["max_eta"] = int(m.group(1) or m.group(2))
    return out


_CLEAR_LIMITS_RE = re.compile(r"\b(no limit|any price|any budget|price (doesn'?t|does not) matter|budget (doesn'?t|"
                              r"does not) matter|forget the (limit|budget)|koi limit nahi|kitna bhi|no budget)\b")


def clears_limits(text: str) -> bool:
    """Only the user's explicit words lift a limit they set ("any price is fine")."""
    return bool(_CLEAR_LIMITS_RE.search(normalize(text)))


def merge_limits(current: dict | None, text: str) -> dict:
    """Limits are sticky for the conversation: a new number replaces the old one for that key, nothing is
    dropped silently ("your best suggestion please" after "under 150" still means under 150)."""
    if clears_limits(text):
        return extract_limits(text)
    return {**(current or {}), **extract_limits(text)}


@lru_cache
def _vocab() -> tuple[frozenset, frozenset, tuple]:
    dishes = json.loads((DATASET / "dishes.json").read_text(encoding="utf-8"))
    restaurants = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    dish_words = {w for d in dishes for w in normalize(re.sub(r"\(.*?\)", "", d["name"])).split() if len(w) > 2}
    cuisine_words = {w for r in restaurants for w in normalize(r["cuisine"]).split() if len(w) > 2}
    stems = tuple(sorted({normalize(re.sub(r"\s*\d+$", "", r["name"])) for r in restaurants}, key=len, reverse=True))
    return frozenset(dish_words), frozenset(cuisine_words), stems


_GENERIC = {"something", "anything", "nice", "good", "tasty", "order", "food", "get", "want", "some", "please",
            "dish", "meal"}


def has_food_signal(text: str) -> bool:
    words = set(normalize(text).split())
    dish_words, cuisine_words, _ = _vocab()
    signal = (words & (dish_words | cuisine_words | _MOODS)) - _GENERIC
    if re.search(r"\br\d{3}\b", normalize(text)):  # a restaurant id ("the menu at R007") is concrete
        return True
    return bool(signal) or bool(extract_limits(text).get("max_total") and words & {"dessert", "meal"})


def is_edit(text: str) -> bool:
    return bool(_EDIT_RE.match(normalize(text)))


def is_history_request(text: str) -> bool:
    return bool(_HISTORY_RE.search(normalize(text)))


# B7 eatlists: "save this as Monday light lunch", "order my saved list", "my eatlists"
_EATLIST_SAVE_RE = re.compile(r"\b(save|store|keep) (this|it|the cart|my cart|cart|the order|this order)\b.*?\b(as|under|called|named)\b (.+)$", re.I)
_EATLIST_RE = re.compile(r"\b(eat ?lists?|saved (lists?|carts?|orders?)|my lists?)\b")


def eatlist_save_name(text: str) -> str | None:
    """The name in "save this as Monday light lunch" (None when the message is not a save)."""
    m = _EATLIST_SAVE_RE.search(re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip())
    if not m:
        return None
    name = m.group(4)
    quoted = re.match(r"[\"'“‘](.+?)[\"'”’]", name)  # 'save it as "Friday treat" please' -> Friday treat
    name = quoted.group(1) if quoted else re.sub(r"\s+please$", "", name, flags=re.I)
    return name.strip(" .!?\"'")[:60] or None


def is_eatlist_request(text: str) -> bool:
    return eatlist_save_name(text) is not None or bool(_EATLIST_RE.search(normalize(text)))


def wants_cancel(text: str) -> bool:
    return bool(re.search(r"\b(cancel|band karo|nahi chahiye ab|stop the order)\b", normalize(text)))


def quantity_word(text: str) -> int | None:
    t = normalize(text)
    m = re.search(r"\b(\d{1,2})\b", t)
    if m:
        return int(m.group(1))
    for w, n in _WORDNUM.items():
        if re.search(rf"\b{w}\b", t):
            return n
    return None


def restaurant_mention(text: str) -> dict | None:
    """'order from Spice House 7' -> {"stem": "spice house", "number": 7, "label": "Spice House 7"}.
    A stem counts only with a number after it or 'from'/'at' before it (dish words like 'dosa' alone
    are not restaurant names)."""
    t = normalize(text)
    for stem in _vocab()[2]:
        m = re.search(rf"(?:\b(from|at|se)\s+)?\b{re.escape(stem)}\b(?:\s+(\d{{1,3}}))?", t)
        if m and (m.group(1) or m.group(2)):
            number = int(m.group(2)) if m.group(2) else None
            label = stem.title() + (f" {number}" if number is not None else "")
            return {"stem": stem, "number": number, "label": label}
    return None


@lru_cache
def _names() -> tuple[dict, tuple]:
    """Public catalogue facts used to read a request: restaurant name -> city, and base dish names."""
    dishes = json.loads((DATASET / "dishes.json").read_text(encoding="utf-8"))
    restaurants = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    cities = {normalize(r["name"]): r["city"] for r in restaurants}
    bases = {normalize(re.sub(r"\s*\((?:Regular|Large|Combo|Special)\)\s*$", "", d["name"])) for d in dishes}
    return cities, tuple(sorted(bases, key=len, reverse=True))


@lru_cache
def _cuisines() -> dict[str, str]:
    restaurants = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    out = {}
    for c in {r["cuisine"] for r in restaurants}:
        out[normalize(c)] = c
        if c.endswith("s"):
            out[normalize(c[:-1])] = c  # "dessert" -> Desserts
    return out


def cuisine_in_text(text: str) -> str | None:
    """A catalogue cuisine named in the text ("chinese food" -> Chinese, "a dessert" -> Desserts)."""
    t = normalize(text)
    return next((c for k, c in sorted(_cuisines().items(), key=lambda kv: -len(kv[0]))
                 if re.search(rf"\b{re.escape(k)}\b", t)), None)


def restaurant_city(label: str) -> str | None:
    """The city of a restaurant named exactly like this, anywhere in the catalogue ("Chaat Hub 1" -> Bengaluru)."""
    return _names()[0].get(normalize(label))


def dish_in_text(text: str) -> str | None:
    """The dish a request names: the longest catalogue base dish in it ("mysore masala dosa from X"), else a 2 or
    3 word phrase that sits inside one ("chicken biryani" -> part of Hyderabadi Chicken Biryani). Plurals folded."""
    words = [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in normalize(text).split()]
    t = " ".join(words)
    bases = _names()[1]
    full = next((b for b in bases if re.search(rf"\b{re.escape(b)}\b", t)), None)
    if full:
        return full
    for n in (3, 2):
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i:i + n])
            if any(re.search(rf"\b{re.escape(phrase)}\b", b) for b in bases):
                return phrase
    return None


_ORDINALS = {"first": 0, "1st": 0, "pehla": 0, "pehle": 0, "second": 1, "2nd": 1, "doosra": 1, "dusra": 1,
             "third": 2, "3rd": 2, "teesra": 2, "fourth": 3, "4th": 3}


def resolve_option(text: str, options: list[str]) -> int | None:
    t = normalize(text)
    m = re.fullmatch(r"(?:option\s*|number\s*|no\s*)?(\d)(?:\s*(?:please|pls|ji))?", t)
    if m and 1 <= int(m.group(1)) <= len(options):
        return int(m.group(1)) - 1
    for word, idx in _ORDINALS.items():
        if re.search(rf"\b{word}\b", t) and idx < len(options):
            return idx
    for i, opt in enumerate(options):
        o = normalize(opt)
        if t and (t in o or o in t) and len(t) >= 3:
            return i
    return None
