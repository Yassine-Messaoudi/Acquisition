"""Bounded campaigns (Section 11.1 and 11.9).

A campaign is an explicit, frozen set of reviewed drafts. Approving it is the operator's authorization for exactly
those messages, scheduled no faster than the campaign's daily cap (and never faster than the sender limits, which
dispatch enforces independently). Drafts cannot be added after approval; newly imported recipients are never
included automatically. Pausing stops dispatch of unsent messages; cancelling cancels them.
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import mailconfig, outreach
from .auth import Principal
from .db import utcnow
from .models import Campaign, Contact, Draft, SendIntent
from .outreach import PENDING_STATES, _transition, get_sender
from .shared import DomainError, NotFound, audit, canonical_hash

MAX_DRAFTS = 200


def _get(db: Session, ws, campaign_id) -> Campaign:
    c = db.scalar(select(Campaign).where(Campaign.id == campaign_id, Campaign.workspace_id == ws).with_for_update())
    if c is None:
        raise NotFound("Campaign")
    return c


def _validate_drafts(db: Session, ws, draft_ids: list[str]) -> list[Draft]:
    ids = []
    for d in draft_ids:
        try:
            ids.append(uuid.UUID(str(d)))
        except ValueError:
            raise DomainError("invalid_draft", f"'{d}' is not a draft id.", 422)
    if len(set(ids)) != len(ids):
        raise DomainError("duplicate_draft", "A draft appears twice.", 422)
    if len(ids) > MAX_DRAFTS:
        raise DomainError("too_many", f"A campaign holds at most {MAX_DRAFTS} drafts.", 422)
    drafts = db.scalars(select(Draft).where(Draft.workspace_id == ws, Draft.id.in_(ids))).all()
    if len(drafts) != len(ids):
        raise DomainError("unknown_draft", "Some drafts do not exist in this workspace.", 422)
    contacts = [d.contact_id for d in drafts]
    if len(set(contacts)) != len(contacts):
        raise DomainError("duplicate_recipient", "Two drafts go to the same contact; keep one per recipient.", 422)
    if any(d.step == "reply" for d in drafts):
        raise DomainError("reply_in_campaign", "Replies are answered individually, not through a campaign.", 422)
    taken = db.scalars(select(SendIntent.draft_id).where(SendIntent.draft_id.in_(ids),
                                                         SendIntent.state.notin_(("canceled",)))).all()
    if taken:
        raise DomainError("already_scheduled", f"{len(taken)} draft(s) are already scheduled or sent.", 409)
    order = {i: n for n, i in enumerate(ids)}
    return sorted(drafts, key=lambda d: order[d.id])


def create(db: Session, ws, actor, body: dict[str, Any]) -> Campaign:
    name = (body.get("name") or "").strip()
    if not name:
        raise DomainError("name_required", "Name the campaign.", 422)
    sender = get_sender(db, ws)
    cap = int(body.get("daily_cap") or 5)
    if cap <= 0:
        raise DomainError("invalid_cap", "The daily cap must be at least 1.", 422)
    drafts = _validate_drafts(db, ws, body.get("draft_ids") or [])
    c = Campaign(workspace_id=ws, sender_business_id=sender.id, name=name[:200], status="draft", daily_cap=cap,
                 draft_ids=[str(d.id) for d in drafts], note=(body.get("note") or None), created_by=actor)
    db.add(c)
    db.flush()
    audit(db, ws, actor, "campaign.created", "campaign", c.id, details={"drafts": len(drafts), "daily_cap": cap})
    return c


def update(db: Session, ws, actor, campaign_id, body: dict[str, Any]) -> Campaign:
    c = _get(db, ws, campaign_id)
    if c.status != "draft":
        raise DomainError("campaign_frozen", "An approved campaign is frozen. Create a new campaign for other drafts.", 409)
    if body.get("version") is not None and int(body["version"]) != c.version:
        raise DomainError("stale_version", "The campaign changed in another tab.", 409)
    if "draft_ids" in body:
        c.draft_ids = [str(d.id) for d in _validate_drafts(db, ws, body["draft_ids"] or [])]
    if body.get("name"):
        c.name = body["name"].strip()[:200]
    if body.get("daily_cap") is not None:
        cap = int(body["daily_cap"])
        if cap <= 0:
            raise DomainError("invalid_cap", "The daily cap must be at least 1.", 422)
        c.daily_cap = cap
    c.version += 1
    return c


def check(db: Session, principal: Principal, c: Campaign) -> list[dict[str, Any]]:
    rows = []
    for did in c.draft_ids:
        d = db.get(Draft, uuid.UUID(did))
        st = outreach.composer_state(db, principal, d)
        contact = db.get(Contact, d.contact_id)
        rows.append({"draft_id": did, "opportunity_id": str(d.opportunity_id), "recipient": contact.email,
                     "status": st["status"], "explanations": st["eligibility"]["explanations"],
                     "missing_fields": st["missing_fields"], "subject": (st["rendered"] or {}).get("subject")})
    return rows


def approve(db: Session, principal: Principal, campaign_id) -> Campaign:
    ws = principal.workspace_id
    c = _get(db, ws, campaign_id)
    if c.status != "draft":
        raise DomainError("invalid_state", f"Only a draft campaign can be approved (this one is {c.status}).", 409)
    if not c.draft_ids:
        raise DomainError("empty_campaign", "Add at least one reviewed draft.", 422)
    sender = get_sender(db, ws)
    lim = mailconfig.limits(db, sender)
    if c.daily_cap > lim["sender_daily"]:
        raise DomainError("cap_above_limit", f"The campaign cap ({c.daily_cap}/day) exceeds the sender limit "
                                             f"({lim['sender_daily']}/day). Lower it.", 422)
    rows = check(db, principal, c)
    not_ready = [r for r in rows if r["status"] != "Ready to send"]
    if not_ready:
        raise DomainError("drafts_not_ready", f"{len(not_ready)} draft(s) are not ready to send. Fix or remove them "
                          "before approving.", 409, {"drafts": not_ready})
    _validate_drafts(db, ws, c.draft_ids)  # nothing scheduled them meanwhile
    now = utcnow()
    c.status, c.approved_at, c.approved_by = "approved", now, principal.user_id
    for n, did in enumerate(c.draft_ids):
        day = n // c.daily_cap
        outreach.send_draft(db, principal, uuid.UUID(did), not_before=now + timedelta(days=day) if day else None,
                            campaign_id=c.id)
    c.frozen_hash = canonical_hash({"drafts": c.draft_ids, "cap": c.daily_cap, "approved_at": now.isoformat()})
    c.version += 1
    audit(db, ws, principal.user_id, "campaign.approved", "campaign", c.id,
          details={"drafts": len(c.draft_ids), "daily_cap": c.daily_cap, "frozen_hash": c.frozen_hash})
    return c


def set_status(db: Session, principal: Principal, campaign_id, action: str, reason: str | None) -> Campaign:
    ws = principal.workspace_id
    c = _get(db, ws, campaign_id)
    allowed = {"pause": ("approved",), "resume": ("paused",), "cancel": ("draft", "approved", "paused")}
    if action not in allowed:
        raise DomainError("invalid_action", "Use pause, resume or cancel.", 422)
    if c.status not in allowed[action]:
        raise DomainError("invalid_state", f"Cannot {action} a {c.status} campaign.", 409)
    canceled = 0
    if action == "pause":
        c.status = "paused"
    elif action == "resume":
        c.status = "approved"
    else:
        c.status = "canceled"
        for it in db.scalars(select(SendIntent).where(SendIntent.campaign_id == c.id,
                                                      SendIntent.state.in_(PENDING_STATES)).with_for_update()).all():
            _transition(db, it, "canceled", "campaign canceled")
            canceled += 1
    c.version += 1
    audit(db, ws, principal.user_id, f"campaign.{action}", "campaign", c.id, reason=reason, details={"canceled": canceled})
    return c


def campaign_out(db: Session, c: Campaign, with_rows: list | None = None) -> dict[str, Any]:
    states = dict(db.execute(select(SendIntent.state, func.count()).where(SendIntent.campaign_id == c.id)
                             .group_by(SendIntent.state)).all())
    pending = sum(v for k, v in states.items() if k in PENDING_STATES or k in ("claimed", "dispatching"))
    status = c.status
    if c.status == "approved" and states and pending == 0:
        status = "completed"
    return {"id": str(c.id), "name": c.name, "status": status, "stored_status": c.status, "daily_cap": c.daily_cap,
            "draft_ids": c.draft_ids, "drafts": len(c.draft_ids), "states": states, "approved_at": c.approved_at.isoformat() if c.approved_at else None,
            "frozen_hash": c.frozen_hash, "version": c.version, "note": c.note, "created_at": c.created_at.isoformat(),
            "rows": with_rows}
