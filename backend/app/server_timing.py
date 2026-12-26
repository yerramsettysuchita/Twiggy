"""Server-Timing header on every API response: where the time went (database, outside services, total).

    Server-Timing: db;dur=12.3;desc="4 queries", external;dur=0.0;desc="0 calls", total;dur=19.8

Browsers show it in the Network tab (Timing) for each request, so slowness can be measured, not guessed.
- db: time inside the database driver (SQLAlchemy cursor events on the app's engine) and the number of queries
- external: time waiting for outside services (weather, geocoding, email, web push, Razorpay), via `external()`
- total: from the request arriving to the response headers leaving (for a stream: until it starts)

Pure ASGI like SecurityHeaders, so it never holds back a streaming response (Genie chat, order tracking). One
mutable dict per request lives in a context variable; sync routes run in a worker thread that gets a copy of the
context, and the copy points at the same dict, so their queries are counted too. Nothing secret is in the header:
only durations and counts.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import Engine, event

_current: ContextVar[dict | None] = ContextVar("server_timing", default=None)


def _new() -> dict:
    return {"db": 0.0, "queries": 0, "external": 0.0, "calls": 0}


@contextmanager
def external():
    """Wrap a call to an outside service so its time shows as `external` in Server-Timing."""
    start = time.perf_counter()
    try:
        yield
    finally:
        t = _current.get()
        if t is not None:
            t["external"] += time.perf_counter() - start
            t["calls"] += 1


def instrument(engine: Engine) -> None:
    """Count queries and database time on this engine (called once, in create_app)."""

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("_st_start", []).append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        starts = conn.info.get("_st_start")
        if not starts:
            return
        took = time.perf_counter() - starts.pop()
        t = _current.get()
        if t is not None:
            t["db"] += took
            t["queries"] += 1


def header_value(t: dict, total_s: float) -> bytes:
    return (f'db;dur={t["db"] * 1000:.1f};desc="{t["queries"]} queries", '
            f'external;dur={t["external"] * 1000:.1f};desc="{t["calls"]} calls", '
            f"total;dur={total_s * 1000:.1f}").encode()


class ServerTiming:
    def __init__(self, app, allow_origins: list[str] | None = None) -> None:
        self.app = app
        # Timing-Allow-Origin lets the web app's own origin read these numbers (PerformanceResourceTiming)
        self.tao = ", ".join(o for o in (allow_origins or []) if o and o != "*").encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        t = _new()
        token = _current.set(t)
        start = time.perf_counter()

        async def send_with_timing(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"server-timing", header_value(t, time.perf_counter() - start)))
                if self.tao:
                    headers.append((b"timing-allow-origin", self.tao))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_timing)
        finally:
            _current.reset(token)
