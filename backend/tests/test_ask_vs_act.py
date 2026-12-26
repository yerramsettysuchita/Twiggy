"""The ask-versus-act measurement (evals/ask_vs_act.py) on a small synthetic result: no LLM, dataset only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evals import ask_vs_act  # noqa: E402

BLR_VEG = {"diet": "veg", "allergens": [], "city": "Bengaluru"}


def _case(cid, text, asked, expect_ask=False):
    return {"id": cid, "text": text, "profile": BLR_VEG, "clarified_first_turn": asked, "unnecessary_question": False,
            "expect": {"asks_clarifying_question": True} if expect_ask else {}}


def test_vague_requests_are_open_and_named_dishes_are_narrow(tmp_path):
    result = tmp_path / "x-dev.json"
    result.write_text(json.dumps({"cases": [
        _case("A", "I'm hungry", asked=True, expect_ask=True),
        _case("B", "masala dosa please", asked=False),
        _case("C", "jain food, gluten free", asked=False),
    ]}), encoding="utf-8")
    rows, s = ask_vs_act.analyse(result)
    by = {r["id"]: r for r in rows}
    assert not by["A"]["signal"] and by["A"]["bits"] >= 4      # anything at all in the city: many kinds of dish
    assert by["B"]["signal"] and by["B"]["kinds"] == 1 and by["B"]["bits"] == 0.0  # one named dish: 0 bits
    assert by["C"]["signal"]                                    # a diet and an allergen are things to act on
    assert s["asked_when_expected"] == "1/1" and s["asked_when_not_expected"] == 0
    assert s["acted_with_no_signal"] == []
