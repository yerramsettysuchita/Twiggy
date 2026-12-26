"""What the model sees on each call: a bounded prompt and only the tools this turn needs.

Prompt size. Every prompt must stay under 100,000 tokens (Claude Haiku 5.5's cheaper price tier ends
there, and long prompts are slow). Before each call `fit()` estimates the size and trims the oldest
conversation history to fit PROMPT_TARGET; if the current turn alone is still too big, long tool results
are shortened; if that is still not enough, the call is refused with PromptTooLarge instead of sending
it. The estimate is deliberately pessimistic (2.5 characters per token, where English text and JSON run
about 3 to 4 on Claude's tokenizer), so the real count lands below the estimate. Every response's real
prompt token count is recorded per turn (usage.max_prompt_tokens) and checked by the evals.

Tools. The model gets the core ordering tools every turn and the rest only when the request or the
conversation needs them (an edit, a reorder, a cancel, a bill question...). place_order and ask_user are
never sent: orders are placed by Genie's confirmation step in code after the user's explicit yes, and
clarifying questions come only from Genie's code ambiguity check. The gates in genie.py still block both
if a model names them anyway.
"""

from __future__ import annotations

import json
import math
import re

from . import rules
from .llm import LLMError

PROMPT_TOKEN_LIMIT = 100_000  # hard limit: nothing above this estimate is ever sent
PROMPT_TARGET = 60_000        # what fit() trims to: room for the estimate being off
HISTORY_TOKEN_BUDGET = 24_000  # what a conversation keeps between turns
HISTORY_LIMIT = 30            # and at most this many messages
CHARS_PER_TOKEN = 2.5
TOOL_RESULT_SHORT = 1500      # characters kept of a tool result when a prompt must shrink

CORE_TOOLS = ("search_restaurants", "get_menu", "view_cart", "add_to_cart", "preview_order")
EDIT_TOOLS = ("update_cart_item", "suggest_swap")
NEVER_OFFERED = ("place_order", "ask_user")  # Genie places orders and asks questions in code
_TRACK_RE = re.compile(r"\b(track|where is|where's|status|kab aayega|kahan hai|delivered|arriv)", re.I)
_BILL_RE = re.compile(r"\b(bill|fee|fees|charge|charges|gst|tax|why .*(cost|total)|breakdown)\b", re.I)
_ISSUE_RE = re.compile(r"\b(wrong|missing|cold|spilled|refund|complain|complaint|issue|problem|late)\b", re.I)


class PromptTooLarge(LLMError):
    pass


def estimate_tokens(obj) -> int:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def _groups(history: list[dict]) -> list[list[dict]]:
    """Split history into turns, each starting at a user message (tool results never lose their call)."""
    groups: list[list[dict]] = []
    for m in history:
        if m.get("role") == "user" or not groups:
            groups.append([])
        groups[-1].append(m)
    return groups


def trim_history(history: list[dict], budget: int = HISTORY_TOKEN_BUDGET, max_messages: int = HISTORY_LIMIT) -> list[dict]:
    """Drop the oldest turns until the history fits both the message count and the token budget."""
    groups = _groups(history)
    while groups and (groups[0][0].get("role") != "user" or sum(len(g) for g in groups) > max_messages
                      or estimate_tokens([m for g in groups for m in g]) > budget):
        groups.pop(0)
    return [m for g in groups for m in g]


def _shorten(messages: list[dict]) -> list[dict]:
    out = []
    for m in messages:
        content = m.get("content")
        if m.get("role") == "tool" and isinstance(content, str) and len(content) > TOOL_RESULT_SHORT:
            m = {**m, "content": content[:TOOL_RESULT_SHORT] + " ...(shortened to keep the prompt small)"}
        out.append(m)
    return out


def fit(system: list[dict], history: list[dict], current: list[dict], tools: list[dict],
        target: int = PROMPT_TARGET, limit: int = PROMPT_TOKEN_LIMIT) -> list[dict]:
    """The messages for one call, estimated under `limit` tokens with tools included; raises PromptTooLarge."""
    fixed = estimate_tokens(system) + estimate_tokens(tools) + estimate_tokens(current)
    kept = trim_history(history, budget=max(0, target - fixed))
    messages = [*system, *kept, *current]
    if estimate_tokens(messages) + estimate_tokens(tools) > limit:
        messages = [*system, *kept, *_shorten(current)]
    if estimate_tokens(messages) + estimate_tokens(tools) > limit:
        raise PromptTooLarge(f"prompt estimated above {limit} tokens even after trimming")
    return messages


def tool_names(request: str, state: dict) -> set[str]:
    """The tools this turn may need. Sticky: a tool used earlier in the conversation stays offered."""
    names = set(CORE_TOOLS)
    if (state.get("cart") or {}).get("items") or rules.is_edit(request):
        names.update(EDIT_TOOLS)
    if rules.is_history_request(request):
        names.add("order_history")
    if rules.wants_cancel(request):
        names.update(("cancel_order", "track_order", "order_history"))
    if _TRACK_RE.search(request):
        names.update(("track_order", "order_history"))
    if _BILL_RE.search(request):
        names.add("explain_bill")
    if rules.is_eatlist_request(request):
        names.update(("list_eatlists", "save_eatlist", "reorder_eatlist"))
    if _ISSUE_RE.search(request):
        names.update(("report_issue", "order_history"))
    names.update(state.get("tools_used") or [])
    return names - set(NEVER_OFFERED)


def select_tools(specs: list[dict], request: str, state: dict) -> list[dict]:
    wanted = tool_names(request, state)
    return [s for s in specs if s["function"]["name"] in wanted]
