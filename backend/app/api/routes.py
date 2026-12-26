"""REST endpoints. Thin: parse input, call one service function, return its typed output.
No business rule lives here; every rule is in app/services so MCP and Genie share it."""

from __future__ import annotations

from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import utcnow
from ..models import AuthAttempt, DevMailbox, Dish, Restaurant, User
from ..schemas import (
    ReorderView,
    CartView, MenuView, OrderView,
    CartItemOptionsIn,
    AddressIn, AddressOut, AddToCartIn, AllergyCard, GeoResult, PushPromptIn, AuditEventOut, AuthOut, BillExplanation, CancelIn, CancelOut, CartOut, ChatIn,
    ConnectClientIn, ConnectClientOut, EatlistIn, GroupCreateIn, GroupItemIn, GroupJoinIn, GroupPlacedIn, GroupUpdateIn, EatlistOut, EvalTokenIn, HandoverIn, IssueIn, IssueOut, LandmarkOut, LoginIn, MenuIn,
    MenuOut, Mode, NotificationPrefsIn, OrderHistoryOut, OrderOut, PayOnlineIn, PushSubscriptionIn, EmailIn, CodeIn, EmailCodeIn, LinkTokenIn, ResetIn, PayVerifyIn, PhoneCodeIn, PhoneIn, PlaceOrderIn, PreviewIn, PreviewOut, PreviewView, ScheduleSlot, ScheduleSlotsOut, ProfileOut, ProfilePatch, TasteEraseOut,
    MoodOut, RainIn, RainOut, RatingIn, ReorderOut, ReplayOut, SearchIn,
    CategoryOut, CategoryPage, CuisineAvailability, SearchView, SignupIn, TipIn, TokenInfo, TokenOut, UpdateCartItemIn,
)
from ..security import SCOPE_ORDER, SCOPE_READ
from ..services import (addresses, audit, cart, catalog, categories, eatlists, email_auth, explain, geocode, invoice, llm_usage,
                        orders, payments, schedule, users)
from ..services.context import Ctx
from ..services.errors import Forbidden, InvalidInput, NotFound, ServiceError, TooManyRequests, Unauthorized
from ..services.geo import CITY_CENTRES
from . import streams
from .deps import get_db, get_settings, require_scopes

router = APIRouter(prefix="/api")

Reader = Annotated[Ctx, Depends(require_scopes(SCOPE_READ))]
Orderer = Annotated[Ctx, Depends(require_scopes(SCOPE_ORDER))]
# the signed-in account itself, before its email is verified or its onboarding is done (profile and verification)
Account = Annotated[Ctx, Depends(require_scopes(SCOPE_READ, ready=False))]
DB = Annotated[Session, Depends(get_db)]
Conf = Annotated[Settings, Depends(get_settings)]


@router.get("/ping", tags=["meta"])
def ping() -> dict:
    """Keep-alive for an outside cron (docs/DEPLOY.md): wakes the web service without touching the database, so a
    ping every 10 minutes keeps Render's free plan awake while Neon can still sleep between real requests."""
    return {"status": "ok"}


@router.get("/health", tags=["meta"])
def health(db: DB, settings: Conf, request: Request) -> dict:
    llm = llm_usage.llm_status(db, settings, getattr(request.app.state, "genie_llm", None))
    return {
        "status": "ok",
        "restaurants": db.scalar(select(func.count()).select_from(Restaurant)),
        "dishes": db.scalar(select(func.count()).select_from(Dish)),
        "features": {**settings.feature_status(), "llm": llm["status"]},
        "llm": llm,  # active provider, daily Anthropic budget and spend; never keys
    }


@router.get("/meta", tags=["meta"])
def meta(db: DB) -> dict:
    cuisines = sorted(db.scalars(select(Restaurant.cuisine).distinct()).all())
    return {"cities": list(CITY_CENTRES), "cuisines": cuisines, "diets": ["veg", "eggetarian", "jain", "nonveg"],
            "allergens": ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish", "fish"],
            "modes": list(catalog.MODES)}


# ---------- auth and profile ----------

@router.post("/eval/token", response_model=TokenOut, tags=["auth"])
def eval_token(body: EvalTokenIn, db: DB, settings: Conf) -> TokenOut:
    """Required contract: creates a fresh user and returns a bearer token (read + order scopes)."""
    return users.create_eval_user(db, settings, body)


def _ip(request: Request, settings: Settings) -> str:
    from ..services import llm_usage
    return llm_usage.ip_hash(llm_usage.client_ip(request, settings), settings)  # stored hashed, never the raw IP


@router.post("/auth/signup", response_model=AuthOut, status_code=201, tags=["auth"])
def signup(body: SignupIn, db: DB, settings: Conf, request: Request) -> AuthOut:
    """Creates the account (with the onboarding answers the web app held until now) and emails a 6 digit
    verification code. Until the code is entered the account can read and edit only its own profile (api/deps.py)."""
    out = users.signup(db, settings, body)
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    try:
        email_auth.send_verification(db, settings, user, _ip(request, settings))
    except ServiceError:
        db.rollback()  # the account exists either way; the code can be sent again from the profile
    return out


@router.post("/auth/login", response_model=AuthOut, tags=["auth"])
def login(body: LoginIn, db: DB, settings: Conf, request: Request) -> AuthOut:
    """Password login, with the same lockout as codes: 5 failures in 15 minutes lock the address for 15 minutes."""
    ip = _ip(request, settings)
    if email_auth._locked(db, settings, body.email, ip):
        raise TooManyRequests("LOCKED", "Too many failed sign-ins. Try again in 15 minutes, or sign in with an "
                              "email code.", retry_after=900)
    try:
        out = users.login(db, settings, body)
    except Unauthorized:
        db.add(AuthAttempt(email_hash=email_auth.email_hash(settings, body.email), ip=ip, kind="verify", success=False))
        db.commit()
        raise
    return out


@router.post("/auth/logout", status_code=204, tags=["auth"])
def logout(request: Request, db: DB, settings: Conf) -> Response:
    """Ends this web session on the server: its token is revoked, so a copied token stops working too.
    Only web session tokens are ended here; MCP and eval tokens are managed under /api/tokens."""
    from ..db import utcnow
    from .deps import _bearer
    row = users.resolve_token(db, settings, _bearer(request))
    if row is not None and row.kind == "session" and row.revoked_at is None:
        row.revoked_at = utcnow()
        db.commit()
    return Response(status_code=204)


@router.post("/auth/email/verify/request", tags=["auth"])
def verify_request(ctx: Account, request: Request) -> dict:
    """Send (again) the 6 digit code that verifies the signed-in user's email."""
    return email_auth.send_verification(ctx.db, ctx.settings, ctx.user, _ip(request, ctx.settings))


@router.get("/auth/email/status", tags=["auth"])
def verify_status(ctx: Account) -> dict:
    """For the email code screen: the address the code went to and where it goes on this server (a real inbox, or
    the dev outbox in local development), with the sentence that says so."""
    return email_auth.code_status(ctx.settings, ctx.user)


@router.post("/auth/email/change", tags=["auth"])
def change_email(body: EmailIn, ctx: Account, request: Request) -> dict:
    """"Wrong email? Change it": before the email is verified only; sends a new code to the new address."""
    _account_owner(ctx)
    return email_auth.change_unverified_email(ctx.db, ctx.settings, ctx.user, body.email, _ip(request, ctx.settings))


@router.post("/auth/email/verify", tags=["auth"])
def verify_email(body: CodeIn, ctx: Account, request: Request) -> dict:
    return email_auth.verify_email(ctx.db, ctx.settings, ctx.user, body.code, _ip(request, ctx.settings))


@router.post("/auth/otp/request", tags=["auth"])
def otp_request(body: EmailIn, db: DB, settings: Conf, request: Request) -> dict:
    """Passwordless sign-in: emails a 6 digit code and a one-tap link. Same answer whether the account exists."""
    return email_auth.request_login(db, settings, body.email, _ip(request, settings))


@router.post("/auth/otp/verify", response_model=AuthOut, tags=["auth"])
def otp_verify(body: EmailCodeIn, db: DB, settings: Conf, request: Request) -> AuthOut:
    return email_auth.login_with_code(db, settings, body.email, body.code, _ip(request, settings))


@router.get("/auth/phone/test", tags=["auth"])
def phone_test_number(settings: Conf) -> dict:
    """The judges' test number and its code, published on the login page (null when switched off). It signs in to
    the shared sample account; no text is ever sent to it."""
    from ..services import phone_auth
    if not settings.test_phone or not settings.sample_account:
        return {"phone": None, "code": None, "sms_available": phone_auth.sms_available(settings)}
    return {"phone": phone_auth.pretty(phone_auth.normalize(settings.test_phone)), "code": settings.test_phone_code,
            "sms_available": phone_auth.sms_available(settings)}


@router.post("/auth/phone/request", tags=["auth"])
def phone_request(body: PhoneIn, db: DB, settings: Conf, request: Request) -> dict:
    """Sign in by phone: texts a 6 digit code where texting is possible. Same answer whether the number has an account."""
    from ..services import phone_auth
    return phone_auth.request_login(db, settings, body.phone, _ip(request, settings))


@router.post("/auth/phone/verify", response_model=AuthOut, tags=["auth"])
def phone_verify_login(body: PhoneCodeIn, db: DB, settings: Conf, request: Request) -> AuthOut:
    from ..services import phone_auth
    return phone_auth.login_with_code(db, settings, body.phone, body.code, _ip(request, settings))


@router.put("/me/phone", tags=["auth"])
def set_my_phone(body: PhoneIn, ctx: Account, request: Request) -> dict:
    """Add or change the account's mobile number (sign-up, or the next login for older accounts)."""
    from ..services import phone_auth
    _account_owner(ctx)  # an assistant key must not change the number the delivery partner calls
    return phone_auth.set_phone(ctx.db, ctx.settings, ctx.user, body.phone, _ip(request, ctx.settings))


@router.post("/me/phone/verify", tags=["auth"])
def verify_my_phone(body: CodeIn, ctx: Account, request: Request) -> dict:
    from ..services import phone_auth
    return phone_auth.verify_phone(ctx.db, ctx.settings, ctx.user, body.code, _ip(request, ctx.settings))


@router.post("/auth/magic", response_model=AuthOut, tags=["auth"])
def magic(body: LinkTokenIn, db: DB, settings: Conf, request: Request) -> AuthOut:
    return email_auth.login_with_link(db, settings, body.token, _ip(request, settings))


@router.post("/auth/password/forgot", tags=["auth"])
def forgot(body: EmailIn, db: DB, settings: Conf, request: Request) -> dict:
    return email_auth.request_reset(db, settings, body.email, _ip(request, settings))


@router.post("/auth/password/reset", tags=["auth"])
def reset(body: ResetIn, db: DB, settings: Conf, request: Request) -> dict:
    return email_auth.reset_password(db, settings, body.token, body.password, _ip(request, settings))


@router.get("/dev/mailbox", tags=["dev"])
def dev_mailbox(db: DB, settings: Conf, email: str = Query(min_length=3, max_length=320)) -> list[dict]:
    """Development only (404 in production): emails that would have been sent, newest first, for one address."""
    if settings.is_production:
        raise NotFound("NOT_FOUND", "Not found.")
    rows = db.scalars(select(DevMailbox).where(DevMailbox.to_email == email.strip().lower())
                      .order_by(DevMailbox.id.desc()).limit(20)).all()
    return [{"subject": r.subject, "body": r.body, "at": r.created_at.isoformat()} for r in rows]


@router.get("/me", response_model=ProfileOut, tags=["profile"])
def me(ctx: Account) -> ProfileOut:
    return users.profile_out(ctx.user)


@router.get("/mood", tags=["catalogue"])
def moods() -> list[dict]:
    """D1 mood to meal: the moods on offer, each a name for an existing discovery mode."""
    from ..services.mood import MOODS
    return [{"id": k, "label": v[0], "mode": v[1]} for k, v in MOODS.items()]


@router.get("/mood/{mood}", response_model=MoodOut, tags=["catalogue"])
def mood_to_meal(mood: str, ctx: Reader) -> MoodOut:
    """D1 mood to meal: 3 safe picks for a mood, each with its final total, delivery time and reasons."""
    from ..services import mood as moods_service
    return moods_service.mood_to_meal(ctx, mood)


@router.put("/me/rain", response_model=RainOut, tags=["profile"])
def report_rain(body: RainIn, ctx: Reader) -> RainOut:
    """D5 rain mode: "it is raining where I am" (for 3 hours) or "not any more". While it is on, every delivery time
    for this account is honestly longer (riders ride slower in rain). It never adds a fee."""
    from ..services import rain
    rain.report(ctx.user, body.raining)
    audit.record(ctx, "rain_report", {"raining": body.raining})
    ctx.db.commit()
    return users.profile_out(ctx.user).rain


@router.patch("/me", response_model=ProfileOut, tags=["profile"])
def patch_me(body: ProfilePatch, ctx: Account) -> ProfileOut:
    # Editing your own profile needs only read scope: it is not an order action. But only from your own login: an
    # assistant key (MCP app, Genie) must not change the diet, allergies or the address orders go to.
    _account_owner(ctx)
    return users.update_profile(ctx, body)


@router.post("/me/taste/erase", response_model=TasteEraseOut, tags=["profile"])
def erase_taste(ctx: Account) -> dict:
    """Erase taste memory: 'your usual' forgets every past order. Orders themselves are kept (bills, invoices,
    refunds). Only from your own login, like PATCH /me: an assistant key cannot erase or rewrite your memory."""
    _account_owner(ctx)
    return orders.erase_taste(ctx)


@router.get("/addresses/presets", response_model=list[LandmarkOut], tags=["profile"])
def address_presets(city: str | None = Query(None, description="Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune")
                    ) -> list[LandmarkOut]:
    """Preset delivery addresses (5 public landmarks per city) for the address picker. Public data, no login.
    Choose one with PATCH /api/me {"landmark_id": "..."}; a custom pin shows a smooth route labelled approximate."""
    from ..services import delivery, geo, landmarks

    try:
        name = geo.normalize_city(city) if city else None
    except ValueError as err:
        raise InvalidInput("UNKNOWN_CITY", str(err)) from err
    routed = {lm_id for per in delivery._landmark_routes().values() for lm_id in per}
    return [LandmarkOut(**lm, road_routes=lm["id"] in routed) for lm in landmarks.presets(name)]


# ---------- saved addresses and geocoding ----------

@router.get("/me/addresses", response_model=list[AddressOut], tags=["profile"])
def addresses_list(ctx: Reader) -> list[AddressOut]:
    return addresses.list_addresses(ctx)


@router.post("/me/addresses", response_model=AddressOut, status_code=201, tags=["profile"])
def addresses_create(body: AddressIn, ctx: Reader) -> AddressOut:
    """Save a delivery address (the first one becomes the default). The point must be inside a served city;
    otherwise 422 OUTSIDE_SERVICE_AREA or UNSUPPORTED_CITY with the cities Twiggy serves."""
    return addresses.create(ctx, body)


@router.put("/me/addresses/{address_id}", response_model=AddressOut, tags=["profile"])
def addresses_replace(address_id: int, body: AddressIn, ctx: Reader) -> AddressOut:
    return addresses.replace(ctx, address_id, body)


@router.post("/me/addresses/{address_id}/default", response_model=AddressOut, tags=["profile"])
def addresses_default(address_id: int, ctx: Reader) -> AddressOut:
    """Deliver here from now on: ETAs, delivery fees and new orders use this address."""
    return addresses.set_default(ctx, address_id)


@router.delete("/me/addresses/{address_id}", response_model=list[AddressOut], tags=["profile"])
def addresses_delete(address_id: int, ctx: Reader) -> list[AddressOut]:
    return addresses.delete(ctx, address_id)


_GEO_HITS: dict[int, list[float]] = {}  # per-process sliding window per user; Nominatim is also 1 req/s server-wide
GEO_PER_USER_PER_MIN = 30


def _geo_quota(ctx: Ctx) -> None:
    import time

    now = time.monotonic()
    hits = [t for t in _GEO_HITS.get(ctx.user.id, []) if t > now - 60]
    if len(hits) >= GEO_PER_USER_PER_MIN:
        raise TooManyRequests("GEO_RATE_LIMITED", "Too many address lookups in a minute; type the address instead "
                              "or try again shortly.", retry_after=int(60 - (now - hits[0])) + 1)
    _GEO_HITS[ctx.user.id] = hits + [now]


@router.get("/geo/reverse", response_model=GeoResult, tags=["profile"])
def geo_reverse(ctx: Reader, lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180)) -> GeoResult:
    """Address lines for a map point (the pin), and whether Twiggy delivers there. Signed-in users only."""
    _geo_quota(ctx)
    return geocode.reverse(ctx.settings, lat, lng)


@router.get("/geo/search", response_model=GeoResult, tags=["profile"])
def geo_search(ctx: Reader, q: str = Query(min_length=2, max_length=120),
               city: str | None = Query(None, max_length=40)) -> GeoResult:
    """Places matching a typed address, each with whether Twiggy delivers there."""
    _geo_quota(ctx)
    return geocode.search(ctx.settings, q, city)


@router.get("/me/audit", response_model=list[AuditEventOut], tags=["profile"])
def my_audit(ctx: Reader, limit: int = Query(50, ge=1, le=200),
             view: Literal["normal", "private"] = "normal") -> list[AuditEventOut]:
    """'What the AI did': your own audit log, newest first. view=private shows incognito activity only."""
    return audit.list_events(ctx, limit, private=view == "private")


def _account_owner(ctx: Ctx) -> None:
    # Assistant tokens (mcp, genie) must not manage other tokens: a read-only client could
    # otherwise revoke the user's own logins.
    if ctx.token_kind not in ("session", "eval"):
        raise Forbidden("ACCOUNT_TOKEN_REQUIRED", "Do this from your own Twiggy login, not an assistant token.")


@router.get("/me/tokens", response_model=list[TokenInfo], tags=["profile"])
def my_tokens(ctx: Reader) -> list[TokenInfo]:
    """Assistant permissions: connected clients and tokens, scopes, last use."""
    _account_owner(ctx)
    return users.list_tokens(ctx)


@router.post("/me/tokens", response_model=ConnectClientOut, tags=["profile"])
def connect_client(body: ConnectClientIn, ctx: Reader) -> ConnectClientOut:
    """Connect an MCP client to your own account with the scopes you choose (shown once; revoke any time)."""
    _account_owner(ctx)
    token, info = users.connect_client(ctx, body.client_name, list(body.scopes))
    return ConnectClientOut(token=token, info=info)


@router.delete("/me/tokens/{token_id}", response_model=TokenInfo, tags=["profile"])
def revoke(token_id: int, ctx: Reader) -> TokenInfo:
    _account_owner(ctx)
    return users.revoke_token(ctx, token_id)


@router.get("/me/notification-prefs", tags=["profile"])
def notification_prefs(ctx: Reader) -> dict:
    from notifications import get_prefs

    from ..models import Order

    p = get_prefs(ctx.db, ctx.user.id)
    ctx.db.commit()
    push_on = bool(ctx.settings.vapid_public_key.strip() and ctx.settings.vapid_private_key.strip())
    has_order = ctx.db.scalar(select(Order.id).where(Order.user_id == ctx.user.id).limit(1)) is not None
    return {"tone": p.tone, "quiet_start": p.quiet_start, "quiet_end": p.quiet_end,
            "promo_daily_cap": p.promo_daily_cap, "type_toggles": p.type_toggles, "channels": p.channels,
            # ask once: Twiggy's own prompt appears only after an order, only if push works here, never twice
            "push_prompt": p.push_prompt, "ask_push": push_on and has_order and p.push_prompt is None}


@router.patch("/me/notification-prefs", tags=["profile"])
def notification_prefs_update(body: NotificationPrefsIn, ctx: Reader) -> dict:
    """Tone, quiet hours, daily cap, one-tap unsubscribe per type, and email for essentials (opt in)."""
    from notifications import TEMPLATES, get_prefs

    p = get_prefs(ctx.db, ctx.user.id)
    for k in ("tone", "quiet_start", "quiet_end", "promo_daily_cap"):
        if getattr(body, k) is not None:
            setattr(p, k, getattr(body, k))
    if body.type_toggles is not None:
        unknown = set(body.type_toggles) - set(TEMPLATES)
        if unknown:
            raise InvalidInput("UNKNOWN_TYPE", f"Unknown notification types: {', '.join(sorted(unknown))}.")
        p.type_toggles = {**(p.type_toggles or {}), **body.type_toggles}
    if body.email_essentials is not None:
        p.channels = sorted((set(p.channels or ["in_app"]) - {"email"}) | ({"email"} if body.email_essentials else set()))
    if body.push_prompt is not None:  # a change made in the profile settings, on purpose
        p.push_prompt = body.push_prompt
    ctx.db.commit()
    return notification_prefs(ctx)


@router.post("/me/push-prompt", tags=["profile"])
def push_prompt(body: PushPromptIn, ctx: Reader) -> dict:
    """The answer to Twiggy's own push prompt ("Turn on" or "Not now"). Recorded only the first time: the prompt is
    asked once per account, and only the profile settings change the answer afterwards."""
    from notifications import get_prefs

    from ..db import utcnow

    p = get_prefs(ctx.db, ctx.user.id)
    first = p.push_prompt is None
    if first:
        p.push_prompt, p.push_prompted_at = body.answer, utcnow()
        audit.record(ctx, "push_prompt", {"answer": body.answer})
    ctx.db.commit()
    return {"recorded": first, "push_prompt": p.push_prompt}


@router.get("/notifications", tags=["profile"])
def notifications_list(ctx: Reader, limit: int = Query(30, ge=1, le=100)) -> dict:
    """In-app notifications, newest first, each with the reason it was sent. Reading also catches up on order
    status changes (status is computed on read, so its notifications are too)."""
    from ..models import Notification, Order

    for o in ctx.db.scalars(select(Order).where(Order.user_id == ctx.user.id, Order.cancelled_at.is_(None),
                                                or_(Order.notified_status.is_(None),
                                                    Order.notified_status != "DELIVERED"))).all():
        orders.order_out(ctx, o)
    rows = ctx.db.scalars(select(Notification).where(Notification.user_id == ctx.user.id,
                                                     Notification.channel == "in_app")
                          .order_by(Notification.id.desc()).limit(limit)).all()
    return {"unread": sum(r.read_at is None for r in rows),
            "items": [{"id": r.id, "type": r.type, "priority": r.priority, "title": r.title, "body": r.body,
                       "deep_link": r.deep_link, "reason": r.reason, "created_at": r.created_at.isoformat(),
                       "read": r.read_at is not None} for r in rows]}


@router.post("/notifications/read", tags=["profile"])
def notifications_read(ctx: Reader) -> dict:
    from sqlalchemy import update as sql_update

    from ..db import utcnow
    from ..models import Notification

    ctx.db.execute(sql_update(Notification).where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))
                   .values(read_at=utcnow()))
    ctx.db.commit()
    return {"unread": 0}


@router.get("/push/key", tags=["profile"])
def push_key(settings: Conf) -> dict:
    """The VAPID public key the browser needs to subscribe (public by design), or null when push is off."""
    key = settings.vapid_public_key.strip()
    return {"enabled": bool(key and settings.vapid_private_key.strip()), "public_key": key or None}


@router.post("/push/subscribe", tags=["profile"])
def push_subscribe(body: PushSubscriptionIn, ctx: Reader, request: Request) -> dict:
    from notifications import get_prefs

    from ..db import utcnow

    from ..models import PushSubscription

    if not (body.keys.get("p256dh") and body.keys.get("auth")):
        raise InvalidInput("BAD_SUBSCRIPTION", "The browser's push subscription is missing its keys.")
    old = ctx.db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if old is not None:
        ctx.db.delete(old)
    ctx.db.add(PushSubscription(user_id=ctx.user.id, endpoint=body.endpoint, p256dh=body.keys["p256dh"][:200],
                                auth=body.keys["auth"][:100], user_agent=request.headers.get("user-agent", "")[:300]))
    p = get_prefs(ctx.db, ctx.user.id)
    p.channels = sorted(set(p.channels or ["in_app"]) | {"web_push"})
    if p.push_prompt is None:  # turned on from the profile: the after-order prompt is no longer needed
        p.push_prompt, p.push_prompted_at = "accepted", utcnow()
    ctx.db.commit()
    return {"subscribed": True}


@router.delete("/push/subscribe", tags=["profile"])
def push_unsubscribe(ctx: Reader) -> dict:
    from sqlalchemy import delete

    from notifications import get_prefs

    from ..models import PushSubscription

    ctx.db.execute(delete(PushSubscription).where(PushSubscription.user_id == ctx.user.id))
    p = get_prefs(ctx.db, ctx.user.id)
    p.channels = sorted(set(p.channels or ["in_app"]) - {"web_push"})
    ctx.db.commit()
    return {"subscribed": False}


# ---------- catalogue ----------

@router.get("/cuisines", response_model=list[CuisineAvailability], tags=["catalogue"])
def cuisines(ctx: Reader) -> list[CuisineAvailability]:
    """Cuisines in the user's city with open and safe-for-you restaurant counts (for the cuisine buttons)."""
    return catalog.city_cuisines(ctx)


@router.get("/categories", response_model=list[CategoryOut], tags=["catalogue"])
def category_list(ctx: Reader) -> list[CategoryOut]:
    """Dish categories with at least one open, safe-for-you dish in your city (the home carousel). Built from the
    dishes on the menus; a category with nothing for you is left out, never greyed."""
    return categories.city_categories(ctx)


@router.get("/categories/{category_id}", response_model=CategoryPage, tags=["catalogue"])
def category_get(category_id: str, ctx: Reader) -> CategoryPage:
    """One category: its dishes that are safe for you at open restaurants that deliver to you, and those restaurants."""
    return categories.category_page(ctx, category_id)


@router.get("/restaurants", response_model=SearchView, tags=["catalogue"])
def search_get(
    ctx: Reader,
    city: str | None = None, cuisine: str | None = None, diet: str | None = None,
    max_price: int | None = None, max_total: int | None = None, min_rating: float | None = None,
    max_eta: int | None = None, query: str | None = None, mode: Mode | None = None, people: int | None = None,
    budget: int | None = None,
    is_raining: bool | None = None, include_closed: bool = True, limit: int = 20,
) -> SearchView:
    """Search for the web app: the MCP search result plus photo_dishes (the safe dishes a card photo may show)."""
    params = SearchIn(city=city, cuisine=cuisine, diet=diet, max_price=max_price, max_total=max_total,
                      min_rating=min_rating, max_eta=max_eta, query=query, mode=mode, people=people, budget=budget,
                      is_raining=is_raining, include_closed=include_closed, limit=limit)
    return catalog.search_view(ctx, params)


@router.post("/restaurants/search", response_model=SearchView, tags=["catalogue"])
def search_post(body: SearchIn, ctx: Reader) -> SearchView:
    """Same as GET /restaurants, plus group members for group_safe."""
    return catalog.search_view(ctx, body)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuView, tags=["catalogue"])
def menu_get(restaurant_id: str, ctx: Reader, mode: Mode | None = None, people: int | None = None,
             budget: int | None = None, is_raining: bool | None = None, safe_only: bool = False) -> MenuView:
    return catalog.menu_view(ctx, restaurant_id, MenuIn(mode=mode, people=people, budget=budget,
                                                       is_raining=is_raining, safe_only=safe_only))


@router.post("/restaurants/{restaurant_id}/menu", response_model=MenuView, tags=["catalogue"])
def menu_post(restaurant_id: str, body: MenuIn, ctx: Reader) -> MenuView:
    return catalog.menu_view(ctx, restaurant_id, body)


@router.get("/restaurants/{restaurant_id}/slots", response_model=ScheduleSlotsOut, tags=["catalogue"])
def slots_get(restaurant_id: str, ctx: Reader) -> ScheduleSlotsOut:
    """Schedule for later: delivery slots every 30 minutes, at least 45 minutes ahead, inside the restaurant's hours
    (IST), for the next 24 hours. A closed restaurant has none. The bill does not depend on the slot."""
    r = ctx.db.get(Restaurant, restaurant_id.strip().upper())
    if r is None:
        raise NotFound("RESTAURANT_NOT_FOUND", f"No restaurant {restaurant_id}.")
    now = utcnow()
    found = schedule.slots(r, now)
    note = (f"Slots inside {r.open_hours} (IST), at least {schedule.MIN_LEAD_MIN} minutes ahead. Same bill as ordering now."
            if found else f"{r.name} has no delivery slots in the next {schedule.HORIZON_HOURS} hours.")
    return ScheduleSlotsOut(restaurant_id=r.id, open_hours=r.open_hours, note=note,
                            slots=[ScheduleSlot(at=t.isoformat(), label=schedule.slot_label(t, now)) for t in found])


# ---------- cart ----------

@router.get("/cart", response_model=CartView, tags=["cart"])
def get_cart(ctx: Reader) -> CartOut:
    return cart.view_cart(ctx)


@router.post("/cart/items", response_model=CartView, tags=["cart"])
def add_item(body: AddToCartIn, ctx: Orderer) -> CartOut:
    return cart.add_to_cart(ctx, body)


@router.patch("/cart/items/{dish_id}", response_model=CartView, tags=["cart"])
def update_item(dish_id: str, body: UpdateCartItemIn, ctx: Orderer) -> CartOut:
    return cart.update_cart_item(ctx, dish_id, body.quantity)


@router.put("/cart/items/{dish_id}/options", response_model=CartView, tags=["cart"])
def item_options(dish_id: str, body: CartItemOptionsIn, ctx: Orderer) -> CartOut:
    """Owner audit P2.15: the spice request and the cooking note (max 80 characters) of a dish in the cart. Requests
    to the kitchen only: the dish's own allergens and diet still decide what is safe."""
    return cart.set_item_options(ctx, dish_id, body)


@router.delete("/cart", response_model=CartView, tags=["cart"])
def delete_cart(ctx: Orderer) -> CartOut:
    return cart.clear_cart(ctx)


# ---------- orders ----------

@router.post("/orders/preview", response_model=PreviewView, tags=["orders"])
def preview(ctx: Orderer, body: PreviewIn | None = None) -> PreviewOut:
    """Validate the cart, compute the honest bill, issue a 10 minute single-use confirmation id. scheduled_for
    (web only) books a delivery slot from GET /api/restaurants/{id}/slots."""
    return orders.preview_order(ctx, body)


@router.post("/orders", response_model=OrderView, tags=["orders"])
def place(body: PlaceOrderIn, ctx: Orderer) -> OrderOut:
    """Place the previewed order. Needs the confirmation id; no address or item arguments exist."""
    return orders.place_order(ctx, body)


@router.get("/me/order-history", response_model=OrderHistoryOut, tags=["orders"])
def order_history(ctx: Reader, limit: int = Query(10, ge=1, le=30), when: str | None = Query(None, max_length=40)) -> OrderHistoryOut:
    """'My usual' and 'same as last Friday', the same service the MCP tool and Genie use."""
    return orders.order_history(ctx, limit, when)


@router.get("/orders", response_model=list[OrderView], tags=["orders"])
def history(ctx: Reader, include_incognito: bool = False) -> list[OrderOut]:
    return orders.list_orders(ctx, include_incognito)


@router.get("/orders/{order_id}", response_model=OrderView, tags=["orders"])
def track(order_id: str, ctx: Reader) -> OrderOut:
    return orders.track_order(ctx, order_id)


@router.post("/orders/{order_id}/cancel", response_model=CancelOut, tags=["orders"])
def cancel(order_id: str, ctx: Orderer, body: CancelIn | None = None) -> CancelOut:
    return orders.cancel_order(ctx, order_id, (body or CancelIn()).reason)


@router.post("/orders/{order_id}/issues", response_model=IssueOut, tags=["orders"])
def issue(order_id: str, body: IssueIn, ctx: Orderer) -> IssueOut:
    return orders.report_issue(ctx, order_id, body)


@router.get("/orders/{order_id}/allergy-card", response_model=AllergyCard, tags=["orders"])
def card(order_id: str, ctx: Reader) -> AllergyCard:
    return orders.allergy_card(ctx, order_id)


@router.get("/orders/{order_id}/invoice.pdf", tags=["orders"], response_class=Response)
def order_invoice(order_id: str, ctx: Reader) -> Response:
    """A one-page PDF with the GST breakup (CGST + SGST), labelled a receipt, not a tax invoice."""
    order = orders._own_order(ctx, order_id, "invoice", {"order_id": order_id})
    pdf = invoice.render(order, ctx.db.get(Restaurant, order.restaurant_id))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="twiggy-{order.id}.pdf"'})


# ---------- payments: Razorpay TEST MODE only, web app only; MCP place_order never needs one ----------

@router.get("/payments/config", tags=["payments"])
def payments_config(settings: Conf) -> dict:
    """Whether online payment is on, the public key id for Checkout, and the test-mode label. Never the secret."""
    return payments.config(settings)


@router.post("/payments/order", tags=["payments"])
def payments_order(body: PayOnlineIn, ctx: Orderer) -> dict:
    """Runs place_order's checks, then creates a Razorpay order for exactly the confirmation's final total."""
    return payments.create_payment(ctx, body.confirmation_id, body.acknowledge_high_value)


@router.post("/payments/verify", tags=["payments"])
def payments_verify(body: PayVerifyIn, ctx: Orderer) -> dict:
    """Checks Razorpay's signature on the server; only then marks the payment paid and places the order."""
    return payments.verify_payment(ctx, body.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature)


@router.post("/payments/webhook", tags=["payments"], include_in_schema=False)
async def payments_webhook(request: Request, db: DB, settings: Conf) -> dict:
    """Razorpay calls this (no bearer token): the HMAC signature on the raw body is the authentication."""
    raw = await request.body()
    return await anyio.to_thread.run_sync(lambda: payments.handle_webhook(
        db, settings, raw, request.headers.get("x-razorpay-signature", ""),
        request.headers.get("x-razorpay-event-id", "")))


@router.get("/orders/{order_id}/stream", tags=["orders"])
async def order_stream(order_id: str, request: Request, ctx: Reader,
                       interval: float = Query(2.0, ge=0.2, le=30.0),
                       max_seconds: float = Query(900, ge=1, le=3600)) -> StreamingResponse:
    """Live tracking over SSE: `update` events (status, stage, rider, ETA) when something changes, then `end`."""
    first = await anyio.to_thread.run_sync(lambda: orders.track_order(ctx, order_id))  # ownership check + audit
    events = streams.order_updates(request.app.state, ctx.settings, ctx.user.id, ctx.actor, first.order_id,
                                   interval=interval, max_seconds=max_seconds, token_kind=ctx.token_kind)
    return StreamingResponse(streams.sse_body(events, request), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/orders/{order_id}/handover", response_model=OrderView, tags=["delivery"])
def order_handover(order_id: str, body: HandoverIn, ctx: Orderer) -> OrderOut:
    """Simulated rider app: mark delivered with the 4 digit code the customer reads out."""
    return orders.handover(ctx, order_id, body.otp)


@router.post("/orders/{order_id}/rating", response_model=OrderView, tags=["delivery"])
def order_rating(order_id: str, body: RatingIn, ctx: Orderer) -> OrderOut:
    return orders.rate(ctx, order_id, body)


@router.post("/orders/{order_id}/tip", response_model=OrderView, tags=["delivery"])
def order_tip(order_id: str, body: TipIn, ctx: Orderer) -> OrderOut:
    """Optional, after delivery, never pre-selected; 100% goes to the rider (recorded only, no payment is taken)."""
    return orders.tip(ctx, order_id, body)


@router.post("/orders/{order_id}/chat", tags=["delivery"])
def order_chat(order_id: str, body: ChatIn, ctx: Reader) -> dict:
    """Rider chat with automated replies (fictional riders); contact details stay masked."""
    return orders.rider_chat(ctx, order_id, body)


@router.post("/orders/{order_id}/reorder", response_model=ReorderView, tags=["orders"])
def order_reorder(order_id: str, ctx: Orderer) -> ReorderView:
    return orders.reorder_order(ctx, order_id)


@router.get("/orders/{order_id}/replay", response_model=ReplayOut, tags=["orders"])
def order_replay(order_id: str, ctx: Reader) -> ReplayOut:
    """Order replay: the full story of this order, rebuilt from the audit log."""
    return orders.replay(ctx, order_id)


@router.get("/bill/explain", response_model=BillExplanation, tags=["orders"])
def bill_explain(ctx: Reader, order_id: str | None = None, confirmation_id: str | None = None,
                 language: Literal["en", "hinglish"] = "en") -> BillExplanation:
    return explain.explain_bill(ctx, order_id=order_id, confirmation_id=confirmation_id, language=language)


# ---------- eatlists ----------

@router.get("/eatlists", response_model=list[EatlistOut], tags=["eatlists"])
def eatlist_list(ctx: Reader) -> list[EatlistOut]:
    return eatlists.list_eatlists(ctx)


@router.post("/eatlists", response_model=EatlistOut, tags=["eatlists"])
def eatlist_save(body: EatlistIn, ctx: Orderer) -> EatlistOut:
    """Save the current cart under a name."""
    return eatlists.save_from_cart(ctx, body.name)


@router.post("/eatlists/{name}/reorder", response_model=ReorderOut, tags=["eatlists"])
def eatlist_reorder(name: str, ctx: Orderer) -> ReorderOut:
    """Refill the cart from an eatlist; every dish is re-checked, unsafe ones are skipped with reasons."""
    return eatlists.reorder(ctx, name)



# ---------- Phase 4.5 Batch C: group order room (services/groups.py holds every rule) ----------

def _group_credentials(request: Request) -> None:
    """Runs before the body is read: no login and no member key is a 401 before the room is even looked up, so
    nothing is learned about a code without being in the room."""
    if not request.headers.get("authorization", "").lower().startswith("bearer ") \
            and not request.headers.get("x-group-key"):
        raise Unauthorized("MISSING_TOKEN", "Sign in as the host, or join the group order first.")


_IN_ROOM = [Depends(_group_credentials)]


def _group_viewer(request: Request, db: Session, settings: Settings, code: str):
    """The host by their own login, or a member by the room key in X-Group-Key (never in the URL)."""
    from ..services import groups
    header = request.headers.get("authorization", "")
    room = groups._room(db, code)
    user = None
    if header.lower().startswith("bearer "):
        row = users.resolve_token(db, settings, header[7:].strip())
        if row is not None and row.kind in ("session", "eval"):  # not an assistant key
            user = row.user
    return room, groups.viewer_for(db, settings, room, user, request.headers.get("x-group-key"))


@router.post("/groups", tags=["groups"])
def group_create(body: GroupCreateIn, ctx: Orderer) -> dict:
    """Start a group order for one restaurant; returns the room code (the share link is /group/<code>)."""
    from ..services import groups
    _account_owner(ctx)
    room = groups.create_room(ctx, body.restaurant_id, body.title, body.budget, body.upi_id)
    return {"code": room.code, "expires_at": room.expires_at.isoformat()}


@router.get("/groups/{code}/preview", tags=["groups"])
def group_preview(code: str, db: DB) -> dict:
    """What someone opening the link sees before joining: restaurant, host's first name, people, status. No
    allergies or picks."""
    from ..services import groups
    room = groups._room(db, code)
    r = db.get(Restaurant, room.restaurant_id)
    members = groups._members(db, room)
    host = next((m.name for m in members if m.is_host), "Host")
    expired = room.expires_at <= groups.utcnow()
    return {"title": room.title, "restaurant_name": r.name, "host": host.split(" ")[0], "people": len(members),
            "max_people": groups.MAX_PEOPLE, "status": "expired" if expired and room.status != "ordered" else room.status,
            "expires_at": room.expires_at.isoformat()}


@router.post("/groups/{code}/join", tags=["groups"])
def group_join(code: str, body: GroupJoinIn, db: DB, settings: Conf, request: Request) -> dict:
    """Join with a name, diet and allergies (no account). Returns the member's room key, shown to this browser only."""
    from ..services import groups
    key, m = groups.join(db, settings, code, body.name, body.diet, body.allergens, _ip(request, settings))
    return {"member_key": key, "member_id": m.id}


@router.get("/groups/{code}", tags=["groups"], dependencies=_IN_ROOM)
def group_state(code: str, request: Request, db: DB, settings: Conf) -> dict:
    from ..services import groups
    room, viewer = _group_viewer(request, db, settings, code)
    return groups.state(db, settings, room, viewer)


@router.get("/groups/{code}/menu", tags=["groups"], dependencies=_IN_ROOM)
def group_menu(code: str, request: Request, db: DB, settings: Conf) -> dict:
    from ..services import groups
    room, _ = _group_viewer(request, db, settings, code)
    return groups.menu(db, settings, room)


@router.post("/groups/{code}/items", tags=["groups"], dependencies=_IN_ROOM)
def group_add(code: str, body: GroupItemIn, request: Request, db: DB, settings: Conf) -> dict:
    from ..services import groups
    room, viewer = _group_viewer(request, db, settings, code)
    groups.add_item(db, settings, room, viewer, body.dish_id, body.quantity)
    return groups.state(db, settings, room, viewer)


@router.delete("/groups/{code}/items/{item_id}", tags=["groups"], dependencies=_IN_ROOM)
def group_remove(code: str, item_id: int, request: Request, db: DB, settings: Conf) -> dict:
    from ..services import groups
    room, viewer = _group_viewer(request, db, settings, code)
    groups.remove_item(db, settings, room, viewer, item_id)
    return groups.state(db, settings, room, viewer)


@router.delete("/groups/{code}/members/{member_id}", tags=["groups"], dependencies=_IN_ROOM)
def group_remove_member(code: str, member_id: int, request: Request, db: DB, settings: Conf) -> dict:
    from ..services import groups
    room, viewer = _group_viewer(request, db, settings, code)
    groups.remove_member(db, settings, room, viewer, member_id)
    return groups.state(db, settings, room, viewer)


@router.patch("/groups/{code}", tags=["groups"], dependencies=_IN_ROOM)
def group_update(code: str, body: GroupUpdateIn, request: Request, db: DB, settings: Conf) -> dict:
    from ..services import groups
    room, viewer = _group_viewer(request, db, settings, code)
    groups.update_room(db, settings, room, viewer, budget=body.budget, upi_id=body.upi_id, reopen=body.reopen)
    return groups.state(db, settings, room, viewer)


@router.post("/groups/{code}/combo", tags=["groups"], dependencies=_IN_ROOM)
def group_combo(code: str, request: Request, db: DB, settings: Conf) -> dict:
    from ..services import groups
    room, viewer = _group_viewer(request, db, settings, code)
    added = groups.suggest_combo(db, settings, room, viewer)
    return {"added": added, **groups.state(db, settings, room, viewer)}


@router.post("/groups/{code}/checkout", response_model=CartView, tags=["groups"])
def group_checkout(code: str, ctx: Orderer) -> CartOut:
    """The host's cart becomes the room's dishes (every check runs again); then the normal preview and yes."""
    from ..services import groups
    _account_owner(ctx)
    return groups.checkout(ctx, groups._room(ctx.db, code))


@router.post("/groups/{code}/placed", tags=["groups"])
def group_placed(code: str, body: GroupPlacedIn, ctx: Orderer) -> dict:
    from ..services import groups
    room = groups._room(ctx.db, code)
    groups.placed(ctx, room, body.order_id)
    return {"status": room.status, "order_id": room.order_id}


@router.get("/groups/{code}/events", tags=["groups"])
async def group_events(code: str, request: Request, settings: Conf,
                       max_seconds: float = Query(50, ge=1, le=300)) -> StreamingResponse:
    """Live channel: a `version` event whenever the room changes (no room contents: clients then read the state with
    their own login or key). Heartbeats every 15 s; it ends after max_seconds (50 s by default, under the free host's
    idle limits) and the browser's EventSource reconnects by itself. Clients also poll if the stream keeps failing."""
    from ..services import groups
    state = request.app.state

    def load():
        with state.SessionLocal() as db:
            return groups.version(db, code)

    first = await anyio.to_thread.run_sync(load)
    if first is None:
        raise NotFound("ROOM_NOT_FOUND", "This group order does not exist.")

    async def events():
        last, waited, beat = None, 0.0, 0.0
        yield "retry", {}
        while waited < max_seconds:
            v = await anyio.to_thread.run_sync(load)
            if v is None:
                return
            if v != last:
                last = v
                yield "version", {"version": v[0], "status": v[1]}
            await anyio.sleep(1.0)
            waited += 1.0
            beat += 1.0
            if beat >= 15:
                beat = 0.0
                yield "heartbeat", {}

    async def body():
        yield "retry: 2000\n\n"
        async for event, data in events():
            if await request.is_disconnected():
                return
            if event == "retry":
                continue
            yield ": keep-alive\n\n" if event == "heartbeat" else streams.sse(event, data)

    return StreamingResponse(body(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
