"""Security headers on every API response (NFR, Addendum 9), as a pure ASGI middleware.

Pure ASGI on purpose: Starlette's BaseHTTPMiddleware wraps the body and can hold back a streaming response, and
Genie's chat and order tracking are Server-Sent Events. This only adds headers to the response start message.
- nosniff: the browser never guesses a content type (a JSON error is never run as script)
- frame denial: the API is never framed (clickjacking); CSP frame-ancestors says the same for modern browsers
- Referrer-Policy: other sites never see full API URLs
- HSTS only in production, where the API is served over HTTPS (on localhost it would pin http://127.0.0.1 badly)
"""

from __future__ import annotations

BASE = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"content-security-policy", b"frame-ancestors 'none'"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]
HSTS = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")


class SecurityHeaders:
    def __init__(self, app, production: bool) -> None:
        self.app = app
        self.headers = BASE + ([HSTS] if production else [])

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                have = {k.lower() for k, _ in message.get("headers", [])}
                message.setdefault("headers", [])
                message["headers"] = list(message["headers"]) + [(k, v) for k, v in self.headers if k not in have]
            await send(message)

        await self.app(scope, receive, send_with_headers)
