"""'What the AI did': the audit log.

Every service call writes one event: which tool, a summary of the arguments, the outcome
(ok, blocked, error), why it was blocked, and any confirmation id. Blocked attempts are
committed even though the call then raises, so a refusal is never lost.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from ..models import AuditEvent
from ..schemas import AuditEventOut
from .context import Ctx

_SECRET_HINTS = ("password", "token", "secret", "key", "authorization")
_MAX_STR = 200


def summarize_args(args: dict[str, Any] | None) -> dict[str, Any]:
    """Keep the audit readable and secret-free: drop secret-looking keys, trim long values."""
    out: dict[str, Any] = {}
    for k, v in (args or {}).items():
        if any(h in k.lower() for h in _SECRET_HINTS):
            out[k] = "[redacted]"
        elif v is None or v == [] or v == {}:
            continue
        elif isinstance(v, str):
            out[k] = v if len(v) <= _MAX_STR else v[:_MAX_STR] + "..."
        elif isinstance(v, (int, float, bool)):
            out[k] = v
        else:
            text = repr(v)
            out[k] = text if len(text) <= _MAX_STR else text[:_MAX_STR] + "..."
    return out


def record(
    ctx: Ctx,
    tool: str,
    args: dict[str, Any] | None = None,
    *,
    outcome: str = "ok",
    blocked_reason: str | None = None,
    confirmation_id: str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditEvent:
    event = AuditEvent(
        user_id=ctx.user.id,
        actor=ctx.actor,
        tool=tool,
        args_summary=summarize_args(args),
        outcome=outcome,
        blocked_reason=(blocked_reason or None) and blocked_reason[:300],
        confirmation_id=confirmation_id,
        details=details or {},
        token_id=ctx.token_id,
    )
    ctx.db.add(event)
    if commit:
        ctx.db.commit()
    return event


def list_events(ctx: Ctx, limit: int = 50, private: bool = False) -> list[AuditEventOut]:
    """Normal view hides incognito activity; the private view shows only that."""
    rows = ctx.db.scalars(
        select(AuditEvent)
        .where(AuditEvent.user_id == ctx.user.id, AuditEvent.private.is_(private))  # ownership filter
        .order_by(AuditEvent.id.desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    return [
        AuditEventOut(
            id=r.id, actor=r.actor, tool=r.tool, args_summary=r.args_summary, outcome=r.outcome,
            blocked_reason=r.blocked_reason, confirmation_id=r.confirmation_id, details=r.details,
            order_id=r.order_id, private=r.private, created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]
