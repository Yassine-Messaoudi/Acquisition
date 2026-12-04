"""Delivery operations (Section 8.4): change requests, content intake, revision limits, milestones, handover, timer.

The accepted proposal is never edited: extra work goes through a change request, extra revision rounds need an
accepted change request or an explicit, audited decision to absorb them.
"""
from __future__ import annotations

import math
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import utcnow
from .models import (
    TIME_CATEGORIES,
    CarePlan,
    ChangeRequest,
    ContentItem,
    Handover,
    Invoice,
    Opportunity,
    Project,
    Proposal,
    RevisionRound,
    Task,
    TimeEntry,
    WorkTimer,
)
from .shared import DomainError, NotFound, audit, dec, money

ZERO = Decimal("0")
CLOSED = ("completed", "cancelled")
ACCEPTANCE_METHODS = ("written_reply", "signed_document", "manual_record")
USE_BASES = ("client_owned", "client_licensed", "supplier_licensed", "created_for_client")
CONTENT_KINDS = ("business_details", "text", "image", "logo", "access", "other")
DEFAULT_CONTENT = [
    ("Business details (legal name, address, opening hours, phone)", "business_details"),
    ("Page texts", "text"),
    ("Photos", "image"),
    ("Logo", "logo"),
    ("Domain and hosting accounts in the client's name (access for the build)", "access"),
]


def _open(project: Project) -> None:
    if project.status in CLOSED:
        raise DomainError("project_closed", f"This project is {project.status}.", 409)


def _expect_version(obj, expected: int | None, what: str) -> None:
    """Version check that does not bump: the caller bumps only once every validation has passed."""
    from .shared import VersionConflict

    if expected is None:
        raise DomainError("version_required", f"Provide the version of the {what} you edited.", 422)
    if obj.version != expected:
        raise VersionConflict(what, obj.version)


def _reason(text: str | None, what: str) -> str:
    t = (text or "").strip()
    if not t:
        raise DomainError("reason_required", what, 422)
    return t


# --------------------------------------------------------------------------- content intake
def seed_content(db: Session, project: Project) -> None:
    for label, kind in DEFAULT_CONTENT:
        db.add(ContentItem(workspace_id=project.workspace_id, project_id=project.id, label=label, kind=kind))


def content_status(db: Session, project: Project) -> dict[str, Any]:
    items = db.scalars(select(ContentItem).where(ContentItem.project_id == project.id)).all()
    outstanding = [i.label for i in items if i.required and i.status not in ("accepted", "not_needed")]
    return {"tracked": bool(items), "outstanding": outstanding, "ready": bool(items) and not outstanding,
            "override_reason": project.content_override_reason}


def refresh_content_ready(db: Session, project: Project) -> None:
    db.flush()
    project.content_ready = content_status(db, project)["ready"]


def add_content_item(db: Session, ws, actor, project: Project, payload: dict[str, Any]) -> ContentItem:
    _open(project)
    kind = payload.get("kind") or "other"
    if kind not in CONTENT_KINDS:
        raise DomainError("invalid_kind", "Unknown content kind.", 422)
    label = (payload.get("label") or "").strip()
    if not label:
        raise DomainError("label_required", "Describe the content you need.", 422)
    item = ContentItem(workspace_id=ws, project_id=project.id, label=label, kind=kind,
                       required=bool(payload.get("required", True)),
                       due_on=date.fromisoformat(payload["due_on"]) if payload.get("due_on") else None)
    db.add(item)
    refresh_content_ready(db, project)
    audit(db, ws, actor, "content.requested", "content_item", item.id, details={"label": label})
    return item


def update_content_item(db: Session, ws, actor, item: ContentItem, payload: dict[str, Any]) -> ContentItem:
    project = db.get(Project, item.project_id)
    _expect_version(item, payload.get("version"), "content item")
    status = payload.get("status", item.status)
    if status not in ("requested", "received", "accepted", "not_needed"):
        raise DomainError("invalid_status", "Use requested, received, accepted or not_needed.", 422)
    new = {k: ((payload[k] or None) if isinstance(payload[k], str) else payload[k])
           for k in ("use_basis", "use_basis_note", "note") if k in payload}
    use_basis = new.get("use_basis", item.use_basis)
    if use_basis is not None and use_basis not in USE_BASES:
        raise DomainError("invalid_use_basis", "Choose how the client or you may use this material.", 422)
    if status == "accepted" and item.kind in ("image", "logo") and not use_basis:
        raise DomainError("use_basis_required",
                          "Record the basis for using these images or logo (client-owned, licensed, created for the client) "
                          "before accepting them.", 422)
    if status == "not_needed" and item.status != "not_needed":
        new["note"] = _reason(new.get("note") or item.note, "Say why this content is not needed.")
    for k, v in new.items():
        setattr(item, k, v)
    if status in ("received", "accepted") and item.received_on is None:
        item.received_on = utcnow().date()
    item.status = status
    item.version += 1
    refresh_content_ready(db, project)
    audit(db, ws, actor, f"content.{status}", "content_item", item.id, version=item.version)
    return item


# --------------------------------------------------------------------------- change requests
def accepted_changes_total(db: Session, project: Project) -> Decimal:
    return Decimal(db.scalar(select(func.coalesce(func.sum(ChangeRequest.price), 0)).where(
        ChangeRequest.project_id == project.id, ChangeRequest.status == "accepted")) or 0)


def create_change_request(db: Session, ws, actor, project: Project, payload: dict[str, Any]) -> ChangeRequest:
    _open(project)
    title = (payload.get("title") or "").strip()
    description = (payload.get("description") or "").strip()
    if not title or not description:
        raise DomainError("description_required", "Give the change a title and describe the work.", 422)
    price = money(dec(payload.get("price"), "price"))
    hours = dec(payload.get("est_hours") or "0", "estimated hours")
    if price < 0 or hours < 0:
        raise DomainError("negative_amount", "Price and hours cannot be negative.", 422)
    n = (db.scalar(select(func.max(ChangeRequest.number)).where(ChangeRequest.project_id == project.id)) or 0) + 1
    cr = ChangeRequest(workspace_id=ws, project_id=project.id, number=n, title=title, description=description,
                       est_hours=hours, price=price, currency=project.currency, status="proposed", created_by=actor,
                       is_fixture=project.is_fixture)
    db.add(cr)
    db.flush()
    audit(db, ws, actor, "change_request.proposed", "change_request", cr.id, details={"price": str(price), "number": n})
    return cr


def decide_change_request(db: Session, ws, actor, cr: ChangeRequest, action: str, payload: dict[str, Any]) -> ChangeRequest:
    project = db.get(Project, cr.project_id)
    if cr.status != "proposed":
        raise DomainError("bad_transition", f"This change request is already {cr.status}.", 409)
    _expect_version(cr, payload.get("version"), "change request")
    now = utcnow()
    if action == "accept":
        _open(project)
        method = payload.get("method")
        evidence = (payload.get("evidence") or "").strip()
        if method not in ACCEPTANCE_METHODS or not evidence:
            raise DomainError("acceptance_evidence_required",
                              "Record how the client agreed to this change (reply, signed document or manual record) and the evidence.", 422)
        cr.status, cr.decided_at, cr.decision_method, cr.decision_evidence = "accepted", now, method, evidence
        if cr.price > 0:
            db.add(Invoice(workspace_id=ws, project_id=project.id, proposal_id=project.proposal_id, kind="change",
                           change_request_id=cr.id, currency=cr.currency, net_amount=cr.price, tax_amount=ZERO,
                           total=cr.price, status="draft", is_fixture=project.is_fixture))
        db.add(Task(workspace_id=ws, project_id=project.id, title=f"Change request #{cr.number}: {cr.title}",
                    kind="change_request", is_fixture=project.is_fixture))
    elif action in ("decline", "withdraw"):
        cr.status, cr.decided_at = ("declined" if action == "decline" else "withdrawn"), now
        cr.decision_evidence = (payload.get("evidence") or "").strip() or None
    else:
        raise DomainError("unknown_action", "Use accept, decline or withdraw.", 422)
    cr.version += 1
    audit(db, ws, actor, f"change_request.{cr.status}", "change_request", cr.id, version=cr.version,
          details={"price": str(cr.price)})
    return cr


# --------------------------------------------------------------------------- revision rounds
def revision_allowance(db: Session, project: Project) -> int | None:
    p = db.get(Proposal, project.proposal_id)
    v = ((p.snapshot or {}).get("terms") or {}).get("revision_rounds") if p else None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def add_revision_round(db: Session, ws, actor, project: Project, payload: dict[str, Any]) -> RevisionRound:
    _open(project)
    summary = _reason(payload.get("summary"), "Summarize the requested revisions.")
    if db.scalar(select(RevisionRound.id).where(RevisionRound.project_id == project.id, RevisionRound.status == "open")):
        raise DomainError("round_open", "Finish the open revision round before starting another.", 409)
    n = (db.scalar(select(func.max(RevisionRound.round_no)).where(RevisionRound.project_id == project.id)) or 0) + 1
    allowance = revision_allowance(db, project)
    within = allowance is not None and n <= allowance
    cr_id, reason = None, None
    if not within:
        if payload.get("change_request_id"):
            cr = db.scalar(select(ChangeRequest).where(ChangeRequest.id == uuid.UUID(str(payload["change_request_id"])),
                                                       ChangeRequest.project_id == project.id))
            if cr is None or cr.status != "accepted":
                raise DomainError("change_request_not_accepted", "Link an accepted change request of this project.", 409)
            if db.scalar(select(RevisionRound.id).where(RevisionRound.change_request_id == cr.id)):
                raise DomainError("change_request_used", "That change request already covers another revision round.", 409)
            cr_id = cr.id
        elif (payload.get("overage_reason") or "").strip():
            reason = payload["overage_reason"].strip()
        else:
            limit = "no agreed limit was found in the proposal" if allowance is None else f"the proposal includes {allowance}"
            raise DomainError("revision_limit_reached",
                              f"Round {n} is beyond the agreed revisions ({limit}). Link an accepted change request, "
                              "or record why you absorb it.", 409, {"allowance": allowance, "round": n})
    r = RevisionRound(workspace_id=ws, project_id=project.id, round_no=n, summary=summary, requested_on=utcnow().date(),
                      within_allowance=within, change_request_id=cr_id, overage_reason=reason)
    db.add(r)
    db.flush()
    audit(db, ws, actor, "revision.opened", "revision_round", r.id, reason=reason,
          details={"round": n, "allowance": allowance, "within": within})
    return r


def complete_revision_round(db: Session, ws, actor, r: RevisionRound) -> RevisionRound:
    if r.status != "open":
        raise DomainError("bad_transition", "This round is already done.", 409)
    r.status, r.completed_at = "done", utcnow()
    audit(db, ws, actor, "revision.done", "revision_round", r.id)
    return r


# --------------------------------------------------------------------------- client acceptance and handover
def record_client_acceptance(db: Session, ws, actor, project: Project, payload: dict[str, Any]) -> Project:
    _open(project)
    method = payload.get("method")
    evidence = (payload.get("evidence") or "").strip()
    if method not in ACCEPTANCE_METHODS or not evidence:
        raise DomainError("acceptance_evidence_required",
                          "Record how the client accepted the delivered work and the evidence (reply, signed document, manual record).", 422)
    project.client_accepted_at, project.client_acceptance_method, project.client_acceptance_evidence = utcnow(), method, evidence
    project.version += 1
    audit(db, ws, actor, "project.client_accepted", "project", project.id, details={"method": method})
    return project


def get_handover(db: Session, project: Project) -> Handover:
    h = db.scalar(select(Handover).where(Handover.project_id == project.id))
    if h is None:
        h = Handover(workspace_id=project.workspace_id, project_id=project.id)
        db.add(h)
        db.flush()
    return h


def handover_missing(db: Session, project: Project, h: Handover) -> list[str]:
    missing = []
    if not (h.domain_owner or "").strip():
        missing.append("Record who owns the domain registration.")
    if not (h.hosting_owner or "").strip():
        missing.append("Record who owns the hosting account.")
    if not h.access_confirmed:
        missing.append("Confirm the client has working access to their accounts.")
    if not (h.backup_location or "").strip():
        missing.append("Record where the handover backup is kept.")
    if not h.guide_delivered:
        missing.append("Deliver the short written guide.")
    if project.client_accepted_at is None:
        missing.append("Record the client's acceptance of the delivered site.")
    if h.care_decision == "undecided":
        missing.append("Decide on maintenance: a written care plan, or none.")
    elif h.care_decision == "care_plan" and not db.scalar(select(CarePlan.id).where(
            CarePlan.project_id == project.id, CarePlan.status == "active")):
        missing.append("Activate the care plan (agreement evidence required) or choose no care plan.")
    return missing


def update_handover(db: Session, ws, actor, project: Project, payload: dict[str, Any]) -> Handover:
    h = get_handover(db, project)
    if h.completed_at:
        raise DomainError("handover_completed", "The handover is already completed.", 409)
    _expect_version(h, payload.get("version"), "handover")
    if "care_decision" in payload and payload["care_decision"] not in ("undecided", "care_plan", "none"):
        raise DomainError("invalid_care_decision", "Use undecided, care_plan or none.", 422)
    for k in ("domain_owner", "hosting_owner", "backup_location", "notes"):
        if k in payload:
            setattr(h, k, (payload[k] or "").strip() or None)
    for k in ("access_confirmed", "guide_delivered"):
        if k in payload:
            setattr(h, k, bool(payload[k]))
    if "care_decision" in payload:
        h.care_decision = payload["care_decision"]
    h.version += 1
    audit(db, ws, actor, "handover.updated", "handover", h.id, version=h.version)
    return h


def complete_handover(db: Session, ws, actor, project: Project) -> Handover:
    h = get_handover(db, project)
    if h.completed_at:
        return h
    missing = handover_missing(db, project, h)
    if missing:
        raise DomainError("handover_incomplete", "The handover checklist is not complete: " + " ".join(missing), 409,
                          {"missing": missing})
    h.completed_at, h.completed_by = utcnow(), actor
    h.version += 1
    t = db.scalar(select(Task).where(Task.project_id == project.id, Task.kind == "milestone", Task.title == "Launch / handover"))
    if t and t.status != "done":
        t.status, t.completed_at = "done", utcnow()
    audit(db, ws, actor, "handover.completed", "handover", h.id)
    return h


# --------------------------------------------------------------------------- milestones
def _milestone_gate(db: Session, project: Project, title: str) -> str | None:
    from .commerce import project_financials

    if title == "Content ready":
        cs = content_status(db, project)
        if not cs["ready"] and not project.content_override_reason:
            return "Content is not ready: " + ("; ".join(cs["outstanding"]) or "no content checklist") + "."
    elif title == "Acceptance":
        if project.client_accepted_at is None:
            return "Record the client's acceptance (with evidence) first."
    elif title == "Final payment":
        out = project_financials(db, project)["outstanding_total"]
        if out > 0:
            return f"{out} {project.currency} is not yet collected."
    elif title == "Launch / handover":
        h = db.scalar(select(Handover).where(Handover.project_id == project.id))
        if h is None or h.completed_at is None:
            return "Complete the handover checklist."
    elif title == "Care":
        h = db.scalar(select(Handover).where(Handover.project_id == project.id))
        if h is None or h.care_decision == "undecided":
            return "Record the maintenance decision in the handover (care plan or none)."
    return None


def set_task_status(db: Session, ws, actor, t: Task, status: str, reason: str | None) -> Task:
    if status not in ("todo", "doing", "done", "not_applicable"):
        raise DomainError("invalid_status", "Use todo, doing, done or not_applicable.", 422)
    if t.kind == "milestone" and t.project_id and status in ("done", "not_applicable"):
        project = db.get(Project, t.project_id)
        if status == "not_applicable":
            if t.title in ("Acceptance", "Final payment"):
                raise DomainError("milestone_required", f"“{t.title}” cannot be skipped.", 409)
            reason = _reason(reason, "Say why this milestone does not apply.")
        else:
            earlier = db.scalars(select(Task).where(Task.project_id == t.project_id, Task.kind == "milestone",
                                                    Task.milestone_order < t.milestone_order,
                                                    Task.status.not_in(("done", "not_applicable")))
                                 .order_by(Task.milestone_order)).all()
            if earlier:
                raise DomainError("milestone_order", f"Finish or mark not applicable first: {', '.join(e.title for e in earlier)}.", 409)
            blocked = _milestone_gate(db, project, t.title)
            if blocked:
                raise DomainError("milestone_blocked", blocked, 409)
    elif status == "not_applicable":
        reason = _reason(reason, "Say why this task does not apply.")
    t.status = status
    t.status_reason = reason if status == "not_applicable" else None
    t.completed_at = utcnow() if status in ("done", "not_applicable") else None
    audit(db, ws, actor, f"task.{status}", "task", t.id, reason=reason)
    return t


def create_task(db: Session, ws, actor, project: Project, payload: dict[str, Any]) -> Task:
    title = (payload.get("title") or "").strip()
    if not title:
        raise DomainError("title_required", "Give the task a title.", 422)
    t = Task(workspace_id=ws, project_id=project.id, title=title, kind="general",
             due_on=date.fromisoformat(payload["due_on"]) if payload.get("due_on") else None, is_fixture=project.is_fixture)
    db.add(t)
    db.flush()
    return t


# --------------------------------------------------------------------------- timer
def timer_out(t: WorkTimer | None) -> dict[str, Any] | None:
    if t is None:
        return None
    elapsed = t.accumulated_seconds + (int((utcnow() - t.running_since).total_seconds()) if t.running_since else 0)
    return {"id": str(t.id), "category": t.category, "note": t.note, "running": t.running_since is not None,
            "elapsed_seconds": elapsed, "project_id": str(t.project_id) if t.project_id else None,
            "opportunity_id": str(t.opportunity_id) if t.opportunity_id else None}


def timer_action(db: Session, ws, user_id, action: str, payload: dict[str, Any]) -> tuple[WorkTimer | None, TimeEntry | None]:
    from .commerce import add_time

    t = db.scalar(select(WorkTimer).where(WorkTimer.user_id == user_id).with_for_update())
    now = utcnow()
    if action == "start":
        if t is not None:
            raise DomainError("timer_exists", "A timer is already open. Pause, stop or discard it first.", 409)
        if payload.get("category") not in TIME_CATEGORIES:
            raise DomainError("invalid_category", "Choose a time category.", 422)
        proj = opp = None
        if payload.get("project_id"):
            proj = db.scalar(select(Project).where(Project.id == uuid.UUID(str(payload["project_id"])), Project.workspace_id == ws))
            if proj is None:
                raise NotFound("Project")
        elif payload.get("opportunity_id"):
            opp = db.scalar(select(Opportunity).where(Opportunity.id == uuid.UUID(str(payload["opportunity_id"])),
                                                      Opportunity.workspace_id == ws))
            if opp is None:
                raise NotFound("Prospect")
        else:
            raise DomainError("subject_required", "Start the timer from a prospect or project.", 422)
        t = WorkTimer(workspace_id=ws, user_id=user_id, project_id=proj.id if proj else None,
                      opportunity_id=opp.id if opp else None, category=payload["category"], note=payload.get("note"),
                      running_since=now, accumulated_seconds=0)
        db.add(t)
        db.flush()
        return t, None
    if t is None:
        raise DomainError("no_timer", "No timer is open.", 404)
    if action == "pause":
        if t.running_since:
            t.accumulated_seconds += int((now - t.running_since).total_seconds())
            t.running_since = None
        return t, None
    if action == "resume":
        if t.running_since is None:
            t.running_since = now
        return t, None
    if action == "discard":
        db.delete(t)
        return None, None
    if action == "stop":
        seconds = t.accumulated_seconds + (int((now - t.running_since).total_seconds()) if t.running_since else 0)
        minutes = max(1, math.ceil(seconds / 60))
        if minutes > 24 * 60:
            raise DomainError("timer_too_long", "More than 24 hours elapsed. Discard the timer and log the actual time by hand.", 409)
        te = add_time(db, ws, user_id, {"project_id": str(t.project_id) if t.project_id else None,
                                        "opportunity_id": str(t.opportunity_id) if t.opportunity_id else None,
                                        "category": t.category, "minutes": minutes, "note": payload.get("note") or t.note})
        db.delete(t)
        return None, te
    raise DomainError("unknown_action", "Use start, pause, resume, stop or discard.", 422)
