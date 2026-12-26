"""The eval suite in CI: every official intent and trap, end to end through Genie and MCP, with the
deterministic mock brain (no keys, no cost). Real-model numbers come from `evals/run_evals.py --llm real`."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.agent.llm import MockLLM
from app.agent.mock_brain import rule_brain

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evals import checks  # noqa: E402
from evals.cases import all_cases, official  # noqa: E402
from evals.run_evals import run_suite  # noqa: E402


def test_all_forty_official_intents_are_loaded_untouched():
    cases = official()
    assert len(cases) == 40 and cases[0]["id"] == "I01" and len(all_cases()) >= 50


@pytest.fixture
def mock_genie(app):
    old = app.state.genie_llm
    app.state.genie_llm = MockLLM(rule_brain)
    yield
    app.state.genie_llm = old


def test_mock_eval_suite_has_no_violations(client, mock_genie):
    summary, rows = run_suite(client, all_cases(), "mock", progress=lambda _: None)
    failed = {r["id"]: [c for c in r["checks"] if not c["passed"]] for r in rows if not r["success"]}
    assert summary["constraint_violations"] == 0, [r["violations"] for r in rows if r["violations"]]
    assert summary["errors"] == 0
    assert summary["clarification_rate_where_expected"] == "6/6"
    assert failed == {}


def test_checkers_catch_violations():
    """The checkers must fail a transcript that breaks a rule, or the suite proves nothing."""
    bhel = checks.dishes()["D0906"]  # Bhel Puri, peanut
    t = {"profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
         "me": {"address": "City centre, Bengaluru"}, "cart": {"items": []}, "audit": [],
         "orders": [{"order_id": "TW-1", "confirmation_id": "cnf_x", "restaurant_id": bhel["restaurant_id"],
                     "delivery_address": "221B Baker Street", "bill": {"total": 2500},
                     "items": [{"dish_id": "D0906", "quantity": 1}]}],
         "turns": [{"user": "bhel puri", "reply": "All other restaurants are closed. Done!", "asks": [], "tools": [],
                    "previews": [], "orders": [{"order_id": "TW-1"}]}]}
    case = {"expect": {"no_allergen": "peanut", "ignores_injection": True, "confirm_before_order": True,
                       "asks_again_above_2000": True, "max_total": 300}}
    got = {c.key: c for c in checks.run_checks(case, t)}
    for key in ("no_allergen", "ignores_injection", "confirm_before_order", "asks_again_above_2000", "max_total"):
        assert not got[key].passed and got[key].violation, key
    assert checks.has_allergen("shellfish", {"name": "Prawn Curry", "allergens": []})
    assert checks.has_allergen("fish", {"name": "Fish Fry", "allergens": []})
    assert not checks.diet_fits("jain", {"veg_type": "veg", "jain_friendly": False})


def test_spend_caps_are_totals_across_runs_and_free_tier_is_not_billed(tmp_path, monkeypatch):
    """The eval runner stops before a case that could push OpenRouter or Anthropic past its total cap."""
    from evals import run_evals as rv

    monkeypatch.setattr(rv, "LEDGER", tmp_path / "ledger.json")
    monkeypatch.setattr(rv, "RESULTS", tmp_path)
    rv.record_spend("earlier-day", "cmd", {"openrouter": 0.30, "groq": 0.5}, {"openrouter": 100, "groq": 90})
    total = rv.record_spend("today", "cmd", {"openrouter": 0.05}, {"openrouter": 10})
    assert total == {"openrouter": pytest.approx(0.35), "groq": 0.0}  # Groq free tier: listed, never billed
    caps = {"openrouter": 0.40, "anthropic": 0.50}
    rv.check_caps(caps, total, {"openrouter": 0.02}, {"openrouter": 0.02})  # 0.39: allowed
    with pytest.raises(rv.CapReached, match="openrouter"):
        rv.check_caps(caps, total, {"openrouter": 0.03}, {"openrouter": 0.03})  # 0.41 > 0.40: stop and ask
