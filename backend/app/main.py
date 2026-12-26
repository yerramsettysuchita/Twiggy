"""FastAPI app factory.

`create_app(settings)` builds an independent app (own engine, own sessions), which is
what lets tests run against a throwaway SQLite file. `app` is the default instance for
`uvicorn app.main:app`.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .agent.llm import build_llm
from .api.genie_routes import router as genie_router
from .api.routes import router
from .config import Settings, get_settings
from .db import make_engine, make_sessionmaker
from .mcp_server import mount_mcp
from .migrate import upgrade_to_head
from .seed import seed_if_empty
from .services.errors import ServiceError
from .security_headers import SecurityHeaders
from .server_timing import ServerTiming, instrument

log = logging.getLogger("uvicorn.error")  # shows up in uvicorn output without extra logging config


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if settings.is_production and not settings.jwt_or_token_pepper.strip():
        # Token hashes without a pepper are plain SHA-256: a leaked database would let anyone check guessed
        # tokens offline. Production must never run like that; dev and tests may.
        raise RuntimeError("APP_ENV=production needs JWT_OR_TOKEN_PEPPER (see .env.example); refusing to start.")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auto_seed:
            upgrade_to_head(app.state.engine)
            summary = seed_if_empty(app.state.engine)
            if summary:
                log.info("seeded %s restaurants and %s dishes", summary.restaurants, summary.dishes)
        if settings.sample_account:  # create or restore the judges' sample account (services/sample_account.py)
            from .services.sample_account import ensure_sample_account
            try:
                with app.state.SessionLocal() as db:
                    ensure_sample_account(db, settings)
            except Exception:  # a database without the tables yet (AUTO_SEED off, no migration): skip, never crash
                log.warning("sample account not ensured (database not migrated yet)")
        for name, status in settings.feature_status().items():  # never contains secret values
            log.info("feature %s: %s", name, status)
        async with app.state.mcp.session_manager.run():  # the MCP transport needs its task group running
            yield
        app.state.engine.dispose()

    app = FastAPI(
        title="Twiggy Commerce API",
        version="0.1.0",
        description="Honest food ordering for the AI era. REST over the same service layer as Twiggy MCP and Genie.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = make_engine(settings.sqlalchemy_url)
    app.state.SessionLocal = make_sessionmaker(app.state.engine)
    instrument(app.state.engine)  # query count and database time for the Server-Timing header

    app.add_middleware(ServerTiming, allow_origins=settings.cors_origins)  # db, external, total per response

    app.add_middleware(SecurityHeaders, production=settings.is_production)  # nosniff, no framing, HSTS in production
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # bearer tokens, not cookies
        allow_methods=["*"],
        # MCP's session and protocol headers and SSE resume, so browser MCP clients and the Genie stream work too
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id", "Mcp-Protocol-Version", "Last-Event-ID",
                       "X-Group-Key"],  # a group member's room key (services/groups.py); never in a URL
        expose_headers=["Mcp-Session-Id", "Retry-After", "Server-Timing"],  # so the web app can read the timings
    )

    @app.exception_handler(ServiceError)
    async def service_error_handler(_: Request, exc: ServiceError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.http_status == 401 else None
        if getattr(exc, "retry_after", None):  # 429: tell the client when to try again
            headers = {"Retry-After": str(exc.retry_after)}
        return JSONResponse(exc.to_dict(), status_code=exc.http_status, headers=headers)

    @app.exception_handler(ValidationError)
    async def validation_error_handler(_: Request, exc: ValidationError):
        # Models built inside a route (e.g. SearchIn from query params) raise this directly.
        return JSONResponse({"error": {"code": "INVALID_INPUT", "message": "Invalid input.",
                                       "details": {"errors": exc.errors(include_url=False, include_context=False)},
                                       "alternatives": [], "next_step": None}}, status_code=422)

    app.include_router(router)
    app.include_router(genie_router)
    app.state.genie_llm = build_llm(settings)  # Groq > Anthropic > OpenRouter; None when no key; tests set a mock
    app.state.mcp = mount_mcp(app)  # Streamable HTTP at /mcp, same service layer as REST
    return app


app = create_app()
