"""LLM providers, cost, daily budget, rate limits and prompt size (Day 3 provider update, Day 4 order).

No test calls a real LLM: the Anthropic SDK client is replaced by a fake that records the request and
returns a scripted final message, so the request shape and the cost maths are checked offline.
"""

from __future__ import annotations

import ast
import asyncio
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agent import window
from app.agent.anthropic_llm import MAX_TOKENS, AnthropicProvider, to_anthropic
from app.agent.genie import Genie
from app.agent.llm import LLMChain, LLMError, LLMResult, MockLLM, Usage, build_llm, price
from app.agent.mcp_link import McpLink
from app.agent.mock_brain import rule_brain
from app.config import Settings
from app.db import utcnow
from app.main import create_app
from app.models import GenieTurnUsage
from app.services import llm_usage

from .test_genie import Chat, of, parse_sse

APP = Path(__file__).resolve().parents[1] / "app"


# ------------------------------------------------------------------ conversion to the Messages API

def _call(i, name, args):
    return {"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_openai_history_converts_to_anthropic_blocks():
    msgs = [
        {"role": "system", "content": "rules"}, {"role": "system", "content": "context"},
        {"role": "assistant", "content": "stray reply before any user turn"},
        {"role": "user", "content": "dosa please"},
        {"role": "assistant", "content": "Looking.", "tool_calls": [_call("call_0", "search_restaurants", {"query": "dosa"}),
                                                                   _call("call_1", "view_cart", {})]},
        {"role": "tool", "tool_call_id": "call_0", "content": '{"count": 3}'},
        {"role": "tool", "tool_call_id": "call_1", "content": '{"items": []}'},
        {"role": "tool", "tool_call_id": "gone", "content": "orphan"},
        {"role": "assistant", "content": None, "tool_calls": [_call("call_0", "get_menu", {"restaurant_id": "R001"})]},
        # no result for this call (interrupted turn), then the next user message
        {"role": "user", "content": "make it two"},
    ]
    tools = [{"type": "function", "function": {"name": "view_cart", "description": "d", "parameters": {}}}]
    system, out, atools = to_anthropic(msgs, tools)
    assert system == "rules\n\ncontext"
    assert [m["role"] for m in out] == ["user", "assistant", "user", "assistant", "user"]
    a1 = out[1]["content"]
    assert a1[0] == {"type": "text", "text": "Looking."}
    assert [b["id"] for b in a1[1:]] == ["toolu_001", "toolu_002"]  # renumbered: "call_0" repeats later
    results = out[2]["content"]
    assert [(b["type"], b["tool_use_id"]) for b in results] == [("tool_result", "toolu_001"),
                                                                ("tool_result", "toolu_002")]  # orphan dropped
    assert out[3]["content"][0]["id"] == "toolu_003"
    last = out[4]["content"]
    assert last[0]["type"] == "tool_result" and last[0]["tool_use_id"] == "toolu_003" and last[0]["is_error"]
    assert last[1] == {"type": "text", "text": "make it two"}  # results first, then the user's words
    assert atools == [{"name": "view_cart", "description": "d",
                       "input_schema": {"type": "object", "properties": {}}}]


# ------------------------------------------------------------------ the provider with a fake SDK client

class FakeStream:
    def __init__(self, texts, final):
        self.texts, self.final = texts, final

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    @property
    def text_stream(self):
        async def gen():
            for t in self.texts:
                yield t
        return gen()

    async def get_final_message(self):
        return self.final


class FakeClient:
    def __init__(self, texts, final):
        self.requests = []
        outer = self

        class Messages:
            def stream(self, **kwargs):
                outer.requests.append(kwargs)
                return FakeStream(texts, final)

        self.messages = Messages()


def _final(stop="tool_use", blocks=(), input_tokens=1000, output_tokens=200, cache_read=0):
    return SimpleNamespace(stop_reason=stop, content=list(blocks),
                           usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                                                 cache_creation_input_tokens=0, cache_read_input_tokens=cache_read))


def _collect(provider, messages, tools):
    async def go():
        return [ev async for ev in provider.stream(messages, tools)]
    return asyncio.run(go())


def test_genie_nudge_after_a_reply_keeps_the_request_valid_for_claude():
    """Dev eval finding (Haiku 5.5, 19 turns): Genie's one-off ACT_NUDGE comes after the assistant's reply. Folded
    into the top-level system prompt it left the request ending on the assistant turn, and Claude rejected it
    ("does not support assistant message prefill"). It must reach Claude while the request ends with the user."""
    msgs = [{"role": "system", "content": "rules"},
            {"role": "user", "content": "paneer biryani"},
            {"role": "assistant", "content": "Which city?"},
            {"role": "system", "content": "Genie: do not ask the user anything; act."}]
    system, out, _ = to_anthropic(msgs, [])
    assert system == "rules"
    assert [m["role"] for m in out] == ["user", "assistant", "user"]  # ends with the user: no prefill
    assert out[-1]["content"] == [{"type": "text", "text": "<system-reminder>Genie: do not ask the user anything; act."
                                                           "</system-reminder>"}]


def test_system_note_after_a_user_turn_is_a_mid_conversation_system_message():
    msgs = [{"role": "system", "content": "rules"},
            {"role": "user", "content": "dosa"},
            {"role": "assistant", "content": None, "tool_calls": [_call("c1", "view_cart", {})]},
            {"role": "tool", "tool_call_id": "c1", "content": "{}"},
            {"role": "system", "content": "note"}]
    _, out, _ = to_anthropic(msgs, [])
    assert [m["role"] for m in out] == ["user", "assistant", "user", "system"]
    assert out[-1] == {"role": "system", "content": "note"}  # follows a user turn and is last: allowed


def test_anthropic_request_shape_tool_calls_and_cost():
    tool = SimpleNamespace(type="tool_use", id="toolu_x", name="search_restaurants", input={"query": "dosa"})
    client = FakeClient(["Let me ", "look."], _final(blocks=[SimpleNamespace(type="text", text="Let me look."), tool]))
    p = AnthropicProvider("k", "claude-haiku-5-5", client=client)
    events = _collect(p, [{"role": "system", "content": "S"}, {"role": "user", "content": "dosa"}],
                      [{"type": "function", "function": {"name": "search_restaurants", "parameters": {"type": "object"}}}])
    assert [v for k, v in events if k == "token"] == ["Let me ", "look."]
    result: LLMResult = events[-1][1]
    assert result.content == "Let me look."
    assert result.tool_calls == [{"id": "toolu_x", "name": "search_restaurants", "arguments": '{"query": "dosa"}'}]
    # published Claude Haiku 5.5 rates: $0.10 input, $0.50 output per million tokens
    assert result.usage.cost_usd == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1e6)
    assert result.usage.by_provider == {"anthropic": pytest.approx(0.0002)}
    req = client.requests[0]
    assert req["model"] == "claude-haiku-5-5" and req["max_tokens"] == MAX_TOKENS
    assert req["thinking"] == {"type": "disabled"} and req["output_config"] == {"effort": "low"}
    assert "temperature" not in req and "top_p" not in req  # Haiku 5.5 rejects sampling parameters
    assert req["system"].startswith("S\n\n") and req["messages"] == [{"role": "user", "content": [
        {"type": "text", "text": "dosa"}]}]
    assert req["tools"][0]["name"] == "search_restaurants"


def test_a_tool_call_cut_off_at_max_tokens_is_never_run():
    tool = SimpleNamespace(type="tool_use", id="t", name="add_to_cart", input={"dish_id": "D00"})
    p = AnthropicProvider("k", "claude-haiku-5-5", client=FakeClient([], _final(stop="max_tokens", blocks=[tool])))
    assert _collect(p, [{"role": "user", "content": "x"}], [])[-1][1].tool_calls == []


def test_a_refusal_before_any_text_lets_the_chain_fall_back():
    class Other:
        name, model = "openrouter", "m"

        async def stream(self, messages, tools):
            yield "token", "from fallback"
            yield "result", LLMResult(content="from fallback", usage=Usage(provider="openrouter", calls=1))

    refusing = AnthropicProvider("k", "claude-haiku-5-5", client=FakeClient([], _final(stop="refusal")))
    events = _collect(LLMChain([refusing, Other()]), [{"role": "user", "content": "x"}], [])
    assert events[-1][1].content == "from fallback"
    with pytest.raises(LLMError):
        _collect(LLMChain([refusing]), [{"role": "user", "content": "x"}], [])


def test_price_tables():
    assert price("anthropic", "claude-haiku-5-5", 50_000, 10_000) == pytest.approx((50_000 * 0.10 + 10_000 * 0.50) / 1e6)
    # above 100K prompt tokens Anthropic bills the long-context rate ($0.50 / $2.50)
    assert price("anthropic", "claude-haiku-5-5", 120_000, 1000) == pytest.approx((120_000 * 0.5 + 1000 * 2.5) / 1e6)
    # cache reads cost 0.1x the input rate
    assert price("anthropic", "claude-haiku-5-5", 0, 0, cache_read_tokens=50_000) == pytest.approx(50_000 * 0.01 / 1e6)
    u = Usage()
    u.add(Usage(cost_usd=0.002, provider="openrouter", calls=1, prompt_tokens=900))
    u.add(Usage(cost_usd=0.001, provider="anthropic", calls=1, by_provider={"anthropic": 0.001}, prompt_tokens=1200))
    assert u.by_provider == {"openrouter": 0.002, "anthropic": 0.001} and u.max_prompt_tokens == 1200
    assert u.calls_by_provider == {"openrouter": 1, "anthropic": 1}  # which provider served each call


def test_provider_order_follows_the_setting():
    keys = dict(_env_file=None, openrouter_api_key="a", anthropic_api_key="b", groq_api_key="c")
    # Groq free quota first, then Claude Haiku 5.5 (daily budget), OpenRouter last as the emergency reserve
    assert build_llm(Settings(**keys)).names == ["groq", "anthropic", "openrouter"]
    assert build_llm(Settings(**keys, llm_provider_order="anthropic,groq")).names == ["anthropic", "groq"]
    chain = build_llm(Settings(_env_file=None, anthropic_api_key="b"))
    assert chain.model_label == "anthropic:claude-haiku-5-5" and chain.without("anthropic") is None
    assert build_llm(Settings(_env_file=None)) is None
    assert Settings(**keys).feature_status()["llm"] == "enabled: groq > anthropic > openrouter"
    both = build_llm(Settings(**keys, llm_model_primary="openai/gpt-oss-120b", llm_model_fallback="claude-haiku-5-5"))
    assert both.model_label == ("groq:openai/gpt-oss-120b > anthropic:claude-haiku-5-5 > "
                                "openrouter:openai/gpt-oss-120b")  # PRIMARY = the open model, FALLBACK = Claude
    assert both.fallback_on_rate_limit is True
    assert build_llm(Settings(**keys, llm_fallback_on_429=False)).without("anthropic").fallback_on_rate_limit is False


def _sse(*chunks: dict) -> bytes:
    return b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n"


def _patch_http(monkeypatch, handler):
    import httpx

    from app.agent import llm as llm_mod

    real = httpx.AsyncClient
    monkeypatch.setattr(llm_mod.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def _drain(provider):
    async def run():
        return [ev async for ev in provider.stream([{"role": "user", "content": "hi"}], [])]
    return asyncio.run(run())


class FakeClock:
    """Time that moves only when the code sleeps, so waits can be asserted exactly."""

    def __init__(self) -> None:
        self.t, self.waits = 1000.0, []

    def __call__(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.waits.append(round(s, 3))
        self.t += s


def _groq(clock, **kw):
    from app.agent.llm import OpenAICompatProvider

    return OpenAICompatProvider("groq", "k", "openai/gpt-oss-120b", sleep=clock.sleep, clock=clock, **kw)


def _ok(text="ok", headers=None, cost=None):
    import httpx

    usage = {"prompt_tokens": 10, "completion_tokens": 2, **({"cost": cost} if cost is not None else {})}
    return httpx.Response(200, headers=headers or {}, content=_sse({"choices": [{"delta": {"content": text}}]},
                                                                   {"choices": [], "usage": usage}))


def test_groq_short_429_is_waited_out_then_succeeds(monkeypatch):
    import httpx

    calls, clock = [], FakeClock()

    def handler(request):
        calls.append(1)
        if len(calls) <= 2:
            return httpx.Response(429, headers={"retry-after": "3"}, json={"error": "rate limited"})
        return _ok()

    _patch_http(monkeypatch, handler)
    events = _drain(_groq(clock, retries_on_429=2, max_wait_s=15))
    assert len(calls) == 3 and clock.waits == [3.0, 3.0]
    result = events[-1][1]
    assert result.content == "ok" and result.usage.calls_by_provider == {"groq": 1}


def test_groq_daily_quota_hands_over_at_once_and_is_skipped_until_it_resets(monkeypatch):
    """Retry-After 864 s (requests per day used up): no waiting, straight to the next provider (Claude in
    production), and the next turn does not even spend a request on Groq until the quota frees up."""
    import httpx

    from app.agent.llm import LLMChain, OpenAICompatProvider

    seen, clock = [], FakeClock()

    def handler(request):
        seen.append(request.url.host)
        if "groq" in request.url.host:
            return httpx.Response(429, headers={"retry-after": "864"}, json={"error": "requests per day"})
        return _ok("from the next provider", cost=0.00001)

    _patch_http(monkeypatch, handler)
    chain = LLMChain([_groq(clock, retries_on_429=2, max_wait_s=15), OpenAICompatProvider("openrouter", "k", "m")])
    first = _drain(chain)
    assert clock.waits == [] and seen == ["api.groq.com", "openrouter.ai"]
    assert first[-1][1].content == "from the next provider" and first[-1][1].usage.rate_limit_wait_ms == 0
    _drain(chain)
    assert seen.count("api.groq.com") == 1  # skipped while limited: no request spent on a sure 429
    clock.t += 900
    _drain(chain)
    assert seen.count("api.groq.com") == 2  # tried again once the quota freed up


def test_eval_mode_never_moves_a_rate_limited_call_to_a_paid_provider(monkeypatch):
    import httpx

    from app.agent.llm import LLMChain, OpenAICompatProvider, RateLimited

    seen, clock = [], FakeClock()

    def handler(request):
        seen.append(request.url.host)
        if "groq" in request.url.host:
            return httpx.Response(429, headers={"retry-after": "864"}, json={"error": "requests per day"})
        return _ok(cost=0.00001)

    _patch_http(monkeypatch, handler)
    chain = LLMChain([_groq(clock, retries_on_429=2, max_wait_s=15), OpenAICompatProvider("openrouter", "k", "m")],
                     fallback_on_rate_limit=False)
    with pytest.raises(RateLimited):
        _drain(chain)
    assert "openrouter.ai" not in seen


def test_eval_mode_still_falls_back_on_a_hard_error(monkeypatch):
    import httpx

    from app.agent.llm import LLMChain, OpenAICompatProvider

    clock = FakeClock()

    def handler(request):
        if "groq" in request.url.host:
            return httpx.Response(500, json={"error": "server error"})
        return _ok("from openrouter", cost=0.00001)

    _patch_http(monkeypatch, handler)
    chain = LLMChain([_groq(clock), OpenAICompatProvider("openrouter", "k", "m")], fallback_on_rate_limit=False)
    events = _drain(chain)
    assert events[-1][1].content == "from openrouter" and events[-1][1].usage.calls_by_provider == {"openrouter": 1}


def test_patient_eval_pacing_waits_out_a_long_retry_after(monkeypatch):
    """Evals set LLM_MAX_429_WAIT_S high: the run waits for Groq and reports the wait separately."""
    import httpx

    calls, clock = [], FakeClock()

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "864"}, json={"error": "requests per day"})
        return _ok()

    _patch_http(monkeypatch, handler)
    events = _drain(_groq(clock, retries_on_429=50, max_wait_s=3 * 3600))
    assert clock.waits == [864.0] and events[-1][1].usage.calls_by_provider == {"groq": 1}


def test_low_token_budget_pauses_the_next_call_instead_of_provoking_a_429(monkeypatch):
    clock = FakeClock()

    def handler(request):
        return _ok(headers={"x-ratelimit-remaining-tokens": "1200", "x-ratelimit-reset-tokens": "7.5s"})

    _patch_http(monkeypatch, handler)
    groq = _groq(clock, max_wait_s=15)
    _drain(groq)
    assert clock.waits == []
    _drain(groq)
    assert clock.waits == [7.5] and groq.waited_ms == 7500


def test_chain_reports_waits_of_a_provider_that_then_failed(monkeypatch):
    import httpx

    from app.agent.llm import LLMChain, OpenAICompatProvider

    calls, clock = [], FakeClock()

    def handler(request):
        if "groq" in request.url.host:
            calls.append(1)
            return httpx.Response(429, headers={"x-ratelimit-reset-tokens": "4s"}, json={"error": "tokens per minute"})
        return _ok("from openrouter", cost=0.00001)

    _patch_http(monkeypatch, handler)
    chain = LLMChain([_groq(clock, retries_on_429=2, max_wait_s=15), OpenAICompatProvider("openrouter", "k", "m")])
    events = _drain(chain)
    assert len(calls) == 3 and clock.waits == [4.0, 4.0]
    assert events[-1][1].usage.rate_limit_wait_ms == 8000  # Groq's waits are reported, not hidden


def test_retry_after_parsing():
    from app.agent.llm import retry_after_seconds

    assert retry_after_seconds({"retry-after": "7"}) == 7.0
    assert retry_after_seconds({"x-ratelimit-reset-tokens": "7.66s"}) == pytest.approx(7.66)
    assert retry_after_seconds({"x-ratelimit-reset-requests": "120ms"}) == 0.5  # floor
    assert retry_after_seconds({}) == 2.0
    assert retry_after_seconds({"retry-after": "864"}) == 60.0  # default cap
    assert retry_after_seconds({"retry-after": "864"}, cap=None) == 864.0  # the provider compares it to its limit


# ------------------------------------------------------------------ daily budget, health, rate limits

@pytest.fixture
def fresh(tmp_path):
    """A separate app and database per test, so recorded spend and turn rows never leak between tests."""

    def make(**overrides):
        s = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'llm.db').as_posix()}", **overrides)
        return create_app(s)

    return make


def _token(c, **profile):
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 5000, **profile}
    return {"Authorization": f"Bearer {c.post('/api/eval/token', json=body).json()['token']}"}


def _spend(app, usd, user_id=1, when=None):
    with app.state.SessionLocal() as db:
        db.add(GenieTurnUsage(user_id=user_id, ip_hash="x", anthropic_cost_usd=usd, cost_usd=usd,
                              created_at=when or utcnow()))
        db.commit()


def test_health_says_when_groq_is_paused_for_its_daily_quota_and_lists_the_ip_limits(fresh):
    app = fresh(llm_daily_budget_usd=0.30, genie_rate_per_ip_per_min=30)
    clock = FakeClock()
    groq = SimpleNamespace(name="groq", model="gpt-oss-120b", clock=clock, resume_at=clock() + 3600)
    with TestClient(app) as c:
        app.state.genie_llm = LLMChain([groq, SimpleNamespace(name="anthropic", model="claude-haiku-5-5")])
        llm = c.get("/api/health").json()["llm"]
        assert llm["rate_limited_for_s"] == {"groq": 3600} and "rate limited, skipped for now: groq" in llm["status"]
        assert llm["daily_budget_usd"] == 0.30 and llm["budget_reached"] is False
        assert llm["rate_limits_per_minute"]["ip"] == 30
        clock.t += 3601  # the quota frees up: no longer reported
        assert c.get("/api/health").json()["llm"]["rate_limited_for_s"] == {}


def test_budget_reached_skips_anthropic_and_health_says_so(fresh):
    app = fresh(llm_daily_budget_usd=0.50)
    with TestClient(app) as c:
        h = _token(c)
        app.state.genie_llm = LLMChain([SimpleNamespace(name="openrouter", model="gpt-oss"),
                                        SimpleNamespace(name="anthropic", model="claude-haiku-5-5")])
        llm = c.get("/api/health").json()["llm"]
        assert llm["budget_reached"] is False and llm["active"] == ["openrouter", "anthropic"]
        _spend(app, 0.30, when=utcnow() - timedelta(days=1))  # yesterday does not count
        _spend(app, 0.51)
        body = c.get("/api/health").json()
        assert body["llm"]["budget_reached"] is True and body["llm"]["active"] == ["openrouter"]
        assert body["llm"]["anthropic_spent_today_usd"] == pytest.approx(0.51)
        assert "Anthropic skipped: daily budget reached" in body["features"]["llm"]
        assert "key" not in json.dumps(body["llm"]).lower().replace("no other provider key", "")
        # Anthropic-only server: Genie says the AI budget is used up (and still answers)
        app.state.genie_llm = LLMChain([SimpleNamespace(name="anthropic", model="claude-haiku-5-5")])
        r = c.post("/api/genie/chat", headers=h, json={"message": "masala dosa please"})
        ev = parse_sse(r.text)
        assert "budget" in ev[0]["llm_note"]
        assert "budget for today is used up" in "".join(e["text"] for e in ev if e["event"] == "token")
        assert "paused" in c.get("/api/health").json()["features"]["llm"]


def test_budget_day_is_india_time():
    from datetime import datetime, timezone
    # 20:00 UTC on 22 Dec is 01:30 IST on 23 Dec: the budget day started at 18:30 UTC
    start = llm_usage.day_start_utc(datetime(2026, 12, 22, 20, 0, tzinfo=timezone.utc))
    assert start == datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc)


def test_each_turn_records_its_cost(fresh):
    app = fresh()
    with TestClient(app) as c:
        h = _token(c)
        app.state.genie_llm = MockLLM(rule_brain)
        r = c.post("/api/genie/chat", headers=h, json={"message": "masala dosa please"})
        done = [e for e in parse_sse(r.text) if e["event"] == "done"][0]
        with app.state.SessionLocal() as db:
            row = db.query(GenieTurnUsage).one()
        assert row.turn == 1 and row.llm_calls == done["usage"]["llm_calls"] > 0
        assert row.prompt_tokens == done["usage"]["prompt_tokens"] and row.provider == "mock"
        assert row.max_prompt_tokens == done["usage"]["max_prompt_tokens"] < window.PROMPT_TOKEN_LIMIT
        assert len(row.ip_hash) == 64 and "testclient" not in row.ip_hash  # hashed, never the raw IP


def test_rate_limit_per_user_and_per_ip(fresh):
    app = fresh(genie_rate_per_user_per_min=2, genie_rate_per_ip_per_min=3)
    with TestClient(app) as c:
        app.state.genie_llm = MockLLM(rule_brain)
        h1, h2 = _token(c), _token(c)
        for _ in range(2):
            assert c.post("/api/genie/chat", headers=h1, json={"message": "hi"}).status_code == 200
        r = c.post("/api/genie/chat", headers=h1, json={"message": "hi"})
        assert r.status_code == 429 and r.json()["error"]["code"] == "GENIE_RATE_LIMITED"
        assert r.json()["error"]["details"]["scope"] == "user" and 1 <= int(r.headers["Retry-After"]) <= 60
        assert c.post("/api/genie/chat", headers=h2, json={"message": "hi"}).status_code == 200  # 3rd from this IP
        r = c.post("/api/genie/chat", headers=h2, json={"message": "hi"})
        assert r.status_code == 429 and r.json()["error"]["details"]["scope"] == "ip"
        with app.state.SessionLocal() as db:
            assert db.query(GenieTurnUsage).count() == 3  # refused requests write nothing


def test_client_ip_trusts_forwarded_for_only_behind_a_proxy():
    req = SimpleNamespace(headers={"x-forwarded-for": "6.6.6.6, 1.2.3.4"}, client=SimpleNamespace(host="10.0.0.1"))
    assert llm_usage.client_ip(req, Settings(_env_file=None)) == "10.0.0.1"
    assert llm_usage.client_ip(req, Settings(_env_file=None, trusted_proxy_hops=1)) == "1.2.3.4"  # not the forged one


# ------------------------------------------------------------------ prompt size and tool subset

def test_history_is_trimmed_by_tokens_at_turn_boundaries():
    big = "x" * 30_000  # about 12K estimated tokens per turn
    history = []
    for i in range(5):
        history += [{"role": "user", "content": f"turn {i}"}, {"role": "assistant", "content": big}]
    kept = window.trim_history(history)
    assert kept[0]["role"] == "user" and window.estimate_tokens(kept) <= window.HISTORY_TOKEN_BUDGET
    assert kept[-1] == history[-1] and len(kept) == 2


def test_fit_keeps_every_prompt_under_100k_or_refuses():
    system = [{"role": "system", "content": "s"}]
    history = [{"role": "user", "content": "old"}, {"role": "assistant", "content": "y" * 200_000}]
    current = [{"role": "user", "content": "now"}, {"role": "tool", "tool_call_id": "a", "content": "z" * 300_000}]
    msgs = window.fit(system, history, current, [])
    assert window.estimate_tokens(msgs) < window.PROMPT_TOKEN_LIMIT
    assert all(m["content"] != "old" for m in msgs)  # old history dropped first
    assert msgs[-1]["content"].endswith("(shortened to keep the prompt small)")
    with pytest.raises(window.PromptTooLarge):
        window.fit(system, [], [{"role": "user", "content": "u" * 400_000}], [])


def test_only_the_needed_tools_are_sent():
    assert window.tool_names("masala dosa under 300", {}) == set(window.CORE_TOOLS)
    assert {"update_cart_item", "suggest_swap"} <= window.tool_names("make it two", {})
    assert "order_history" in window.tool_names("my usual please", {})
    assert {"cancel_order", "track_order"} <= window.tool_names("cancel my order", {})
    assert "explain_bill" in window.tool_names("why is the delivery fee so high", {})
    assert "track_order" in window.tool_names("anything", {"tools_used": ["track_order", "place_order"]})
    for text in ("place the order now", "yes place it", "cancel"):
        assert "place_order" not in window.tool_names(text, {"tools_used": ["place_order"]})


def test_genie_offers_the_model_a_small_tool_set(client, new_user):
    from app.agent.prompt import LOCAL_TOOLS, MCP_TOOLS

    _, h = new_user(diet="veg", city="Bengaluru")
    mock = MockLLM(rule_brain)
    app = client.app
    old, app.state.genie_llm = app.state.genie_llm, mock
    try:
        chat = Chat(client, h)
        chat.say("masala dosa please")
        first = set(mock.seen_tools[0])
        assert first == set(window.CORE_TOOLS) and "place_order" not in first
        assert max(mock.seen_prompt_tokens) < window.PROMPT_TOKEN_LIMIT
    finally:
        app.state.genie_llm = old
    all_specs = [{"name": n} for n in MCP_TOOLS] + LOCAL_TOOLS
    assert len(first) < len(all_specs)


# ------------------------------------------------------------------ MCP and the commerce API never use an LLM

def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add(("." * node.level) + (node.module or ""))
    return names


def test_mcp_and_services_import_no_llm_code():
    files = [APP / "mcp_server.py", APP / "api" / "routes.py", *sorted((APP / "services").glob("*.py"))]
    for f in files:
        bad = {n for n in _imports(f) if "agent" in n or n.startswith("anthropic") or n.endswith("llm")}
        assert not bad, (f.name, bad)


def test_mcp_tools_run_with_an_llm_that_explodes(client, new_user):
    """Hidden tests drive our MCP with eval tokens: the whole order flow must work with no LLM at all."""

    class Tripwire:
        names, model_label = ["tripwire"], "tripwire"

        def without(self, name):
            return self

        async def stream(self, messages, tools):
            raise AssertionError("an LLM was called")
            yield  # pragma: no cover

    token, _ = new_user(diet="veg", city="Bengaluru", budget=5000)
    app = client.app
    old, app.state.genie_llm = app.state.genie_llm, Tripwire()

    async def flow():
        async with McpLink(token, app=app) as link:
            ok, found = await link.call("search_restaurants", {"query": "dosa"})
            rid = found["restaurants"][0]["id"]
            ok, menu = await link.call("get_menu", {"restaurant_id": rid, "safe_only": True})
            dish = next(d for cat in menu["categories"] for d in cat["dishes"] if d.get("safe", True))
            ok, _ = await link.call("add_to_cart", {"dish_id": dish["id"], "quantity": 1})
            ok, prev = await link.call("preview_order", {})
            ok, order = await link.call("place_order", {"confirmation_id": prev["confirmation_id"]})
            return ok, order

    try:
        ok, order = asyncio.run(flow())
    finally:
        app.state.genie_llm = old
    assert ok and order["order_id"].startswith("TW-")


def test_genie_without_llm_still_confirms_in_code(client, new_user):
    """With no provider at all, the code stages still answer (no crash, no LLM call)."""
    _, h = new_user()
    g = Genie(None)
    assert g.llm is None
    r = client.post("/api/genie/chat", headers=h, json={"message": "masala dosa please"})
    assert r.status_code == 200
