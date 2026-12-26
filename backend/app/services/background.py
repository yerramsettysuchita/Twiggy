"""Work that must never hold up a response: sending email and web push.

`after_commit(db, fn, *args)` runs fn(*args) on a small thread pool, but only once the request's transaction has
committed. So a sign-in code is emailed only after its hash is safely stored (the person can never get a code the
server does not know yet), and if the request fails and rolls back, nothing is sent at all.

The person gets their answer as soon as the database has committed; Brevo, Resend or a push service taking a second
(or failing) no longer adds to it. A failure is logged by type only (never the address, code or key); the in-app
notification row and the code are already stored, and the code screen offers "Resend code".
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event
from sqlalchemy.orm import Session

log = logging.getLogger("twiggy.background")
_KEY = "_after_commit_jobs"
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="twiggy-send")


def after_commit(db: Session, fn, *args) -> None:
    db.connection()  # make sure a real transaction is open, so a later rollback really drops the job
    db.info.setdefault(_KEY, []).append((fn, args))


def _run(fn, args) -> None:
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001 - a background send must never crash the worker
        log.warning("background %s failed: %s", getattr(fn, "__name__", "job"), type(e).__name__)


@event.listens_for(Session, "after_commit")
def _submit(session: Session) -> None:
    for fn, args in session.info.pop(_KEY, []):
        _pool.submit(_run, fn, args)


@event.listens_for(Session, "after_rollback")
def _drop(session: Session) -> None:
    session.info.pop(_KEY, None)  # the transaction did not happen, so neither does its email or push
