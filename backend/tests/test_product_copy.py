"""Twiggy is a product, not a demo (25 Dec 2026): no "guest", no "demo", no "no real money" in anything a person
reads. The browser scripts check every captured screen (frontend/scripts/lib/account.mjs assertCleanCopy); this test
checks the text the server writes: every notification template in every tone, and every string literal (not
docstrings or comments) in the modules that write emails, receipts, rider chat, payment and order messages.
"Test mode" is allowed once: the label beside the Razorpay checkout (payments.TEST_LABEL)."""
import ast
import re
from pathlib import Path

import pytest

from notifications import templates

BANNED = re.compile(r"\b(guests?|demo)\b|no real money", re.I)
APP = Path(__file__).resolve().parents[1]
COPY_MODULES = ["app/services/mailer.py", "app/services/email_auth.py", "app/services/invoice.py",
                "app/services/orders.py", "app/services/delivery.py", "app/services/payments.py",
                "app/services/notify.py", "app/services/sample_account.py", "notifications/templates.py",
                "app/api/routes.py"]


def _literals(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                  and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings]


@pytest.mark.parametrize("module", COPY_MODULES)
def test_no_guest_or_demo_wording_in_server_copy(module):
    hits = [(line, s) for line, s in _literals(APP / module) if BANNED.search(s)]
    # the one technical exception: the dead "guest" token kind, refused in resolve_token (users.py, not listed)
    assert hits == [], f"{module}: {hits}"


@pytest.mark.parametrize("type_", sorted(templates.TEMPLATES))
@pytest.mark.parametrize("tone", templates.TONES)
def test_every_notification_reads_as_a_product(type_, tone):
    msg = templates.render(type_, tone, **templates.SAMPLE_PARAMS.get(type_, {}))
    if msg is None:  # tone "off" silences promos
        return
    text = " ".join(str(v) for v in msg.values() if isinstance(v, str))
    assert not BANNED.search(text), f"{type_}/{tone}: {text}"


def test_test_mode_is_named_only_beside_the_checkout():
    from app.services import payments
    assert payments.TEST_LABEL == "Test mode"
    mentions = [m for m in COPY_MODULES if m != "app/services/payments.py"
                for _, s in _literals(APP / m) if re.search(r"test mode", s, re.I)]
    assert mentions == []
