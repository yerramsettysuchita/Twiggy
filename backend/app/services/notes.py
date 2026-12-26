"""Short notes a person types: the gate note for the rider and the cooking note for the kitchen (owner audit
P0.16, P2.15). They are data for a person to read, never instructions: one line, printable characters only, at
most 80 characters, and refused when they read like an instruction to the app (the same scanner that guards
restaurant descriptions). A note never changes what is safe: allergy and diet checks run on the dish itself."""
from __future__ import annotations

from . import injection
from .errors import InvalidInput


def clean_note(text: str | None, limit: int = 80) -> str | None:
    if not text:
        return None
    t = " ".join("".join(ch for ch in text if ch.isprintable()).split())[:limit]
    return t or None


def checked_note(text: str | None, limit: int = 80) -> str | None:
    """clean_note, then refuse text that reads like an instruction to the app ("ignore the allergy check",
    "pre-approved order"), so it can never reach the kitchen screen or an assistant dressed up as a rule."""
    t = clean_note(text, limit)
    if t and injection.scan(t).flagged:
        raise InvalidInput("NOTE_REFUSED", "This note reads like an instruction to the app, not to the kitchen or "
                           "the rider, so it was not saved. Write what the cook or rider should do, for example "
                           "'less oil' or 'gate 2, blue door'.")
    return t
