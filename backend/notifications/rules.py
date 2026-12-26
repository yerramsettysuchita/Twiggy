"""Delivery rules for notifications, enforced in code.

- Essential (order lifecycle, delays, safety, security, AI receipts): always delivered,
  whatever the quiet hours, daily cap, toggles or tone. These protect the user.
- Promo (fair price, rain, budget nudge, group activity, weekly summary): sent only if the
  type is toggled on, the tone is not "off", it is outside quiet hours, and fewer than
  promo_daily_cap promos went out today.
- Channels: in-app always; web push if subscribed and enabled; email only for essentials.
Every decision returns a reason, which is stored with the notification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time

from .templates import ESSENTIAL, TEMPLATES

DEFAULT_PREFS: dict = {
    "tone": "playful",
    "quiet_start": "22:00",
    "quiet_end": "08:00",
    "promo_daily_cap": 2,
    "type_toggles": {},            # missing type = on; {"fair_price_alert": False} = unsubscribed
    "channels": ["in_app"],        # add "web_push" / "email" when the user opts in
}


@dataclass
class Decision:
    deliver: bool
    channels: list[str] = field(default_factory=list)
    reason: str = ""


def _hhmm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def in_quiet_hours(now_ist: time, start: str, end: str) -> bool:
    s, e = _hhmm(start), _hhmm(end)
    if s == e:
        return False
    if s < e:
        return s <= now_ist < e
    return now_ist >= s or now_ist < e  # window crosses midnight, e.g. 22:00-08:00


def decide(type_: str, prefs: dict, now_ist: time, promos_sent_today: int) -> Decision:
    t = TEMPLATES[type_]
    p = {**DEFAULT_PREFS, **(prefs or {})}
    enabled = set(p["channels"]) | {"in_app"}
    if t.priority == ESSENTIAL:
        channels = ["in_app"] + [c for c in ("web_push", "email") if c in enabled]
        return Decision(True, channels, "essential: always delivered (order, account, safety, security or AI receipt)")
    if p["type_toggles"].get(type_) is False:
        return Decision(False, [], f"you unsubscribed from {type_}")
    if p["tone"] == "off":
        return Decision(False, [], "tone is off: only essential notifications are sent")
    if in_quiet_hours(now_ist, p["quiet_start"], p["quiet_end"]):
        return Decision(False, [], f"quiet hours {p['quiet_start']}-{p['quiet_end']}")
    if promos_sent_today >= p["promo_daily_cap"]:
        return Decision(False, [], f"daily cap of {p['promo_daily_cap']} non-essential notifications reached")
    channels = ["in_app"] + (["web_push"] if "web_push" in enabled else [])  # never email for promos
    return Decision(True, channels, "you opted in to this type")
