"""Notifications: every type has every tone, copy is never manipulative, essentials
ignore quiet hours and caps, promos respect toggles, tone off, quiet hours and the cap."""

from __future__ import annotations

import re
from datetime import time

import pytest

from notifications import DEFAULT_PREFS, SAMPLE_PARAMS, TEMPLATES, TONES, decide, get_prefs, in_quiet_hours, render
from notifications.templates import ESSENTIAL, PROMO

ESSENTIAL_TYPES = [t for t, v in TEMPLATES.items() if v.priority == ESSENTIAL]
PROMO_TYPES = [t for t, v in TEMPLATES.items() if v.priority == PROMO]
NIGHT, NOON = time(23, 30), time(12, 0)

# Dark patterns we promise never to use (fake urgency, scarcity, guilt).
MANIPULATIVE = re.compile(
    r"hurry|last chance|only \d+ left|don'?t miss|limited time|act now|you'?ll regret|before it'?s gone|"
    r"ending soon|selling fast|everyone is ordering", re.IGNORECASE)


def test_type_register_is_complete():
    expected = {"order_placed", "order_accepted", "order_preparing", "order_out_for_delivery", "order_delivered",
                "order_cancelled", "order_delayed", "welcome", "ai_action_receipt", "security_alert", "safety_alert",
                "fair_price_alert", "rain_heads_up", "budget_nudge", "group_order_activity", "weekly_summary"}
    assert set(TEMPLATES) == expected
    assert set(SAMPLE_PARAMS) == expected


@pytest.mark.parametrize("type_", sorted(TEMPLATES))
def test_every_type_has_every_tone_and_renders(type_):
    t = TEMPLATES[type_]
    assert set(t.copy) == set(TONES)
    for tone in TONES:
        out = render(type_, tone, **SAMPLE_PARAMS[type_])
        assert out["title"].strip() and out["body"].strip(), (type_, tone)
        assert out["reason"].strip(), type_  # every notification says why it was sent
        assert "{" not in out["title"] + out["body"] + out["reason"], (type_, tone)  # no unfilled placeholder
        assert not MANIPULATIVE.search(out["title"] + " " + out["body"]), (type_, tone)


def test_quiet_hours_window_crossing_midnight():
    assert in_quiet_hours(time(23, 0), "22:00", "08:00")
    assert in_quiet_hours(time(7, 59), "22:00", "08:00")
    assert not in_quiet_hours(time(8, 0), "22:00", "08:00")
    assert not in_quiet_hours(NOON, "22:00", "08:00")
    assert in_quiet_hours(time(14, 0), "13:00", "15:00")
    assert not in_quiet_hours(NOON, "09:00", "09:00")


@pytest.mark.parametrize("type_", ESSENTIAL_TYPES)
def test_essentials_ignore_quiet_hours_cap_toggles_and_tone(type_):
    prefs = {"tone": "off", "type_toggles": {type_: False}, "promo_daily_cap": 0}
    d = decide(type_, prefs, NIGHT, promos_sent_today=99)
    assert d.deliver and d.channels[0] == "in_app" and "essential" in d.reason


def test_essentials_use_email_and_push_when_enabled():
    d = decide("order_delayed", {"channels": ["in_app", "web_push", "email"]}, NIGHT, 0)
    assert d.channels == ["in_app", "web_push", "email"]


@pytest.mark.parametrize("type_", PROMO_TYPES)
def test_promo_rules(type_):
    assert decide(type_, {}, NOON, 0).deliver
    assert not decide(type_, {}, NIGHT, 0).deliver                                # quiet hours
    assert not decide(type_, {"type_toggles": {type_: False}}, NOON, 0).deliver   # one-tap unsubscribe
    assert not decide(type_, {"tone": "off"}, NOON, 0).deliver                    # essentials only
    cap = DEFAULT_PREFS["promo_daily_cap"]
    assert not decide(type_, {}, NOON, cap).deliver                               # daily cap
    d = decide(type_, {"channels": ["in_app", "web_push", "email"]}, NOON, 0)
    assert "email" not in d.channels                                              # never email promos
    assert d.reason


def test_prefs_defaults_created_on_first_use(db, ctx_for):
    ctx = ctx_for()
    p = get_prefs(db, ctx.user.id)
    assert (p.tone, p.quiet_start, p.quiet_end, p.promo_daily_cap) == ("playful", "22:00", "08:00", 2)
    assert p.channels == ["in_app"] and p.type_toggles == {}
    assert get_prefs(db, ctx.user.id) is p  # same row, not a duplicate
    db.rollback()


def test_prefs_endpoint(client, new_user):
    _, h = new_user()
    body = client.get("/api/me/notification-prefs", headers=h).json()
    assert body["tone"] == "playful" and body["channels"] == ["in_app"]


def test_every_notification_link_opens_a_real_page():
    """Phase 4.5 B5: each template's deep link must be a route the web app has (a page.tsx, with [param] folders for
    ids), and a /profile?section=X link must name a section the profile page has. Earlier links pointed at /account/*
    pages that never existed. Anything listed in pending must not have a page yet, so a pending entry cannot outlive
    the page that replaces it (the group order room, Batch C, was the last one)."""
    import re
    from pathlib import Path
    from notifications.templates import SAMPLE_PARAMS, render
    app_dir = Path(__file__).resolve().parents[2] / "frontend" / "src" / "app"
    sections = set(re.findall(r'\{ id: "(\w+)", label:', (app_dir / "profile" / "page.tsx").read_text(encoding="utf-8")))
    pending: set[str] = set()

    def page_exists(path: str) -> bool:
        here = app_dir
        for seg in [s for s in path.strip("/").split("/") if s]:
            if (here / seg).is_dir():
                here = here / seg
                continue
            dyn = [d for d in here.iterdir() if d.is_dir() and d.name.startswith("[")]
            if not dyn:
                return False
            here = dyn[0]
        return (here / "page.tsx").exists()

    for type_, params in SAMPLE_PARAMS.items():
        link = render(type_, "simple", **params)["deep_link"]
        assert link, type_
        path, _, query = link.partition("?")
        if link in pending:
            assert not page_exists(path), f"{link} now exists: drop it from pending"
            continue
        assert page_exists(path), f"{type_}: {link} has no page"
        if path == "/profile" and query:
            assert query.removeprefix("section=") in sections, f"{type_}: {link} names no profile section"
