"""Claude Haiku 5.5 through the official Anthropic Python SDK, as one provider in Genie's LLM chain.

Genie keeps its conversation in the OpenAI chat format (system / user / assistant with tool_calls /
tool), because the fallbacks (Groq, OpenRouter) speak it. `to_anthropic()` converts that history to
the Messages API shape on every call:

- system messages before the conversation become the top-level `system` string. A later one (Genie's one-off
  "act, do not ask" nudge) must keep the request valid: Claude Haiku 5.5 takes no assistant prefill, so a request
  must end with a user turn, and a mid-conversation `role: "system"` message may only follow a user turn. After a
  user turn it stays a system message; after an assistant turn it goes on the user side as a <system-reminder>
  text block (the documented fallback), so the request still ends with the user;
- an assistant tool call becomes a `tool_use` block; its result (role "tool") becomes a `tool_result`
  block in the next user message, all results of one assistant message together, results first;
- tool ids are renumbered (toolu_001, ...) so ids from another provider, or a repeated "call_0",
  can never clash or break Anthropic's id format; an unanswered tool_use gets an error result and an
  orphan result is dropped, so a trimmed or interrupted history is still a valid request.

Request settings, and why:
- thinking disabled, effort low: Genie's history is trimmed every turn (not append-only), and
  Claude Haiku 5.5 checks that a replayed thinking block's prefix is unchanged. With thinking off
  there are no blocks to replay. The decisions that matter (confirmation, limits, allergens) are
  made in code anyway, and low effort keeps chat replies fast and cheap.
- no temperature/top_p: Claude Haiku 5.5 rejects non-default sampling parameters.
- max_tokens 4096: Genie replies are a few sentences plus small tool calls; the cap bounds the cost
  of a runaway reply (4096 x $0.50 per million = $0.002). A cut-off tool call is never run.
- eager_input_streaming stays off: tool inputs are tiny (ids, quantities), so buffering is invisible,
  and the API keeps validating each tool input against its schema before Genie sees it.
"""

from __future__ import annotations

import json

import anthropic

from .llm import LLMError, LLMResult, Usage, price

MAX_TOKENS = 4096
EFFORT = "low"
# For thinking-off routes the Anthropic guidance is to tell the model how to use tools and not to print tags.
TOOL_NOTE = ("When you use a tool, you may say a brief sentence first. If no tool can express what the user asked "
             "for, say so instead of guessing. Do not include internal or system XML tags in your response.")


def to_anthropic(messages: list[dict], tools: list[dict]) -> tuple[str, list[dict], list[dict]]:
    """OpenAI-style messages and tools -> (system, messages, tools) for the Messages API."""
    system_parts: list[str] = []
    out: list[dict] = []
    open_calls: list[list[str]] = []  # [old id, new id] of the last assistant message, consumed by its results
    n = 0

    def push(role: str, blocks: list[dict]) -> None:
        if out and out[-1]["role"] == role and isinstance(out[-1]["content"], list):
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": list(blocks)})

    for m in messages:
        role = m.get("role")
        content = m.get("content")
        if role == "system":
            if not content:
                continue
            if not out:  # before the conversation: part of the top-level system prompt
                system_parts.append(str(content))
            elif out[-1]["role"] == "user":  # mid-conversation operator message, allowed right after a user turn
                out.append({"role": "system", "content": str(content)})
            else:  # right after an assistant turn: a system message (or ending on the assistant) would be a 400
                push("user", [{"type": "text", "text": f"<system-reminder>{content}</system-reminder>"}])
        elif role == "user":
            if content and str(content).strip():
                push("user", [{"type": "text", "text": str(content)}])
        elif role == "assistant":
            blocks: list[dict] = []
            if content and str(content).strip():
                blocks.append({"type": "text", "text": str(content)})
            open_calls = []
            for call in m.get("tool_calls") or []:
                fn = call.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = {}
                n += 1
                new_id = f"toolu_{n:03d}"
                open_calls.append([call.get("id") or new_id, new_id])
                blocks.append({"type": "tool_use", "id": new_id, "name": fn.get("name") or "unknown",
                               "input": args if isinstance(args, dict) else {}})
            if blocks:
                push("assistant", blocks)
        elif role == "tool":
            match = next((c for c in open_calls if c[0] == m.get("tool_call_id")), None)
            if match is None:
                continue  # orphan result (its call was trimmed away): the API would reject it
            open_calls.remove(match)
            push("user", [{"type": "tool_result", "tool_use_id": match[1], "content": str(content or "")}])

    _answer_every_tool_use(out)
    while out and out[0]["role"] != "user":  # a conversation starts with the user
        out.pop(0)
    atools = []
    for t in tools:
        fn = t.get("function") or t
        schema = dict(fn.get("parameters") or {})
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        atools.append({"name": fn["name"], "description": fn.get("description") or "", "input_schema": schema})
    return "\n\n".join(system_parts), out, atools


def _answer_every_tool_use(out: list[dict]) -> None:
    """Each tool_use must be answered by a tool_result at the start of the next user message."""
    i = 0
    while i < len(out):
        m = out[i]
        ids = [b["id"] for b in m["content"] if m["role"] == "assistant" and b["type"] == "tool_use"]
        if ids:
            if i + 1 >= len(out) or out[i + 1]["role"] != "user":
                out.insert(i + 1, {"role": "user", "content": []})
            nxt = out[i + 1]["content"]
            have = {b.get("tool_use_id") for b in nxt if b["type"] == "tool_result"}
            missing = [{"type": "tool_result", "tool_use_id": x, "is_error": True,
                        "content": "No result was recorded for this call."} for x in ids if x not in have]
            results = [b for b in nxt if b["type"] == "tool_result"] + missing
            out[i + 1]["content"] = results + [b for b in nxt if b["type"] != "tool_result"]
        i += 1


def _api_message(err: anthropic.APIStatusError) -> str:
    body = err.body if isinstance(err.body, dict) else {}
    msg = (body.get("error") or {}).get("message") if isinstance(body.get("error"), dict) else None
    return str(msg or err.message)[:240]


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, key: str, model: str, client: anthropic.AsyncAnthropic | None = None) -> None:
        self.model = model
        # The key is passed explicitly (from settings, i.e. the environment); it is never logged.
        self.client = client or anthropic.AsyncAnthropic(api_key=key, timeout=60.0, max_retries=2)

    async def stream(self, messages: list[dict], tools: list[dict]):
        system, msgs, atools = to_anthropic(messages, tools)
        system = f"{system}\n\n{TOOL_NOTE}" if system else TOOL_NOTE
        kwargs: dict = {"model": self.model, "max_tokens": MAX_TOKENS, "system": system, "messages": msgs,
                        "thinking": {"type": "disabled"}, "output_config": {"effort": EFFORT}}
        if atools:
            kwargs["tools"] = atools
        result = LLMResult()
        try:
            async with self.client.messages.stream(**kwargs) as stream:
                async for text in stream.text_stream:
                    if text:
                        result.content += text
                        yield "token", text
                final = await stream.get_final_message()
        except anthropic.APIStatusError as err:  # 4xx/5xx, also an error event mid-stream
            # the API's own message (e.g. which field was invalid) is kept: it never contains the key
            raise LLMError(f"HTTP {err.status_code}: {type(err).__name__}: {_api_message(err)}") from err
        except anthropic.APIConnectionError as err:  # includes timeouts
            raise LLMError(type(err).__name__) from err

        if final.stop_reason == "refusal":
            if not result.content:
                raise LLMError("refusal")  # nothing shown yet: the chain may try the next provider
        elif not (final.stop_reason == "max_tokens" and any(b.type == "tool_use" for b in final.content)):
            # a tool call cut off at max_tokens may parse as a partial object: never run it
            result.tool_calls = [{"id": b.id, "name": b.name, "arguments": json.dumps(b.input)}
                                 for b in final.content if b.type == "tool_use"]
        u = final.usage
        fresh = int(u.input_tokens or 0)
        write = int(getattr(u, "cache_creation_input_tokens", 0) or 0)
        read = int(getattr(u, "cache_read_input_tokens", 0) or 0)
        out_tokens = int(u.output_tokens or 0)
        cost = price(self.name, self.model, fresh, out_tokens, write, read)
        result.usage = Usage(prompt_tokens=fresh + write + read, completion_tokens=out_tokens, cost_usd=cost,
                             calls=1, provider=self.name, model=self.model, cost_exact=False,
                             by_provider={self.name: cost}, calls_by_provider={self.name: 1},
                             max_prompt_tokens=fresh + write + read)
        yield "result", result
