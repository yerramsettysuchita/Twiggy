"""Structured errors. Refusals are data the agent can act on, not just a message:
a stable code, the reason, safe alternatives, and the next step to take."""

from __future__ import annotations

from typing import Any


class ServiceError(Exception):
    http_status = 400

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        alternatives: list[dict] | None = None,
        next_step: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.alternatives = alternatives or []
        self.next_step = next_step

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
                "alternatives": self.alternatives,
                "next_step": self.next_step,
            }
        }


class NotFound(ServiceError):
    http_status = 404


class Refusal(ServiceError):
    """A guardrail said no (allergen, diet, closed, other restaurant, spending...)."""
    http_status = 409


class InvalidInput(ServiceError):
    http_status = 422


class Unauthorized(ServiceError):
    http_status = 401


class Forbidden(ServiceError):
    http_status = 403


class Conflict(ServiceError):
    http_status = 409


class TooManyRequests(ServiceError):
    """A rate limit (Genie turns per minute). Sent with a Retry-After header."""
    http_status = 429

    def __init__(self, code: str, message: str, *, retry_after: int = 60, **kw) -> None:
        super().__init__(code, message, **kw)
        self.retry_after = retry_after
