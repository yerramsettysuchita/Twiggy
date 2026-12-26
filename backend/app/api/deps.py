"""FastAPI dependencies: database session and bearer-token auth with scope checks."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ..config import Settings
from ..services import users
from ..services.context import Ctx
from ..services.errors import Forbidden, Unauthorized


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise Unauthorized("MISSING_TOKEN", "Send 'Authorization: Bearer <token>'. "
                           "Get a test token from POST /api/eval/token.")
    return token.strip()


def require_scopes(*needed: str, ready: bool = True) -> Callable[..., Ctx]:
    """Dependency factory: resolve the bearer token, check scopes, return a service Ctx.

    Web access rules (the frontend redirects too, but this is where they hold):
      - only a real account's token works: there is no guest mode (users.resolve_token refuses old guest tokens);
      - `ready` (every route except the profile and email-verification ones): a web session belongs to an account
        whose email is verified and whose onboarding (diet, allergies, city) is done. Until then the diet and city
        are placeholders, so no menu, cart or order may use them.
    Eval, MCP and Genie tokens are not web sessions: their users are complete from the start, and the MCP server
    resolves its tokens on its own path (mcp_server.py), so the eval contract and MCP behave exactly as before.
    """

    def dependency(request: Request, db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)) -> Ctx:
        row = users.resolve_token(db, settings, _bearer(request))
        if row is None:
            raise Unauthorized("INVALID_TOKEN", "Token is invalid, expired or revoked.")
        granted = set(row.scopes.split())
        missing = [s for s in needed if s not in granted]
        if missing:
            raise Forbidden("INSUFFICIENT_SCOPE", f"This token lacks the scope(s): {', '.join(missing)}.",
                            details={"granted": sorted(granted), "needed": list(needed)})
        if ready and row.kind == "session" and not row.user.is_eval:  # eval users never had an email to verify
            if row.user.email_verified_at is None:
                raise Forbidden("EMAIL_NOT_VERIFIED", "Verify your email first: enter the 6 digit code we sent.",
                                details={"next_step": "POST /api/auth/email/verify"})
            if not row.user.onboarded:
                raise Forbidden("PROFILE_INCOMPLETE", "Finish setting up: your diet, allergies and city.",
                                details={"next_step": "PATCH /api/me with diet, allergens, city and onboarded: true"})
        return Ctx(db=db, user=row.user, settings=settings, actor="web", token_kind=row.kind, token_id=row.id)

    return dependency
