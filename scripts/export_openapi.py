"""Write the backend's OpenAPI schema to frontend/openapi.json (no server, no keys needed).

The frontend generates its typed API client from it:  cd frontend && npm run api:types
Run from the repo root:  backend/.venv/Scripts/python scripts/export_openapi.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
for key in ("DATABASE_URL", "GROQ_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "CLAUDE_API_KEY"):
    os.environ[key] = ""  # the schema never depends on keys

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

spec = create_app(Settings(_env_file=None)).openapi()
out = ROOT / "frontend" / "openapi.json"
out.write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
print(f"wrote {out.relative_to(ROOT)}: {len(spec['paths'])} paths, {len(spec['components']['schemas'])} schemas")
