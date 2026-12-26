"""Phone numbers: on the account (sign-up, or added at the next login), and on every order for the delivery partner.
Free mode only: Twiggy has no SMS provider wired (docs/SMS_OTP_OPTIONS.md lists the options and costs).

- Indian mobiles only: +91 and 10 digits starting 6, 7, 8 or 9. "98765 43210", "+91-98765-43210", "09876543210"
  and "919876543210" all become +919876543210 (E.164). One number belongs to one account.
- With no SMS provider nobody is asked for a phone code: a code that can never arrive is a dead end (owner test,
  25 Dec). The number is saved as "not verified" and said so plainly; the account is already proven by its email
  code, and the delivery partner still sees the number on every order. The dev outbox is NOT an SMS provider.
- The judges' test number (settings.test_phone, default +91 90000 00001) is the one phone code path: it signs in to
  the shared sample account with a published fixed code. No text is ever sent to it. Its lockout counts per
  network, like the sample password, so one person guessing cannot lock every judge out.
- Phone sign-in for any other number says honestly that texting is off and points to email or password.
"""

from __future__ import annotations

import re
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import utcnow
from ..models import AuthAttempt, User
from ..schemas import AuthOut
from . import audit
from .context import Ctx
from .email_auth import LOCK_MINUTES, MAX_FAILURES, email_hash
from .errors import Conflict, InvalidInput, TooManyRequests, Unauthorized

INVALID = "Enter a 10 digit Indian mobile number (it starts with 6, 7, 8 or 9)."
NOT_VERIFIED = "We can't text codes yet, so your number is saved but not verified. Your delivery partner will still see it."
SMS_OFF = ("We can't text codes yet, so signing in by phone works only with the judges' test number shown on this "
           "page. Use your email code or password instead.")


def normalize(raw: str) -> str:
    digits = re.sub(r"[\s\-().]", "", raw or "")
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise InvalidInput("PHONE_INVALID", INVALID)
    return "+91" + digits


def pretty(phone: str | None) -> str:
    """+919876543210 -> +91 98765 43210"""
    if not phone or len(phone) != 13:
        return phone or ""
    return f"{phone[:3]} {phone[3:8]} {phone[8:]}"


def sms_available(settings: Settings) -> bool:
    """No SMS provider is wired, so nothing can be texted anywhere (local development included). A provider's
    key check goes here when one is added; until then every number is saved as not verified."""
    return False


def is_test_number(settings: Settings, phone: str) -> bool:
    return bool(settings.test_phone) and phone == settings.test_phone


# ---------------------------------------------------------------- the number on the account

def check_free(db: Session, settings: Settings, phone: str, user: User | None) -> None:
    """The test number belongs to the sample account only; any other number to one account."""
    from .sample_account import is_sample_email
    if is_test_number(settings, phone) and not (user is not None and is_sample_email(user.email)):
        raise Conflict("PHONE_TAKEN", "That is the judges' test number. Use your own mobile number.")
    owner = db.scalar(select(User.id).where(User.phone == phone))
    if owner is not None and (user is None or owner != user.id):
        raise Conflict("PHONE_TAKEN", "This number is already on another Twiggy account. Sign in with it instead.")


def set_phone(db: Session, settings: Settings, user: User, raw: str, ip: str) -> dict:
    """Save (or change) the number. Nothing is texted (no provider), so it is saved as not verified and the flow
    goes on: no code screen for a code that cannot arrive."""
    phone = normalize(raw)
    check_free(db, settings, phone, user)
    if user.phone != phone:
        user.phone, user.phone_verified_at = phone, None
    audit.record(Ctx(db, user, settings, "web"), "set_phone", {"phone": pretty(phone)[:7] + " ..."})
    verified = user.phone_verified_at is not None
    db.commit()
    return {"phone": phone, "verified": verified, "sent": False,
            "message": "This number is already verified." if verified else NOT_VERIFIED}


def verify_phone(db: Session, settings: Settings, user: User, code: str, ip: str) -> dict:
    """Kept so the API shape is ready for a provider; with none, no code was ever sent, so it says so."""
    raise InvalidInput("SMS_OFF", "No code was sent. " + NOT_VERIFIED)


# ---------------------------------------------------------------- sign in with a code

def request_login(db: Session, settings: Settings, raw: str, ip: str) -> dict:
    """Phone sign-in, step 1. Only the judges' test number goes on to the code screen (its code is published and
    never texted); any other number is told plainly that texting is off. The answer does not depend on whether the
    number has an account."""
    phone = normalize(raw)
    if is_test_number(settings, phone):
        return {"sent": False, "test_number": True, "message": (
            f"This is the judges' test number. No text is sent to {pretty(phone)}: type the test code "
            f"{settings.test_phone_code}, also shown on this page.")}
    return {"sent": False, "test_number": False, "message": SMS_OFF}


def _locked_test_number(db: Session, settings: Settings, ip: str) -> bool:
    since = utcnow() - timedelta(minutes=LOCK_MINUTES)
    fails = db.scalar(select(func.count()).select_from(AuthAttempt).where(
        AuthAttempt.email_hash == email_hash(settings, settings.test_phone), AuthAttempt.ip == ip,
        AuthAttempt.kind == "verify", AuthAttempt.success.is_(False), AuthAttempt.created_at >= since))
    return fails >= MAX_FAILURES


def login_with_code(db: Session, settings: Settings, raw: str, code: str, ip: str) -> AuthOut:
    from .sample_account import SAMPLE_EMAIL
    from .users import issue_token

    phone = normalize(raw)
    if is_test_number(settings, phone):
        if _locked_test_number(db, settings, ip):
            raise TooManyRequests("LOCKED", f"Too many wrong codes. Try again in {LOCK_MINUTES} minutes.",
                                  retry_after=LOCK_MINUTES * 60)
        ok = secrets.compare_digest(code.strip(), settings.test_phone_code)
        db.add(AuthAttempt(email_hash=email_hash(settings, phone), ip=ip, kind="verify", success=ok))
        user = db.scalar(select(User).where(User.email == SAMPLE_EMAIL)) if ok else None
        if user is None:
            db.commit()
            raise Unauthorized("CODE_INVALID", "That code is not right. The test code is shown on this page.")
    else:
        raise InvalidInput("SMS_OFF", SMS_OFF)  # no code can have been texted to any other number
    token, tok = issue_token(db, settings, user, kind="session", ttl_hours=settings.session_token_ttl_hours)
    audit.record(Ctx(db, user, settings, "web"), "login", {"method": "phone_code"})
    db.commit()
    return AuthOut(token=token, scopes=tok.scopes.split(), expires_at=tok.expires_at.isoformat())
