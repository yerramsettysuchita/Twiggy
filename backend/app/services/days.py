"""Turn a spoken day ("last Friday", "yesterday", "pichhle shukravar", "2026-12-18") into one IST date.

Used by order_history(when=...) so "same as last Friday" is resolved by code, the same way for REST, MCP and Genie,
instead of trusting a model to do calendar maths. Rules, all in IST:
  today / aaj -> today; yesterday -> today - 1;
  "<weekday>", "last <weekday>", "pichhle <weekday>" -> the most recent such day BEFORE today (on a Friday,
  "last Friday" means a week ago, because today's orders are "today");
  an ISO date -> that date. Anything else -> None (the caller says it did not understand the day).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .cart import IST

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
    "somvar": 0, "mangalvar": 1, "budhvar": 2, "guruvar": 3, "shukravar": 4, "shanivar": 5, "ravivar": 6,
}
_DAY_RE = re.compile(r"\b(?:(?:last|previous|pichhle|pichle|pichla)\s+)?(" + "|".join(_WEEKDAYS) + r")\b")


def today_ist(now: datetime | None = None) -> date:
    return (now or datetime.now(IST)).astimezone(IST).date()


def resolve_day(when: str, now: datetime | None = None) -> date | None:
    t = re.sub(r"\s+", " ", (when or "").strip().lower())
    today = today_ist(now)
    if not t:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        try:
            return date.fromisoformat(t)
        except ValueError:
            return None
    if re.search(r"\b(today|aaj)\b", t):
        return today
    if re.search(r"\byesterday\b", t):
        return today - timedelta(days=1)
    m = _DAY_RE.search(t)
    if m:
        back = (today.weekday() - _WEEKDAYS[m.group(1)]) % 7 or 7
        return today - timedelta(days=back)
    return None


def day_phrase(text: str) -> str | None:
    """The day words in a sentence, for the mock agent and the tool trace ("same as last Friday" -> "last friday")."""
    t = text.lower()
    m = _DAY_RE.search(t)
    if m:
        return m.group(0)
    m = re.search(r"\b(yesterday|today)\b", t)
    return m.group(1) if m else None
