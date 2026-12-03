"""Composer, approval, durable send intents, suppression (Section 11, Section 13.2)."""
from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from . import eligibility
from .auth import Principal
from .config import get_settings
from .db import utcnow
from .models import (
    Contact,
    Draft,
    Evidence,
    InboundMessage,
    Location,
    MessageApproval,
    MessageVersion,
    Opportunity,
    SenderBusiness,
    SendIntent,
    SendIntentHistory,
    SourcePolicy,
    Suppression,
    Task,
    Thread,
    UnsubscribeToken,
)
from .shared import DomainError, NotFound, audit, canonical_hash, new_token, sha256_hex
from .templates import T, RenderError, render

PENDING_STATES = ("needs_review", "scheduled", "claimed", "rejected_retryable")
FINAL_OR_INFLIGHT = ("dispatching", "accepted_by_transport", "delivery_unknown", "rejected_permanent")


# --------------------------------------------------------------------------- helpers
def get_sender(db: Session, workspace_id: uuid.UUID) -> SenderBusiness:
    s = db.scalar(select(SenderBusiness).where(SenderBusiness.workspace_id == workspace_id))
    if s is None:
        raise DomainError("sender_missing", "Configure your sender identity in Setup first.", 409)
    return s


def zone(tz: str | None) -> ZoneInfo:
    if not tz:
        raise DomainError("timezone_required", "Choose the recipient's time zone first.", 422)
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise DomainError("invalid_timezone", f"'{tz}' is not a valid IANA time zone.", 422)


def next_allowed_instant(after_utc: datetime, tz: str, window: str | None = None, weekdays_only: bool | None = None) -> datetime:
    """Earliest instant >= after_utc inside the recipient-local sending window. Handles DST via zoneinfo."""
    settings = get_settings()
    window = settings.send_window if window is None else window
    weekdays_only = settings.send_window_weekdays_only if weekdays_only is None else weekdays_only
    if not window:
        return after_utc
    z = zone(tz)
    start_s, end_s = window.split("-")
    start_t, end_t = time.fromisoformat(start_s), time.fromisoformat(end_s)
    local = after_utc.astimezone(z)
    for day_offset in range(0, 9):
        day = (local + timedelta(days=day_offset)).date()
        if weekdays_only and day.weekday() >= 5:
            continue
        # Normalising through UTC resolves nonexistent (DST gap) local times forward.
        start = datetime.combine(day, start_t, tzinfo=z).astimezone(ZoneInfo("UTC"))
        end = datetime.combine(day, end_t, tzinfo=z).astimezone(ZoneInfo("UTC"))
        if after_utc < start:
            return start
        if start <= after_utc < end:
            return after_utc
    raise DomainError("no_send_window", "No allowed sending time found in the next week.", 422)


def _transition(db: Session, intent: SendIntent, to_state: str, reason: str | None, version_id=None) -> None:
    db.add(
        SendIntentHistory(
            intent_id=intent.id, from_state=intent.state, to_state=to_state, reason=reason, message_version_id=version_id
        )
    )
    intent.state = to_state
    intent.state_reason = reason
    if to_state not in ("claimed", "dispatching"):
        intent.lease_owner = None
        intent.lease_expires_at = None


def _domain_of(email: str) -> str:
    return email.rsplit("@", 1)[-1] if "@" in email else "localhost"


# --------------------------------------------------------------------------- composing
def draft_context(db: Session, draft: Draft, sender: SenderBusiness, contact: Contact, unsubscribe_url: str) -> dict[str, Any]:
    opp = db.get(Opportunity, draft.opportunity_id)
    loc = db.get(Location, opp.location_id) if opp else None
    src = db.get(SourcePolicy, contact.source_policy_id) if contact.source_policy_id else None
    ctx: dict[str, Any] = {k: v for k, v in (draft.fields or {}).items() if k in (
        "observation", "observation_evidence_id", "hypothesis", "offer_scope", "next_step", "greeting_name", "body")}
    ev_id = ctx.get("observation_evidence_id")
    if ev_id:
        ev = db.get(Evidence, uuid.UUID(str(ev_id))) if _is_uuid(ev_id) else None
        if ev is None or ev.workspace_id != draft.workspace_id:
            ctx["observation_evidence_id"] = None
        elif ev.verification_state != "verified":
            raise DomainError(
                "evidence_not_verified", "The observation's evidence must be verified before it is used in a message.", 422
            )
    ctx.update(
        business_name=loc.trading_name if loc else None,
        sender_name=sender.trading_name or sender.legal_name,
        from_name=sender.from_name or sender.trading_name or sender.legal_name,
        postal_address=sender.postal_address,
        privacy_url=sender.privacy_url,
        contact_source=(contact.source_note or (src.name if src else None)),
        unsubscribe_url=unsubscribe_url,
        postal_required=contact.jurisdiction == "US",
    )
    if draft.thread_id:
        th = db.get(Thread, draft.thread_id)
        ctx["previous_subject"] = th.subject if th else ""
    return ctx


def _is_uuid(v: Any) -> bool:
    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


def composer_state(db: Session, principal: Principal, draft: Draft) -> dict[str, Any]:
    """Preview: rendered text, eligibility, transport, and the single status shown to the operator."""
    sender = get_sender(db, principal.workspace_id)
    contact = db.get(Contact, draft.contact_id)
    commercial = draft.step != "reply"
    rendered = None
    missing: list[str] = []
    try:
        ctx = draft_context(db, draft, sender, contact, f"{get_settings().public_base_url}/u/<created-when-sent>")
        r = render(draft.template_key, draft.language, ctx, commercial=commercial)
        rendered = {"subject": r.subject, "text": r.text}
    except RenderError as e:
        missing = e.missing
    has_inbound = _thread_has_inbound(db, draft.thread_id)
    d = eligibility.evaluate(db, contact, sender, purpose=draft.purpose, step=draft.step, has_inbound_reply=has_inbound)
    transport = eligibility.transport_status(sender)
    intent = db.scalar(
        select(SendIntent).where(
            SendIntent.workspace_id == principal.workspace_id, SendIntent.logical_send_key == f"draft:{draft.id}"
        )
    )
    sent_labels = {"dispatching": "Sending", "accepted_by_transport": "Sent", "delivery_unknown": "Delivery unknown",
                   "rejected_permanent": "Rejected by mail server", "needs_review": "Needs review"}
    if intent is not None and intent.state in ("scheduled", "claimed"):
        status = "Scheduled"
    elif intent is not None and intent.state in sent_labels:
        status = sent_labels[intent.state]
    elif d.decision == "blocked":
        status = "Blocked"
    elif missing or d.decision == "needs_review" or not transport["ready"]:
        status = "Needs information"
    else:
        status = "Ready to send"
    return {
        "status": status,
        "rendered": rendered,
        "missing_fields": missing,
        "recipient": contact.email,
        "recipient_timezone": contact.timezone,
        "eligibility": {"decision": d.decision, "reason_codes": d.reason_codes, "explanations": d.explanations,
                        "rule_pack": d.rule_pack.version_label if d.rule_pack else None,
                        "basis": d.permission.basis if d.permission else None},
        "transport": transport,
        "intent": intent_out(intent) if intent else None,
    }


def _thread_has_inbound(db: Session, thread_id) -> bool:
    if not thread_id:
        return False
    return db.scalar(
        select(func.count()).select_from(InboundMessage).where(
            InboundMessage.thread_id == thread_id, InboundMessage.classification.in_(("human_reply", "interested", "declined"))
        )
    ) > 0


def intent_out(i: SendIntent) -> dict[str, Any]:
    return {
        "id": str(i.id),
        "state": i.state,
        "state_reason": i.state_reason,
        "scheduled_for": i.scheduled_for.isoformat(),
        "step": i.step,
        "attempts": i.attempts_count,
        "message_id": i.message_id_header,
    }


# --------------------------------------------------------------------------- sending
def send_draft(
    db: Session, principal: Principal, draft_id: uuid.UUID, *, not_before: datetime | None = None,
    campaign_id: uuid.UUID | None = None,
) -> SendIntent:
    """Operator's explicit Send/Schedule: approve this exact version and create/attach one logical intent.

    The caller wraps this in the API idempotency receipt. The unique (workspace, logical_send_key)
    constraint is the last line of defence against double sends.
    """
    draft = db.scalar(
        select(Draft).where(Draft.id == draft_id, Draft.workspace_id == principal.workspace_id).with_for_update()
    )
    if draft is None:
        raise NotFound("Draft")
    sender = get_sender(db, principal.workspace_id)
    contact = db.get(Contact, draft.contact_id)
    key = f"draft:{draft.id}"
    existing = db.scalar(
        select(SendIntent).where(SendIntent.workspace_id == principal.workspace_id, SendIntent.logical_send_key == key)
        .with_for_update()
    )
    if existing is not None and existing.state in FINAL_OR_INFLIGHT:
        raise DomainError(
            "already_submitted",
            "This message was already submitted (or its outcome is uncertain). A resend needs a new, separately "
            "reviewed draft.",
            409,
        )

    d = eligibility.evaluate(
        db, contact, sender, purpose=draft.purpose, step=draft.step, has_inbound_reply=_thread_has_inbound(db, draft.thread_id)
    )
    review = eligibility.record_review(db, contact, d, purpose=draft.purpose, step=draft.step)
    if d.decision != "eligible":
        db.commit()  # keep the reproducible review record
        raise DomainError(
            "not_eligible",
            " ".join(d.explanations) or "This recipient is not eligible.",
            409,
            {"decision": d.decision, "reason_codes": d.reason_codes},
        )
    transport = eligibility.transport_status(sender)
    if not transport["ready"]:
        raise DomainError("transport_not_ready", " ".join(transport["problems"]), 409)

    # Freeze: render with a fresh opaque unsubscribe token for this version.
    token = new_token()
    unsubscribe_url = f"{get_settings().public_base_url}/u/{token}"
    try:
        r = render(draft.template_key, draft.language, draft_context(db, draft, sender, contact, unsubscribe_url),
                   commercial=draft.step != "reply")
    except RenderError as e:
        raise DomainError("missing_fields", "Complete the message: " + ", ".join(e.missing), 422, {"missing": e.missing})

    frozen = {
        "recipient": contact.email,
        "from": f"{sender.from_name or sender.trading_name or sender.legal_name} <{sender.from_email}>",
        "reply_to": sender.reply_to,
        "subject": r.subject,
        "text": r.text,
        "html": r.html,
        "offer": (draft.fields or {}).get("offer_scope"),
        "evidence": (draft.fields or {}).get("observation_evidence_id"),
        "rule_pack": d.rule_pack.version_label if d.rule_pack else None,
    }
    # Compare against the currently approved version, ignoring the per-version token.
    stable_hash = canonical_hash({**frozen, "text": r.text.replace(token, "<t>"), "html": r.html.replace(token, "<t>")})
    if existing is not None and existing.state in ("scheduled", "claimed"):
        current = db.get(MessageVersion, existing.approved_version_id)
        if current and current.sentence_evidence.get("_stable_hash") == stable_hash:
            return existing  # unchanged double submission -> same intent, no new version

    version_no = (db.scalar(select(func.max(MessageVersion.version_no)).where(MessageVersion.draft_id == draft.id)) or 0) + 1
    mv = MessageVersion(
        workspace_id=principal.workspace_id,
        draft_id=draft.id,
        version_no=version_no,
        sender_business_id=sender.id,
        from_header=frozen["from"],
        reply_to=sender.reply_to,
        recipient_email=contact.email,
        subject=r.subject,
        body_text=r.text,
        body_html=r.html,
        template_key=draft.template_key,
        language=draft.language,
        offer_key=frozen["offer"],
        evidence_ids=[str(frozen["evidence"])] if frozen["evidence"] else [],
        sentence_evidence={**r.sentence_evidence, "_stable_hash": stable_hash},
        content_hash=canonical_hash(frozen),
    )
    db.add(mv)
    db.flush()
    db.add(UnsubscribeToken(
        workspace_id=principal.workspace_id, sender_business_id=sender.id, contact_id=contact.id,
        email_key=contact.email_key, token_hash=sha256_hex(token),
    ))
    approval = MessageApproval(
        message_version_id=mv.id, approved_by=principal.user_id, content_hash=mv.content_hash,
        eligibility_review_id=review.id,
    )
    db.add(approval)
    db.flush()

    # Thread
    thread_id = draft.thread_id
    if thread_id is None:
        th = Thread(
            workspace_id=principal.workspace_id, opportunity_id=draft.opportunity_id, contact_id=contact.id, subject=r.subject
        )
        db.add(th)
        db.flush()
        thread_id = th.id
        draft.thread_id = th.id

    now = utcnow()
    earliest = max(now, not_before) if not_before else now
    if draft.step == "follow_up" and draft.follow_up_delay_days and not not_before:
        earliest = now + timedelta(days=draft.follow_up_delay_days)
    scheduled_for = next_allowed_instant(earliest, contact.timezone)

    if existing is None:
        intent = SendIntent(
            workspace_id=principal.workspace_id,
            logical_send_key=key,
            draft_id=draft.id,
            thread_id=thread_id,
            contact_id=contact.id,
            sender_business_id=sender.id,
            approved_version_id=mv.id,
            approval_id=approval.id,
            step=draft.step,
            state="scheduled",
            scheduled_for=scheduled_for,
            recipient_timezone=contact.timezone,
            message_id_header=f"<{uuid.uuid4()}@{_domain_of(sender.from_email or 'localhost')}>",
            campaign_id=campaign_id,
            is_fixture=draft.is_fixture,
        )
        db.add(intent)
        db.flush()
        db.add(SendIntentHistory(intent_id=intent.id, from_state=None, to_state="scheduled", reason="operator send",
                                 message_version_id=mv.id))
    else:
        # Revision of an unsent intent: invalidate the old approval and attach the new version (13.2).
        old = db.get(MessageApproval, existing.approval_id)
        if old and old.invalidated_at is None:
            old.invalidated_at = now
            old.invalidation_reason = "superseded by a newly reviewed version"
        _transition(db, existing, "needs_review", "revised by operator", mv.id)
        existing.approved_version_id = mv.id
        existing.approval_id = approval.id
        existing.scheduled_for = scheduled_for
        existing.recipient_timezone = contact.timezone
        if campaign_id is not None:
            existing.campaign_id = campaign_id
        _transition(db, existing, "scheduled", "operator send of revised version", mv.id)
        intent = existing
    audit(db, principal.workspace_id, principal.user_id, "message.approved_and_scheduled", "send_intent", intent.id,
          details={"version": version_no, "scheduled_for": scheduled_for.isoformat()})
    return intent


def cancel_intent(db: Session, principal: Principal, intent_id: uuid.UUID, reason: str) -> SendIntent:
    intent = db.scalar(
        select(SendIntent).where(SendIntent.id == intent_id, SendIntent.workspace_id == principal.workspace_id)
        .with_for_update()
    )
    if intent is None:
        raise NotFound("Message")
    if intent.state not in PENDING_STATES:
        raise DomainError(
            "cannot_cancel",
            "Only unsent messages can be canceled. A message already being transmitted cannot be recalled.",
            409,
        )
    _transition(db, intent, "canceled", reason or "canceled by operator")
    audit(db, principal.workspace_id, principal.user_id, "message.canceled", "send_intent", intent.id, reason=reason)
    return intent


def suppress(
    db: Session, workspace_id: uuid.UUID, sender_id: uuid.UUID, email_key: str, reason: str, source_event: str,
    actor: uuid.UUID | None = None, scope: str = "all_marketing",
) -> int:
    """Suppress an address for all marketing from this sender and cancel every unsent intent. Idempotent.

    scope 'paused' (repeated temporary failures) can be lifted by the operator; 'all_marketing' cannot.
    An existing 'paused' row is upgraded to 'all_marketing' when a permanent reason arrives.
    """
    stmt = pg_insert(Suppression).values(
        id=uuid.uuid4(), created_at=utcnow(), workspace_id=workspace_id, sender_business_id=sender_id,
        email_key=email_key, scope=scope, reason=reason, source_event=source_event)
    if scope == "all_marketing":
        stmt = stmt.on_conflict_do_update(
            index_elements=["workspace_id", "sender_business_id", "email_key"],
            set_={"scope": "all_marketing", "reason": reason, "source_event": source_event},
            where=Suppression.scope == "paused")
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=["workspace_id", "sender_business_id", "email_key"])
    db.execute(stmt)
    contact_ids = db.scalars(
        select(Contact.id).where(Contact.workspace_id == workspace_id, Contact.email_key == email_key)
    ).all()
    canceled = 0
    if contact_ids:
        for intent in db.scalars(
            select(SendIntent).where(
                SendIntent.workspace_id == workspace_id,
                SendIntent.sender_business_id == sender_id,
                SendIntent.contact_id.in_(contact_ids),
                SendIntent.state.in_(PENDING_STATES),
            ).with_for_update()
        ).all():
            _transition(db, intent, "canceled", f"suppressed: {reason}")
            canceled += 1
    audit(db, workspace_id, actor, "contact.suppressed", "suppression", None, reason=reason,
          details={"source_event": source_event, "canceled_messages": canceled})
    return canceled


def pause_thread_followups(db: Session, thread: Thread, reason: str) -> int:
    thread.automation_paused = True
    n = 0
    for intent in db.scalars(
        select(SendIntent).where(
            SendIntent.thread_id == thread.id,
            SendIntent.step != "reply",  # any queued outreach on the thread waits for the operator
            SendIntent.state.in_(("scheduled", "claimed", "rejected_retryable")),
        ).with_for_update()
    ).all():
        _transition(db, intent, "needs_review", reason)
        n += 1
    return n


def create_task(db: Session, workspace_id, title: str, *, opportunity_id=None, project_id=None, kind="general",
                due_on=None) -> Task:
    t = Task(workspace_id=workspace_id, title=title, opportunity_id=opportunity_id, project_id=project_id, kind=kind,
             due_on=due_on)
    db.add(t)
    return t


def template_catalog() -> list[dict[str, Any]]:
    return [{"key": t.key, "label": t.label, "step": t.step, "required": list(t.required)} for t in T.values()]
