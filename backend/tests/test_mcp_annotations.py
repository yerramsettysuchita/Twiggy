"""Every MCP tool declares all four tool hints (readOnlyHint, destructiveHint, idempotentHint, openWorldHint) as a
boolean, over real Streamable HTTP, both through the official SDK client and in the raw tools/list JSON a client
such as Claude Desktop or MCP Inspector receives. The expected values are pinned, so a change to a hint is a
deliberate edit here too; the reason for each value is written next to the tool in app/mcp_server.py."""

from __future__ import annotations

import httpx

from .test_mcp import _token, base_url, run  # noqa: F401 (base_url is a fixture)

HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")

# tool: (readOnlyHint, destructiveHint, idempotentHint, openWorldHint)
EXPECTED = {
    "search_restaurants": (True, False, True, True),
    "get_menu": (True, False, True, False),
    "view_cart": (True, False, True, False),
    "track_order": (True, False, True, True),
    "order_history": (True, False, True, False),
    "list_eatlists": (True, False, True, False),
    "explain_bill": (True, False, True, False),
    "suggest_for_mood": (True, False, True, True),
    "add_to_cart": (False, True, False, False),
    "update_cart_item": (False, True, True, False),
    "preview_order": (False, False, False, False),
    "place_order": (False, True, True, True),
    "cancel_order": (False, True, True, True),
    "report_issue": (False, False, False, False),
    "save_eatlist": (False, True, True, False),
    "reorder_eatlist": (False, True, True, False),
}


def test_every_tool_has_all_four_hints_as_booleans_via_the_sdk_client(base_url):  # noqa: F811
    async def fn(mcp):
        return (await mcp.list_tools()).tools

    tools = run(base_url, _token(base_url), fn)
    assert len(tools) == 16 and {t.name for t in tools} == set(EXPECTED)
    for t in tools:
        assert t.annotations is not None, t.name
        hints = t.annotations.model_dump(by_alias=True)
        for h in HINTS:
            assert isinstance(hints.get(h), bool), (t.name, h, hints.get(h))
        assert tuple(hints[h] for h in HINTS) == EXPECTED[t.name], t.name


def test_hints_are_in_the_raw_tools_list_json(base_url):  # noqa: F811
    r = httpx.post(f"{base_url}/mcp", timeout=30,
                   json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Accept": "application/json, text/event-stream",
                            "Authorization": f"Bearer {_token(base_url)}"})
    assert r.status_code == 200, r.text
    tools = r.json()["result"]["tools"]
    assert len(tools) == 16
    for t in tools:
        ann = t["annotations"]
        assert all(type(ann.get(h)) is bool for h in HINTS), (t["name"], ann)
        assert tuple(ann[h] for h in HINTS) == EXPECTED[t["name"]], t["name"]


def test_a_read_only_tool_is_never_marked_destructive_and_writers_are_not_read_only():
    for name, (read_only, destructive, _, _) in EXPECTED.items():
        assert not (read_only and destructive), name
    for name in ("add_to_cart", "update_cart_item", "preview_order", "place_order", "cancel_order", "report_issue",
                 "save_eatlist", "reorder_eatlist"):
        assert EXPECTED[name][0] is False, name
