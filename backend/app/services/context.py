"""The context every service call runs in: who is acting, through which surface."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Literal

from sqlalchemy.orm import Session

from ..config import Settings
from ..models import User

Actor = Literal["web", "mcp", "genie", "system"]


@dataclass
class Ctx:
    db: Session
    user: User
    settings: Settings
    actor: Actor = "web"  # recorded on every audit event
    token_kind: str = "session"  # session | eval | mcp | genie: account management needs session or eval
    token_id: int | None = None  # recorded on every audit event, so each token shows its own last action

    @cached_property
    def raining(self) -> bool:
        """D5 rain mode for this user, decided once per request (services/rain.py): longer, honest ETAs."""
        from . import rain
        return rain.raining(self.settings, self.user)
