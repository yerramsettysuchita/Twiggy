"""Email sending, pluggable (Addendum 2): Brevo if BREVO_API_KEY is set, else Resend if RESEND_API_KEY is set, else
the dev mailbox table (shown at /dev/mailbox, switched off in production).

- Production with no provider key: refused with an error, never a silent "sent" that went nowhere.
- EMAIL_REAL_ALLOWLIST (optional, local and test runs only): when set, real email goes only to those addresses,
  the rest to the dev mailbox. It keeps local testing from emailing anyone by accident. It is IGNORED in
  production (APP_ENV=production): there every person who signs up must get their verification code.
- Tests never call a provider: conftest blanks the keys, and TRANSPORT lets a test fake the HTTP call.
The email body never contains a password; codes and links are single use and expire (see email_auth).
"""

from __future__ import annotations

import httpx
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import DevMailbox
from .errors import ServiceError

TRANSPORT: httpx.BaseTransport | None = None  # tests only


class EmailUnavailable(ServiceError):
    http_status = 503


def provider(settings: Settings) -> str:
    if settings.brevo_api_key.strip() and settings.brevo_sender_email.strip():
        return "brevo"
    if settings.resend_api_key.strip() and settings.brevo_sender_email.strip():
        return "resend"
    return "dev_mailbox"


def _allowed_for_real(settings: Settings, to: str) -> bool:
    if settings.is_production:
        return True  # the allowlist is a local safety net; production emails everyone who signs up
    allow = {a.strip().lower() for a in settings.email_real_allowlist.split(",") if a.strip()}
    return not allow or to.lower() in allow


def _how(settings: Settings, to: str) -> str:
    how = provider(settings)
    if how != "dev_mailbox" and not _allowed_for_real(settings, to):
        how = "dev_mailbox"
    return how


def route(settings: Settings, to: str) -> str:
    """Where a code for this address would go, for the code screens: "email" (a real inbox), "dev_outbox" (local
    development: stored, shown at /dev/mailbox) or "none" (production with no provider: sending is refused). It
    depends only on the server's settings and the address, never on whether an account exists."""
    how = _how(settings, to)
    if how != "dev_mailbox":
        return "email"
    return "none" if settings.is_production else "dev_outbox"


def send(db: Session, settings: Settings, to: str, subject: str, text: str) -> str:
    """Send one plain text email; returns where it went: brevo, resend or dev_mailbox."""
    how = _how(settings, to)
    if how == "dev_mailbox":
        if settings.is_production:
            raise EmailUnavailable("EMAIL_UNAVAILABLE", "Email is not set up on this server yet. Try the sample "
                                                        "account on the login page, or try again later.")
        db.add(DevMailbox(to_email=to, subject=subject[:200], body=text))
        db.flush()
        return how
    sender = settings.brevo_sender_email.strip()
    with httpx.Client(timeout=15, transport=TRANSPORT) as http:
        if how == "brevo":
            r = http.post("https://api.brevo.com/v3/smtp/email", headers={"api-key": settings.brevo_api_key},
                          json={"sender": {"email": sender, "name": "Twiggy"}, "to": [{"email": to}],
                                "subject": subject, "textContent": text})
        else:
            r = http.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                          json={"from": f"Twiggy <{sender}>", "to": [to], "subject": subject, "text": text})
    if r.status_code >= 300:
        raise EmailUnavailable("EMAIL_SEND_FAILED", "We could not send the email right now. Try again in a minute.",
                               details={"provider": how, "status": r.status_code})
    return how
