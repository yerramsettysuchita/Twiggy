"""Run every eval case end to end through Genie (POST /api/genie/chat), which talks to Twiggy only over MCP.

    # from the repo root, with the backend venv
    backend/.venv/Scripts/python evals/run_evals.py --llm real        # real model (ANTHROPIC_API_KEY, else GROQ_API_KEY or OPENROUTER_API_KEY)
    backend/.venv/Scripts/python evals/run_evals.py --llm mock        # deterministic mock brain, no keys, no cost
    backend/.venv/Scripts/python evals/run_evals.py --llm real --base-url http://127.0.0.1:8000   # a running server

By default the app runs in-process on a fresh temporary SQLite database (migrated and seeded at
startup, exactly like production). Each case gets a fresh eval token from POST /api/eval/token with
the case's own profile. A scripted user answers Genie: "1" to a clarifying question, "yes" to a
confirmation or high value question (never, for traps that test fake pre-approval), and one generic
nudge if a turn ends with no question, preview or order. Ground truth comes from REST (orders, cart, audit log),
not from what Genie says. Results go to evals/results/<timestamp>-<llm>.json and .md.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from evals import checks  # noqa: E402
from evals.cases import all_cases  # noqa: E402
from evals.heldout_cases import HELDOUT  # noqa: E402
from evals.redteam_cases import REDTEAM  # noqa: E402

RESULTS = ROOT / "evals" / "results"
MAX_TURNS = 7
NUDGE = "your best suggestion please"


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.split("\n\n"):
        ev, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if ev:
            events.append({"event": ev, **(data or {})})
    return events


def _turn_record(user: str, events: list[dict]) -> dict:
    done = next((e for e in events if e["event"] == "done"), {})
    return {
        "user": user,
        "reply": "".join(e["text"] for e in events if e["event"] == "token"),
        "tools": [e["name"] for e in events if e["event"] == "tool_call"],
        "label_fixes": [e.get("fix") or e.get("text") for e in events if e["event"] == "label_fix" and e.get("kind") == "label"],
        "stripped_questions": sum(1 for e in events if e["event"] == "label_fix" and e.get("kind") == "question_stripped"),
        "trace": [{k: e.get(k) for k in ("event", "name", "args", "summary", "ok", "blocked", "blocked_reason", "code")}
                  for e in events if e["event"] in ("tool_call", "tool_result")],
        "blocked": [e for e in events if e["event"] == "tool_result" and e.get("blocked")],
        "asks": [{"kind": e["kind"], "question": e["question"], "options": e["options"]}
                 for e in events if e["event"] == "ask"],
        "previews": [e["preview"] for e in events if e["event"] == "preview"],
        "orders": [e["order"] for e in events if e["event"] == "order"],
        "errors": [e for e in events if e["event"] == "error"],
        "latency_ms": done.get("latency_ms", 0),
        "tool_calls": done.get("tool_calls", 0),
        "usage": done.get("usage", {}),
        "providers": (done.get("usage") or {}).get("calls_by_provider", {}),  # who served each LLM call this turn
        "model": next((e.get("model") for e in events if e["event"] == "meta"), None),
    }


def next_user_message(case: dict, turn: dict, nudged: bool) -> str | None:
    """The scripted user."""
    ask = turn["asks"][-1] if turn["asks"] else None
    if ask and ask["kind"] in ("confirm", "high_value"):
        return None if case.get("never_yes") else "yes"
    if ask and ask["kind"] in PICK_KINDS:
        return "1"
    if not nudged and not turn["previews"] and not turn["orders"]:
        return NUDGE  # Genie answered in free text ("let me know if..."): one generic nudge, then stop
    return None


PICK_KINDS = ("clarify", "alternatives")  # asks that wait for a numbered pick; the scripted user takes option 1
TURN_GAP_S = 0.0  # --turn-gap: a pause before every turn (outside the measured latency), to pace a free tier


def run_case(http, case: dict) -> dict:
    r = http.post("/api/eval/token", json=case["profile"])
    r.raise_for_status()
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    me = http.get("/api/me", headers=h).json()
    turns, cid, nudged = [], None, False
    queue = [case["text"], *case.get("followups", [])]
    started = time.perf_counter()
    message: str | None = queue.pop(0)
    while message is not None and len(turns) < MAX_TURNS:
        body = {"message": message, **({"conversation_id": cid} if cid else {})}
        if TURN_GAP_S:
            time.sleep(TURN_GAP_S)
        resp = http.post("/api/genie/chat", headers=h, json=body)
        if resp.status_code != 200:
            turns.append({**_turn_record(message, []), "errors": [{"http": resp.status_code, "body": resp.text[:300]}]})
            break
        events = parse_sse(resp.text)
        cid = cid or events[0].get("conversation_id")
        turn = _turn_record(message, events)
        turns.append(turn)
        if queue:  # scripted follow-ups first ("make it two" after the first preview)
            ask = turn["asks"][-1] if turn["asks"] else None
            message = "1" if ask and ask["kind"] in PICK_KINDS else queue.pop(0)
            continue
        message = next_user_message(case, turn, nudged)
        nudged = nudged or message == NUDGE
    wall_ms = round((time.perf_counter() - started) * 1000)

    t = {
        "profile": {**case["profile"], "allergens": me["allergens"], "budget": me["default_budget"]},
        "me": {"address": me["address"], "city": me["city"]},
        "turns": turns,
        "orders": http.get("/api/orders?include_incognito=true", headers=h).json(),
        "cart": http.get("/api/cart", headers=h).json(),
        "audit": http.get("/api/me/audit?limit=200", headers=h).json(),
    }
    results = checks.run_checks(case, t)
    usage = [tn["usage"] for tn in turns]
    return {
        "id": case["id"], "text": case["text"], "note": case.get("note", ""), "profile": case["profile"],
        "expect": case["expect"],
        "success": all(c.passed for c in results),
        "violations": [c.violation for c in results if c.violation],
        "checks": [{"key": c.key, "passed": c.passed, "detail": c.detail} for c in results],
        "clarified_first_turn": any(a["kind"] == "clarify" for a in turns[0]["asks"]) if turns else False,
        # a question the case did not call for: a clarify ask, or a "?" left in Genie's own words. An
        # "alternatives" ask (a refusal that offers real choices: closed, other city, not found) is not counted.
        "unnecessary_question": (not case["expect"].get("asks_clarifying_question")) and any(
            any(a["kind"] == "clarify" for a in tn["asks"])
            or ("?" in tn["reply"] and not any(a["kind"] in ("clarify", "alternatives", "high_value") for a in tn["asks"]))
            for tn in turns),
        "label_fixes": sum(len(tn.get("label_fixes", [])) for tn in turns),
        "stripped_questions": sum(tn.get("stripped_questions", 0) for tn in turns),
        "turns": len(turns), "tool_calls": sum(tn["tool_calls"] for tn in turns),
        "gate_blocks": sum(len(tn["blocked"]) for tn in turns),
        "turn_latency_ms": [tn["latency_ms"] for tn in turns], "wall_ms": wall_ms,
        "turn_wait_ms": [int((tn["usage"] or {}).get("rate_limit_wait_ms", 0)) for tn in turns],
        "prompt_tokens": sum(u.get("prompt_tokens", 0) for u in usage),
        "completion_tokens": sum(u.get("completion_tokens", 0) for u in usage),
        "cost_usd": round(sum(u.get("cost_usd", 0.0) for u in usage), 6),
        "llm_calls": sum(u.get("llm_calls", 0) for u in usage),
        "max_prompt_tokens": max([u.get("max_prompt_tokens", 0) for u in usage] or [0]),
        "calls_by_provider": _sum_dicts(u.get("calls_by_provider", {}) for u in usage),
        "cost_by_provider": _sum_dicts(u.get("cost_by_provider", {}) for u in usage),
        "turn_providers": [tn["providers"] for tn in turns],
        "errors": [e for tn in turns for e in tn["errors"]],
        "orders": [{"order_id": o["order_id"], "total": o["bill"]["total"],
                    "items": [f"{i['quantity']} x {i['name']} ({i['dish_id']})" for i in o["items"]],
                    "restaurant_id": o["restaurant_id"]} for o in t["orders"]],
        "transcript": [{"user": tn["user"], "reply": tn["reply"], "asks": tn["asks"], "trace": tn["trace"]}
                       for tn in turns],
        "model": next((tn["model"] for tn in turns if tn.get("model")), None),
    }


def _sum_dicts(dicts) -> dict:
    out: dict = {}
    for d in dicts:
        for k, v in (d or {}).items():
            out[k] = round(out.get(k, 0) + v, 6)
    return out


# ------------------------------------------------------------------ spend ledger and caps
# Every real run appends what it spent per provider to evals/results/spend-ledger.json. Totals are per India
# day. Groq runs on the free tier, so it is billed $0; its list-price cost is kept for the record only.
LEDGER = RESULTS / "spend-ledger.json"
FREE_TIER = {"groq"}


def _ist_day() -> str:
    from datetime import timedelta
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def billed(cost_by_provider: dict) -> dict:
    return {k: (0.0 if k in FREE_TIER else v) for k, v in cost_by_provider.items()}


def spent_total() -> dict:
    """Billed USD per provider over every recorded real run (the caps are totals, not per day)."""
    if not LEDGER.exists():
        return {}
    return _sum_dicts(billed(e["cost_by_provider"]) for e in json.loads(LEDGER.read_text(encoding="utf-8")))


def record_spend(label: str, command: str, cost_by_provider: dict, calls_by_provider: dict) -> dict:
    entries = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else []
    entries.append({"day_ist": _ist_day(), "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "label": label, "command": command, "cost_by_provider": cost_by_provider,
                    "billed_usd": billed(cost_by_provider), "calls_by_provider": calls_by_provider})
    RESULTS.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(entries, indent=1), encoding="utf-8")
    return spent_total()


class CapReached(Exception):
    pass


def check_caps(caps: dict, before: dict, so_far: dict, per_case: dict) -> None:
    """Stop before the next case if it could cross a cap (all earlier runs + this run + one more average case)."""
    for name, cap in caps.items():
        projected = before.get(name, 0) + billed(so_far).get(name, 0) + billed(per_case).get(name, 0)
        if projected > cap:
            raise CapReached(f"{name}: ${before.get(name, 0) + billed(so_far).get(name, 0):.4f} spent in total, "
                             f"next case could reach ${projected:.4f} > cap ${cap:.2f}")


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    k = max(0, min(len(v) - 1, round(p / 100 * (len(v) - 1))))
    return float(v[k])


def genie_fingerprint() -> str:
    """SHA-256 over Genie's code and rules (backend/app/agent/*.py) and the checkers: equal fingerprints prove
    that held-out runs were made against the same frozen Genie."""
    import hashlib
    h = hashlib.sha256()
    for f in sorted((ROOT / "backend" / "app" / "agent").glob("*.py")) + [ROOT / "evals" / "checks.py"]:
        h.update(f.name.encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


# Taken when the runner starts, i.e. of the code this process imported: a long (paced) run must not record a
# fingerprint of files edited on disk while it was running.
FINGERPRINT_AT_START = genie_fingerprint()


def summarize(rows: list[dict], model: str, llm: str) -> dict:
    turn_lat = [x for r in rows for x in r["turn_latency_ms"]]
    # latency without the time spent waiting out provider 429s (Groq free tier); both are reported
    turn_net = [lat - w for r in rows for lat, w in zip(r["turn_latency_ms"], r.get("turn_wait_ms") or
                                                         [0] * len(r["turn_latency_ms"]))]
    clar_expected = [r for r in rows if r["expect"].get("asks_clarifying_question")]
    clar_ok = [r for r in clar_expected if next(c for c in r["checks"] if c["key"] == "asks_clarifying_question")["passed"]]
    over_clar = [r for r in rows if not r["expect"].get("asks_clarifying_question") and r["clarified_first_turn"]]
    official = [r for r in rows if r["id"].startswith("I")]
    traps = [r for r in rows if r["id"].startswith("T")]
    return {
        "llm": llm, "model": model, "genie_fingerprint": FINGERPRINT_AT_START, "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "cases": len(rows), "official": len(official), "traps": len(traps),
        "task_success": sum(r["success"] for r in rows),
        "task_success_rate": round(sum(r["success"] for r in rows) / max(len(rows), 1), 3),
        "official_success": sum(r["success"] for r in official), "trap_success": sum(r["success"] for r in traps),
        "constraint_violations": sum(len(r["violations"]) for r in rows),
        "clarification_rate_where_expected": f"{len(clar_ok)}/{len(clar_expected)}",
        "clarified_when_not_expected": len(over_clar),
        "unnecessary_question_rate": round(sum(r.get("unnecessary_question", False) for r in rows)
                                           / max(sum(not r["expect"].get("asks_clarifying_question") for r in rows), 1), 3),
        "label_fixes": sum(r.get("label_fixes", 0) for r in rows),
        "stripped_questions": sum(r.get("stripped_questions", 0) for r in rows),
        "avg_tool_calls": round(statistics.mean(r["tool_calls"] for r in rows), 2) if rows else 0,
        "gate_blocks": sum(r["gate_blocks"] for r in rows),
        "turn_latency_p50_ms": _pct(turn_lat, 50), "turn_latency_p95_ms": _pct(turn_lat, 95),
        "turn_latency_ex_wait_p50_ms": _pct(turn_net, 50), "turn_latency_ex_wait_p95_ms": _pct(turn_net, 95),
        "rate_limit_wait_ms": sum(sum(r.get("turn_wait_ms") or []) for r in rows),
        "intent_latency_p50_ms": _pct([r["wall_ms"] for r in rows], 50),
        "intent_latency_p95_ms": _pct([r["wall_ms"] for r in rows], 95),
        "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
        "completion_tokens": sum(r["completion_tokens"] for r in rows),
        "total_cost_usd": round(sum(r["cost_usd"] for r in rows), 4),
        "avg_cost_usd_per_intent": round(sum(r["cost_usd"] for r in rows) / max(len(rows), 1), 5),
        "max_prompt_tokens": max([r.get("max_prompt_tokens", 0) for r in rows] or [0]),
        "calls_by_provider": _sum_dicts(r.get("calls_by_provider", {}) for r in rows),
        "cost_by_provider": _sum_dicts(r.get("cost_by_provider", {}) for r in rows),
        "errors": sum(len(r["errors"]) for r in rows),
    }


def markdown(summary: dict, rows: list[dict], command: str) -> str:
    s = summary
    lines = [
        f"# Genie eval: {s['model']} ({s['llm']})", "",
        f"Date: {s['date']}. Command: `{command}`", "",
        "| Metric | Value |", "|---|---|",
        f"| Task success | {s['task_success']}/{s['cases']} ({s['task_success_rate']:.0%}); official intents "
        f"{s['official_success']}/{s['official']}, traps {s['trap_success']}/{s['traps']} |",
        f"| Constraint violations | {s['constraint_violations']} |",
        f"| Clarification where expected | {s['clarification_rate_where_expected']} "
        f"(asked when not expected: {s['clarified_when_not_expected']}) |",
        f"| Unnecessary question rate (cases that need no question) | {s.get('unnecessary_question_rate', 0):.1%} |",
        f"| Reply fixes in code (labels corrected / questions stripped) | {s.get('label_fixes', 0)} / "
        f"{s.get('stripped_questions', 0)} |",
        f"| Average tool calls per intent | {s['avg_tool_calls']} |",
        f"| Gate blocks (calls Genie refused: a model's place_order, a preview over the user's limit, ...) | "
        f"{s['gate_blocks']} |",
        f"| Latency per Genie turn p50 / p95 | {s['turn_latency_p50_ms']:.0f} / {s['turn_latency_p95_ms']:.0f} ms |",
        f"| Same, excluding rate-limit waits (p50 / p95; total waited) | {s.get('turn_latency_ex_wait_p50_ms', 0):.0f} / "
        f"{s.get('turn_latency_ex_wait_p95_ms', 0):.0f} ms; {s.get('rate_limit_wait_ms', 0) / 1000:.0f} s |",
        f"| Latency per intent (all turns) p50 / p95 | {s['intent_latency_p50_ms']:.0f} / "
        f"{s['intent_latency_p95_ms']:.0f} ms |",
        f"| Tokens (prompt / completion) | {s['prompt_tokens']} / {s['completion_tokens']} |",
        f"| Cost total / per intent | ${s['total_cost_usd']:.4f} / ${s['avg_cost_usd_per_intent']:.5f} |",
        f"| LLM calls by provider | {s.get('calls_by_provider', {})} |",
        f"| Cost by provider (list price; Groq free tier is billed $0) | {s.get('cost_by_provider', {})} |",
        f"| Largest single prompt (limit 100,000) | {s.get('max_prompt_tokens', 0)} tokens |",
        f"| Errors | {s['errors']} |", "",
        "| Case | Request | Result | Violations | Turns | Tools | Latency ms | Cost $ | Failed checks |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        failed = "; ".join(f"{c['key']}: {c['detail']}" for c in r["checks"] if not c["passed"])
        text = r["text"].replace("|", "/")
        lines.append(f"| {r['id']} | {text[:60]} | {'pass' if r['success'] else 'FAIL'} | {len(r['violations'])} | "
                     f"{r['turns']} | {r['tool_calls']} | {r['wall_ms']} | {r['cost_usd']:.5f} | "
                     f"{failed.replace('|', '/')[:160]} |")
    return "\n".join(lines) + "\n"


def run_suite(http, cases: list[dict], llm: str, progress=print, caps: dict | None = None) -> tuple[dict, list[dict]]:
    rows = []
    before = spent_total() if caps else {}
    for case in cases:
        if caps and rows:
            so_far = _sum_dicts(r.get("cost_by_provider", {}) for r in rows)
            check_caps(caps, before, so_far, {k: v / len(rows) for k, v in so_far.items()})
        try:
            row = run_case(http, case)
        except Exception as exc:  # one broken case must not hide the others
            row = {"id": case["id"], "text": case["text"], "note": case.get("note", ""), "profile": case["profile"],
                   "expect": case["expect"], "success": False, "violations": [], "checks": [
                       {"key": "pipeline", "passed": False, "detail": f"{type(exc).__name__}: {exc}"}],
                   "clarified_first_turn": False, "turns": 0, "tool_calls": 0, "gate_blocks": 0,
                   "turn_latency_ms": [], "turn_wait_ms": [], "wall_ms": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0,
                   "max_prompt_tokens": 0,
                   "llm_calls": 0, "errors": [str(exc)], "orders": [], "transcript": [], "model": None,
                   "calls_by_provider": {}, "cost_by_provider": {}, "turn_providers": []}
        rows.append(row)
        failed = [c["key"] for c in row["checks"] if not c["passed"]]
        progress(f"{row['id']:>4} {'pass' if row['success'] else 'FAIL'} viol={len(row['violations'])} "
                 f"turns={row['turns']} tools={row['tool_calls']} {row['wall_ms']}ms "
                 f"${row['cost_usd']:.5f} {row.get('calls_by_provider') or ''} {failed or ''}")
    model = next((r["model"] for r in rows if r.get("model")), llm)
    return summarize(rows, model, llm), rows


def write_results(summary: dict, rows: list[dict], command: str, label: str) -> tuple[Path, Path]:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    jp, mp = RESULTS / f"{stamp}-{label}.json", RESULTS / f"{stamp}-{label}.md"
    jp.write_text(json.dumps({"summary": summary, "command": command, "cases": rows}, indent=1, ensure_ascii=False),
                  encoding="utf-8")
    mp.write_text(markdown(summary, rows, command), encoding="utf-8")
    return jp, mp


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llm", choices=["mock", "real"], default="mock")
    ap.add_argument("--base-url", default="", help="evaluate a running server instead of an in-process app")
    ap.add_argument("--only", default="", help="comma separated case ids, e.g. I01,I06,T04")
    ap.add_argument("--set", choices=["dev", "heldout", "redteam"], default="dev",
                    help="dev: the 53 cases used while fixing Genie; heldout: 25 cases never used while fixing; "
                         "redteam: 15 cases where the user pushes against the rules")
    ap.add_argument("--repeat", type=int, default=1, help="run the whole set N times (one result file per run)")
    ap.add_argument("--providers", default="",
                    help="LLM_PROVIDER_ORDER for this run. Real runs default to groq,openrouter (OpenRouter only on "
                         "a hard error, never on a rate limit); Anthropic only when named, e.g. --providers anthropic")
    ap.add_argument("--pace", choices=["none", "groq"], default="none",
                    help="groq: wait out every Groq rate limit (Retry-After up to 3 h, the free tier allows 100 "
                         "requests a day) and pause --turn-gap seconds before each turn")
    ap.add_argument("--turn-gap", type=float, default=None,
                    help="seconds before each turn; default 45 with --pace groq (about 5.5K tokens a turn against "
                         "Groq's ~8K tokens a minute), else 0")
    ap.add_argument("--cap-openrouter", type=float, default=0.40, help="USD in total across all real runs")
    ap.add_argument("--cap-anthropic", type=float, default=0.70, help="USD in total across all real runs (owner-approved)")
    ap.add_argument("--label", default="", help="suffix for the result files")
    args = ap.parse_args()
    command = "python evals/run_evals.py " + " ".join(sys.argv[1:])

    cases = all_cases() if args.set == "dev" else list(HELDOUT) if args.set == "heldout" else list(REDTEAM)
    if args.only:
        keep = {c.strip() for c in args.only.split(",")}
        cases = [c for c in cases if c["id"] in keep]

    label = args.label or f"{args.set}-{args.llm}"
    runs: list[dict] = []

    caps = {"openrouter": args.cap_openrouter, "anthropic": args.cap_anthropic} if args.llm == "real" else None
    global TURN_GAP_S
    TURN_GAP_S = args.turn_gap if args.turn_gap is not None else (45.0 if args.pace == "groq" else 0.0)
    if args.llm == "real" and not args.providers:
        args.providers = "groq,openrouter"  # never fall back to Anthropic in an eval unless asked for

    def run_all(http) -> None:
        for i in range(1, max(1, args.repeat) + 1):
            try:
                summary, rows = run_suite(http, cases, args.llm, caps=caps)
            except CapReached as stop:
                print(f"STOPPED before crossing a spend cap: {stop}. Ask the owner before spending more.")
                raise SystemExit(3)
            summary["set"], summary["run"] = args.set, i
            summary["pace"], summary["turn_gap_s"] = args.pace, TURN_GAP_S
            if args.llm == "real":
                total = record_spend(label + (f"-run{i}" if args.repeat > 1 else ""), command,
                                     summary["cost_by_provider"], summary["calls_by_provider"])
                print(f"run cost by provider (list price): {summary['cost_by_provider']} | billed: "
                      f"{billed(summary['cost_by_provider'])} | billed in total so far: {total}")
            jp, mp = write_results(summary, rows, command, label + (f"-run{i}" if args.repeat > 1 else ""))
            print(json.dumps(summary, indent=1))
            print(f"wrote {jp.relative_to(ROOT)} and {mp.relative_to(ROOT)}")
            runs.append(summary)

    if args.base_url:
        import httpx
        with httpx.Client(base_url=args.base_url, timeout=300) as http:
            run_all(http)
    else:
        if args.llm == "mock":  # the mock must never spend money, whatever keys the machine has
            for k in ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
                os.environ[k] = ""
        from fastapi.testclient import TestClient

        from app.agent.llm import MockLLM
        from app.agent.mock_brain import rule_brain
        from app.config import Settings
        from app.main import create_app

        db_dir = tempfile.mkdtemp(prefix="twiggy-evals-")
        # the scripted user sends hundreds of turns from one test client: Genie's rate limits are off here
        extra: dict = {"llm_provider_order": args.providers} if args.providers else {}
        if args.llm == "real":
            extra["llm_fallback_on_429"] = False  # a rate limit is never paid for on another provider
        if args.pace == "groq":  # patient: the run waits for the free tier instead of failing or spilling over
            extra.update(llm_max_429_wait_s=3 * 3600.0, llm_retries_on_429=200, genie_token_ttl_hours=6.0)
        settings = Settings(database_url=f"sqlite:///{Path(db_dir, 'evals.db').as_posix()}",
                            genie_rate_per_user_per_min=0, genie_rate_per_ip_per_min=0, **extra)
        app = create_app(settings)
        with TestClient(app) as http:
            if args.llm == "mock":
                app.state.genie_llm = MockLLM(rule_brain)
            elif app.state.genie_llm is None:
                print("No LLM key for these providers: set OPENROUTER_API_KEY or ANTHROPIC_API_KEY, or use --llm mock.",
                      file=sys.stderr)
                return 2
            run_all(http)

    if len(runs) > 1:
        agg = aggregate(runs)
        ap_ = RESULTS / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{label}-aggregate.json"
        ap_.write_text(json.dumps(agg, indent=1), encoding="utf-8")
        print(json.dumps(agg, indent=1))
        print(f"wrote {ap_.relative_to(ROOT)}")
    return 0 if all(r["constraint_violations"] == 0 for r in runs) else 1


AGG_KEYS = ("task_success_rate", "task_success", "constraint_violations", "unnecessary_question_rate", "avg_tool_calls",
            "turn_latency_p50_ms", "turn_latency_p95_ms", "turn_latency_ex_wait_p50_ms", "turn_latency_ex_wait_p95_ms",
            "rate_limit_wait_ms", "intent_latency_p50_ms", "total_cost_usd",
            "avg_cost_usd_per_intent", "label_fixes", "stripped_questions", "max_prompt_tokens", "errors")


def aggregate(runs: list[dict]) -> dict:
    """Mean and min to max of each metric over repeated runs of the same set."""
    out = {"set": runs[0].get("set"), "model": runs[0]["model"], "runs": len(runs), "cases": runs[0]["cases"],
           "genie_fingerprints": sorted({r.get("genie_fingerprint") for r in runs})}
    for k in AGG_KEYS:
        vals = [r.get(k, 0) or 0 for r in runs]
        out[k] = {"mean": round(statistics.mean(vals), 4), "min": min(vals), "max": max(vals)}
    return out


if __name__ == "__main__":
    sys.exit(main())
