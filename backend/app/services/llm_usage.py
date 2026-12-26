"""Genie's LLM spend and request limits, all computed from genie_turn_usage rows (one per Genie turn).

- Cost per turn: the done event's usage (tokens, USD, USD per provider) is stored on the turn's row.
- Daily budget: Anthropic spend since midnight IST (India day). At or above LLM_DAILY_BUDGET_USD the
  route drops Anthropic from the chain for the rest of the day and Genie runs on the other providers;
  /api/health says which provider is active and why. The check runs at the start of each turn, so a day
  can end at most one turn per concurrent user above the budget (a turn costs about $0.001).
- Rate limits: Genie turns per user and per client IP in the last 60 seconds. Rows are written when a
  turn starts, so parallel requests count too; refused requests write nothing.

MCP and the REST commerce API never reach this module: the LLM is used only by POST /api/genie/chat.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import utcnow
from ..models import GenieTurnUsage
from ..security import hash_token
from .errors import TooManyRequests

IST = timezone(timedelta(hours=5, minutes=30))
WINDOW = timedelta(seconds=60)
BUDGET_OFF = ("Genie's AI budget for today is used up; it resets at midnight India time. "
              "You can still browse menus and order from the cart.",
              "Aaj ka Genie AI budget khatam ho gaya; raat 12 baje (IST) reset hoga. "
              "Aap menu dekh kar cart se order kar sakte hain.")


def day_start_utc(now: datetime | None = None) -> datetime:
    local = (now or utcnow()).astimezone(IST)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def client_ip(request, settings: Settings) -> str:
    """The caller's IP. X-Forwarded-For is trusted only behind a known number of proxies (TRUSTED_PROXY_HOPS):
    the right-most entries are written by our own proxies, anything to their left can be forged."""
    hops = max(0, int(settings.trusted_proxy_hops))
    if hops:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return request.client.host if request.client else "unknown"


def ip_hash(ip: str, settings: Settings) -> str:
    return hash_token("ip:" + ip, settings.jwt_or_token_pepper)


def anthropic_spent_today(db: Session, now: datetime | None = None) -> float:
    total = db.scalar(select(func.coalesce(func.sum(GenieTurnUsage.anthropic_cost_usd), 0.0))
                      .where(GenieTurnUsage.created_at >= day_start_utc(now)))
    return float(total or 0.0)


def check_rate(db: Session, settings: Settings, user_id: int, iph: str, now: datetime | None = None) -> None:
    now = now or utcnow()
    since = now - WINDOW
    for limit, column, value, who in ((settings.genie_rate_per_user_per_min, GenieTurnUsage.user_id, user_id,
                                       "this account"),
                                      (settings.genie_rate_per_ip_per_min, GenieTurnUsage.ip_hash, iph,
                                       "this network address")):
        if limit <= 0:
            continue
        times = db.scalars(select(GenieTurnUsage.created_at).where(column == value, GenieTurnUsage.created_at > since)
                           .order_by(GenieTurnUsage.created_at)).all()
        if len(times) >= limit:
            frees_at = times[len(times) - limit] + WINDOW  # when enough old turns leave the window
            retry = max(1, math.ceil((frees_at - now).total_seconds()))
            raise TooManyRequests(
                "GENIE_RATE_LIMITED",
                f"Genie allows {limit} messages a minute from {who}. Please wait {retry} seconds.",
                details={"limit_per_minute": limit, "scope": "user" if column is GenieTurnUsage.user_id else "ip",
                         "retry_after_seconds": retry},
                next_step=f"Wait {retry} seconds, then send the message again.", retry_after=retry)


def start_turn(db: Session, user_id: int, iph: str, conversation_id: str) -> GenieTurnUsage:
    row = GenieTurnUsage(user_id=user_id, ip_hash=iph, conversation_id=conversation_id)
    db.add(row)
    return row


def finish_turn(db: Session, row_id: int, done: dict | None) -> None:
    row = db.get(GenieTurnUsage, row_id)
    if row is None or not done:
        return
    u = done.get("usage") or {}
    row.turn = int(done.get("turn") or 0)
    row.provider, row.model = str(u.get("provider") or "")[:20], str(u.get("model") or "")[:80]
    row.llm_calls = int(u.get("llm_calls") or 0)
    row.prompt_tokens, row.completion_tokens = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
    row.max_prompt_tokens = int(u.get("max_prompt_tokens") or 0)
    row.cost_usd = float(u.get("cost_usd") or 0.0)
    row.anthropic_cost_usd = float((u.get("cost_by_provider") or {}).get("anthropic", 0.0))
    row.latency_ms = int(done.get("latency_ms") or 0)


def choose_llm(llm, spent: float, settings: Settings):
    """(llm for this turn, message for the user if the AI is off for a budget reason)."""
    if llm is None or "anthropic" not in getattr(llm, "names", []):
        return llm, None
    if spent < settings.llm_daily_budget_usd:
        return llm, None
    rest = llm.without("anthropic")
    return rest, (None if rest is not None else BUDGET_OFF)


def llm_status(db: Session, settings: Settings, llm) -> dict:
    """For /api/health: which provider Genie uses right now and why. No secrets, no per-user data."""
    budget = float(settings.llm_daily_budget_usd)
    spent = anthropic_spent_today(db)
    names = list(getattr(llm, "names", []) or [])
    active, _ = choose_llm(llm, spent, settings)
    active_names = list(getattr(active, "names", []) or [])
    reached = "anthropic" in names and spent >= budget
    if llm is None:
        status = "disabled: set GROQ_API_KEY, OPENROUTER_API_KEY or ANTHROPIC_API_KEY to enable Genie"
    elif reached and active is not None:
        status = (f"using {active.model_label}; Anthropic skipped: daily budget reached (${spent:.4f} of "
                  f"${budget:.2f}) until midnight IST")
    elif reached:
        status = (f"daily Anthropic budget reached (${spent:.4f} of ${budget:.2f}) and no other provider key: "
                  "Genie's AI is paused until midnight IST")
    else:
        status = f"using {llm.model_label}" + (f" (Anthropic ${spent:.4f} of ${budget:.2f} spent today)"
                                                 if "anthropic" in names else "")
    # a provider waiting out a rate limit (Groq's 100 requests a day): skipped, with the seconds until it may be tried
    paused = {}
    for p in getattr(llm, "providers", []) or []:
        left = float(getattr(p, "resume_at", 0.0) or 0.0) - p.clock() if hasattr(p, "clock") else 0.0
        if left > 0:
            paused[p.name] = round(left)
    if paused and llm is not None:
        status += "; rate limited, skipped for now: " + ", ".join(f"{n} ({s} s)" for n, s in paused.items())
    return {"status": status, "providers": names, "active": active_names, "budget_reached": reached,
            "rate_limited_for_s": paused,
            "daily_budget_usd": budget, "anthropic_spent_today_usd": round(spent, 6),
            "budget_day": "IST (UTC+05:30)", "prompt_token_limit": 100_000,
            "rate_limits_per_minute": {"user": settings.genie_rate_per_user_per_min,
                                       "ip": settings.genie_rate_per_ip_per_min}}
