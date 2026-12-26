"""Email auth flows (Addendum 2): signup verification by OTP, passwordless login by OTP or magic link, password
reset link. The eval token contract (POST /api/eval/token) does not touch any of this.

Security, all in code:
- Codes are 6 random digits (10 minutes); links carry a 32 byte random token (login 10 minutes, reset 15). Only a
  peppered SHA-256 hash is stored (email_codes.code_hash), so a database leak gives no usable code. Single use.
- A new code for the same email and purpose retires the older ones.
- Sending: at most 3 emails per address per 15 minutes and 20 per IP per hour.
- Checking: 5 wrong codes for an address within 15 minutes locks it for 15 minutes (auth_attempts).
- Messages are generic: "if an account exists, we sent a code". Nobody learns which emails have accounts.
- A password reset signs the user out everywhere (every session token is revoked).
Emails go through mailer.send_soon (Brevo, Resend or the dev mailbox): a real provider is called after the commit,
on a background thread, so sending never holds up the screen.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import utcnow
from ..models import AuthAttempt, AuthToken, EmailCode, User
from ..schemas import AuthOut
from ..security import hash_password
from . import audit, mailer, notify
from .context import Ctx
from .errors import Conflict, InvalidInput, TooManyRequests, Unauthorized

OTP_MINUTES, LINK_MINUTES, RESET_MINUTES = 10, 10, 15
SENDS_PER_EMAIL, SENDS_PER_IP = 3, 20  # per address per 15 minutes, per IP per hour
# settings.email_sends_per_ip_per_hour overrides the per-IP figure (0 = no limit, local check scripts only).
MAX_FAILURES, LOCK_MINUTES = 5, 15
GENERIC_SENT = "If an account exists for this email, we sent it a code and a sign-in link. It works for 10 minutes."
GENERIC_SENT_DEV = ("Local development: no email is sent. If an account has this email, its 6 digit code and "
                    "sign-in link are in the dev outbox.")
GENERIC_BAD = "That code or link is not valid any more. Ask for a new one."


def _norm(email: str) -> str:
    return (email or "").strip().lower()


def _h(settings: Settings, *parts: str) -> str:
    return hashlib.sha256(("|".join([settings.jwt_or_token_pepper or "twiggy-dev", *parts])).encode()).hexdigest()


def email_hash(settings: Settings, email: str) -> str:
    return _h(settings, "email", _norm(email))


def _link(settings: Settings, path: str, token: str) -> str:
    base = (settings.frontend_origin.split(",")[0].strip().rstrip("/") or "http://localhost:3000")
    return f"{base}{path}?token={token}"


def _throttle_send(db: Session, settings: Settings, email: str, ip: str) -> None:
    now = utcnow()
    eh = email_hash(settings, email)
    by_email = db.scalar(select(func.count()).select_from(AuthAttempt).where(
        AuthAttempt.email_hash == eh, AuthAttempt.kind == "send", AuthAttempt.created_at >= now - timedelta(minutes=15)))
    by_ip = db.scalar(select(func.count()).select_from(AuthAttempt).where(
        AuthAttempt.ip == ip, AuthAttempt.kind == "send", AuthAttempt.created_at >= now - timedelta(hours=1)))
    per_ip = settings.email_sends_per_ip_per_hour
    if per_ip is None or (per_ip == 0 and settings.is_production):  # never unlimited in production
        per_ip = SENDS_PER_IP
    elif per_ip == 0:
        per_ip = 10**9
    if by_email >= SENDS_PER_EMAIL or by_ip >= per_ip:
        raise TooManyRequests("TOO_MANY_EMAILS", "Too many emails asked for. Wait a few minutes and try again.",
                              retry_after=300)
    db.add(AuthAttempt(email_hash=eh, ip=ip, kind="send", success=True))


def _locked(db: Session, settings: Settings, email: str, ip: str | None = None) -> bool:
    """5 failures in 15 minutes lock the address for 15 minutes. The shared sample account (services/sample_account.py) is
    locked per address AND network instead: its password is published, so one person guessing wrong (or on
    purpose) must not lock every judge out; their own network is still locked."""
    from .sample_account import is_sample_email

    since = utcnow() - timedelta(minutes=LOCK_MINUTES)
    where = [AuthAttempt.email_hash == email_hash(settings, email), AuthAttempt.kind == "verify",
             AuthAttempt.success.is_(False), AuthAttempt.created_at >= since]
    if ip is not None and is_sample_email(email):
        where.append(AuthAttempt.ip == ip)
    fails = db.scalar(select(func.count()).select_from(AuthAttempt).where(*where))
    return fails >= MAX_FAILURES


def _new_code(db: Session, settings: Settings, user: User | None, email: str, purpose: str, minutes: int,
              secret: str) -> None:
    now = utcnow()
    db.execute(update(EmailCode).where(EmailCode.email == email, EmailCode.purpose == purpose,
                                       EmailCode.used_at.is_(None)).values(used_at=now))  # retire older codes
    db.add(EmailCode(user_id=user.id if user else None, email=email, purpose=purpose,
                     code_hash=_h(settings, purpose, email, secret), expires_at=now + timedelta(minutes=minutes)))


def _use_code(db: Session, settings: Settings, email: str, purposes: tuple[str, ...], secret: str, ip: str) -> EmailCode:
    """Find a live code by its hash, mark it used, record the attempt. Raises the same error for every failure."""
    if _locked(db, settings, email):
        raise TooManyRequests("LOCKED", f"Too many wrong codes. Try again in {LOCK_MINUTES} minutes.",
                              retry_after=LOCK_MINUTES * 60)
    now = utcnow()
    row = None
    for purpose in purposes:
        row = db.scalar(select(EmailCode).where(EmailCode.code_hash == _h(settings, purpose, email, secret)))
        if row:
            break
    ok = row is not None and row.used_at is None and row.expires_at > now and row.email == email
    db.add(AuthAttempt(email_hash=email_hash(settings, email), ip=ip, kind="verify", success=ok))
    if not ok:
        db.commit()
        raise Unauthorized("CODE_INVALID", GENERIC_BAD)
    row.used_at = now
    return row


def _session(db: Session, settings: Settings, user: User, how: str) -> AuthOut:
    from .users import issue_token  # users imports nothing from here; local import keeps the modules independent
    if user.email_verified_at is None:  # a code that reached the inbox proves the address
        user.email_verified_at = utcnow()
        notify.welcome(db, settings, user)
    token, row = issue_token(db, settings, user, kind="session", ttl_hours=settings.session_token_ttl_hours)
    audit.record(Ctx(db, user, settings, "web"), "login", {"method": how})
    db.commit()
    return AuthOut(token=token, scopes=row.scopes.split(), expires_at=row.expires_at.isoformat())


# ---------------------------------------------------------------- signup verification

def send_verification(db: Session, settings: Settings, user: User, ip: str) -> dict:
    if user.email_verified_at is not None:
        return {"sent": False, "message": "Your email is already verified."}
    _throttle_send(db, settings, user.email, ip)
    code = f"{secrets.randbelow(1_000_000):06d}"
    _new_code(db, settings, user, user.email, "verify", OTP_MINUTES, code)
    mailer.send_soon(db, settings, user.email, "Your Twiggy verification code",
                f"Your code is {code}. It works for {OTP_MINUTES} minutes, once.\n\n"
                "If you did not sign up for Twiggy, ignore this email.")
    db.commit()
    return {"sent": True, "via": mailer.route(settings, user.email), "email": user.email, "message": sent_to(settings, user.email)}


def sent_to(settings: Settings, email: str) -> str:
    """Where the code went, said plainly on the code screen."""
    if mailer.route(settings, email) == "dev_outbox":
        return (f"Local development: no email is sent. The 6 digit code for {email} is in the dev outbox. "
                f"It works for {OTP_MINUTES} minutes.")
    return f"We sent a 6 digit code to {email}. It works for {OTP_MINUTES} minutes; check spam if it is not there in a minute."


def code_status(settings: Settings, user: User) -> dict:
    """For the email code screen: the address, where its code goes, and the sentence that says so."""
    return {"email": user.email, "via": mailer.route(settings, user.email), "message": sent_to(settings, user.email)}


def change_unverified_email(db: Session, settings: Settings, user: User, new_email: str, ip: str) -> dict:
    """"Wrong email? Change it" on the code screen: only before the email is verified (afterwards the address is
    proven and changing it is a different, stricter flow). The new address must be free; a new code goes to it, and
    the old address's codes stop mattering (verification always checks the account's current address)."""
    if user.email_verified_at is not None:
        raise Conflict("EMAIL_ALREADY_VERIFIED", "Your email is already verified.")
    email = _norm(new_email)
    if email != user.email:
        if db.scalar(select(User.id).where(User.email == email)) is not None:
            raise Conflict("EMAIL_TAKEN", "An account with this email already exists. Log in instead.")
        audit.record(Ctx(db, user, settings, "web"), "change_email", {})
        user.email = email
        db.flush()
    return send_verification(db, settings, user, ip)


def verify_email(db: Session, settings: Settings, user: User, code: str, ip: str) -> dict:
    _use_code(db, settings, user.email, ("verify",), code.strip(), ip)
    first = user.email_verified_at is None
    user.email_verified_at = utcnow()
    if first:
        notify.welcome(db, settings, user)
    audit.record(Ctx(db, user, settings, "web"), "verify_email", {})
    db.commit()
    return {"verified": True}


# ---------------------------------------------------------------- passwordless login

def request_login(db: Session, settings: Settings, email: str, ip: str) -> dict:
    email = _norm(email)
    _throttle_send(db, settings, email, ip)
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and not email.endswith(".twiggy.local"):
        code, link_token = f"{secrets.randbelow(1_000_000):06d}", secrets.token_urlsafe(32)
        _new_code(db, settings, user, email, "login_otp", OTP_MINUTES, code)
        _new_code(db, settings, user, email, "magic_link", LINK_MINUTES, link_token)
        mailer.send_soon(db, settings, email, "Sign in to Twiggy",
                    f"Your sign-in code is {code}.\n\nOr open this link on this device:\n"
                    f"{_link(settings, '/login/magic', link_token)}\n\n"
                    f"Both work once, for {OTP_MINUTES} minutes. If you did not ask for this, ignore this email; "
                    "nobody can sign in without it.")
    db.commit()  # the same answer, and roughly the same work, whether or not the account exists
    via = mailer.route(settings, email)
    return {"message": GENERIC_SENT_DEV if via == "dev_outbox" else GENERIC_SENT, "via": via}


def login_with_code(db: Session, settings: Settings, email: str, code: str, ip: str) -> AuthOut:
    email = _norm(email)
    row = _use_code(db, settings, email, ("login_otp",), code.strip(), ip)
    return _session(db, settings, db.get(User, row.user_id), "email_otp")


def _live_link(db: Session, settings: Settings, purpose: str, token: str) -> EmailCode | None:
    """A link carries only the token. Its stored hash also covers the email, so match it against the few live
    links of this purpose (they expire in minutes, so the set stays small)."""
    live = db.scalars(select(EmailCode).where(EmailCode.purpose == purpose, EmailCode.used_at.is_(None),
                                              EmailCode.expires_at > utcnow())).all()
    return next((r for r in live if r.code_hash == _h(settings, purpose, r.email, token)), None)


def login_with_link(db: Session, settings: Settings, token: str, ip: str) -> AuthOut:
    found = _live_link(db, settings, "magic_link", token.strip())
    if found is None:
        raise Unauthorized("CODE_INVALID", GENERIC_BAD)
    row = _use_code(db, settings, found.email, ("magic_link",), token.strip(), ip)
    return _session(db, settings, db.get(User, row.user_id), "magic_link")


# ---------------------------------------------------------------- password reset

def request_reset(db: Session, settings: Settings, email: str, ip: str) -> dict:
    email = _norm(email)
    _throttle_send(db, settings, email, ip)
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.password_hash and not email.endswith(".twiggy.local"):
        token = secrets.token_urlsafe(32)
        _new_code(db, settings, user, email, "reset", RESET_MINUTES, token)
        mailer.send_soon(db, settings, email, "Reset your Twiggy password",
                    f"Open this link to choose a new password:\n{_link(settings, '/reset', token)}\n\n"
                    f"It works once, for {RESET_MINUTES} minutes. If you did not ask, ignore this email; your "
                    "password stays the same.")
    db.commit()
    return {"message": "If an account with a password exists for this email, we sent it a reset link."}


def reset_password(db: Session, settings: Settings, token: str, new_password: str, ip: str) -> dict:
    if len(new_password) < 8:
        raise InvalidInput("WEAK_PASSWORD", "Use at least 8 characters.")
    found = _live_link(db, settings, "reset", token.strip())
    if found is None:
        raise Unauthorized("CODE_INVALID", GENERIC_BAD)
    row = _use_code(db, settings, found.email, ("reset",), token.strip(), ip)
    user = db.get(User, row.user_id)
    user.password_hash = hash_password(new_password)
    # signed out everywhere: every session token of this account stops working
    db.execute(update(AuthToken).where(AuthToken.user_id == user.id, AuthToken.kind == "session",
                                       AuthToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
    audit.record(Ctx(db, user, settings, "web"), "password_reset", {})
    db.commit()
    return {"message": "Password changed. Sign in with the new password; other devices were signed out."}
