"""Schedule for later (owner audit P2.19): delivery slots a restaurant can honour, and the check on a chosen one.

The rules, all here so the cart page, the preview and the tests share them:
- slots are every 30 minutes, at least 45 minutes ahead (MIN_LEAD_MIN) and at most 24 hours ahead;
- a slot must fall inside the restaurant's open_hours (IST), overnight hours such as 18:00-02:00 included;
- a closed restaurant (is_open false) has no slots: the usual "closed restaurants take no orders" rule still wins.
open_hours is otherwise display data (ARCHITECTURE.md, trade-offs); a scheduled order is the one place it decides something, because
"deliver at 23:30" from a kitchen that closes at 23:00 would be a promise nobody can keep.

The bill does not depend on the slot: the honest bill has no time-of-day, surge or rain fee, so a scheduled order
costs exactly what an order now costs. Only the ETA and the tracking clock move to the slot (services/orders.py).
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from ..models import Restaurant

IST = timezone(timedelta(hours=5, minutes=30))
MIN_LEAD_MIN = 45
HORIZON_HOURS = 24
STEP_MIN = 30


def _minutes(hhmm: str) -> int | None:
    try:
        h, m = hhmm.strip().split(":")
        return int(h) * 60 + int(m)
    except ValueError:
        return None


def is_open_at(open_hours: str, when: datetime) -> bool:
    """True when `when` (any timezone) falls inside open_hours read in IST. "18:00-02:00" spans midnight."""
    try:
        start_s, end_s = open_hours.split("-")
    except ValueError:
        return False
    start, end = _minutes(start_s), _minutes(end_s)
    if start is None or end is None:
        return False
    local = when.astimezone(IST)
    t = local.hour * 60 + local.minute
    if start == end:  # "00:00-00:00": open all day
        return True
    if start < end:
        return start <= t <= end
    return t >= start or t <= end  # past midnight


def slot_label(when: datetime, now: datetime) -> str:
    local, today = when.astimezone(IST), now.astimezone(IST).date()
    day = "Today" if local.date() == today else "Tomorrow" if local.date() == today + timedelta(days=1) \
        else local.strftime("%a %d %b")
    return f"{day} {local.strftime('%H:%M')}"


def slots(r: Restaurant, now: datetime) -> list[datetime]:
    """Every slot (UTC, on the hour or half hour in IST) the restaurant can deliver at, soonest first."""
    if not r.is_open:
        return []
    earliest = now + timedelta(minutes=MIN_LEAD_MIN)
    local = earliest.astimezone(IST)
    hour = local.replace(minute=0, second=0, microsecond=0)  # round UP to the next :00 or :30 in IST
    first = hour + timedelta(minutes=STEP_MIN * math.ceil((local - hour).total_seconds() / (STEP_MIN * 60)))
    out, t = [], first
    while t <= now + timedelta(hours=HORIZON_HOURS):
        if is_open_at(r.open_hours, t):
            out.append(t.astimezone(timezone.utc))
        t += timedelta(minutes=STEP_MIN)
    return out


def check_slot(r: Restaurant, when: datetime, now: datetime) -> str | None:
    """None when `when` is a slot the restaurant can honour; otherwise the reason, in plain words."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when < now + timedelta(minutes=MIN_LEAD_MIN):
        return f"a scheduled order needs at least {MIN_LEAD_MIN} minutes' notice"
    if when > now + timedelta(hours=HORIZON_HOURS):
        return f"orders can be scheduled up to {HORIZON_HOURS} hours ahead"
    if when.astimezone(IST).minute % STEP_MIN or when.second or when.microsecond:
        return "slots start on the hour or half hour"
    if not is_open_at(r.open_hours, when):
        return f"{r.name} is not open then (hours {r.open_hours})"
    return None
