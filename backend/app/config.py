"""Settings loaded from environment variables (and the repo-root .env file).

Every key is optional. With all keys empty the app still starts: SQLite instead of
Postgres, no image downloads, LLM features disabled with a clear message.
Secrets are never logged: `Settings.__repr__` is pydantic's default, so never print
the settings object; use `feature_status()` for a values-free summary.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
DATASET_DIR = DATA_DIR / "twiggy_genie_v1"
SQLITE_FALLBACK_PATH = BACKEND_DIR / "twiggy.db"

DEFAULT_OPEN_METEO = "https://api.open-meteo.com"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True
    )

    # --- keys from .env.example (all optional) ---
    database_url: str = ""
    jwt_or_token_pepper: str = ""
    groq_api_key: str = ""          # first LLM provider (free tier), model LLM_MODEL_PRIMARY
    openrouter_api_key: str = ""    # second LLM provider (paid, cheap), same model LLM_MODEL_PRIMARY
    # last fallback: Claude Haiku 5.5 via the Anthropic SDK, within LLM_DAILY_BUDGET_USD. CLAUDE_API_KEY is accepted too.
    anthropic_api_key: str = Field("", validation_alias=AliasChoices("ANTHROPIC_API_KEY", "CLAUDE_API_KEY",
                                                                     "anthropic_api_key"))
    llm_model_primary: str = ""     # open model on Groq and OpenRouter (default openai/gpt-oss-120b)
    # Claude model on Anthropic (default claude-haiku-5-5); ANTHROPIC_MODEL is accepted too
    llm_model_fallback: str = Field("", validation_alias=AliasChoices("LLM_MODEL_FALLBACK", "ANTHROPIC_MODEL",
                                                                      "llm_model_fallback"))
    pexels_api_key: str = ""
    unsplash_access_key: str = ""
    open_meteo_base_url: str = DEFAULT_OPEN_METEO
    nominatim_user_agent: str = ""  # set = reverse geocoding and address search through Nominatim (services/geocode.py)
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    frontend_origin: str = ""
    backend_public_url: str = ""
    sarvam_api_key: str = ""
    brevo_api_key: str = ""
    brevo_sender_email: str = ""
    # Optional safety net for local testing: when set (comma separated), real email goes ONLY to these addresses and
    # everything else lands in the dev mailbox. Empty in production, where users get their own email.
    email_real_allowlist: str = ""
    resend_api_key: str = ""
    # Razorpay TEST MODE only (Addendum 8): a key id that does not start with rzp_test_ switches payments off
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""

    # --- behaviour switches (not secrets) ---
    # DATABASE_URL is used only in production or with USE_POSTGRES=1; otherwise local dev and tests stay on SQLite
    # even when .env holds the Neon URL (so a dev server or a test run never writes to the production database).
    use_postgres: bool = False
    auto_seed: bool = True          # migrate + seed an empty database on startup
    weather_live: bool = False      # call Open-Meteo for rainy_day; off by default (no network in tests)
    session_token_ttl_hours: int = 24 * 30
    eval_token_ttl_hours: int = 24 * 7
    app_env: str = "development"    # "production" disables dev-only pages such as /dev/mailbox
    # City service area: straight-line km from the CITY CENTRE. 12.5 covers every restaurant in the dataset
    # (farthest: R118, 12.14 km from Hyderabad centre; Bengaluru 10.31, Mumbai 10.61, Delhi 10.00,
    # Pune 10.82, Chennai 11.40). Distance to the user changes only the ETA and the delivery fee.
    delivery_radius_km: float = 12.5
    mcp_allowed_hosts: str = "localhost,127.0.0.1"  # + the BACKEND_PUBLIC_URL host (any port)
    mcp_host_check: bool | None = None  # None = on only when APP_ENV=production; true/false forces it
    genie_mcp_url: str = ""  # empty: Genie reaches /mcp in-process over ASGI (same HTTP stack, no socket)
    genie_max_steps: int = 10  # LLM <-> tool round trips per user turn
    # Groq free tier first (100 requests a day), then Claude Haiku 5.5 (daily budget below), then OpenRouter as an
    # emergency reserve (prepaid credit). Providers without a key are skipped.
    llm_provider_order: str = "groq,anthropic,openrouter"
    llm_retries_on_429: int = 2     # retries of a rate-limited Groq call whose Retry-After is short
    llm_max_429_wait_s: float = 15.0  # longer Retry-After (daily quota used up): hand over at once, no waiting
    llm_fallback_on_429: bool = True  # false in evals: a rate limit never moves a call to a paid provider
    genie_token_ttl_hours: float = 1.0  # Genie's per-turn MCP token (revoked when the turn ends)
    # Daily cap on Anthropic spend (USD, India day, from recorded per-turn costs). When reached, Genie uses the
    # other providers until midnight IST and /api/health says so. 0 = no Anthropic calls at all.
    llm_daily_budget_usd: float = 0.50
    genie_rate_per_user_per_min: int = 10   # Genie turns per user per minute; 0 = no limit
    genie_rate_per_ip_per_min: int = 30     # Genie turns per client IP per minute; 0 = no limit
    email_sends_per_ip_per_hour: int | None = None  # override for the per-IP email limit (default 20/hour);
                                                    # 0 = no limit, for local check scripts that sign up many accounts
    # The shared sample account for judges (services/sample_account.py): created or restored on every start; its
    # credentials are published in the README and on the login page
    sample_account: bool = True
    # Phone codes (services/phone_auth.py). Free mode only: no SMS provider is wired, so codes go to the dev outbox
    # (never in production). The judges' test number signs in to the sample account with a published fixed code and
    # never sends a text. TEST_PHONE="" switches it off.
    test_phone: str = "+919000000001"
    test_phone_code: str = "246810"
    trusted_proxy_hops: int = 0  # >0 behind a proxy (Render: 1): client IP = that many hops from the right of X-Forwarded-For
    confirmation_ttl_minutes: int = 10
    order_sim_speed: float = 1.0    # 1 = real time; 10 = the order simulator runs 10x faster (local reviews)

    @property
    def postgres_wanted(self) -> bool:
        return self.use_postgres or self.is_production

    @property
    def using_sqlite_fallback(self) -> bool:
        url = self.database_url.strip()
        return not url or (not url.startswith("sqlite") and not self.postgres_wanted)

    @property
    def sqlalchemy_url(self) -> str:
        """The URL for SQLAlchemy: an explicit sqlite URL as given; a Postgres URL (Neon) normalised for psycopg 3
        when Postgres is wanted; otherwise the local SQLite file."""
        url = self.database_url.strip()
        if url.startswith("sqlite"):
            return url
        if self.using_sqlite_fallback:
            return f"sqlite:///{SQLITE_FALLBACK_PATH.as_posix()}"
        return normalize_postgres_url(url)

    @property
    def weather_base(self) -> str:
        return self.open_meteo_base_url.strip() or DEFAULT_OPEN_METEO

    @property
    def llm_enabled(self) -> bool:
        return bool(self.anthropic_api_key.strip() or self.groq_api_key.strip() or self.openrouter_api_key.strip())

    @property
    def llm_providers(self) -> list[str]:
        """Configured providers (key set) in LLM_PROVIDER_ORDER."""
        keys = {"openrouter": self.openrouter_api_key, "anthropic": self.anthropic_api_key, "groq": self.groq_api_key}
        order = [n.strip().lower() for n in self.llm_provider_order.split(",") if n.strip().lower() in keys]
        return [n for n in dict.fromkeys(order) if keys[n].strip()]

    @property
    def cors_origins(self) -> list[str]:
        """FRONTEND_ORIGIN may list several origins, comma separated (the Vercel URL and http://localhost:3000)."""
        origins = [o.strip().rstrip("/") for o in self.frontend_origin.split(",") if o.strip()]
        return origins or ["http://localhost:3000"]

    def feature_status(self) -> dict:
        """Which features are on, with no secret values. Safe to return from /api/health."""
        return {
            "database": ("sqlite (fallback: DATABASE_URL is empty)" if not self.database_url.strip()
                         else "sqlite (DATABASE_URL is set; USE_POSTGRES=1 or APP_ENV=production uses it)")
            if self.using_sqlite_fallback
            else self.sqlalchemy_url.split(":", 1)[0].split("+", 1)[0],  # dialect only, never the URL
            "llm": ("enabled: " + " > ".join(n for n in self.llm_providers))
            if self.llm_enabled
            else "disabled: set GROQ_API_KEY, OPENROUTER_API_KEY or ANTHROPIC_API_KEY to enable Genie",
            "token_pepper": "set" if self.jwt_or_token_pepper.strip() else "not set (plain SHA-256 token hashes)",
            "images": "keys present" if (self.pexels_api_key.strip() or self.unsplash_access_key.strip())
            else "no image keys: styled placeholders are used",
            "weather": "live (Open-Meteo)" if self.weather_live else "off (rainy_day uses the is_raining argument)",
            "email": "brevo" if self.brevo_api_key.strip() else "resend" if self.resend_api_key.strip()
            else "dev mailbox (no email provider key)",
            "geocoding": "Nominatim (OpenStreetMap)" if self.nominatim_user_agent.strip()
            else "offline: known places only (set NOMINATIM_USER_AGENT for street-level addresses)",
            "web_push": "configured" if self.vapid_private_key.strip() else "off (no VAPID keys)",
            "payments": self.payments_status,
        }

    @property
    def payments_enabled(self) -> bool:
        return self.razorpay_key_id.strip().startswith("rzp_test_") and bool(self.razorpay_key_secret.strip())

    @property
    def payments_status(self) -> str:
        kid = self.razorpay_key_id.strip()
        if kid and not kid.startswith("rzp_test_"):
            return "off: only Razorpay TEST keys (rzp_test_) are accepted; pay on delivery only"
        if not self.payments_enabled:
            return "off (no Razorpay test keys): pay on delivery only"
        return "Razorpay test mode" + ("" if self.razorpay_webhook_secret.strip() else " (webhook secret not set)")

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"


# libpq connection parameters psycopg 3 passes through (libpq 18 is bundled, so channel_binding works too)
PG_PARAMS = {"sslmode", "channel_binding", "connect_timeout", "options", "application_name", "target_session_attrs",
             "sslrootcert", "sslcert", "sslkey", "gssencmode"}


def normalize_postgres_url(url: str) -> str:
    """postgres:// | postgresql:// | postgresql+psycopg2:// -> postgresql+psycopg:// (our driver), keeping sslmode and
    channel_binding; parameters libpq does not know are dropped (they would fail the connection)."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme in ("postgres", "postgresql") or scheme.startswith("postgresql+"):
        scheme = "postgresql+psycopg"
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k in PG_PARAMS]
    if not any(k == "sslmode" for k, _ in query) and (parts.hostname or "").endswith(".neon.tech"):
        query.append(("sslmode", "require"))
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), ""))


def redact(text: str) -> str:
    """Remove connection strings, passwords and Neon host names from text before it is printed or logged."""
    import re
    text = re.sub(r"postgres(?:ql)?(?:\+\w+)?://\S+", "postgresql://***", str(text))
    text = re.sub(r"(password|user)=\S+", r"\1=***", text, flags=re.I)
    return re.sub(r"[\w.-]+\.neon\.tech", "***.neon.tech", text)


@lru_cache
def get_settings() -> Settings:
    return Settings()
