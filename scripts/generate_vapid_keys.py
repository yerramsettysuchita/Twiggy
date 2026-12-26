"""Generate a VAPID key pair for web push notifications.

Run:
    backend/.venv/Scripts/python scripts/generate_vapid_keys.py            # instructions only
    backend/.venv/Scripts/python scripts/generate_vapid_keys.py --generate # print a new key pair

The keys are printed to YOUR terminal once and written nowhere. Copy them into .env
(gitignored) locally and into your host's secret settings in production. Never commit them
and never paste them into chat, issues or logs. If a private key leaks, generate a new pair:
existing browser subscriptions must then subscribe again.

Format (what browsers and pywebpush expect):
  VAPID_PUBLIC_KEY  = base64url (no padding) of the uncompressed P-256 public point (65 bytes)
  VAPID_PRIVATE_KEY = base64url (no padding) of the raw 32 byte private scalar
  VAPID_SUBJECT     = mailto:you@example.com or https://your-site (contact for push services)
"""

from __future__ import annotations

import base64
import sys

INSTRUCTIONS = """\
Web push (VAPID) keys are optional. Without them the app still runs: in-app notifications
work and web push is reported as "disabled" by GET /api/health.

To enable web push:
  1. Run this script with --generate. It prints a new key pair to this terminal only.
  2. Put the three values in .env (never in .env.example, never in git):
       VAPID_PUBLIC_KEY=...
       VAPID_PRIVATE_KEY=...
       VAPID_SUBJECT=mailto:you@example.com
  3. In production, add the same three values in the host's secret settings.
  4. Restart the backend and check: python scripts/check_env.py (shows SET or MISSING, never values).
"""


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def generate() -> tuple[str, str]:
    """Return (public_key, private_key), both base64url without padding."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    private_raw = key.private_numbers().private_value.to_bytes(32, "big")
    public_raw = key.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)
    return _b64url(public_raw), _b64url(private_raw)


def main(argv: list[str]) -> int:
    print(INSTRUCTIONS)
    if "--generate" not in argv:
        print("Nothing generated. Re-run with --generate to print a new key pair.")
        return 0
    public, private = generate()
    print("New key pair (shown once, stored nowhere). Copy into .env now:\n")
    print(f"VAPID_PUBLIC_KEY={public}")
    print(f"VAPID_PRIVATE_KEY={private}")
    print("VAPID_SUBJECT=mailto:you@example.com")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
