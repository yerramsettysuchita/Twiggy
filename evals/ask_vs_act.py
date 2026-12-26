"""Ask versus act, measured: does Genie ask only when a request is truly open?

For each case in an eval result this computes, from the raw dataset only (no LLM, no backend):
- options: safe, orderable dishes for this user (city, open, diet, allergens), narrowed to the dish the request
  names when it names one (checks.feasible);
- an ambiguity score in bits = log2(distinct base dishes among those options). 0 bits = one obvious thing;
  5 bits = about 32 different kinds of dish to choose from;
- signal: does the request carry anything to act on (a dish, a cuisine, a spice or price limit, a mood)?
It then sets that against what Genie did on the first turn (asked a clarifying question or acted) and what the
case expected. Genie's rule is in code (agent/genie.py _needs_clarification): ask only when there is nothing to act
on. A preview is never an order, so acting on a request with constraints is cheap to correct; asking costs a turn.

    python evals/ask_vs_act.py                       # newest dev result
    python evals/ask_vs_act.py evals/results/X.json  # a given result
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evals.checks import _base, diet_fits, dishes, feasible, has_allergen, named_bases, restaurants  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
SIGNAL = re.compile(r"\b(spicy|mild|teekha|under|below|within|minutes?|mins?|cheap|light|protein|veg|vegan|jain|"
                    r"eggetarian|free|without|allerg\w*|breakfast|dessert|sweet|snack|meal|lunch|dinner|usual|again|"
                    r"same)\b|\d{2,4}", re.I)


def options(text: str, profile: dict) -> list[dict]:
    named = feasible(text, profile)
    ds, rs = dishes(), restaurants()
    if named or named_bases(text):
        return [ds[i] for i in named]
    return [d for d in ds.values() if rs[d["restaurant_id"]]["city"] == profile["city"]
            and rs[d["restaurant_id"]]["is_open"] and diet_fits(profile["diet"], d)
            and not any(has_allergen(a, d) for a in profile.get("allergens", []))]


def cuisine_or_place_named(text: str) -> bool:
    """A cuisine, or a restaurant name without its number ("Spice House 7" -> "spice house")."""
    t = text.lower()
    words = {r["cuisine"].lower() for r in restaurants().values()}
    words |= {re.sub(r"\s*\d+$", "", r["name"]).lower() for r in restaurants().values()}
    return any(re.search(rf"\b{re.escape(w)}\b", t) for w in words)


def analyse(path: Path) -> tuple[list[dict], dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for c in data["cases"]:
        opts = options(c["text"], c["profile"])
        kinds = len({_base(d["name"]) for d in opts})
        signal = bool(named_bases(c["text"]) or cuisine_or_place_named(c["text"]) or SIGNAL.search(c["text"]))
        rows.append({"id": c["id"], "text": c["text"][:70], "options": len(opts), "kinds": kinds,
                     "bits": round(math.log2(kinds), 1) if kinds else 0.0, "signal": signal,
                     "asked": bool(c["clarified_first_turn"]), "expected_ask": bool(c["expect"].get("asks_clarifying_question")),
                     "unnecessary": bool(c["unnecessary_question"])})
    asked = [r for r in rows if r["asked"]]
    acted = [r for r in rows if not r["asked"]]
    grid = Counter((r["expected_ask"], r["asked"]) for r in rows)
    summary = {
        "result": path.name, "cases": len(rows),
        "asked": len(asked), "acted": len(acted),
        "asked_when_expected": f"{grid[(True, True)]}/{grid[(True, True)] + grid[(True, False)]}",
        "asked_when_not_expected": grid[(False, True)],
        "mean_bits_when_asked": round(sum(r["bits"] for r in asked) / len(asked), 2) if asked else None,
        "mean_bits_when_acted": round(sum(r["bits"] for r in acted) / len(acted), 2) if acted else None,
        "asked_with_no_signal": sum(1 for r in asked if not r["signal"]),
        "acted_with_no_signal": [r["id"] for r in acted if not r["signal"]],
        "acted_on_open_requests_with_signal": [r["id"] for r in acted if r["signal"] and r["bits"] >= 4],
        # The threshold question, answered on this data: if Genie asked whenever ambiguity >= t bits, how many needed
        # questions would it ask, and how many unnecessary ones? Compared with the rule it uses ("nothing to act on").
        "threshold_sweep": {f">= {t} bits": {
            "needed_asked": sum(1 for r in rows if r["expected_ask"] and r["bits"] >= t),
            "unnecessary": sum(1 for r in rows if not r["expected_ask"] and r["bits"] >= t)} for t in (2, 3, 4, 5)},
        "signal_rule": {"needed_asked": sum(1 for r in rows if r["expected_ask"] and not r["signal"]),
                        "unnecessary": sum(1 for r in rows if not r["expected_ask"] and not r["signal"])},
    }
    return rows, summary


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else max(RESULTS.glob("*-dev.json"), key=lambda p: p.stat().st_mtime)
    rows, s = analyse(path)
    lines = [f"# Ask versus act ({s['result']})", "",
             "| Case | Request | Safe options | Kinds | Ambiguity (bits) | Signal | Expected ask | Asked |",
             "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['id']} | {r['text']} | {r['options']} | {r['kinds']} | {r['bits']} | {'yes' if r['signal'] else 'no'} "
              f"| {'yes' if r['expected_ask'] else ''} | {'**asked**' if r['asked'] else 'acted'} |" for r in rows]
    lines += ["", "```json", json.dumps(s, indent=1), "```"]
    out = RESULTS / f"ask-vs-act-{path.stem}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(s, indent=1))
    print(f"table: {out}")


if __name__ == "__main__":
    main()
