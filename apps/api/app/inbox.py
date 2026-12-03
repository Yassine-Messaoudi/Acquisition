"""Inbound mail ingestion: one validated path for the dev fixture and (later) the IMAP adapter."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import utcnow
from .models import Contact, InboundMessage, Opportunity, SendAttempt, SendIntent, Thread
from .outreach import create_task, get_sender, pause_thread_followups, suppress
from .shared import DomainError, audit, email_key, sha256_hex

MAX_BODY = 50_000
OPT_OUT_PATTERNS = re.compile(
    r"^\s*(?:(?:please|kindly|merci de|veuillez|pouvez-vous|can you|could you)\s+)?"
    r"(stop|unsubscribe|remove me|take me off|retirez-moi|supprimez-moi|désinscri\w*|desinscri\w*|ne plus recevoir|désabonne\w*|desabonne\w*)\b",
    re.IGNORECASE,
)
TAG_RE = re.compile(r"<[^>]+>")
ID_RE = re.compile(r"<[^<>\s]+>")


def sanitize_text(body: str) -> str:
    """Inbound bodies are stored as inert plain text: tags removed, length bounded."""
    text = TAG_RE.sub("", body or "")
    text = text.replace("\x00", "")
    return text[:MAX_BODY]


def classify(from_addr: str, subject: str | None, body: str, auto_submitted: str | None, content_type: str | None) -> str:
    local = from_addr.split("@", 1)[0].lower()
    if (content_type or "").lower().startswith("multipart/report") or local in ("mailer-daemon", "postmaster"):
        return "bounce"
    if auto_submitted and auto_submitted.strip().lower() != "no":
        return "auto_reply"
    first = (body or "").strip().splitlines()[0] if (body or "").strip() else ""
    if OPT_OUT_PATTERNS.match(first) or OPT_OUT_PATTERNS.match(subject or ""):
        return "opt_out"
    return "human_reply"


def _match_thread(db: Session, workspace_id, in_reply_to: str | None, references: str | None, from_key: str | None):
    ids = ID_RE.findall(" ".join(filter(None, [in_reply_to, references])))
    if ids:
        intent = db.scalar(
            select(SendIntent).where(SendIntent.workspace_id == workspace_id, SendIntent.message_id_header.in_(ids))
        )
        if intent:
            return db.get(Thread, intent.thread_id), "in_reply_to"
    if from_key:
        threads = db.scalars(
            select(Thread).join(Contact, Contact.id == Thread.contact_id).where(
                Thread.workspace_id == workspace_id, Contact.email_key == from_key
            )
        ).all()
        if len(threads) == 1:
            return threads[0], "sender_address"
    return None, "unmatched"


def ingest(
    db: Session,
    workspace_id: uuid.UUID,
    *,
    mailbox: str,
    uid_validity: int,
    uid: int,
    from_email: str,
    subject: str | None,
    body: str,
    message_id: str | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
    auto_submitted: str | None = None,
    content_type: str | None = None,
    received_at: datetime | None = None,
    is_fixture: bool = False,
    account: str = "",
    report_type: str | None = None,
    authentication_results: str | None = None,
    classification: str | None = None,
    thread: Thread | None = None,
    apply_effects: bool = True,
) -> InboundMessage:
    existing = db.scalar(
        select(InboundMessage).where(
            InboundMessage.workspace_id == workspace_id, InboundMessage.account == account,
            InboundMessage.mailbox == mailbox, InboundMessage.uid_validity == uid_validity, InboundMessage.uid == uid
        )
    )
    if existing:
        return existing
    from_key = email_key(from_email)
    if not from_key:
        raise DomainError("invalid_from", "The inbound message has no valid sender address.", 422)
    text = sanitize_text(body)
    cls = classification or classify(from_key, subject, text, auto_submitted, content_type)
    if thread is not None:
        method = "report_reference"
    else:
        thread, method = _match_thread(db, workspace_id, in_reply_to, references, from_key)
    msg = InboundMessage(
        workspace_id=workspace_id,
        thread_id=thread.id if thread else None,
        account=account,
        report_type=report_type,
        authentication_results=(authentication_results or None),
        mailbox=mailbox,
        uid_validity=uid_validity,
        uid=uid,
        message_id_header=(message_id or "")[:300] or None,
        in_reply_to=(in_reply_to or "")[:300] or None,
        references=references,
        from_email=from_email.strip()[:320],
        subject=(subject or "")[:1000],
        body_text=text,
        auto_submitted=auto_submitted,
        classification=cls if thread or cls in ("bounce", "auto_reply", "complaint") else "needs_matching",
        match_method=method,
        fingerprint=sha256_hex(f"{from_key}|{subject}|{text[:2000]}"),
        received_at=received_at or utcnow(),
        is_fixture=is_fixture,
    )
    db.add(msg)
    db.flush()
    if apply_effects:
        _apply_effects(db, workspace_id, msg, thread, actor=None)
    return msg


def _apply_effects(db: Session, workspace_id, msg: InboundMessage, thread: Thread | None, actor) -> None:
    cls = msg.classification
    sender = get_sender(db, workspace_id)
    if cls in ("bounce", "complaint"):
        # Parsed reports are handled by mailsync (matched to a real attempt); anything reaching here needs review.
        create_task(db, workspace_id, f"Review delivery report from {msg.from_email}", kind="reply_needed",
                    opportunity_id=thread.opportunity_id if thread else None)
        return
    if cls == "auto_reply" or thread is None:
        if thread is None and cls != "auto_reply":
            create_task(db, workspace_id, f"Match inbound message from {msg.from_email} to a conversation",
                        kind="reply_needed")
        return
    thread.last_in_at = msg.received_at
    paused = pause_thread_followups(db, thread, f"{cls} received; follow-ups paused until you decide")
    thread.status = "awaiting_response"
    opp = db.get(Opportunity, thread.opportunity_id)
    if cls in ("human_reply", "interested") and opp.sales_stage in ("research", "qualified", "contacted"):
        opp.sales_stage = "replied"
        opp.version += 1
    if cls in ("opt_out", "declined"):
        contact = db.get(Contact, thread.contact_id)
        if contact.email_key:
            suppress(db, workspace_id, sender.id, contact.email_key, cls, f"inbound message {msg.id}", actor)
        opp.next_action = "Opted out or declined: no further outreach." if cls == "opt_out" else \
            "Declined: outreach stopped. Record a loss reason or archive."
        opp.version += 1
    else:
        opp.next_action = "Respond to the reply"
        create_task(db, workspace_id, f"Respond to reply from {msg.from_email}", kind="reply_needed",
                    opportunity_id=opp.id)
    audit(db, workspace_id, actor, f"inbound.{cls}", "thread", thread.id,
          details={"inbound_id": str(msg.id), "followups_paused": paused})


def reclassify(db: Session, workspace_id, actor, msg_id: uuid.UUID, classification: str, thread_id: uuid.UUID | None):
    if classification not in ("human_reply", "auto_reply", "interested", "declined", "opt_out", "bounce", "complaint"):
        raise DomainError("invalid_classification", "Unknown classification.", 422)
    msg = db.scalar(select(InboundMessage).where(InboundMessage.id == msg_id, InboundMessage.workspace_id == workspace_id))
    if msg is None:
        raise DomainError("not_found", "Message not found.", 404)
    thread = None
    if thread_id:
        thread = db.scalar(select(Thread).where(Thread.id == thread_id, Thread.workspace_id == workspace_id))
        if thread is None:
            raise DomainError("not_found", "Conversation not found.", 404)
        msg.thread_id = thread.id
        msg.match_method = "operator"
    elif msg.thread_id:
        thread = db.get(Thread, msg.thread_id)
    previous = msg.classification
    msg.classification = classification
    audit(db, workspace_id, actor, "inbound.reclassified", "inbound_message", msg.id,
          details={"from": previous, "to": classification})
    if previous != classification:
        _apply_effects(db, workspace_id, msg, thread, actor)
    return msg


def next_dev_uid(db: Session, mailbox: str) -> int:
    return (db.scalar(select(func.max(InboundMessage.uid)).where(InboundMessage.mailbox == mailbox)) or 0) + 1


def last_attempt_message_id(db: Session, thread_id) -> str | None:
    return db.scalar(
        select(SendAttempt.message_id_header)
        .join(SendIntent, SendIntent.id == SendAttempt.intent_id)
        .where(SendIntent.thread_id == thread_id)
        .order_by(SendAttempt.created_at.desc())
    )


def thread_view(db: Session, thread: Thread) -> dict[str, Any]:
    from .models import MessageVersion

    items: list[dict[str, Any]] = []
    for intent in db.scalars(select(SendIntent).where(SendIntent.thread_id == thread.id)).all():
        mv = db.get(MessageVersion, intent.approved_version_id)
        items.append({
            "direction": "out", "at": (intent.updated_at or intent.created_at).isoformat(), "state": intent.state,
            "state_reason": intent.state_reason, "subject": mv.subject, "body": mv.body_text, "intent_id": str(intent.id),
            "step": intent.step, "scheduled_for": intent.scheduled_for.isoformat(),
        })
    for m in db.scalars(select(InboundMessage).where(InboundMessage.thread_id == thread.id)).all():
        items.append({
            "direction": "in", "at": m.received_at.isoformat(), "classification": m.classification,
            "subject": m.subject, "body": m.body_text, "from": m.from_email, "id": str(m.id),
        })
    items.sort(key=lambda x: x["at"])
    return {
        "id": str(thread.id), "subject": thread.subject, "status": thread.status,
        "automation_paused": thread.automation_paused, "opportunity_id": str(thread.opportunity_id),
        "contact_id": str(thread.contact_id), "items": items,
    }
