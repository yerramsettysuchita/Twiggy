"""Passwords (argon2id) and opaque bearer tokens (stored only as a hash)."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # argon2id with the library's current recommended parameters

TOKEN_PREFIX = "tw_"
SCOPE_READ = "read"
SCOPE_ORDER = "order"
ALL_SCOPES = (SCOPE_READ, SCOPE_ORDER)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    """256 bits of randomness. Opaque: it carries no data, so the server must look it up,
    which means it can be revoked instantly (unlike a self-contained JWT)."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str, pepper: str) -> str:
    """HMAC-SHA256 with a server-side pepper when set, plain SHA-256 otherwise.
    A database leak alone then does not let anyone check guessed tokens."""
    if pepper:
        return hmac.new(pepper.encode(), token.encode(), hashlib.sha256).hexdigest()
    return hashlib.sha256(token.encode()).hexdigest()
