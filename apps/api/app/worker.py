"""Single background worker: lease recovery, outbox dispatch, read-only mailbox sync, exports, care periods, retention."""
from __future__ import annotations

import logging
import os
import signal
import socket
import time

from sqlalchemy.dialects.postgresql import insert as pg_insert

from . import care, dispatch, exports, mailsync, retention, sitecheck
from .config import get_settings
from .db import SessionLocal, utcnow
from .models import WorkerHeartbeat

log = logging.getLogger("caw.worker")
_stop = False


def _handle(*_):
    global _stop
    _stop = True


def heartbeat(worker_id: str, details: dict) -> None:
    with SessionLocal() as db:
        db.execute(pg_insert(WorkerHeartbeat).values(worker_id=worker_id, seen_at=utcnow(), details=details)
                   .on_conflict_do_update(index_elements=["worker_id"], set_={"seen_at": utcnow(), "details": details}))
        db.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    problems = get_settings().production_problems()
    if problems:  # same refusal as the API: a misconfigured production worker must not send or sync anything
        log.error("Refusing to start in production: %s", " ".join(problems))
        raise SystemExit(1)
    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    processed = 0
    last_hb = 0.0
    last_sync = 0.0
    last_hourly = 0.0
    sync_every = max(15, get_settings().imap_sync_seconds)
    log.info("worker %s started", worker_id)
    while not _stop:
        try:
            now = time.monotonic()
            if now - last_hb > 10:
                recovered = dispatch.recover_leases()
                heartbeat(worker_id, {"processed": processed, "recovered_last": recovered})
                last_hb = now
            if now - last_sync > sync_every:
                last_sync = now  # set first: a failing mailbox must not be retried in a tight loop
                try:
                    mailsync.run_due(sync_every)
                except Exception:  # noqa: BLE001 - mailbox problems are recorded on the sync state
                    log.exception("mailbox sync failed")
            if now - last_hourly > 3600:
                last_hourly = now
                for name, job in (("care periods", care.run_due), ("retention", retention.run_scheduled)):
                    try:
                        log.info("%s: %s", name, job())
                    except Exception:  # noqa: BLE001 - next hour retries; state is transactional
                        log.exception("%s failed", name)
            did = dispatch.run_once(worker_id)
            did = exports.run_once() or did
            did = sitecheck.run_once() or did
            if did:
                processed += 1
            else:
                time.sleep(2)
        except Exception:  # keep the loop alive; the failing row's state is already persisted
            log.exception("worker iteration failed")
            time.sleep(5)
    log.info("worker %s stopped", worker_id)


if __name__ == "__main__":
    main()
