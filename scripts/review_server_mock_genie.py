"""Local review server: the real Twiggy app with Genie on the deterministic mock brain (no LLM key, no cost).

Used to record UI review videos of a Genie conversation without spending LLM credit. It changes no Genie code:
it does exactly what the tests do (tests/test_genie.py sets app.state.genie_llm = MockLLM(...)). Every gate, MCP
tool and guardrail runs for real; only the model's words come from the rule-based brain used by CI evals.
Refuses to run with APP_ENV=production. Run from backend/ so the app finds its .env and SQLite file:

    cd backend
    .venv\\Scripts\\python ..\\scripts\\review_server_mock_genie.py [port, default 8100]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

if os.environ.get("APP_ENV", "").lower() == "production":
    sys.exit("review_server_mock_genie: refusing to run with APP_ENV=production")

import uvicorn  # noqa: E402

from app.agent.llm import MockLLM  # noqa: E402
from app.agent.mock_brain import rule_brain  # noqa: E402
from app.main import app  # noqa: E402

app.state.genie_llm = MockLLM(rule_brain)
print("review server: Genie uses the mock brain (mock:rule-brain); no LLM provider is called", flush=True)
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8100)
