"""Read-only IMAP synchronization and handling of replies, delivery reports and complaints (Section 11.8).

- EXAMINE + BODY.PEEK[]: nothing is moved, deleted or flagged as seen.
- Progress is tracked per (account, mailbox, UIDVALIDITY, UID). A UIDVALIDITY change triggers a full rescan that
  deduplicates by Message-ID and content fingerprint, so threads and objections survive.
- Reports are trusted only when they reference a message this workspace actually submitted (stored Message-ID)
  for the same recipient. Anything else is kept for review and has no automatic effect.
- Downstream events (bounce, complaint, reply) never overwrite the transmission state of a send intent.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import inbox, mailconfig, mailparse
from .db import SessionLocal, utcnow
from .models import (
    DeliveryEvent,
    InboundMessage,
    MailboxSyncState,
    MessageVersion,
    ReadinessCheck,
    SenderBusiness,
    SendAttempt,
    SendIntent,
    Thread,
)
from .outreach import create_task, pause_thread_followups, suppress
from .shared import DomainError, audit, email_key, sha256_hex

log = logging.getLogger("caw.mailsync")
SOFT_WINDOW = timedelta(days=14)
SOFT_LIMIT = 2
COMPLAINT_WINDOW = timedelta(days=30)


# --------------------------------------------------------------------------- IMAP loop
def sync_sender(sender_id: uuid.UUID, max_messages: int = 200) -> dict[str, Any]:
    with SessionLocal() as db:
        sender = db.get(SenderBusiness, sender_id)
        cfg = mailconfig.sync_imap(db, sender)
        ws = sender.workspace_id
    if cfg is None:
        return {"status": "not_configured", "processed": 0}
    counts: dict[str, int] = {}
    error = None
    conn = None
    try:
        conn = mailconfig.open_imap(cfg)
        typ, _ = conn.select(mailconfig._quote(cfg.mailbox), readonly=True)
        if typ != "OK":
            raise DomainError("imap_select_failed", f"Mailbox {cfg.mailbox} could not be opened read-only.", 502)
        uidv = mailconfig._resp_code(conn, "UIDVALIDITY")
        if uidv is None:
            raise DomainError("imap_no_uidvalidity", "The server did not report UIDVALIDITY; refusing to sync.", 502)
        with SessionLocal() as db:
            state = _state(db, ws, cfg.account, cfg.mailbox)
            if state.uid_validity != uidv:
                if state.uid_validity is not None:
                    state.rescans += 1
                    audit(db, ws, None, "mailbox.uidvalidity_changed", "mailbox_sync_state", state.id,
                          details={"old": state.uid_validity, "new": uidv})
                state.uid_validity, state.last_uid = uidv, 0
            last_uid = state.last_uid
            db.commit()
        typ, data = conn.uid("SEARCH", None, f"UID {last_uid + 1}:*")
        uids = sorted({int(x) for x in (data[0] or b"").split()} if data else set())
        uids = [u for u in uids if u > last_uid][:max_messages]
        for uid in uids:
            typ, md = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
            raw = next((part[1] for part in md or [] if isinstance(part, tuple) and len(part) > 1), None)
            with SessionLocal() as db:
                try:
                    outcome = process_raw(db, ws, sender_id, cfg.account, cfg.mailbox, uidv, uid, raw or b"")
                    db.commit()
                except IntegrityError:  # concurrent sync stored it first
                    db.rollback()
                    outcome = "duplicate"
                except Exception as e:  # noqa: BLE001 - a malformed message must not block the mailbox
                    db.rollback()
                    log.exception("inbound message %s/%s failed", cfg.mailbox, uid)
                    create_task(db, ws, f"Inbound message UID {uid} in {cfg.mailbox} could not be processed: "
                                        f"{type(e).__name__}", kind="reply_needed")
                    outcome = "error"
                state = _state(db, ws, cfg.account, cfg.mailbox)
                state.last_uid = max(state.last_uid, uid)
                db.commit()
            counts[outcome] = counts.get(outcome, 0) + 1
    except DomainError as e:
        error = e.message
    except Exception as e:  # noqa: BLE001 - connection problems are reported, not raised into the worker loop
        error = f"{type(e).__name__}: {e}"
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:  # noqa: BLE001
                pass
    with SessionLocal() as db:
        state = _state(db, ws, cfg.account, cfg.mailbox)
        state.last_sync_at = utcnow()
        state.last_error = error
        db.commit()
    return {"status": "error" if error else "ok", "error": error, "processed": sum(counts.values()), "outcomes": counts,
            "mailbox": cfg.mailbox, "source": cfg.kind}


def _state(db: Session, ws, account: str, mailbox: str) -> MailboxSyncState:
    st = db.scalar(select(MailboxSyncState).where(MailboxSyncState.workspace_id == ws, MailboxSyncState.account == account,
                                                  MailboxSyncState.mailbox == mailbox).with_for_update())
    if st is None:
        st = MailboxSyncState(workspace_id=ws, account=account, mailbox=mailbox, last_uid=0, rescans=0)
        db.add(st)
        db.flush()
    return st


def run_due(interval_seconds: int) -> int:
    """Called by the worker: synchronize every configured mailbox whose last sync is older than the interval."""
    n = 0
    with SessionLocal() as db:
        senders = db.scalars(select(SenderBusiness)).all()
        due = []
        for s in senders:
            try:
                cfg = mailconfig.sync_imap(db, s)
            except DomainError:
                continue
            if cfg is None:
                continue
            st = db.scalar(select(MailboxSyncState).where(MailboxSyncState.workspace_id == s.workspace_id,
                                                          MailboxSyncState.account == cfg.account,
                                                          MailboxSyncState.mailbox == cfg.mailbox))
            if st is None or st.last_sync_at is None or st.last_sync_at < utcnow() - timedelta(seconds=interval_seconds):
                due.append(s.id)
    for sid in due:
        sync_sender(sid)
        n += 1
    return n


# --------------------------------------------------------------------------- one message
def _fingerprint(p: mailparse.Parsed) -> str:
    return sha256_hex(f"{email_key(p.from_email) or p.from_email}|{p.subject}|{inbox.sanitize_text(p.body_text)[:2000]}")


def process_raw(db: Session, ws, sender_id, account: str, mailbox: str, uidv: int, uid: int, raw: bytes) -> str:
    sender = db.get(SenderBusiness, sender_id)
    if db.scalar(select(InboundMessage.id).where(
            InboundMessage.workspace_id == ws, InboundMessage.account == account, InboundMessage.mailbox == mailbox,
            InboundMessage.uid_validity == uidv, InboundMessage.uid == uid)):
        return "already_stored"
    p = mailparse.parse(raw)
    fp = _fingerprint(p)
    # After a UIDVALIDITY change the same message reappears under new coordinates: keep the original.
    if db.scalar(select(InboundMessage.id).where(
            InboundMessage.workspace_id == ws, InboundMessage.account == account, InboundMessage.mailbox == mailbox,
            InboundMessage.fingerprint == fp,
            InboundMessage.message_id_header.is_not_distinct_from(p.message_id))):
        return "duplicate_after_rescan"

    if p.message_id:
        rc = db.scalar(select(ReadinessCheck).where(
            ReadinessCheck.workspace_id == ws, ReadinessCheck.kind == "auth_test", ReadinessCheck.test_message_id == p.message_id))
        if rc is not None:
            if rc.status == "pending":
                complete_auth_test(db, rc, sender, p)
            return "readiness_test"
        if db.scalar(select(SendAttempt.id).join(SendIntent, SendIntent.id == SendAttempt.intent_id).where(
                SendIntent.workspace_id == ws, SendAttempt.message_id_header == p.message_id)):
            return "own_message"  # a copy of something we sent (e.g. a Cc or a shared mailbox)

    if p.report_type == "delivery-status":
        return _handle_dsn(db, ws, sender, account, mailbox, uidv, uid, p)
    if p.report_type == "feedback-report":
        return _handle_arf(db, ws, sender, account, mailbox, uidv, uid, p)
    if p.report_type or not email_key(p.from_email):
        # Unknown report types or messages without a usable sender go to review.
        msg = _store(db, ws, account, mailbox, uidv, uid, p, "needs_matching", None)
        create_task(db, ws, f"Review an inbound message that could not be classified ({p.subject[:80]})", kind="reply_needed")
        return "needs_review" if msg else "skipped"

    msg = inbox.ingest(
        db, ws, mailbox=mailbox, uid_validity=uidv, uid=uid, from_email=p.from_email, subject=p.subject,
        body=p.body_text, message_id=p.message_id, in_reply_to=p.in_reply_to, references=p.references,
        auto_submitted=p.automation, account=account,
        authentication_results=p.authentication_results[0] if p.authentication_results else None,
    )
    if msg.thread_id:
        intent = _intent_for_reply(db, ws, msg)
        kind = {"auto_reply": "auto_reply", "opt_out": "unsubscribed"}.get(msg.classification, "human_reply")
        db.add(DeliveryEvent(workspace_id=ws, intent_id=intent.id if intent else None, inbound_message_id=msg.id,
                             kind=kind, recipient_key=email_key(p.from_email), trusted=intent is not None,
                             details={"automation": p.automation} if p.automation else {}))
    return msg.classification


def _store(db: Session, ws, account, mailbox, uidv, uid, p: mailparse.Parsed, classification: str,
           thread: Thread | None) -> InboundMessage:
    return inbox.ingest(
        db, ws, mailbox=mailbox, uid_validity=uidv, uid=uid, from_email=p.from_email if email_key(p.from_email) else "unknown-sender@example.invalid",
        subject=p.subject, body=p.body_text, message_id=p.message_id, in_reply_to=p.in_reply_to, references=p.references,
        auto_submitted=p.automation, account=account, report_type=p.report_type,
        authentication_results=p.authentication_results[0] if p.authentication_results else None,
        classification=classification, thread=thread, apply_effects=False,
    )


def _intent_for_reply(db: Session, ws, msg: InboundMessage) -> SendIntent | None:
    ids = mailparse.ID_RE.findall(" ".join(filter(None, [msg.in_reply_to, msg.references])))
    if ids:
        it = db.scalar(select(SendIntent).where(SendIntent.workspace_id == ws, SendIntent.message_id_header.in_(ids)))
        if it:
            return it
    return db.scalar(select(SendIntent).where(SendIntent.thread_id == msg.thread_id,
                                              SendIntent.state == "accepted_by_transport")
                     .order_by(SendIntent.updated_at.desc()))


def _attempt_for(db: Session, ws, original_message_id: str | None) -> tuple[SendAttempt | None, SendIntent | None]:
    if not original_message_id:
        return None, None
    a = db.scalar(select(SendAttempt).join(SendIntent, SendIntent.id == SendAttempt.intent_id).where(
        SendIntent.workspace_id == ws, SendAttempt.message_id_header == original_message_id)
        .order_by(SendAttempt.attempt_no.desc()))
    return (a, db.get(SendIntent, a.intent_id)) if a else (None, None)


def _unmatched(db: Session, ws, msg: InboundMessage, p: mailparse.Parsed, why: str) -> str:
    db.add(DeliveryEvent(workspace_id=ws, inbound_message_id=msg.id, kind="unmatched_report", trusted=False,
                         recipient_key=email_key(p.original_recipient or "") or None,
                         details={"report_type": p.report_type, "reason": why, "original_message_id": p.original_message_id}))
    create_task(db, ws, f"Review a {p.report_type} report: {why}. No automatic action was taken.", kind="reply_needed")
    return "unmatched_report"


def _handle_dsn(db: Session, ws, sender: SenderBusiness, account, mailbox, uidv, uid, p: mailparse.Parsed) -> str:
    attempt, intent = _attempt_for(db, ws, p.original_message_id)
    thread = db.get(Thread, intent.thread_id) if intent else None
    msg = _store(db, ws, account, mailbox, uidv, uid, p, "bounce", thread)
    if attempt is None:
        return _unmatched(db, ws, msg, p, "it does not reference a message sent from this workspace")
    mv = db.get(MessageVersion, intent.approved_version_id)
    expected = email_key(mv.recipient_email)
    recipients = p.dsn or [mailparse.DsnRecipient(p.original_recipient, None, None, None)]
    outcome = "bounce_ignored"
    for r in recipients:
        rk = email_key(r.final_recipient or p.original_recipient or "")
        if rk and rk != expected:
            _unmatched(db, ws, msg, p, f"the reported recipient {r.final_recipient} differs from the original recipient")
            outcome = "unmatched_report"
            continue
        kind = mailparse.bounce_kind(r)
        base = dict(workspace_id=ws, intent_id=intent.id, attempt_id=attempt.id, inbound_message_id=msg.id,
                    recipient_key=expected, status_code=r.status, diagnostic=r.diagnostic, trusted=True,
                    details={"action": r.action})
        if kind == "none":
            continue
        if kind == "hard":
            db.add(DeliveryEvent(kind="bounce_hard", **base))
            suppress(db, ws, sender.id, expected, "hard_bounce", f"DSN {r.status} for {mv.recipient_email}")
            pause_thread_followups(db, thread, f"hard bounce {r.status}")
            outcome = "bounce_hard"
        elif kind == "policy":
            db.add(DeliveryEvent(kind="bounce_policy", **base))
            sender.global_pause = True
            audit(db, ws, None, "sender.paused_after_policy_bounce", "sender_business", sender.id,
                  reason=f"{r.status} {r.diagnostic or ''}"[:500])
            create_task(db, ws, f"Sending paused: a receiving server rejected your mail for policy/authentication "
                                f"({r.status}). Review the sender configuration before resuming.", kind="reply_needed")
            outcome = "bounce_policy"
        elif kind == "soft":
            db.add(DeliveryEvent(kind="delayed" if r.action == "delayed" else "bounce_soft", **base))
            db.flush()
            recent = db.scalar(select(func.count()).select_from(DeliveryEvent).where(
                DeliveryEvent.workspace_id == ws, DeliveryEvent.recipient_key == expected, DeliveryEvent.trusted.is_(True),
                DeliveryEvent.kind.in_(("bounce_soft", "delayed")), DeliveryEvent.created_at >= utcnow() - SOFT_WINDOW)) or 0
            if recent >= SOFT_LIMIT:
                suppress(db, ws, sender.id, expected, "repeated_soft_bounce",
                         f"{recent} temporary failures within {SOFT_WINDOW.days} days", scope="paused")
                outcome = "recipient_paused"
            else:
                outcome = "bounce_soft"
        else:
            db.add(DeliveryEvent(kind="bounce_other", **base))
            create_task(db, ws, f"Review a permanent delivery failure to {mv.recipient_email} ({r.status}). "
                                "It is not a clear address failure, so the address was not suppressed.", kind="reply_needed",
                        opportunity_id=thread.opportunity_id if thread else None)
            outcome = "bounce_other"
    return outcome


def _handle_arf(db: Session, ws, sender: SenderBusiness, account, mailbox, uidv, uid, p: mailparse.Parsed) -> str:
    attempt, intent = _attempt_for(db, ws, p.original_message_id)
    thread = db.get(Thread, intent.thread_id) if intent else None
    msg = _store(db, ws, account, mailbox, uidv, uid, p, "complaint", thread)
    if attempt is None:
        return _unmatched(db, ws, msg, p, "it does not reference a message sent from this workspace")
    mv = db.get(MessageVersion, intent.approved_version_id)
    expected = email_key(mv.recipient_email)
    db.add(DeliveryEvent(workspace_id=ws, intent_id=intent.id, attempt_id=attempt.id, inbound_message_id=msg.id,
                         kind="complaint", recipient_key=expected, trusted=True,
                         details={"feedback_type": p.feedback_type}))
    suppress(db, ws, sender.id, expected, "complaint", f"feedback report ({p.feedback_type or 'unspecified'})")
    pause_thread_followups(db, thread, "complaint received")
    db.flush()
    lim = mailconfig.limits(db, sender)
    n = db.scalar(select(func.count()).select_from(DeliveryEvent).where(
        DeliveryEvent.workspace_id == ws, DeliveryEvent.kind == "complaint", DeliveryEvent.trusted.is_(True),
        DeliveryEvent.created_at >= utcnow() - COMPLAINT_WINDOW)) or 0
    if n >= lim["complaint_pause_threshold"]:
        sender.global_pause = True
        audit(db, ws, None, "sender.paused_after_complaints", "sender_business", sender.id,
              details={"complaints_30d": n, "threshold": lim["complaint_pause_threshold"]})
        create_task(db, ws, f"Sending paused after {n} complaint(s) in 30 days. Investigate before resuming.",
                    kind="reply_needed")
    return "complaint"


def complete_auth_test(db: Session, rc: ReadinessCheck, sender: SenderBusiness, p: mailparse.Parsed) -> None:
    domain = (sender.from_email or "").rsplit("@", 1)[-1]
    r = mailparse.evaluate_authentication(p, domain)
    rc.status, rc.summary = r["status"], r["summary"]
    rc.details = {**(rc.details or {}), "results": r["results"],
                  "authentication_results": p.authentication_results[:1], "received_at": utcnow().isoformat()}
    rc.completed_at = utcnow()
    audit(db, rc.workspace_id, None, "mail.check_auth_test_completed", "sender_business", sender.id,
          details={"status": rc.status})
