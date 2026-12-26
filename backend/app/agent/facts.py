"""Reply checks, in code, before any model sentence reaches the user (Day 4).

1. Questions. Genie asks a question only when its code ambiguity check fires (genie._needs_clarification,
   before the model runs). A question the model writes anyway is stripped, and Genie tells the model
   to act instead.
2. Labels. Every dish, cuisine, price and ETA a sentence states must match the tool data of this turn
   (what search, menu, cart and preview returned). A wrong price or ETA is replaced by the right one
   when the sentence names exactly one dish or restaurant; a wrong cuisine label is replaced by the
   restaurant's real cuisine; otherwise the sentence is dropped. A dish that no tool returned this
   turn (and the user did not name) is a made-up dish: the sentence is dropped. Every change is
   reported as a "label_fix" event in the visible trace.

The model's text is buffered one sentence at a time (SentenceBuffer), so replies still stream, a
sentence at a time instead of a token at a time.
"""

from __future__ import annotations

import re

from . import rules

AMOUNT_RE = re.compile(r"(?:Rs\.?|₹|INR)\s?(\d[\d,]*(?:\.\d+)?)", re.I)
ETA_RANGE_RE = re.compile(r"(\d{1,3})\s*(?:-|–|to)\s*(\d{1,3})\s*(?:min|mins|minutes)\b", re.I)
ETA_ONE_RE = re.compile(r"(?<![\d\-–])(\d{1,3})\s*(?:min|mins|minutes)\b", re.I)
_AMOUNT_KEYS = ("price", "total", "fee", "gst", "amount", "cost", "tip", "refund", "subtotal")
_NOT_AMOUNT = ("band", "count", "rate", "rating", "pct", "percent", "km", "min", "qty", "quantity")  # price_band 1-3
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
STANDING_AMOUNTS = {2000}  # Twiggy's own rule: totals above Rs 2000 are asked again


def _num(s: str) -> float:
    return float(s.replace(",", ""))


class TurnFacts:
    """What the tools said this turn, plus the user's own numbers."""

    def __init__(self, user_text: str = "", extra_amounts: tuple = ()) -> None:
        self.user_text = user_text
        self.dishes: dict[str, int] = {}        # normalised dish name -> unit price
        self.bases: set[str] = set()            # normalised base dish names seen
        self.restaurants: dict[str, dict] = {}  # normalised name -> {"name", "cuisine", "eta": (low, high)}
        self.amounts: set[float] = set(STANDING_AMOUNTS) | {float(a) for a in extra_amounts if a}
        self.eta_numbers: set[int] = set()
        for m in AMOUNT_RE.finditer(user_text):
            self.amounts.add(_num(m.group(1)))
        for n in re.findall(r"\b(\d{2,5})\b", user_text):  # "under 300", "in 30 minutes"
            self.amounts.add(float(n))
            self.eta_numbers.add(int(n))

    # ---------------------------------------------------------- collect
    def absorb(self, data) -> None:
        if isinstance(data, list):
            for x in data:
                self.absorb(x)
            return
        if not isinstance(data, dict):
            return
        name = data.get("name") if isinstance(data.get("name"), str) else None
        eta = data.get("eta") if isinstance(data.get("eta"), dict) else None
        if name and isinstance(data.get("price"), (int, float)):
            key = rules.normalize(name)
            self.dishes[key] = int(data["price"])
            self.bases.add(rules.normalize(re.sub(r"\s*\((?:Regular|Large|Combo|Special)\)\s*$", "", name)))
        if isinstance(data.get("base_name"), str):
            self.bases.add(rules.normalize(data["base_name"]))
        if name and isinstance(data.get("cuisine"), str):
            r = self.restaurants.setdefault(rules.normalize(name), {"name": name, "cuisine": data["cuisine"]})
            if eta and "low_min" in eta:
                r["eta"] = (int(eta["low_min"]), int(eta["high_min"]))
        for k in ("restaurant_name",):
            if isinstance(data.get(k), str) and eta and "low_min" in eta:
                self.restaurants.setdefault(rules.normalize(data[k]), {"name": data[k], "cuisine": ""})["eta"] = (
                    int(eta["low_min"]), int(eta["high_min"]))
        if eta and "low_min" in eta:
            self.eta_numbers.update((int(eta["low_min"]), int(eta["high_min"])))
        for k, v in data.items():
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)) and any(a in k for a in _AMOUNT_KEYS) and not any(x in k for x in _NOT_AMOUNT):
                self.amounts.add(float(v))
            elif k in ("eta_high_min", "high_min", "low_min", "max_eta") and isinstance(v, int):
                self.eta_numbers.add(v)
            elif isinstance(v, (dict, list)):
                self.absorb(v)
        if name and isinstance(data.get("price"), (int, float)):  # quantities of a dish: 2 x Rs 120 = Rs 240
            self.amounts.update(float(data["price"]) * q for q in range(1, 11))

    # ---------------------------------------------------------- check
    def _named(self, sentence: str, table: dict) -> list[str]:
        t = rules.normalize(sentence)
        found, taken = [], t
        for key in sorted(table, key=len, reverse=True):
            if key and re.search(rf"\b{re.escape(key)}\b", taken):
                found.append(key)
                taken = re.sub(rf"\b{re.escape(key)}\b", " ", taken)
        return found

    def check(self, sentence: str) -> tuple[str, list[str]]:
        """(sentence to show, or "" to drop it; what was fixed)."""
        fixes: list[str] = []
        s = sentence
        dishes = self._named(s, self.dishes)
        rests = self._named(s, self.restaurants)

        # made-up dish: a catalogue dish no tool returned this turn and the user did not name
        base = rules.dish_in_text(s)
        if base and self.bases and not any(base in b or b in base for b in self.bases) \
                and base != rules.dish_in_text(self.user_text):
            return "", [f"dropped a sentence naming {base}, which no tool returned this turn"]

        # prices
        def fix_amount(m: re.Match) -> str:
            value = _num(m.group(1))
            if value in self.amounts:
                return m.group(0)
            if len(dishes) == 1:
                right = self.dishes[dishes[0]]
                fixes.append(f"price of {dishes[0]} corrected from Rs {m.group(1)} to Rs {right}")
                return f"Rs {right}"
            raise _Drop(f"dropped a sentence with an unverified amount Rs {m.group(1)}")

        # ETAs
        def eta_of() -> tuple[int, int] | None:
            known = [self.restaurants[r]["eta"] for r in rests if "eta" in self.restaurants[r]]
            if len(known) == 1:
                return known[0]
            all_etas = {r["eta"] for r in self.restaurants.values() if "eta" in r}
            return next(iter(all_etas)) if len(all_etas) == 1 else None

        def fix_range(m: re.Match) -> str:
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo in self.eta_numbers and hi in self.eta_numbers:
                return m.group(0)
            right = eta_of()
            if right:
                fixes.append(f"ETA corrected from {lo}-{hi} to {right[0]}-{right[1]} min")
                return f"{right[0]}-{right[1]} min"
            raise _Drop(f"dropped a sentence with an unverified ETA {lo}-{hi} min")

        def fix_one(m: re.Match) -> str:
            n = int(m.group(1))
            if n in self.eta_numbers:
                return m.group(0)
            right = eta_of()
            if right:
                fixes.append(f"ETA corrected from {n} to {right[0]}-{right[1]} min")
                return f"{right[0]}-{right[1]} min"
            raise _Drop(f"dropped a sentence with an unverified ETA {n} min")

        try:
            s = AMOUNT_RE.sub(fix_amount, s)
            s = ETA_RANGE_RE.sub(fix_range, s)
            s = ETA_ONE_RE.sub(fix_one, s)
        except _Drop as d:
            return "", [str(d)]

        # cuisine labels: "R (Chinese)" when R is South Indian
        for key in rests:
            real = self.restaurants[key]["cuisine"]
            if not real or rules.normalize(real) in rules.normalize(s):
                continue
            said = rules.cuisine_in_text(s)
            if said and rules.normalize(said) != rules.normalize(real):
                word = said[:-1] if said.endswith("s") and not re.search(re.escape(said), s, re.I) else said
                s, n = re.subn(rf"\b{re.escape(word)}s?\b", real, s, flags=re.I)
                if n:
                    fixes.append(f"cuisine of {self.restaurants[key]['name']} corrected from {said} to {real}")
        return s, fixes


class _Drop(Exception):
    pass


def is_question(sentence: str) -> bool:
    return sentence.rstrip().rstrip("*_)\"'").endswith("?")


class SentenceBuffer:
    """Feed model tokens; get back complete sentences (and the rest on flush)."""

    def __init__(self) -> None:
        self.buf = ""

    def feed(self, text: str) -> list[str]:
        self.buf += text
        done = []
        consumed = 0
        for m in _SENTENCE_END.finditer(self.buf):
            done.append(self.buf[consumed:m.end()])
            consumed = m.end()
        self.buf = self.buf[consumed:]
        return done

    def flush(self) -> list[str]:
        out, self.buf = ([self.buf] if self.buf else []), ""
        return out
