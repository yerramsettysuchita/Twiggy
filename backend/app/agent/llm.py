"""LLM access for Genie: a chain of providers, a mock for tests.

Order (LLM_PROVIDER_ORDER, default), cheapest first: Groq free tier > OpenRouter (both run the open model
LLM_MODEL_PRIMARY, default openai/gpt-oss-120b) > Anthropic (LLM_MODEL_FALLBACK, default Claude Haiku 5.5,
anthropic_llm.py) > OpenRouter (the same open model, an emergency reserve), each only if its key is set.

Rate limits (Groq free tier: 100 requests a day and about 8K tokens a minute per model):
- A 429 whose Retry-After is short (at most LLM_MAX_429_WAIT_S) is waited out, up to LLM_RETRIES_ON_429 times.
- A long one (the daily quota is used up) is not waited for: the provider raises RateLimited at once, remembers
  when it may be called again (resume_at) and is skipped without spending a request until then.
- After every answer the provider reads x-ratelimit-remaining-tokens; when the minute's tokens are nearly gone
  it pauses its next call until x-ratelimit-reset-tokens instead of provoking a 429.
- LLM_FALLBACK_ON_429 (default true) decides whether a RateLimited provider hands over to the next one. Evals
  turn it off, so a rate limit is never paid for on another provider; hard errors still fall back.
The chain falls back only if the current provider fails before any token was streamed (otherwise the user would
see a half answer twice). When the daily Anthropic budget is spent, the route asks for `chain.without("anthropic")`
and Genie runs on the other providers.

Keys come from the environment and are never logged; error messages carry the provider name and
HTTP status only. Every call reports tokens and cost, also per provider (the daily budget counts
Anthropic spend only). OpenRouter returns the exact cost per call (usage.cost); other providers are
priced from the published rates below.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field

import httpx

from ..config import Settings

DEFAULT_MODEL = "openai/gpt-oss-120b"
ANTHROPIC_MODEL = "claude-haiku-5-5"
# USD per million tokens (input, output).
# Anthropic: published Claude Haiku 5.5 rates for prompts up to 100K tokens ($0.10 / $0.50); longer prompts are
# billed at $0.50 / $2.50 (LONG_PROMPT below). Genie keeps every prompt under 100K tokens (window.py).
# OpenRouter: its public /models list (22 Dec 2026). Groq: an estimate to check against groq.com/pricing.
PRICES = {
    ("anthropic", "claude-haiku-5-5"): (0.10, 0.50),
    ("openrouter", "openai/gpt-oss-120b"): (0.037, 0.17),
    ("groq", "openai/gpt-oss-120b"): (0.15, 0.60),
}
LONG_PROMPT = {("anthropic", "claude-haiku-5-5"): (100_000, 0.50, 2.50)}  # (threshold, input, output)
# Prompt caching multipliers on the input rate (Anthropic): 5 minute cache write 1.25x, cache read 0.1x.
CACHE_WRITE, CACHE_READ = 1.25, 0.10
RETRY_AFTER_CAP_S = 60.0
ENDPOINTS = {"groq": "https://api.groq.com/openai/v1/chat/completions",
             "openrouter": "https://openrouter.ai/api/v1/chat/completions"}


class LLMError(Exception):
    pass


class RateLimited(LLMError):
    """The provider is rate limited for longer than we are willing to wait (or retries ran out)."""

    def __init__(self, provider: str, wait_s: float) -> None:
        super().__init__(f"{provider} rate limited, next call allowed in {wait_s:.0f}s")
        self.provider, self.wait_s = provider, wait_s


def price(provider: str, model: str, prompt_tokens: int, completion_tokens: int,
          cache_write_tokens: int = 0, cache_read_tokens: int = 0) -> float:
    """USD for one call from the published per-million rates. prompt_tokens excludes cached tokens."""
    pin, pout = PRICES.get((provider, model), (0.0, 0.0))
    long = LONG_PROMPT.get((provider, model))
    if long and prompt_tokens + cache_write_tokens + cache_read_tokens > long[0]:
        pin, pout = long[1], long[2]
    return (prompt_tokens * pin + cache_write_tokens * pin * CACHE_WRITE + cache_read_tokens * pin * CACHE_READ
            + completion_tokens * pout) / 1e6


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0
    provider: str = ""
    model: str = ""
    cost_exact: bool = True
    by_provider: dict[str, float] = field(default_factory=dict)  # USD per provider (the budget counts "anthropic")
    calls_by_provider: dict[str, int] = field(default_factory=dict)  # which provider served each LLM call
    rate_limit_wait_ms: int = 0  # time spent waiting out 429s (so latency can be reported with and without it)
    max_prompt_tokens: int = 0  # the largest single prompt this turn (must stay under 100K)

    def add(self, other: "Usage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.cost_usd += other.cost_usd
        self.calls += other.calls
        self.provider, self.model = other.provider or self.provider, other.model or self.model
        self.cost_exact = self.cost_exact and other.cost_exact
        for name, usd in (other.by_provider or ({other.provider: other.cost_usd} if other.provider else {})).items():
            self.by_provider[name] = self.by_provider.get(name, 0.0) + usd
        for name, n in (other.calls_by_provider or ({other.provider: other.calls} if other.provider else {})).items():
            self.calls_by_provider[name] = self.calls_by_provider.get(name, 0) + n
        self.max_prompt_tokens = max(self.max_prompt_tokens, other.max_prompt_tokens, other.prompt_tokens)
        self.rate_limit_wait_ms += other.rate_limit_wait_ms

    def as_dict(self) -> dict:
        return {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens,
                "cost_usd": round(self.cost_usd, 6), "llm_calls": self.calls, "provider": self.provider,
                "model": self.model, "cost_exact": self.cost_exact,
                "cost_by_provider": {k: round(v, 6) for k, v in self.by_provider.items()},
                "calls_by_provider": dict(self.calls_by_provider), "rate_limit_wait_ms": self.rate_limit_wait_ms,
                "max_prompt_tokens": self.max_prompt_tokens}


@dataclass
class LLMResult:
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)  # [{"id", "name", "arguments": str}]
    usage: Usage = field(default_factory=Usage)

    def as_message(self) -> dict:
        msg: dict = {"role": "assistant", "content": self.content or None}
        if self.tool_calls:
            msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                  "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
                                 for c in self.tool_calls]
        return msg


class OpenAICompatProvider:
    """Groq or OpenRouter: the OpenAI chat-completions protocol with tool calling, streamed over httpx."""

    MIN_TOKENS_LEFT = 3000  # pause the next call when fewer tokens than this remain in the minute (one prompt)

    def __init__(self, name: str, key: str, model: str, retries_on_429: int = 0,
                 max_wait_s: float = RETRY_AFTER_CAP_S, sleep=asyncio.sleep, clock=time.monotonic) -> None:
        self.name, self.key, self.model = name, key, model
        self.retries_on_429, self.max_wait_s, self.sleep, self.clock = retries_on_429, max_wait_s, sleep, clock
        self.waited_ms = 0  # rate-limit waits during the latest stream() call
        self.resume_at = 0.0  # clock() time before which a call would only be refused again

    async def _pause_if_limited(self) -> None:
        pause = self.resume_at - self.clock()
        if pause <= 0:
            return
        if pause > self.max_wait_s:  # e.g. the daily quota: hand over now, spend no request on a sure 429
            raise RateLimited(self.name, pause)
        await self.sleep(pause)
        self.waited_ms += int(pause * 1000)

    def _note_limits(self, headers) -> None:
        """After a success: if the minute's token budget is nearly spent, hold the next call until it resets."""
        try:
            left = int(headers.get("x-ratelimit-remaining-tokens", ""))
        except ValueError:
            return
        if left < self.MIN_TOKENS_LEFT:
            reset = retry_after_seconds({"x-ratelimit-reset-tokens": headers.get("x-ratelimit-reset-tokens", "")},
                                        cap=None)
            self.resume_at = max(self.resume_at, self.clock() + reset)

    async def stream(self, messages: list[dict], tools: list[dict]):
        payload: dict = {"model": self.model, "messages": messages, "temperature": 0.2, "stream": True,
                         "stream_options": {"include_usage": True}}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if "gpt-oss" in self.model:  # keep hidden reasoning short: cheaper and faster
            if self.name == "groq":
                payload["reasoning_effort"] = "low"
            else:
                payload["reasoning"] = {"effort": "low"}
        if self.name == "openrouter":
            payload["usage"] = {"include": True}
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        if self.name == "openrouter":
            headers["X-Title"] = "Twiggy Genie"
        result = LLMResult()
        calls: dict[int, dict] = {}
        usage_raw: dict = {}
        self.waited_ms = 0
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0)) as http:
            for attempt in range(self.retries_on_429 + 1):
                await self._pause_if_limited()  # nothing was streamed yet, so a wait is invisible to the user
                resp = await http.send(http.build_request("POST", ENDPOINTS[self.name], json=payload, headers=headers),
                                       stream=True)
                if resp.status_code == 429:
                    wait = retry_after_seconds(resp.headers, cap=None)
                    self.resume_at = self.clock() + wait
                    await resp.aclose()
                    if attempt < self.retries_on_429 and wait <= self.max_wait_s:
                        continue  # the pause happens at the top of the loop
                    raise RateLimited(self.name, wait)
                self._note_limits(resp.headers)
                break
            try:
                if resp.status_code != 200:
                    body = (await resp.aread())[:300].decode(errors="replace")
                    raise LLMError(f"HTTP {resp.status_code}: {body}")
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if chunk.get("error"):
                        raise LLMError(str(chunk["error"])[:200])
                    usage_raw = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage") or usage_raw
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            result.content += delta["content"]
                            yield "token", delta["content"]
                        for tc in delta.get("tool_calls") or []:
                            slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                            slot["id"] = tc.get("id") or slot["id"]
                            fn = tc.get("function") or {}
                            slot["name"] += fn.get("name") or ""
                            slot["arguments"] += fn.get("arguments") or ""
            finally:
                await resp.aclose()
        result.tool_calls = [dict(c, id=c["id"] or f"call_{i}") for i, c in sorted(calls.items()) if c["name"]]
        u = Usage(prompt_tokens=int(usage_raw.get("prompt_tokens") or 0),
                  completion_tokens=int(usage_raw.get("completion_tokens") or 0), calls=1,
                  provider=self.name, model=self.model)
        if usage_raw.get("cost") is not None:
            u.cost_usd = float(usage_raw["cost"])
        else:
            u.cost_usd = price(self.name, self.model, u.prompt_tokens, u.completion_tokens)
            u.cost_exact = False
        u.max_prompt_tokens = u.prompt_tokens
        u.calls_by_provider = {self.name: 1}
        result.usage = u
        yield "result", result


class LLMChain:
    """Streams one completion. Yields ("token", str) events and finally ("result", LLMResult)."""

    def __init__(self, providers: list, fallback_on_rate_limit: bool = True) -> None:
        if not providers:
            raise LLMError("no LLM provider configured")
        self.providers = providers
        self.fallback_on_rate_limit = fallback_on_rate_limit

    @property
    def names(self) -> list[str]:
        return [p.name for p in self.providers]

    @property
    def model_label(self) -> str:
        return " > ".join(f"{p.name}:{p.model}" for p in self.providers)

    def without(self, name: str) -> "LLMChain | None":
        rest = [p for p in self.providers if p.name != name]
        return LLMChain(rest, self.fallback_on_rate_limit) if rest else None

    async def stream(self, messages: list[dict], tools: list[dict]) -> AsyncIterator[tuple[str, object]]:
        errors = []
        waited = 0  # 429 waits on providers that then failed, carried into the result's usage
        for p in self.providers:
            streamed = False
            try:
                async for kind, value in p.stream(messages, tools):
                    if kind == "token":
                        streamed = True
                    if kind == "result":
                        value.usage.rate_limit_wait_ms += waited + getattr(p, "waited_ms", 0)
                    yield kind, value
                return
            except (LLMError, httpx.HTTPError) as err:
                waited += getattr(p, "waited_ms", 0)
                errors.append(f"{p.name}: {type(err).__name__}: {str(err)[:160]}")
                if streamed:
                    raise LLMError("; ".join(errors)) from err
                if isinstance(err, RateLimited) and not self.fallback_on_rate_limit:
                    raise  # evals: a rate limit is waited out or reported, never paid for on another provider
        raise LLMError("all providers failed: " + "; ".join(errors))


Brain = Callable[[list[dict], list[dict]], dict]


class MockLLM:
    """Deterministic stand-in for tests and CI evals. `brain(messages, tools)` returns
    {"content": str, "tool_calls": [{"name", "arguments": dict}]}; content is streamed word by word."""

    model_label = "mock:rule-brain"
    names = ["mock"]

    def __init__(self, brain: Brain) -> None:
        self.brain = brain
        self.calls = 0
        self.seen_tools: list[list[str]] = []  # tool names offered on each call (tests check the subset)
        self.seen_prompt_tokens: list[int] = []

    def without(self, name: str) -> "MockLLM":
        return self

    async def stream(self, messages: list[dict], tools: list[dict]):
        from .window import estimate_tokens

        self.calls += 1
        self.seen_tools.append([t["function"]["name"] for t in tools])
        prompt = estimate_tokens(messages) + estimate_tokens(tools)
        self.seen_prompt_tokens.append(prompt)
        out = self.brain(messages, tools)
        result = LLMResult(content=out.get("content", "") or "")
        for i, c in enumerate(out.get("tool_calls") or []):
            result.tool_calls.append({"id": f"mock_{self.calls}_{i}", "name": c["name"],
                                      "arguments": json.dumps(c.get("arguments") or {})})
        for word in result.content.split(" "):
            if word:
                yield "token", word + " "
        result.usage = Usage(prompt_tokens=prompt, completion_tokens=len(result.content) // 4 + 10, calls=1,
                             provider="mock", model="rule-brain", cost_usd=0.0, max_prompt_tokens=prompt)
        yield "result", result


def retry_after_seconds(headers, cap: float | None = RETRY_AFTER_CAP_S) -> float:
    """Seconds to wait after a 429: Retry-After, else Groq's x-ratelimit-reset-* ("7.66s", "1m2.5s", "120ms").
    Capped at `cap` (a minute by default; None = the server's own figure); 2 s if the server gives no hint."""
    def parse(text: str) -> float | None:
        text = (text or "").strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            pass
        total, ok = 0.0, False
        for num, unit in re.findall(r"([\d.]+)(ms|h|m|s)", text):
            total += float(num) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
            ok = True
        return total if ok else None

    value = parse(headers.get("retry-after", ""))
    if value is None:  # no Retry-After: wait for the later of the two resets (either limit may be the one hit)
        resets = [v for v in (parse(headers.get(k, "")) for k in ("x-ratelimit-reset-requests",
                                                                   "x-ratelimit-reset-tokens")) if v is not None]
        value = max(resets) if resets else None
    value = 2.0 if value is None else max(value, 0.5)
    return value if cap is None else min(value, cap)


def build_llm(settings: Settings) -> LLMChain | None:
    """Providers with a key, in LLM_PROVIDER_ORDER (default groq > anthropic > openrouter). None if no key:
    Genie then says clearly that its AI is off (code-only stages such as confirming a preview still work)."""
    providers: list = []
    for name in settings.llm_providers:
        if name == "groq":  # free tier: short 429s are waited out, a used-up daily quota hands over at once
            providers.append(OpenAICompatProvider("groq", settings.groq_api_key.strip(),
                                                  settings.llm_model_primary.strip() or DEFAULT_MODEL,
                                                  retries_on_429=max(0, settings.llm_retries_on_429),
                                                  max_wait_s=max(0.0, settings.llm_max_429_wait_s)))
        elif name == "openrouter":
            providers.append(OpenAICompatProvider("openrouter", settings.openrouter_api_key.strip(),
                                                  settings.llm_model_primary.strip() or DEFAULT_MODEL))
        elif name == "anthropic":
            from .anthropic_llm import AnthropicProvider

            providers.append(AnthropicProvider(settings.anthropic_api_key.strip(),
                                               settings.llm_model_fallback.strip() or ANTHROPIC_MODEL))
    return LLMChain(providers, fallback_on_rate_limit=settings.llm_fallback_on_429) if providers else None


def now_ms() -> float:
    return time.perf_counter() * 1000
