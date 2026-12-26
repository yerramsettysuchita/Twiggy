"""Genie over HTTP: a streaming chat endpoint (SSE) with a visible tool trace (G1), and order updates
pushed into the chat (G3).

POST /api/genie/chat streams these events:
  meta         {conversation_id, model, llm_note?}  llm_note when the daily Anthropic budget switched providers
  token        {text}                          the reply, as it is generated
  tool_call    {name, args}                    every MCP call Genie makes
  tool_result  {name, ok, summary, code?, blocked?, blocked_reason?, injection_flagged?}
  ask          {kind: clarify|confirm|high_value, question, options}
  preview      {preview}                       the bill card to confirm
  order        {order}                         after the user's yes
  done         {latency_ms, tool_calls, usage{tokens, cost, cost_by_provider, max_prompt_tokens}, reply}
  error        {message}

Limits: GENIE_RATE_PER_USER_PER_MIN and GENIE_RATE_PER_IP_PER_MIN turns a minute (429 + Retry-After), and the
daily Anthropic budget (LLM_DAILY_BUDGET_USD), checked when the turn starts; every turn's cost is stored in
genie_turn_usage (services/llm_usage.py).

Each turn uses a fresh "genie" token for the user (1 hour, revoked when the turn ends), so Genie goes
through /mcp exactly like any other MCP client and the audit log shows its actions as actor "genie".
"""

from __future__ import annotations

import logging
import secrets
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..agent.genie import Genie, Profile
from ..agent.mcp_link import McpLink
from ..db import utcnow
from ..models import AuthToken, GenieConversation, User
from ..security import SCOPE_ORDER, SCOPE_READ
from ..services import llm_usage, users
from ..services.context import Ctx
from ..services.errors import InvalidInput, NotFound
from . import streams
from .deps import require_scopes

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/genie", tags=["genie"])
Orderer = Annotated[Ctx, Depends(require_scopes(SCOPE_ORDER))]
Reader = Annotated[Ctx, Depends(require_scopes(SCOPE_READ))]
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


class GenieChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(default="", max_length=1000)
    conversation_id: str | None = Field(default=None, max_length=40)
    action: Literal["confirm"] | None = Field(default=None, description="The UI Confirm button: an explicit yes")


def _own_conversation(db, user_id: int, cid: str | None) -> GenieConversation | None:
    conv = db.get(GenieConversation, cid) if cid else None
    if cid and (conv is None or conv.user_id != user_id):
        raise NotFound("CONVERSATION_NOT_FOUND", "No such conversation on your account.")
    return conv


@router.post("/chat")
async def chat(body: GenieChatIn, request: Request, ctx: Orderer) -> StreamingResponse:
    if not body.message.strip() and body.action != "confirm":
        raise InvalidInput("EMPTY_MESSAGE", "Say something to Genie.")
    app_state, settings = request.app.state, ctx.settings
    u = ctx.user
    user_id = u.id
    profile = Profile(city=u.city, diet=u.diet, allergens=list(u.allergens or []), budget=u.default_budget,
                      address=u.address)
    iph = llm_usage.ip_hash(llm_usage.client_ip(request, settings), settings)

    def open_turn():
        db = app_state.SessionLocal()
        try:
            llm_usage.check_rate(db, settings, user_id, iph)  # 429 before anything is created
            conv = _own_conversation(db, user_id, body.conversation_id)
            if conv is None:
                conv = GenieConversation(id="gc_" + secrets.token_urlsafe(12), user_id=user_id, state={}, messages=[])
                db.add(conv)
            token, row = users.issue_token(db, settings, db.get(User, user_id), kind="genie",
                                           scopes=(SCOPE_READ, SCOPE_ORDER), ttl_hours=settings.genie_token_ttl_hours,
                                           client_name="Genie")
            spent = llm_usage.anthropic_spent_today(db)
            usage_row = llm_usage.start_turn(db, user_id, iph, conv.id)
            db.commit()
            return conv.id, dict(conv.state or {}), token, row.id, usage_row.id, spent
        finally:
            db.close()

    cid, state, token, token_id, usage_id, spent = await anyio.to_thread.run_sync(open_turn)
    done: dict = {}

    def close_turn():
        db = app_state.SessionLocal()
        try:
            conv = db.get(GenieConversation, cid)
            conv.state = state
            conv.turns = int(state.get("turn", 0))
            conv.updated_at = utcnow()
            t = db.get(AuthToken, token_id)
            if t is not None and t.revoked_at is None:
                t.revoked_at = utcnow()
            llm_usage.finish_turn(db, usage_id, done)  # cost per turn, also the source of the daily budget
            db.commit()
        finally:
            db.close()

    base_llm = getattr(app_state, "genie_llm", None)
    llm, off_message = llm_usage.choose_llm(base_llm, spent, settings)  # daily Anthropic budget -> fallback
    genie = Genie(llm, max_steps=settings.genie_max_steps, off_message=off_message)
    meta = {"conversation_id": cid, "model": getattr(llm, "model_label", None)}
    if llm is not base_llm:
        meta["llm_note"] = ("daily Anthropic budget reached: Anthropic skipped until midnight IST" +
                            ("" if llm else "; no other provider, Genie's AI is paused"))

    async def events():
        yield streams.sse("meta", meta)
        try:
            async with McpLink(token, url=settings.genie_mcp_url, app=request.app) as link:
                async for ev in genie.run_turn(state, link, profile, body.message, body.action):
                    if ev["type"] == "done":
                        done.update(ev)
                    yield streams.sse(ev["type"], ev)
        except Exception as err:  # never leak internals; the turn's state is still saved below
            log.exception("genie turn failed")
            yield streams.sse("error", {"message": "Genie hit an unexpected error. Your cart is unchanged.",
                                        "detail": type(err).__name__})
        finally:
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(close_turn)

    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/conversations/{cid}")
def conversation(cid: str, ctx: Reader) -> dict:
    conv = _own_conversation(ctx.db, ctx.user.id, cid)
    st = conv.state or {}
    visible = [{"role": m["role"], "content": m["content"]} for m in st.get("history", [])
               if m.get("role") in ("user", "assistant") and m.get("content")]
    return {"conversation_id": conv.id, "turns": conv.turns, "pending": st.get("pending"),
            "preview": st.get("preview"), "orders": st.get("orders", []), "blocked": st.get("blocked", []),
            "messages": visible}


@router.get("/conversations/{cid}/updates")
async def conversation_updates(cid: str, request: Request, ctx: Reader,
                               interval: float = Query(3.0, ge=0.2, le=30.0),
                               max_seconds: float = Query(900, ge=1, le=3600)) -> StreamingResponse:
    """G3: order updates pushed into the Genie chat, as short chat lines, for the latest order placed here."""
    conv = _own_conversation(ctx.db, ctx.user.id, cid)
    order_ids = (conv.state or {}).get("orders", [])

    async def none():
        yield "end", {"reason": "no_orders_in_this_conversation"}

    events = (streams.order_updates(request.app.state, ctx.settings, ctx.user.id, "genie", order_ids[-1],
                                    interval=interval, max_seconds=max_seconds, token_kind=ctx.token_kind)
              if order_ids else none())
    return StreamingResponse(streams.sse_body(events, request), media_type="text/event-stream", headers=SSE_HEADERS)
