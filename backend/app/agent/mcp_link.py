"""Genie's connection to Twiggy MCP, with the user's own bearer token.

Genie never imports the commerce services: every action is an MCP tool call, so Genie gets exactly
the guardrails that Claude Desktop or the hidden tests get. By default the call goes in-process
through httpx2's ASGI transport (the full HTTP stack: BearerGate, scope check, MCP session manager,
no socket). Set GENIE_MCP_URL to call a remote /mcp over the network instead.
"""

from __future__ import annotations

import json
from typing import Any

import httpx2
from mcp.client.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client


class McpLink:
    def __init__(self, token: str, *, url: str = "", app: Any = None) -> None:
        self.token, self.url, self.app = token, url.rstrip("/"), app
        self.calls = 0
        self._http = None
        self._client = None

    async def __aenter__(self) -> "McpLink":
        headers = {"Authorization": f"Bearer {self.token}"}
        if self.url:
            self._http = create_mcp_http_client(headers=headers)
            endpoint = f"{self.url}/mcp"
        else:
            self._http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=self.app),
                                            base_url="http://genie.internal", headers=headers,
                                            timeout=httpx2.Timeout(60.0))
            endpoint = "http://genie.internal/mcp"
        await self._http.__aenter__()
        self._client = Client(streamable_http_client(endpoint, http_client=self._http))
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc) -> None:
        try:
            if self._client is not None:
                await self._client.__aexit__(*exc)
        finally:
            if self._http is not None:
                await self._http.__aexit__(*exc)

    async def tools(self) -> list:
        return (await self._client.list_tools()).tools

    async def call(self, name: str, args: dict) -> tuple[bool, dict]:
        """Returns (ok, data). Errors carry {"error": {code, message, details, alternatives, next_step}}."""
        self.calls += 1
        res = await self._client.call_tool(name, args)
        data = res.structured_content
        if data is None and res.content:
            text = getattr(res.content[0], "text", "") or ""
            try:
                data = json.loads(text)
            except ValueError:
                data = {"error": {"code": "TOOL_ERROR", "message": text[:500]}} if res.is_error else {"text": text}
        data = data or {}
        if "result" in data and len(data) == 1 and isinstance(data["result"], dict):
            data = data["result"]
        return (not res.is_error), data
