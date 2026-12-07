"""Configurable retention by data class (Section 12.10) and prospect erasure.

No universal legal duration is assumed: every class is off until the owner sets a period and records the basis,
except two technical classes with engineering defaults (export files, security logs). Suppressions, the audit trail
and financial records (proposals, invoices, payments) are never removed here: a suppression is the minimal record
that keeps a person from being contacted again, and financial retention needs local advice.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from .db import SessionLocal, utcnow
from .models import (
    Company, Contact, DeliveryEvent, Draft, Evidence, ExportJob, ImportBatch, ImportRow, InboundMessage, Location,
    LoginAttempt, MessageVersion, Opportunity, Project, RetentionPolicy, RetentionRun, SendAttempt, SendIntent, Suppression,
    Thread, UserSession, WebsiteCheck, Workspace, ContactLog,
)
from .shared import DomainError, audit

ERASED = "[erased]"
ACTIVE_SEND_STATES = ("needs_review", "scheduled", "claimed", "dispatching", "rejected_retryable")
CLASSES: dict[str, dict[str, Any]] = {
    "inactive_prospects": {
        "label": "Prospects that did not become clients (lost or archived)",
        "effect": "Erase contact identities, evidence values, addresses, notes and message bodies; keep the anonymous "
                  "funnel counts and any suppression.",
        "default": None},
    "inbound_bodies": {
        "label": "Bodies of received emails",
        "effect": "Replace the body with a removal note; keep sender, date, classification and thread links.",
        "default": None},
    "import_raw_rows": {
        "label": "Raw CSV rows kept from imports",
        "effect": "Clear the raw file row; keep the identity key used to stop duplicates on reimport.",
        "default": None},
    "security_logs": {
        "label": "Login attempts and ended sessions",
        "effect": "Delete them.",
        "default": 90, "default_basis": "Engineering default: enough to investigate a login problem."},
    "export_files": {
        "label": "Generated export files",
        "effect": "Delete the file content; keep the record that the export happened.",
        "default": 7, "default_basis": "Engineering default: download within a week, the file holds personal data."},
}
NEVER = ["Suppressions (minimal record that prevents contacting a person again)",
         "Audit trail", "Proposals, invoices, payments and contract records (configure financial retention with an adviser)"]


def policies(db: Session, ws) -> list[RetentionPolicy]:
    have = {p.data_class: p for p in db.scalars(select(RetentionPolicy).where(RetentionPolicy.workspace_id == ws)).all()}
    for k, meta in CLASSES.items():
        if k not in have:
            p = RetentionPolicy(workspace_id=ws, data_class=k, keep_days=meta["default"], basis=meta.get("default_basis"))
            db.add(p)
            have[k] = p
    db.flush()
    return [have[k] for k in CLASSES]


def set_policy(db: Session, ws, actor, data_class: str, payload: dict[str, Any]) -> RetentionPolicy:
    p = next((x for x in policies(db, ws) if x.data_class == data_class), None)
    if p is None:
        raise DomainError("unknown_class", "Unknown data class.", 404)
    from .delivery import _expect_version

    _expect_version(p, payload.get("version"), "retention policy")
    days = payload.get("keep_days")
    if days is not None:
        days = int(days)
        if days < 1:
            raise DomainError("invalid_days", "Keep data at least one day, or leave the period empty to keep it.", 422)
        if not (payload.get("basis") or "").strip():
            raise DomainError("basis_required", "Record why this period fits (purpose, advice received).", 422)
    p.version += 1
    p.keep_days, p.basis, p.updated_by = days, (payload.get("basis") or "").strip() or None, actor
    audit(db, ws, actor, "retention.policy_set", "retention_policy", p.id, version=p.version,
          details={"class": data_class, "keep_days": days})
    return p


# --------------------------------------------------------------------------- erasure
def erase_prospect(db: Session, ws, actor, opp: Opportunity, reason: str, suppress: bool) -> dict[str, int]:
    if opp.erased_at:
        raise DomainError("already_erased", "This prospect was already erased.", 409)
    if db.scalar(select(Project.id).where(Project.opportunity_id == opp.id)):
        raise DomainError("client_record",
                          "This prospect became a client; contract and payment records must be kept. Only research "
                          "prospects can be erased.", 409)
    threads = db.scalars(select(Thread.id).where(Thread.opportunity_id == opp.id)).all()
    if threads and db.scalar(select(SendIntent.id).where(SendIntent.thread_id.in_(threads),
                                                         SendIntent.state.in_(ACTIVE_SEND_STATES))):
        raise DomainError("messages_pending", "Cancel this prospect's pending messages first.", 409)
    contacts = db.scalars(select(Contact).where(Contact.workspace_id == ws, or_(
        Contact.location_id == opp.location_id, Contact.id == opp.primary_contact_id))).all()
    suppressed = 0
    if suppress:
        from .outreach import get_sender

        sender = get_sender(db, ws)
        for c in contacts:
            if c.email_key and not db.scalar(select(Suppression.id).where(
                    Suppression.workspace_id == ws, Suppression.sender_business_id == sender.id, Suppression.email_key == c.email_key)):
                db.add(Suppression(workspace_id=ws, sender_business_id=sender.id, email_key=c.email_key, scope="all_marketing",
                                   reason="erasure_request", source_event=f"Erasure of prospect {opp.id}: {reason}"[:2000]))
                suppressed += 1
    other_opps = db.scalar(select(func.count()).select_from(Opportunity).where(
        Opportunity.company_id == opp.company_id, Opportunity.id != opp.id, Opportunity.erased_at.is_(None))) or 0
    subject_ids = [opp.location_id] + [c.id for c in contacts] + ([opp.company_id] if not other_opps else [])
    ev = db.execute(update(Evidence).where(Evidence.workspace_id == ws, Evidence.subject_id.in_(subject_ids))
                    .values(value=None, excerpt=None, source_location=None)).rowcount
    for c in contacts:
        c.name = c.role = c.email = c.email_key = c.phone = c.source_note = None
        c.version += 1
    loc = db.get(Location, opp.location_id)
    loc.address = loc.postal_code = loc.phone = loc.mobile = loc.opening_hours = loc.website_url = None
    loc.trading_name = ERASED
    db.execute(delete(WebsiteCheck).where(WebsiteCheck.location_id == loc.id))
    db.execute(update(ContactLog).where(ContactLog.opportunity_id == opp.id).values(note=None, spoke_with=None))
    opp.example_link = None
    if not other_opps:
        co = db.get(Company, opp.company_id)
        co.legal_name, co.registry_id, co.financial_research_note = ERASED, None, None
    for k in ("observed_problem", "purchase_intent_note", "declared_budget_note", "next_action", "loss_reason", "scale_note"):
        setattr(opp, k, None)
    opp.fit_assessment, opp.qualification_overrides = {}, {}
    opp.erased_at, opp.erasure_reason = utcnow(), reason
    opp.version += 1
    msgs = 0
    if threads:
        msgs = db.execute(update(InboundMessage).where(InboundMessage.thread_id.in_(threads)).values(
            body_text=ERASED, from_email=ERASED, subject=None, references=None)).rowcount
        db.execute(update(Thread).where(Thread.id.in_(threads)).values(subject=None))
        drafts = select(Draft.id).where(Draft.opportunity_id == opp.id)
        db.execute(update(Draft).where(Draft.opportunity_id == opp.id).values(fields={}))
        db.execute(update(MessageVersion).where(MessageVersion.draft_id.in_(drafts)).values(
            recipient_email=ERASED, subject=ERASED, body_text=ERASED, body_html=None, sentence_evidence=None))
        intents = select(SendIntent.id).where(SendIntent.thread_id.in_(threads))
        db.execute(update(SendAttempt).where(SendAttempt.intent_id.in_(intents)).values(mime=None))
        db.execute(update(DeliveryEvent).where(DeliveryEvent.intent_id.in_(intents)).values(recipient_key=None, diagnostic=None))
    counts = {"contacts": len(contacts), "evidence": ev, "inbound_messages": msgs, "suppressions_added": suppressed}
    audit(db, ws, actor, "prospect.erased", "opportunity", opp.id, reason=reason, details=counts)
    return counts


# --------------------------------------------------------------------------- runs
def _cutoffs(db: Session, ws) -> dict[str, Any]:
    now = utcnow()
    return {p.data_class: now - timedelta(days=p.keep_days) for p in policies(db, ws) if p.keep_days}


def _candidates(db: Session, ws, cls: str, cutoff):
    if cls == "inactive_prospects":
        return select(Opportunity).where(
            Opportunity.workspace_id == ws, Opportunity.erased_at.is_(None), Opportunity.sales_stage.in_(("lost", "archived")),
            Opportunity.updated_at < cutoff, Opportunity.id.not_in(select(Project.opportunity_id).where(Project.workspace_id == ws)))
    if cls == "inbound_bodies":
        return select(InboundMessage.id).where(InboundMessage.workspace_id == ws, InboundMessage.received_at < cutoff,
                                               InboundMessage.body_text.not_in(("", ERASED, "[removed by retention policy]")))
    if cls == "import_raw_rows":
        return select(ImportRow.id).join(ImportBatch, ImportBatch.id == ImportRow.batch_id).where(
            ImportBatch.workspace_id == ws, ImportBatch.created_at < cutoff, ImportRow.raw != {})
    if cls == "export_files":
        return select(ExportJob.id).where(ExportJob.workspace_id == ws, ExportJob.status == "done", ExportJob.created_at < cutoff)
    return None


def preview(db: Session, ws) -> dict[str, int]:
    out = {}
    for cls, cutoff in _cutoffs(db, ws).items():
        if cls == "security_logs":
            out[cls] = _security_count(db, ws, cutoff)
        else:
            out[cls] = db.scalar(select(func.count()).select_from(_candidates(db, ws, cls, cutoff).subquery())) or 0
    return out


def _security_users(ws):
    from .models import User

    return select(User.id).where(User.workspace_id == ws)


def _security_count(db: Session, ws, cutoff) -> int:
    from .models import User

    emails = select(User.email).where(User.workspace_id == ws)
    a = db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.created_at < cutoff, LoginAttempt.email.in_(emails))) or 0
    s = db.scalar(select(func.count()).select_from(UserSession).where(
        UserSession.user_id.in_(_security_users(ws)), or_(UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff))) or 0
    return a + s


def execute(db: Session, ws, actor, trigger: str = "manual") -> RetentionRun:
    from .models import User

    counts: dict[str, int] = {}
    for cls, cutoff in _cutoffs(db, ws).items():
        if cls == "inactive_prospects":
            n = 0
            for opp in db.scalars(_candidates(db, ws, cls, cutoff)).all():
                try:
                    with db.begin_nested():
                        erase_prospect(db, ws, actor, opp, "Retention policy: inactive prospect", suppress=False)
                    n += 1
                except DomainError:
                    continue  # e.g. pending messages: retried on the next run
            counts[cls] = n
        elif cls == "inbound_bodies":
            counts[cls] = db.execute(update(InboundMessage).where(InboundMessage.id.in_(_candidates(db, ws, cls, cutoff)))
                                     .values(body_text="[removed by retention policy]")).rowcount
        elif cls == "import_raw_rows":
            counts[cls] = db.execute(update(ImportRow).where(ImportRow.id.in_(_candidates(db, ws, cls, cutoff)))
                                     .values(raw={})).rowcount
        elif cls == "export_files":
            counts[cls] = db.execute(update(ExportJob).where(ExportJob.id.in_(_candidates(db, ws, cls, cutoff)))
                                     .values(content=None, status="expired")).rowcount
        elif cls == "security_logs":
            emails = select(User.email).where(User.workspace_id == ws)
            a = db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < cutoff, LoginAttempt.email.in_(emails))).rowcount
            s = db.execute(delete(UserSession).where(UserSession.user_id.in_(_security_users(ws)), or_(
                UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff))).rowcount
            counts[cls] = a + s
    run = RetentionRun(workspace_id=ws, trigger=trigger, counts=counts, actor=actor)
    db.add(run)
    db.flush()
    audit(db, ws, actor, "retention.run", "retention_run", run.id, details=counts)
    return run


def run_scheduled() -> int:
    """Daily worker pass for every workspace; only classes with a period run."""
    total = 0
    with SessionLocal() as db:
        for ws in db.scalars(select(Workspace.id)).all():
            last = db.scalar(select(func.max(RetentionRun.created_at)).where(RetentionRun.workspace_id == ws,
                                                                             RetentionRun.trigger == "scheduled"))
            if last and utcnow() - last < timedelta(hours=23):
                continue
            run = execute(db, ws, None, "scheduled")
            total += sum(run.counts.values())
        db.commit()
    return total
