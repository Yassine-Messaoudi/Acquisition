"""Contact log: calls, shop visits and messages that happen outside the app's email.

Local businesses without a website are mostly reached by phone or in person. Recording those conversations keeps the
pipeline truthful: an attempt moves a prospect to 'contacted', an interested answer to 'replied', a refusal to 'lost',
and a request not to be contacted is permanent: it closes the prospect, suppresses its email addresses and blocks any
further outbound contact (email or logged).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .db import utcnow
from .models import CONTACT_CHANNELS, CONTACT_OUTCOMES, Contact, ContactLog, Opportunity, Task
from .shared import DomainError, audit

OPEN_BEFORE_REPLY = ("research", "qualified")
NOTE_REQUIRED = {
    "interested": "Write down what they said (who, and what they want).",
    "not_interested": "Record why they are not interested; it becomes the loss reason.",
    "do_not_contact": "Record who asked not to be contacted and how.",
    "other": "Describe what happened.",
}


def log_out(c: ContactLog) -> dict[str, Any]:
    return {
        "id": str(c.id), "opportunity_id": str(c.opportunity_id), "contact_id": str(c.contact_id) if c.contact_id else None,
        "channel": c.channel, "direction": c.direction, "outcome": c.outcome, "spoke_with": c.spoke_with, "note": c.note,
        "happened_at": c.happened_at.isoformat(), "follow_up_on": c.follow_up_on.isoformat() if c.follow_up_on else None,
        "created_at": c.created_at.isoformat() if c.created_at else None, "is_fixture": c.is_fixture,
    }


def record(db: Session, ws, actor, opp: Opportunity, payload: dict[str, Any]) -> ContactLog:
    if opp.erased_at:
        raise DomainError("erased", "This prospect was erased.", 409)
    channel = payload.get("channel")
    outcome = payload.get("outcome")
    direction = payload.get("direction") or "outbound"
    if channel not in CONTACT_CHANNELS:
        raise DomainError("invalid_channel", "Choose how the contact happened.", 422)
    if outcome not in CONTACT_OUTCOMES:
        raise DomainError("invalid_outcome", "Choose the outcome.", 422)
    if direction not in ("outbound", "inbound"):
        raise DomainError("invalid_direction", "Direction is outbound (you contacted them) or inbound (they did).", 422)
    if opp.do_not_contact_at and direction == "outbound":
        raise DomainError("do_not_contact",
                          "This business asked not to be contacted. Only a contact they start themselves can be recorded.", 409)
    note = (payload.get("note") or "").strip() or None
    if outcome in NOTE_REQUIRED and not note:
        raise DomainError("note_required", NOTE_REQUIRED[outcome], 422)
    now = utcnow()
    happened_at = payload.get("happened_at") or now
    if isinstance(happened_at, str):
        try:
            happened_at = datetime.fromisoformat(happened_at)
        except ValueError:
            raise DomainError("invalid_time", "Give the date and time it happened.", 422) from None
    if happened_at.tzinfo is None:
        raise DomainError("invalid_time", "The time needs a time zone.", 422)
    if happened_at > now + timedelta(minutes=5):
        raise DomainError("future_contact", "A contact cannot be recorded in the future.", 422)
    follow_up_on = payload.get("follow_up_on")
    if isinstance(follow_up_on, str):
        follow_up_on = date.fromisoformat(follow_up_on) if follow_up_on else None
    if outcome == "call_back" and not follow_up_on:
        raise DomainError("follow_up_required", "Choose when to contact them again.", 422)
    if outcome in ("not_interested", "do_not_contact"):
        follow_up_on = None
    if follow_up_on and follow_up_on < now.date():
        raise DomainError("follow_up_past", "The follow-up date is in the past.", 422)
    contact_id = payload.get("contact_id") or None
    if contact_id:
        c = db.get(Contact, contact_id)
        if c is None or c.workspace_id != ws or (c.location_id != opp.location_id and c.id != opp.primary_contact_id):
            raise DomainError("contact_mismatch", "That contact does not belong to this business.", 422)

    log = ContactLog(workspace_id=ws, opportunity_id=opp.id, contact_id=contact_id, channel=channel, direction=direction,
                     outcome=outcome, spoke_with=(payload.get("spoke_with") or "").strip()[:200] or None, note=note,
                     happened_at=happened_at, follow_up_on=follow_up_on, user_id=actor, is_fixture=opp.is_fixture)
    db.add(log)

    # Earlier open follow-ups for this prospect are answered by this contact (a do-not-contact closes them below).
    if outcome != "do_not_contact":
        db.execute(update(Task).where(Task.opportunity_id == opp.id, Task.kind == "follow_up", Task.status.in_(("todo", "doing")))
                   .values(status="done", completed_at=now, status_reason="Superseded by a newer contact log entry."))

    if opp.first_contact_at is None or happened_at < opp.first_contact_at:
        opp.first_contact_at = happened_at
    stage_before = opp.sales_stage
    if outcome == "interested":
        if opp.sales_stage in OPEN_BEFORE_REPLY + ("contacted",):
            opp.sales_stage = "replied"
        opp.next_action = "Prepare a quote or arrange a discovery conversation."
        opp.next_action_due = follow_up_on
    elif outcome == "not_interested":
        if opp.sales_stage != "won":
            opp.sales_stage = "lost"
            opp.loss_reason = f"Not interested ({channel}, {happened_at.date().isoformat()}): {note}"[:2000]
        opp.next_action, opp.next_action_due = None, None
    elif outcome == "do_not_contact":
        _do_not_contact(db, ws, actor, opp, f"{channel} on {happened_at.date().isoformat()}: {note}")
    else:
        if direction == "outbound" and opp.sales_stage in OPEN_BEFORE_REPLY:
            opp.sales_stage = "contacted"
        if follow_up_on:
            verb = {"phone": "Call", "visit": "Visit", "sms": "Text", "whatsapp": "Message"}.get(channel, "Contact")
            opp.next_action = f"{verb} again" + (f": {note}" if note else ".")
            opp.next_action_due = follow_up_on
    if follow_up_on:
        db.add(Task(workspace_id=ws, opportunity_id=opp.id, kind="follow_up", due_on=follow_up_on,
                    title=(opp.next_action or "Follow up")[:500], is_fixture=opp.is_fixture))
    opp.version += 1
    db.flush()
    audit(db, ws, actor, "contact_log.recorded", "contact_log", log.id,
          details={"channel": channel, "outcome": outcome, "stage_before": stage_before, "stage_after": opp.sales_stage})
    return log


def _do_not_contact(db: Session, ws, actor, opp: Opportunity, source: str) -> None:
    from .outreach import get_sender, suppress

    opp.do_not_contact_at = utcnow()
    if opp.sales_stage != "won":
        opp.sales_stage = "lost"
        opp.loss_reason = f"Asked not to be contacted ({source})"[:2000]
    opp.next_action, opp.next_action_due = None, None
    db.execute(update(Task).where(Task.opportunity_id == opp.id, Task.kind.in_(("follow_up", "reply_needed")),
                                  Task.status.in_(("todo", "doing")))
               .values(status="not_applicable", status_reason="The business asked not to be contacted."))
    contacts = db.scalars(select(Contact).where(Contact.workspace_id == ws, Contact.location_id == opp.location_id)).all()
    keys = {c.email_key for c in contacts if c.email_key}
    sender = None
    if keys:
        try:
            sender = get_sender(db, ws)
        except DomainError:
            sender = None  # no sender yet: nothing could be sent anyway, and location_blocked() still applies
    if sender is not None:
        for k in sorted(keys):
            suppress(db, ws, sender.id, k, "objection", f"Asked not to be contacted: {source}"[:2000], actor)


def location_blocked(db: Session, ws, location_id) -> bool:
    """True when any prospect at this location asked not to be contacted."""
    if location_id is None:
        return False
    return db.scalar(select(Opportunity.id).where(Opportunity.workspace_id == ws, Opportunity.location_id == location_id,
                                                  Opportunity.do_not_contact_at.is_not(None)).limit(1)) is not None


def list_for(db: Session, opp: Opportunity) -> list[dict[str, Any]]:
    rows = db.scalars(select(ContactLog).where(ContactLog.opportunity_id == opp.id)
                      .order_by(ContactLog.happened_at.desc(), ContactLog.created_at.desc())).all()
    return [log_out(r) for r in rows]
