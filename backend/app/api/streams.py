"""Server-Sent Events: live order tracking (G3).

One generator, used by GET /api/orders/{id}/stream (tracking page) and by Genie's
GET /api/genie/conversations/{id}/updates (order updates pushed into the chat). Each tick opens
its own short DB session and recomputes the order from the clock (the simulator has no
background job), and sends an `update` only when something visible changed: status, stage,
rider position or ETA. A comment line every 15 s keeps proxies from closing the connection.
Clients use fetch() streaming with the Authorization header (EventSource cannot send headers).
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

import anyio

from ..models import Order, User
from ..services import orders
from ..services.context import Ctx

HEARTBEAT_SECONDS = 15.0
FINAL = ("DELIVERED", "CANCELLED")


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def chat_line(out) -> str:
    """A short, honest sentence for the chat panel."""
    d = out.delivery
    if out.status == "CANCELLED":
        return f"Order {out.order_id} is cancelled. Refund: {out.refund_status} Rs {out.refund_amount}."
    if out.status == "DELIVERED":
        late = f" {d.delay_reason}" if d and d.delay_reason else ""
        return f"Order {out.order_id} delivered{' on time' if d and d.on_time else ''}.{late} Enjoy your meal!"
    eta = f", arriving in {out.eta.label}" if out.eta else ""
    rider = f" {d.rider['name']} ({d.rider['vehicle']}) is your rider." if d and d.rider else ""
    stage = d.stage_label if d else out.status
    return f"{out.order_id}: {stage}{eta}.{rider}"


async def order_updates(app_state, settings, user_id: int, actor: str, order_id: str, *, interval: float,
                        max_seconds: float, token_kind: str = "session") -> AsyncIterator[tuple[str, dict]]:
    def load():
        db = app_state.SessionLocal()
        try:
            order = db.get(Order, order_id)
            if order is None or order.user_id != user_id:
                return None
            ctx = Ctx(db=db, user=db.get(User, user_id), settings=settings, actor=actor, token_kind=token_kind)
            return orders.order_out(ctx, order)
        finally:
            db.close()

    start = last_beat = time.monotonic()
    last_key = None
    while True:
        out = await anyio.to_thread.run_sync(load)
        if out is None:
            yield "error", {"code": "ORDER_NOT_FOUND", "message": f"No order {order_id} on your account."}
            return
        d = out.delivery
        key = (out.status, d.stage if d else None, out.rider.progress if out.rider else None,
               out.eta.label if out.eta else None)
        if key != last_key:
            last_key = key
            yield "update", {"order_id": out.order_id, "status": out.status, "stage": d.stage if d else None,
                             "message": chat_line(out), "order": out.model_dump()}
        if out.status in FINAL:
            yield "end", {"order_id": out.order_id, "status": out.status}
            return
        now = time.monotonic()
        if now - start >= max_seconds:
            yield "end", {"order_id": out.order_id, "status": out.status, "reason": "max_seconds"}
            return
        if now - last_beat >= HEARTBEAT_SECONDS:
            last_beat = now
            yield "heartbeat", {}
        await anyio.sleep(interval)


async def sse_body(events: AsyncIterator[tuple[str, dict]], request=None) -> AsyncIterator[str]:
    async for event, data in events:
        if request is not None and await request.is_disconnected():
            return
        yield ": keep-alive\n\n" if event == "heartbeat" else sse(event, data)
