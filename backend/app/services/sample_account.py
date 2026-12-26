"""The shared sample account for judges: a normal, verified, onboarded account with a saved Home address, whose
email and password are published (README "For judges" and the login page), so the live site can be tried without
waiting for an email.

- It signs in through the normal POST /api/auth/login, with the normal rate limits; only its lockout is counted per
  network as well as per address (email_auth._locked), because its password is public.
- Its email is on the reserved .example domain (RFC 2606): no real mailbox, so no code, link or receipt can ever
  be delivered to someone else, and a password reset cannot take it over.
- ensure_sample_account() runs on every start (app.seed and the app's startup). It creates the account, or restores
  its password, profile and Home address, so one visitor's changes (diet, city, budget) never reach the next for long.
- Orders are ordinary orders: pay on delivery by default; online payment runs through Razorpay test mode.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import utcnow
from ..models import Address, User
from ..security import hash_password, password_needs_rehash, verify_password
from . import landmarks
from .addresses import apply_default

SAMPLE_EMAIL = "sample@twiggy.example"
SAMPLE_PASSWORD = "twiggy-taste-2026"
SAMPLE_LANDMARK = "BLR-1"  # Cubbon Park, Kasturba Road, Bengaluru: a public landmark from data/landmarks.json
SAMPLE_PROFILE = {
    "name": "Sam Taster", "diet": "veg", "allergens": ["peanut"], "spice_tolerance": 2,
    "default_budget": 800, "daily_spend_cap": 3000,
}
# the Home address: a public place (no private home), pinned at the landmark's own point
SAMPLE_HOME = {"label": "home", "flat": "Visitor desk", "building": "Cubbon Park", "street": "Kasturba Road",
               "landmark": "Opposite the State Central Library", "pincode": "560001", "source": "search"}


def is_sample_email(email: str) -> bool:
    return email.strip().lower() == SAMPLE_EMAIL


def ensure_sample_account(db: Session, settings: Settings) -> User | None:
    """Create or restore the sample account (idempotent). Returns it, or None when SAMPLE_ACCOUNT=false."""
    if not settings.sample_account:
        return None
    lm = landmarks.get(SAMPLE_LANDMARK)
    assert lm is not None, "data/landmarks.json lost the sample account's landmark"
    user = db.scalar(select(User).where(User.email == SAMPLE_EMAIL))
    if user is None:
        user = User(email=SAMPLE_EMAIL, password_hash=hash_password(SAMPLE_PASSWORD), city=lm["city"],
                    lat=lm["lat"], lng=lm["lng"], diet="veg")
        db.add(user)
        db.flush()
    elif password_needs_rehash(user.password_hash) or not verify_password(user.password_hash, SAMPLE_PASSWORD):
        user.password_hash = hash_password(SAMPLE_PASSWORD)  # restored, or moved to the current (faster) parameters
    for field, value in SAMPLE_PROFILE.items():
        setattr(user, field, list(value) if isinstance(value, list) else value)
    home = next((a for a in user.addresses if a.label == "home"), None)
    if home is None:
        home = Address(user_id=user.id, city=lm["city"], lat=lm["lat"], lng=lm["lng"], **SAMPLE_HOME)
        db.add(home)
        db.flush()
        user.addresses.append(home)
    else:
        for k, v in {**SAMPLE_HOME, "city": lm["city"], "lat": lm["lat"], "lng": lm["lng"]}.items():
            setattr(home, k, v)
    apply_default(user, home)
    user.is_eval = False
    user.onboarded = True
    # the judges' test number signs in here with a published code (services/phone_auth.py); nobody else may hold it
    if settings.test_phone:
        from . import phone_auth
        phone = phone_auth.normalize(settings.test_phone)
        other = db.scalar(select(User).where(User.phone == phone, User.id != user.id))
        if other is not None:
            other.phone, other.phone_verified_at = None, None
            db.flush()
        user.phone, user.phone_verified_at = phone, user.phone_verified_at or utcnow()
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
    db.commit()
    return user
