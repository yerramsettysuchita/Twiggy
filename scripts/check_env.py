"""List which Twiggy environment keys are set or missing, never their values.

Reads the process environment first, then the repo-root .env file (same precedence as
the app). Prints only key names and SET / MISSING, plus what is disabled when missing.

Usage: python scripts/check_env.py
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# key -> what happens when it is missing
KEYS: dict[str, str] = {
    "DATABASE_URL": "local SQLite file backend/twiggy.db is used",
    "USE_POSTGRES": "dev and tests stay on SQLite even when DATABASE_URL is set (production always uses it)",
    "TEST_DATABASE_URL": "optional: USE_POSTGRES=1 pytest needs a separate test database (Neon branch)",
    "JWT_OR_TOKEN_PEPPER": "token hashes use plain SHA-256 (fine for local dev, set it in production)",
    "OPENROUTER_API_KEY": "primary LLM disabled",
    "ANTHROPIC_API_KEY": "Claude Haiku 5.5 fallback disabled",
    "GROQ_API_KEY": "optional: last LLM fallback disabled",
    "LLM_MODEL_PRIMARY": "openai/gpt-oss-120b is used on OpenRouter",
    "LLM_MODEL_FALLBACK": "openai/gpt-oss-120b is used on Groq",
    "PEXELS_API_KEY": "image download from Pexels skipped",
    "UNSPLASH_ACCESS_KEY": "Unsplash fallback skipped",
    "OPEN_METEO_BASE_URL": "default https://api.open-meteo.com is used",
    "NOMINATIM_USER_AGENT": "address geocoding disabled (city centre is used)",
    "FRONTEND_ORIGIN": "CORS allows http://localhost:3000 only",
    "BACKEND_PUBLIC_URL": "http://localhost:8000 is assumed",
    "SARVAM_API_KEY": "optional: Sarvam voice disabled (browser Web Speech API still works)",
    "BREVO_API_KEY": "emails go to the dev mailbox unless RESEND_API_KEY is set",
    "BREVO_SENDER_EMAIL": "needed with BREVO_API_KEY",
    "RESEND_API_KEY": "emails go to the dev mailbox unless BREVO_API_KEY is set",
    "VAPID_PUBLIC_KEY": "web push off (run scripts/generate_vapid_keys.py)",
    "VAPID_PRIVATE_KEY": "web push off",
    "VAPID_SUBJECT": "web push off (mailto: contact required by push services)",
    "USDA_FDC_API_KEY": "optional: scripts/enrich_nutrition.py uses USDA DEMO_KEY (rate limited)",
    "ANAKIN_API_KEY": "offline only: market benchmark stays a cited manual fallback",
    "GEMINI_API_KEY": "offline only: film voice-over (video-ad/scripts/voiceover.py) cannot be regenerated",
    "PIXABAY_API_KEY": "Pixabay image fallback skipped",
    "RAZORPAY_KEY_ID": "demo payments off (pay on delivery only); TEST MODE keys only",
    "RAZORPAY_KEY_SECRET": "demo payments off",
    "RAZORPAY_WEBHOOK_SECRET": "payment webhooks off",
    "SENTRY_DSN": "error monitoring off",
    "EMAIL_REAL_ALLOWLIST": "no limit: real email may go to any address (set it locally to your own address for tests)",
}


def read_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


ALIASES = {"ANTHROPIC_API_KEY": "CLAUDE_API_KEY"}  # config.py accepts either name


def source_of(key: str, dotenv: dict[str, str]) -> str | None:
    """Where a non-empty value comes from: 'system env', '.env', or None if unset."""
    value = os.environ.get(key)
    if value is not None:
        found = "system env" if value.strip() else None
    else:
        found = ".env" if dotenv.get(key, "").strip() else None
    if not found and key in ALIASES:
        alias = source_of(ALIASES[key], dotenv)
        return f"{alias}, as {ALIASES[key]}" if alias else None
    return found


def report() -> list[tuple[str, str | None, str]]:
    dotenv = read_dotenv(ROOT / ".env")
    return [(k, source_of(k, dotenv), note) for k, note in KEYS.items()]


def main() -> int:
    rows = report()
    width = max(len(k) for k, _, _ in rows)
    print(f".env file: {'found' if (ROOT / '.env').exists() else 'not found'} (values are never printed)")
    dotenv = read_dotenv(ROOT / ".env")
    for key, src, note in rows:
        status = f"SET (from {src})" if src else "MISSING"
        # a process (system) variable beats .env in pydantic-settings: say so when both exist, or the .env edit is silently unused
        shadow = "  (.env also has one, IGNORED: the system value wins)" if src == "system env" and dotenv.get(key, "").strip() else ""
        print(f"{key.ljust(width)}  {status.ljust(34)}  {'' if src else '-> ' + note}{shadow}")
    have = {k.split("_")[0].lower() for k, src, _ in rows if src and k in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY")}
    order_src = os.environ.get("LLM_PROVIDER_ORDER") or dotenv.get("LLM_PROVIDER_ORDER") or "groq,anthropic,openrouter"
    llm = [n.strip().lower() for n in order_src.split(",") if n.strip().lower() in have]  # the order the backend uses
    print(f"\nLLM features: {'enabled, in this order: ' + ' > '.join(llm) if llm else 'DISABLED (set OPENROUTER_API_KEY or ANTHROPIC_API_KEY)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
