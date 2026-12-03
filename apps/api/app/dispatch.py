"""Worker-side outbox processing: lease claim, send-time recheck, SMTP submission, outcome mapping.

No database transaction is held open during network I/O. An exception after DATA was
transmitted is recorded as delivery_unknown and is never retried automatically.
"""
from __future__ import annotations

import random
import smtplib
import socket
import ssl
import uuid
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from typing import Callable

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import eligibility, mailconfig
from .config import get_settings
from .db import SessionLocal, utcnow
from .models import (
    Campaign,
    Contact,
    Draft,
    MessageApproval,
    MessageVersion,
    Opportunity,
    SenderBusiness,
    SendAttempt,
    SendIntent,
    Thread,
)
from .outreach import _thread_has_inbound, _transition, next_allowed_instant, suppress
from .shared import audit

LEASE = timedelta(minutes=5)
MAX_RETRIES = 5


@dataclass
class SubmitResult:
    outcome: str  # accepted|retryable|permanent_recipient|permanent_sender|permanent_other|unknown
    code: int | None = None
    enhanced: str | None = None
    response: str | None = None


def build_mime(mv: MessageVersion, intent: SendIntent) -> str:
    msg = EmailMessage()
    msg["From"] = mv.from_header
    msg["To"] = mv.recipient_email
    if mv.reply_to:
        msg["Reply-To"] = mv.reply_to
    msg["Subject"] = mv.subject
    msg["Date"] = format_datetime(utcnow())
    msg["Message-ID"] = intent.message_id_header
    unsub = _extract_unsubscribe(mv.body_text)
    if unsub and intent.step != "reply":
        msg["List-Unsubscribe"] = f"<{unsub}>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(mv.body_text)
    msg.add_alternative(mv.body_html, subtype="html")
    return msg.as_string()


def _extract_unsubscribe(text: str) -> str | None:
    for token in text.split():
        if "/u/" in token and token.startswith("http"):
            return token.strip()
    return None


def _enhanced(resp: bytes | str | None) -> str | None:
    s = resp.decode(errors="replace") if isinstance(resp, bytes) else (resp or "")
    parts = s.split()
    if parts and parts[0].count(".") == 2 and parts[0][0] in "245":
        return parts[0]
    return None


def classify_reply(code: int, resp: bytes | str | None, phase: str) -> SubmitResult:
    text = resp.decode(errors="replace") if isinstance(resp, bytes) else (resp or "")
    enh = _enhanced(resp)
    if 400 <= code < 500:
        return SubmitResult("retryable", code, enh, text)
    if phase == "rcpt" and (code in (550, 551, 553) and (enh or "").startswith("5.1")):
        return SubmitResult("permanent_recipient", code, enh, text)
    if (enh or "").startswith("5.7") or phase == "mail":
        return SubmitResult("permanent_sender", code, enh, text)
    return SubmitResult("permanent_other", code, enh, text)


class SMTPTransport:
    """Submits one message, reporting each protocol phase before it starts."""

    name = "smtp"

    def submit(self, mime: str, mail_from: str, rcpt: str, on_phase: Callable[[str], None],
               cfg: "mailconfig.SmtpConfig | None" = None) -> SubmitResult:
        s = get_settings()
        cfg = cfg or mailconfig.sink_smtp()
        on_phase("connecting")
        phase = "connecting"
        try:
            if cfg.security == "tls":
                client = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=cfg.timeout, context=mailconfig.tls_context())
            else:
                client = smtplib.SMTP(cfg.host, cfg.port, timeout=cfg.timeout)
            with client:
                client.ehlo()
                if cfg.security == "starttls":
                    # Never downgrade: a missing STARTTLS raises and the message is not submitted.
                    client.starttls(context=mailconfig.tls_context())  # verifies certificates
                    client.ehlo()
                if cfg.username and cfg.password:
                    if cfg.security == "none":
                        raise smtplib.SMTPException("refusing to send credentials without TLS")
                    client.login(cfg.username, cfg.password)
                phase = "mail"
                on_phase("envelope")
                code, resp = client.mail(mail_from)
                if code != 250:
                    client.rset()
                    return classify_reply(code, resp, "mail")
                phase = "rcpt"
                code, resp = client.rcpt(rcpt)
                if code not in (250, 251):
                    client.rset()
                    return classify_reply(code, resp, "rcpt")
                phase = "data"
                on_phase("transmitting")
                code, resp = client.data(mime.encode("utf-8"))
                if rcpt.lower() in s.fault_uncertain:
                    raise TimeoutError("simulated lost server response after DATA (development fault injection)")
                if code == 250:
                    return SubmitResult("accepted", code, _enhanced(resp), resp.decode(errors="replace") if isinstance(resp, bytes) else str(resp))
                return classify_reply(code, resp, "data")
        except smtplib.SMTPResponseException as e:
            if phase == "data":
                # A reply to DATA was received: the outcome is known.
                return classify_reply(e.smtp_code, e.smtp_error, "data")
            return classify_reply(e.smtp_code, e.smtp_error, phase)
        except smtplib.SMTPNotSupportedError as e:  # e.g. STARTTLS missing: configuration problem, nothing sent
            return SubmitResult("permanent_sender", None, None, f"{type(e).__name__}: {e}")
        except ssl.SSLError as e:
            return SubmitResult("permanent_sender", None, None, f"TLS verification failed: {e}")
        except (smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
            if phase == "data":
                return SubmitResult("unknown", None, None, f"{type(e).__name__}: {e}")
            return SubmitResult("retryable", None, None, f"{type(e).__name__}: {e}")


_transport: SMTPTransport | None = None


def transport() -> SMTPTransport:
    global _transport
    if _transport is None:
        _transport = SMTPTransport()
    return _transport


def set_transport(t) -> None:  # tests
    global _transport
    _transport = t


# --------------------------------------------------------------------------- claim and process
def claim_one(worker_id: str) -> uuid.UUID | None:
    with SessionLocal() as db:
        now = utcnow()
        row = db.execute(
            select(SendIntent)
            .join(SenderBusiness, SenderBusiness.id == SendIntent.sender_business_id)
            .outerjoin(Campaign, Campaign.id == SendIntent.campaign_id)
            .where(
                SendIntent.state.in_(("scheduled", "rejected_retryable")),
                SendIntent.scheduled_for <= now,
                SenderBusiness.global_pause.is_(False),
                (Campaign.id.is_(None)) | (Campaign.status == "approved"),
            )
            .order_by(SendIntent.scheduled_for)
            .limit(1)
            .with_for_update(skip_locked=True, of=SendIntent)
        ).scalar_one_or_none()
        if row is None:
            return None
        _transition(db, row, "claimed", f"leased by {worker_id}")
        row.lease_owner = worker_id
        row.lease_expires_at = now + LEASE
        db.commit()
        return row.id


def _reserved(db: Session, since, *, workspace_id=None, sender_id=None, domain: str | None = None, campaign_id=None) -> int:
    """Attempts that used (or still hold) a sending slot: accepted, uncertain or in progress."""
    q = (select(func.count()).select_from(SendAttempt).join(SendIntent, SendIntent.id == SendAttempt.intent_id)
         .where(SendAttempt.created_at >= since,
                SendAttempt.outcome.in_(("accepted", "unknown")) | SendAttempt.outcome.is_(None)))
    if workspace_id is not None:
        q = q.where(SendIntent.workspace_id == workspace_id)
    if sender_id is not None:
        q = q.where(SendIntent.sender_business_id == sender_id)
    if campaign_id is not None:
        q = q.where(SendIntent.campaign_id == campaign_id)
    if domain is not None:
        q = q.join(MessageVersion, MessageVersion.id == SendIntent.approved_version_id).where(
            func.lower(func.split_part(MessageVersion.recipient_email, "@", 2)) == domain)
    return db.scalar(q) or 0


def _sent_today(db: Session, sender_id) -> int:
    return _reserved(db, utcnow() - timedelta(hours=24), sender_id=sender_id)


def _last_reservation(db: Session, sender_id):
    return db.scalar(select(func.max(SendAttempt.created_at)).join(SendIntent, SendIntent.id == SendAttempt.intent_id)
                     .where(SendIntent.sender_business_id == sender_id))


def _limit_wait(db: Session, intent: SendIntent, sender: SenderBusiness, recipient: str, now) -> tuple[str, object] | None:
    """Return (reason, next instant) when a limit is exhausted, else None. Called under the sender lock."""
    lim = mailconfig.limits(db, sender)
    day = now - timedelta(hours=24)
    domain = recipient.rsplit("@", 1)[-1].lower()
    if _reserved(db, day, sender_id=sender.id) >= lim["sender_daily"]:
        return "daily sending limit reached", now + timedelta(hours=12)
    if _reserved(db, day, workspace_id=intent.workspace_id) >= lim["workspace_daily"]:
        return "workspace daily limit reached", now + timedelta(hours=12)
    if _reserved(db, day, sender_id=sender.id, domain=domain) >= lim["domain_daily"]:
        return f"daily limit for recipient domain {domain} reached", now + timedelta(hours=12)
    if intent.campaign_id:
        c = db.get(Campaign, intent.campaign_id)
        if _reserved(db, day, campaign_id=c.id) >= c.daily_cap:
            return "campaign daily cap reached", now + timedelta(hours=12)
    if lim["min_interval_seconds"]:
        last = _last_reservation(db, sender.id)
        if last is not None and (now - last).total_seconds() < lim["min_interval_seconds"]:
            return "pacing: minimum interval between messages", last + timedelta(seconds=lim["min_interval_seconds"])
    return None


def prepare(intent_id: uuid.UUID, worker_id: str) -> uuid.UUID | None:
    """Send-time recheck. Returns an attempt id when the message may be submitted now."""
    with SessionLocal() as db:
        intent = db.scalar(select(SendIntent).where(SendIntent.id == intent_id).with_for_update())
        if intent is None or intent.state != "claimed" or intent.lease_owner != worker_id:
            return None
        sender = db.get(SenderBusiness, intent.sender_business_id)
        contact = db.get(Contact, intent.contact_id)
        thread = db.get(Thread, intent.thread_id)
        mv = db.get(MessageVersion, intent.approved_version_id)
        approval = db.get(MessageApproval, intent.approval_id)

        if sender.global_pause:
            _transition(db, intent, "scheduled", "mail paused")
            db.commit()
            return None
        if intent.campaign_id:
            camp = db.get(Campaign, intent.campaign_id)
            if camp.status != "approved":
                _transition(db, intent, "scheduled" if camp.status == "paused" else "canceled", f"campaign {camp.status}")
                db.commit()
                return None
        if get_settings().is_production and intent.is_fixture:
            _transition(db, intent, "canceled", "demonstration records never use the production transport")
            db.commit()
            return None
        if intent.step != "reply" and thread.automation_paused:
            _transition(db, intent, "needs_review", "thread paused after a reply")
            db.commit()
            return None
        if approval is None or approval.invalidated_at is not None or approval.content_hash != mv.content_hash:
            _transition(db, intent, "needs_review", "approval invalid for the current content")
            db.commit()
            return None
        if mv.recipient_email != contact.email:
            _transition(db, intent, "needs_review", "recipient changed after approval")
            db.commit()
            return None
        draft = db.get(Draft, intent.draft_id)
        d = eligibility.evaluate(db, contact, sender, purpose=draft.purpose, step=intent.step,
                                 has_inbound_reply=_thread_has_inbound(db, intent.thread_id))
        if d.decision != "eligible":
            terminal = {"SUPPRESSED", "PERMISSION_WITHDRAWN", "SOURCE_PROHIBITS_PROSPECTING"}
            to = "canceled" if terminal & set(d.reason_codes) else "needs_review"
            _transition(db, intent, to, "send-time check: " + "; ".join(d.explanations))
            db.commit()
            return None
        t = eligibility.transport_status(sender)
        if not t["ready"]:
            _transition(db, intent, "needs_review", "transport not ready: " + "; ".join(t["problems"]))
            db.commit()
            return None
        now = utcnow()
        allowed = next_allowed_instant(now, intent.recipient_timezone)
        if allowed > now:
            intent.scheduled_for = allowed
            _transition(db, intent, "scheduled", "outside recipient-local sending window")
            db.commit()
            return None
        # Serialize slot reservation per workspace so two workers cannot both take the last slot.
        db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": f"send-slots:{intent.workspace_id}"})
        wait = _limit_wait(db, intent, sender, mv.recipient_email, now)
        if wait is not None:
            reason, after = wait
            intent.scheduled_for = next_allowed_instant(max(after, now), intent.recipient_timezone)
            _transition(db, intent, "scheduled", reason)
            db.commit()
            return None

        intent.attempts_count += 1
        attempt = SendAttempt(
            intent_id=intent.id,
            attempt_no=intent.attempts_count,
            transport=transport().name,
            phase="prepared",
            mime=build_mime(mv, intent),
            message_id_header=intent.message_id_header,
        )
        db.add(attempt)
        _transition(db, intent, "dispatching", f"attempt {intent.attempts_count}")
        intent.lease_owner = worker_id
        intent.lease_expires_at = now + LEASE
        db.commit()
        return attempt.id


def _set_phase(attempt_id: uuid.UUID, phase: str) -> None:
    with SessionLocal() as db:
        a = db.get(SendAttempt, attempt_id)
        a.phase = phase
        db.commit()


def submit(attempt_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        a = db.get(SendAttempt, attempt_id)
        intent = db.get(SendIntent, a.intent_id)
        mv = db.get(MessageVersion, intent.approved_version_id)
        sender = db.get(SenderBusiness, intent.sender_business_id)
        mime, mail_from, rcpt = a.mime, sender.from_email, mv.recipient_email
        try:
            cfg = mailconfig.dispatch_smtp(db, sender)
        except Exception as e:  # noqa: BLE001 - configuration unreadable: nothing was sent
            record_outcome(attempt_id, SubmitResult("permanent_sender", None, None, f"transport configuration: {e}"))
            return
    result = transport().submit(mime, mail_from, rcpt, lambda p: _set_phase(attempt_id, p), cfg=cfg)
    record_outcome(attempt_id, result)


def record_outcome(attempt_id: uuid.UUID, r: SubmitResult) -> None:
    with SessionLocal() as db:
        a = db.get(SendAttempt, attempt_id)
        intent = db.scalar(select(SendIntent).where(SendIntent.id == a.intent_id).with_for_update())
        a.outcome = r.outcome
        a.smtp_code = r.code
        a.enhanced_code = r.enhanced
        a.response = (r.response or "")[:1000]
        a.finished_at = utcnow()
        if r.outcome in ("accepted", "unknown", "permanent_other", "permanent_sender", "permanent_recipient"):
            a.phase = "completed"
        sender = db.get(SenderBusiness, intent.sender_business_id)
        contact = db.get(Contact, intent.contact_id)
        if r.outcome == "accepted":
            _transition(db, intent, "accepted_by_transport", "SMTP server accepted the message (not proof of inbox delivery)")
            thread = db.get(Thread, intent.thread_id)
            thread.last_out_at = utcnow()
            opp = db.get(Opportunity, thread.opportunity_id)
            if opp and opp.sales_stage in ("research", "qualified"):
                opp.sales_stage = "contacted"
                opp.first_contact_at = opp.first_contact_at or utcnow()
                opp.version += 1
        elif r.outcome == "unknown":
            _transition(db, intent, "delivery_unknown",
                        "Connection lost after the message was transmitted. It may or may not have been accepted. "
                        "Not retried automatically.")
        elif r.outcome == "retryable":
            if intent.attempts_count >= MAX_RETRIES:
                _transition(db, intent, "needs_review", f"retries exhausted: {r.response}")
            else:
                delay = timedelta(minutes=2 ** intent.attempts_count) * (1 + random.random() * 0.25)
                intent.scheduled_for = utcnow() + delay
                _transition(db, intent, "rejected_retryable", f"temporary failure, retry after fresh checks: {r.response}")
        elif r.outcome == "permanent_recipient":
            _transition(db, intent, "rejected_permanent", f"recipient rejected: {r.code} {r.enhanced}")
            if contact.email_key:
                suppress(db, intent.workspace_id, sender.id, contact.email_key, "hard_bounce", f"SMTP {r.code} {r.enhanced}")
        elif r.outcome == "permanent_sender":
            _transition(db, intent, "rejected_permanent", f"sender/policy rejection: {r.code} {r.enhanced}")
            sender.global_pause = True
            audit(db, intent.workspace_id, None, "sender.paused_after_policy_rejection", "sender_business", sender.id,
                  reason=r.response)
        else:
            _transition(db, intent, "rejected_permanent", f"rejected: {r.code} {r.response}")
        db.commit()


def recover_leases() -> int:
    """Expired leases: before any network phase -> reschedule; after transmission started -> delivery_unknown."""
    n = 0
    with SessionLocal() as db:
        now = utcnow()
        for intent in db.scalars(
            select(SendIntent).where(
                SendIntent.state.in_(("claimed", "dispatching")), SendIntent.lease_expires_at < now
            ).with_for_update(skip_locked=True)
        ).all():
            if intent.state == "claimed":
                _transition(db, intent, "scheduled", "lease expired before preparation")
            else:
                last = db.scalar(select(SendAttempt).where(SendAttempt.intent_id == intent.id)
                                 .order_by(SendAttempt.attempt_no.desc()))
                if last is None or last.phase == "prepared":
                    _transition(db, intent, "rejected_retryable", "worker stopped before contacting the server")
                    intent.scheduled_for = now
                elif last.phase in ("connecting", "envelope"):
                    last.outcome = "retryable"
                    _transition(db, intent, "rejected_retryable", "worker stopped before message data was sent")
                    intent.scheduled_for = now
                else:
                    last.outcome = "unknown"
                    _transition(db, intent, "delivery_unknown", "worker stopped during or after transmission; outcome unknown")
            n += 1
        db.commit()
    return n


def run_once(worker_id: str) -> bool:
    intent_id = claim_one(worker_id)
    if intent_id is None:
        return False
    attempt_id = prepare(intent_id, worker_id)
    if attempt_id is not None:
        submit(attempt_id)
    return True
