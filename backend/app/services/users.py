"""Users, tokens and the profile (Food Safety Passport + address + spending limits)."""

from __future__ import annotations

import uuid
from datetime import timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from ..config import Settings
from ..db import utcnow
from ..models import AuditEvent, AuthToken, User
from ..schemas import AuthOut, EvalTokenIn, LoginIn, ProfileOut, ProfilePatch, RainOut, SignupIn, TokenInfo, TokenOut
from ..security import (ALL_SCOPES, burn_password_check, hash_password, hash_token, new_token, password_needs_rehash,
                        verify_password)
from . import addresses, audit, landmarks
from .addresses import city_centre_address
from .context import Ctx
from .errors import Conflict, InvalidInput, NotFound, Unauthorized
from .geo import CITY_CENTRES, haversine_km

IST = timezone(timedelta(hours=5, minutes=30))


def profile_out(u: User) -> ProfileOut:
    db = object_session(u)
    return ProfileOut(
        id=u.id, email=u.email, name=u.name, diet=u.diet, allergens=list(u.allergens or []),
        spice_tolerance=u.spice_tolerance, city=u.city, address=u.address, lat=u.lat, lng=u.lng,
        default_budget=u.default_budget, daily_spend_cap=u.daily_spend_cap, is_eval=u.is_eval,
        email_verified=u.email_verified_at is not None, onboarded=bool(u.onboarded),
        phone=u.phone, phone_verified=u.phone_verified_at is not None,
        member_since=u.created_at.isoformat() if u.created_at else "",
        addresses=[addresses.address_out(a, u.default_address_id) for a in u.addresses],
        default_address_id=u.default_address_id,
        delivery_eta=addresses.delivery_estimate(db, u) if db is not None else None,
        rain=_rain_out(u),
        remember_taste=u.remember_taste is not False,
        taste_reset_at=u.taste_reset_at.isoformat() if u.taste_reset_at else None,
    )


def _rain_out(u: User) -> RainOut:
    from ..config import get_settings
    from . import rain
    s = rain.status(get_settings(), u)
    return RainOut(on=s["on"], source=s["source"], until=s["until"].isoformat() if s["until"] else None,
                   offer=s["offer"])


def issue_token(db: Session, settings: Settings, user: User, *, kind: str,
                scopes: tuple[str, ...] = ALL_SCOPES, ttl_hours: float,
                client_name: str | None = None) -> tuple[str, AuthToken]:
    token = new_token()
    row = AuthToken(
        token_hash=hash_token(token, settings.jwt_or_token_pepper),
        user_id=user.id,
        scopes=" ".join(scopes),
        kind=kind,
        client_name=client_name,
        expires_at=utcnow() + timedelta(hours=ttl_hours),
    )
    db.add(row)
    return token, row  # the plain token is returned once and never stored


def resolve_token(db: Session, settings: Settings, token: str) -> AuthToken | None:
    row = db.scalar(select(AuthToken).where(
        AuthToken.token_hash == hash_token(token, settings.jwt_or_token_pepper)))
    now = utcnow()
    # "guest" tokens came from a guest mode that no longer exists: any left in a database are dead everywhere
    if row is None or row.revoked_at is not None or row.expires_at <= now or row.kind == "guest":
        return None
    if row.last_used_at is None or (now - row.last_used_at).total_seconds() > 60:  # at most one write a minute
        row.last_used_at = now
        db.commit()
    return row


def _info(t: AuthToken, last: AuditEvent | None = None) -> TokenInfo:
    return TokenInfo(
        id=t.id, kind=t.kind, client_name=t.client_name, scopes=t.scopes.split(),
        created_at=t.created_at.isoformat(), expires_at=t.expires_at.isoformat(),
        last_used_at=t.last_used_at.isoformat() if t.last_used_at else None, revoked=t.revoked_at is not None,
        last_action=f"{last.tool} ({last.outcome})" if last else None,
        last_action_at=last.created_at.isoformat() if last else None)


TWIGGY_OWN_EVENTS = ("injection_shield",)


def list_tokens(ctx: Ctx) -> list[TokenInfo]:
    """Assistant permissions: every token on the account, what it may do, and its own last action (each audit
    event records the token that acted). The web page folds the per-turn Genie tokens into one line."""
    rows = ctx.db.scalars(select(AuthToken).where(AuthToken.user_id == ctx.user.id)
                          .order_by(AuthToken.id.desc()).limit(200)).all()
    out = []
    for t in rows:
        # Twiggy's own events during a call (the injection shield flagging restaurant text) are not the app's action
        last = ctx.db.scalar(select(AuditEvent).where(AuditEvent.user_id == ctx.user.id, AuditEvent.token_id == t.id,
                                                      AuditEvent.tool.not_in(TWIGGY_OWN_EVENTS))
                             .order_by(AuditEvent.id.desc()).limit(1))
        out.append(_info(t, last))
    return out


CLIENT_TOKEN_DAYS = 30


def connect_client(ctx: Ctx, client_name: str, scopes: list[str]) -> tuple[str, TokenInfo]:
    """A token for an MCP client the user connects (Claude Desktop, Cursor, MCP Inspector), with only the scopes
    they chose. The plain token is returned once; a security alert (essential, always delivered) tells the user a
    new client was connected, with a one-tap revoke on the permissions page."""
    from .notify import notify  # local import: notify imports this module's neighbours

    name = client_name.strip()[:60] or "MCP client"
    chosen = tuple(s for s in ALL_SCOPES if s in set(scopes))
    if not chosen:
        raise InvalidInput("NO_SCOPES", "Choose at least one permission: read, or read and order.")
    token, row = issue_token(ctx.db, ctx.settings, ctx.user, kind="mcp", scopes=chosen,
                             ttl_hours=CLIENT_TOKEN_DAYS * 24, client_name=name)
    ctx.db.flush()
    audit.record(ctx, "connect_client", {"client": name, "scopes": " ".join(chosen)})
    when = row.created_at.astimezone(IST).strftime("%H:%M") if row.created_at else ""
    notify(ctx.db, ctx.settings, ctx.user, "security_alert", dedupe_key=f"token:{row.id}:security_alert",
           client=name, scopes=" + ".join(chosen), time=when)
    ctx.db.commit()
    return token, _info(row)


def revoke_token(ctx: Ctx, token_id: int) -> TokenInfo:
    t = ctx.db.get(AuthToken, token_id)
    if t is None or t.user_id != ctx.user.id:
        raise NotFound("TOKEN_NOT_FOUND", "No such token on your account.")
    if t.revoked_at is None:
        t.revoked_at = utcnow()
    audit.record(ctx, "revoke_token", {"token_id": token_id, "kind": t.kind})
    ctx.db.commit()
    return _info(t)


def signup(db: Session, settings: Settings, data: SignupIn) -> AuthOut:
    email = data.email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise Conflict("EMAIL_TAKEN", "An account with this email already exists. Log in instead.")
    # No diet or city yet: placeholders, unusable until the onboarding sets the real ones (api/deps.py refuses
    # every catalogue, cart and order call while onboarded is false)
    phone = None
    if data.phone:  # checked before the account exists, so a bad or taken number creates nothing
        from . import phone_auth
        phone = phone_auth.normalize(data.phone)
        phone_auth.check_free(db, settings, phone, None)
    complete = data.diet is not None and data.city is not None
    city = data.city or "Bengaluru"
    lat, lng = CITY_CENTRES[city]
    user = User(
        email=email, password_hash=hash_password(data.password), name=data.name.strip(),
        diet=data.diet or "veg", allergens=data.allergens if complete else [], spice_tolerance=data.spice_tolerance,
        city=city, address=data.address.strip() or city_centre_address(city), lat=lat, lng=lng,
        default_budget=data.default_budget, daily_spend_cap=data.daily_spend_cap, onboarded=complete, phone=phone,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # two signups racing for the same email
        db.rollback()
        raise Conflict("EMAIL_TAKEN", "An account with this email already exists. Log in instead.")
    token, row = issue_token(db, settings, user, kind="session", ttl_hours=settings.session_token_ttl_hours)
    audit.record(Ctx(db, user, settings, "web"), "signup", {"city": data.city, "diet": data.diet, "onboarded": complete})
    db.commit()
    return AuthOut(token=token, scopes=row.scopes.split(), expires_at=row.expires_at.isoformat())


def login(db: Session, settings: Settings, data: LoginIn) -> AuthOut:
    user = db.scalar(select(User).where(User.email == data.email.strip().lower()))
    # Same message, and about the same time, whether the email or the password is wrong: do not reveal which
    # emails exist.
    if user is None:
        burn_password_check(data.password)
        raise Unauthorized("INVALID_CREDENTIALS", "Invalid email or password.")
    if not verify_password(user.password_hash, data.password):
        raise Unauthorized("INVALID_CREDENTIALS", "Invalid email or password.")
    if password_needs_rehash(user.password_hash):  # an older, slower hash: upgrade it now that we know the password
        user.password_hash = hash_password(data.password)
    token, row = issue_token(db, settings, user, kind="session", ttl_hours=settings.session_token_ttl_hours)
    audit.record(Ctx(db, user, settings, "web"), "login", {})
    db.commit()
    return AuthOut(token=token, scopes=row.scopes.split(), expires_at=row.expires_at.isoformat())


def create_eval_user(db: Session, settings: Settings, data: EvalTokenIn) -> TokenOut:
    """The required contract: a fresh user per call, placed at the city centre,
    with read and order scopes. No email or password: the token is the only credential."""
    lat, lng = CITY_CENTRES[data.city]
    user = User(
        email=f"eval+{uuid.uuid4().hex}@eval.twiggy.local", password_hash=None, name="Eval user",
        diet=data.diet, allergens=data.allergens, spice_tolerance=3,
        city=data.city, address=city_centre_address(data.city), lat=lat, lng=lng,
        default_budget=data.budget, daily_spend_cap=max(3000, data.budget), is_eval=True,
    )
    db.add(user)
    db.flush()
    token, _ = issue_token(db, settings, user, kind="eval", ttl_hours=settings.eval_token_ttl_hours)
    audit.record(Ctx(db, user, settings, "system"), "eval_token_created",
                 {"diet": data.diet, "allergens": data.allergens, "city": data.city, "budget": data.budget})
    db.commit()
    return TokenOut(token=token)


def update_profile(ctx: Ctx, patch: ProfilePatch) -> ProfileOut:
    u = ctx.user
    changes = patch.model_dump(exclude_unset=True)
    finishing = changes.pop("onboarded", None) is True
    if finishing and not u.onboarded and (changes.get("diet") is None or
                                           (changes.get("city") is None and not changes.get("landmark_id"))):
        # the onboarding must state the diet and the city itself: the signup placeholders are never taken as choices
        raise InvalidInput("ONBOARDING_INCOMPLETE", "Send diet and city (or landmark_id) with onboarded: true.")
    if ("lat" in changes) != ("lng" in changes):
        raise InvalidInput("INVALID_LOCATION", "Send lat and lng together.")
    if changes.get("landmark_id"):  # a preset: the server's own coordinates, never the client's
        if any(changes.get(k) is not None for k in ("lat", "lng", "address", "city")):
            raise InvalidInput("INVALID_LOCATION", "Send either landmark_id or city/address/lat/lng, not both.")
        lm = landmarks.get(changes.pop("landmark_id"))
        if lm is None:
            raise InvalidInput("UNKNOWN_LANDMARK", "Unknown landmark_id; see GET /api/addresses/presets.")
        changes.update(city=lm["city"], address=lm["address"], lat=lm["lat"], lng=lm["lng"])
        u.default_address_id = None  # a preset place, not one of the saved addresses
    changes.pop("landmark_id", None)
    if changes.get("lat") is not None:  # a custom pin must be inside the city's service area
        city = changes.get("city") or u.city
        km = haversine_km(*CITY_CENTRES[city], changes["lat"], changes["lng"])
        if km > ctx.settings.delivery_radius_km:
            raise InvalidInput("OUTSIDE_SERVICE_AREA",
                               f"That point is {km:.1f} km from the {city} centre; Twiggy delivers within "
                               f"{ctx.settings.delivery_radius_km:g} km. Pick a preset address or a closer pin.",
                               details={"km_from_centre": round(km, 2), "radius_km": ctx.settings.delivery_radius_km})
    for field in ("name", "diet", "allergens", "spice_tolerance", "address", "default_budget", "daily_spend_cap",
                  "remember_taste"):
        if field in changes and changes[field] is not None:
            setattr(u, field, changes[field].strip() if isinstance(changes[field], str) else changes[field])
    if changes.get("city") and changes["city"] != u.city:
        if "lat" not in changes:  # moved city without an exact point: a saved address there, else the centre
            addresses.follow_city(u, changes["city"])
        else:
            u.city = changes["city"]
    if changes.get("lat") is not None:
        u.lat, u.lng = changes["lat"], changes["lng"]
        if not changes.get("address") and u.default_address_id is not None:
            u.address = f"Pinned point, {u.city}"
        u.default_address_id = None  # a raw pin, not one of the saved addresses
    if finishing and not u.onboarded:
        u.onboarded = True
        changes["onboarded"] = True
    audit.record(ctx, "update_profile", {k: v for k, v in changes.items() if v is not None})
    ctx.db.commit()
    return profile_out(u)
