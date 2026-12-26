"""Notifications ('honest and fun'): templates and delivery rules now; sending later."""

from __future__ import annotations

from sqlalchemy.orm import Session

from .rules import DEFAULT_PREFS, Decision, decide, in_quiet_hours  # noqa: F401
from .templates import SAMPLE_PARAMS, TEMPLATES, TONES, render  # noqa: F401


def get_prefs(db: Session, user_id: int):
    """The user's notification preferences, created with the defaults on first use."""
    from app.models import NotificationPrefs

    prefs = db.get(NotificationPrefs, user_id)
    if prefs is None:
        prefs = NotificationPrefs(user_id=user_id, tone=DEFAULT_PREFS["tone"],
                                  quiet_start=DEFAULT_PREFS["quiet_start"], quiet_end=DEFAULT_PREFS["quiet_end"],
                                  promo_daily_cap=DEFAULT_PREFS["promo_daily_cap"], type_toggles={},
                                  channels=list(DEFAULT_PREFS["channels"]))
        db.add(prefs)
        db.flush()
    return prefs
