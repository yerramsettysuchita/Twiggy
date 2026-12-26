"""Passwords (argon2id) and opaque bearer tokens (stored only as a hash)."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# argon2id with OWASP's recommended minimum (19 MiB memory, 2 passes, 1 lane). The library default (64 MiB, 3 passes,
# 4 lanes) costs about 0.4 s of CPU per check: on the production server's small CPU share that made one login take
# about 1.5 s. This costs about 0.06 s and is still a memory-hard hash. Old hashes keep working and are upgraded to
# these parameters at the next successful login (password_needs_rehash).
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
# Checked when no account has the email, so an unknown email takes as long as a wrong password (no timing hint).
_DUMMY_HASH = _hasher.hash("twiggy-no-such-account")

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


def burn_password_check(password: str) -> None:
    """Do the work of one password check and throw the answer away (login for an email with no account)."""
    verify_password(_DUMMY_HASH, password)


def password_needs_rehash(password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, ValueError):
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
