"""Versioned REST API (/api/v1). Routes validate and delegate to domain services; the backend owns all rules."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import (campaigns, care, commerce, contactlog, delivery, dnscheck, eligibility, exports, financials, imports, inbox, mailconfig,
               mailops, mailparse, mailsync, osm, outreach, qualification, reports, retention, scenarios, sitecheck, url_guard)
from . import whatsapp
from . import evidence as evidence_rules
from .auth import CSRF_COOKIE, SESSION_COOKIE, Principal, current_principal, login, logout
from .config import get_settings
from .db import get_db, utcnow
from .models import (
    AuditEvent,
    Campaign,
    Company,
    Contact,
    ContactPermission,
    DeliveryEvent,
    Draft,
    EligibilityReview,
    Evidence,
    Expense,
    ImportBatch,
    ImportMappingProfile,
    ImportRow,
    InboundMessage,
    Invoice,
    Location,
    MailboxSyncState,
    MarketRulePack,
    MessageVersion,
    Opportunity,
    PaymentAllocation,
    PaymentEntry,
    PaymentReadiness,
    Project,
    Proposal,
    QualificationRun,
    QuoteVersion,
    ReadinessCheck,
    RevenueScenario,
    SendAttempt,
    SendIntent,
    SourcePolicy,
    Suppression,
    Task,
    Thread,
    TimeEntry,
    TurnoverObservation,
    WorkerHeartbeat,
)
from .shared import DomainError, NotFound, audit, canonical_hash, check_currency, check_version, dec, email_key, money_str
from .templates import OPERATOR_FIELDS

router = APIRouter(prefix="/api/v1")
P = Depends(current_principal)
DB = Depends(get_db)


def iso(v):
    return v.isoformat() if v is not None else None


def get_owned(db: Session, model, obj_id, principal: Principal, what: str):
    try:
        oid = uuid.UUID(str(obj_id))
    except ValueError:
        raise NotFound(what)
    obj = db.get(model, oid)
    if obj is None or getattr(obj, "workspace_id", None) != principal.workspace_id:
        raise NotFound(what)  # same answer for other workspaces: no existence disclosure
    return obj


def idempotent(db: Session, principal: Principal, operation: str, key: str | None, body: Any, fn):
    from .models import IdempotencyReceipt

    if not key or len(key) > 120:
        raise DomainError("idempotency_key_required", "Send an Idempotency-Key header (max 120 chars).", 428)
    req_hash = canonical_hash(body)
    existing = db.scalar(select(IdempotencyReceipt).where(
        IdempotencyReceipt.workspace_id == principal.workspace_id, IdempotencyReceipt.operation == operation,
        IdempotencyReceipt.idempotency_key == key))
    if existing:
        if existing.request_hash != req_hash:
            raise DomainError("idempotency_conflict", "This Idempotency-Key was already used with a different request.", 409)
        return existing.result
    result = fn()
    db.add(IdempotencyReceipt(workspace_id=principal.workspace_id, operation=operation, idempotency_key=key,
                              request_hash=req_hash, result=result))
    db.commit()
    return result


# =========================================================================== auth
class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=500)


@router.post("/auth/login")
def auth_login(body: LoginIn, response: Response, db: Session = DB):
    token, csrf, user = login(db, body.email, body.password)
    secure = get_settings().is_production
    hours = get_settings().session_hours * 3600
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=secure, samesite="lax", max_age=hours, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=secure, samesite="lax", max_age=hours, path="/")
    return {"ok": True, "display_name": user.display_name}


@router.post("/auth/logout")
def auth_logout(response: Response, principal: Principal = P, db: Session = DB):
    logout(db, principal)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def auth_me(principal: Principal = P):
    return {"email": principal.email, "display_name": principal.display_name, "workspace_id": str(principal.workspace_id),
            "csrf_token": principal.csrf_token, "app_env": get_settings().app_env}


# =========================================================================== setup
def sender_out(s) -> dict[str, Any]:
    return {k: getattr(s, k) for k in ("legal_name", "trading_name", "country", "from_name", "from_email", "reply_to",
                                       "postal_address", "privacy_url", "global_pause", "is_fixture", "version")} | {"id": str(s.id)}


def readiness_out(pr: PaymentReadiness | None) -> dict[str, Any] | None:
    if pr is None:
        return None
    return {k: getattr(pr, k) for k in ("status", "accepted_activity", "invoice_identity", "receiving_method",
                                        "payment_instructions", "fees_note", "withdrawal_path", "tax_note", "version")} | {
        "confirmed_at": iso(pr.confirmed_at)}


@router.get("/setup")
def setup_get(principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id
    sender = outreach.get_sender(db, ws)
    pr = commerce.payment_readiness(db, ws)
    try:
        pb = commerce.price_book_out(db, commerce.latest_price_book_version(db, ws))
    except DomainError:
        pb = None
    packs = db.scalars(select(MarketRulePack).where(MarketRulePack.workspace_id == ws).order_by(MarketRulePack.jurisdiction)).all()
    missing = []
    if not sender.from_email or not sender.legal_name:
        missing.append("Sender identity (legal name, from-address)")
    if not sender.postal_address:
        missing.append("Sender postal address (required for US recipients)")
    if pr is None or pr.status != "verified":
        missing.append("Verified payment readiness (needed before issuing invoices or requesting a deposit)")
    if pb is None:
        missing.append("Price book")
    return {
        "sender": sender_out(sender), "payment_readiness": readiness_out(pr), "price_book": pb,
        "transport": eligibility.transport_status(sender), "missing": missing,
        "rule_packs": [{"id": str(p.id), "jurisdiction": p.jurisdiction, "version": p.version_label, "status": p.status,
                        "allowed_bases": p.allowed_bases, "required_fields": p.required_fields, "summary": p.summary,
                        "source_refs": p.source_refs, "reviewed_by": p.reviewed_by, "reviewed_at": iso(p.reviewed_at),
                        "review_due": iso(p.review_due)} for p in packs],
    }


class SenderIn(BaseModel):
    version: int
    legal_name: str | None = None
    trading_name: str | None = None
    country: str | None = None
    from_name: str | None = None
    from_email: str | None = None
    reply_to: str | None = None
    postal_address: str | None = None
    privacy_url: str | None = None


@router.put("/setup/sender")
def setup_sender(body: SenderIn, principal: Principal = P, db: Session = DB):
    s = outreach.get_sender(db, principal.workspace_id)
    check_version(s, body.version, "sender identity")
    for f in ("from_email", "reply_to"):
        v = getattr(body, f)
        if v and email_key(v) is None:
            raise DomainError("invalid_email", f"{f} is not a valid email address.", 422)
    for f in ("legal_name", "trading_name", "from_name"):
        v = getattr(body, f)
        if v and ("\n" in v or "\r" in v):
            raise DomainError("header_injection", f"{f} must not contain line breaks.", 422)
    for f in ("legal_name", "trading_name", "country", "from_name", "from_email", "reply_to", "postal_address", "privacy_url"):
        v = getattr(body, f)
        setattr(s, f, (v.strip() or None) if isinstance(v, str) else v)
    audit(db, principal.workspace_id, principal.user_id, "sender.updated", "sender_business", s.id, version=s.version)
    db.commit()
    return sender_out(s)


class PauseIn(BaseModel):
    paused: bool


@router.post("/setup/mail-pause")
def setup_pause(body: PauseIn, principal: Principal = P, db: Session = DB):
    s = outreach.get_sender(db, principal.workspace_id)
    s.global_pause = body.paused
    s.version += 1
    audit(db, principal.workspace_id, principal.user_id, "mail.paused" if body.paused else "mail.resumed", "sender_business", s.id)
    db.commit()
    return eligibility.transport_status(s)


class ReadinessIn(BaseModel):
    version: int
    status: str
    accepted_activity: str | None = None
    invoice_identity: str | None = None
    receiving_method: str | None = None
    payment_instructions: str | None = None
    fees_note: str | None = None
    withdrawal_path: str | None = None
    tax_note: str | None = None


@router.put("/setup/payment-readiness")
def setup_readiness(body: ReadinessIn, principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id
    pr = commerce.payment_readiness(db, ws)
    if pr is None:
        raise NotFound("Payment readiness")
    check_version(pr, body.version, "payment readiness")
    if body.status not in ("unverified", "setup_in_progress", "verified", "suspended"):
        raise DomainError("invalid_status", "Unknown payment readiness status.", 422)
    if body.status == "verified":
        missing = [f for f in ("accepted_activity", "invoice_identity", "receiving_method", "payment_instructions", "withdrawal_path")
                   if not (getattr(body, f) or "").strip()]
        if missing:
            raise DomainError("verification_incomplete",
                              "Verified status needs your confirmation of: " + ", ".join(m.replace("_", " ") for m in missing), 422)
        pr.confirmed_at = utcnow()
    for f in ("status", "accepted_activity", "invoice_identity", "receiving_method", "payment_instructions", "fees_note",
              "withdrawal_path", "tax_note"):
        setattr(pr, f, getattr(body, f))
    audit(db, ws, principal.user_id, "payment_readiness.updated", "payment_readiness", pr.id, details={"status": pr.status})
    db.commit()
    return readiness_out(pr)


@router.get("/price-book")
def price_book_get(principal: Principal = P, db: Session = DB):
    return commerce.price_book_out(db, commerce.latest_price_book_version(db, principal.workspace_id))


@router.post("/price-book")
def price_book_publish(body: dict[str, Any], principal: Principal = P, db: Session = DB):
    v = commerce.publish_price_book_version(db, principal.workspace_id, principal.user_id, body)
    db.commit()
    return commerce.price_book_out(db, v)


# =========================================================================== sources
SOURCE_FIELDS = ("name", "publisher", "url", "source_type", "jurisdiction", "terms_url", "status", "perm_retention",
                 "perm_enrichment", "perm_export", "perm_prospecting", "attribution", "explanation", "reviewer")


def source_out(s: SourcePolicy) -> dict[str, Any]:
    return {k: getattr(s, k) for k in SOURCE_FIELDS} | {"id": str(s.id), "version": s.version, "is_fixture": s.is_fixture,
                                                       "reviewed_at": iso(s.reviewed_at), "review_due": iso(s.review_due),
                                                       "allowed_fields": s.allowed_fields}


class SourceIn(BaseModel):
    version: int | None = None
    name: str = Field(min_length=1, max_length=200)
    publisher: str | None = None
    url: str | None = None
    source_type: str = "csv_file"
    jurisdiction: str | None = None
    terms_url: str | None = None
    status: str = "unknown"
    perm_retention: str = "unknown"
    perm_enrichment: str = "unknown"
    perm_export: str = "unknown"
    perm_prospecting: str = "unknown"
    attribution: str | None = None
    explanation: str | None = None
    reviewer: str | None = None
    reviewed_at: date | None = None
    review_due: date | None = None
    allowed_fields: list[str] | None = None


def _apply_source(s: SourcePolicy, body: SourceIn) -> None:
    if body.status not in ("approved", "restricted", "unknown", "prohibited"):
        raise DomainError("invalid_status", "Source status must be approved, restricted, unknown or prohibited.", 422)
    for p in ("perm_retention", "perm_enrichment", "perm_export", "perm_prospecting"):
        if getattr(body, p) not in ("yes", "no", "unknown"):
            raise DomainError("invalid_permission", f"{p} must be yes, no or unknown.", 422)
    if body.status == "approved" and not (body.explanation or "").strip():
        raise DomainError("explanation_required", "Explain briefly why the intended use is allowed.", 422)
    if "maps.google" in (body.url or "") or "google.com/maps" in (body.url or ""):
        if body.status == "approved" and body.perm_retention == "yes":
            raise DomainError("maps_restricted",
                              "Google Maps content cannot be approved for retention/export here; record facts you verified independently instead.", 422)
    for f in SOURCE_FIELDS:
        setattr(s, f, getattr(body, f))
    s.reviewed_at, s.review_due = body.reviewed_at, body.review_due
    if body.allowed_fields is not None:
        bad = [f for f in body.allowed_fields if f not in imports.TARGETS]
        if bad:
            raise DomainError("invalid_fields", "Unknown import fields: " + ", ".join(bad), 422)
        s.allowed_fields = sorted(set(body.allowed_fields)) or None


@router.get("/sources")
def sources_list(principal: Principal = P, db: Session = DB):
    return [source_out(s) for s in db.scalars(select(SourcePolicy).where(SourcePolicy.workspace_id == principal.workspace_id)
                                              .order_by(SourcePolicy.name)).all()]


@router.post("/sources")
def sources_create(body: SourceIn, principal: Principal = P, db: Session = DB):
    s = SourcePolicy(workspace_id=principal.workspace_id)
    _apply_source(s, body)
    db.add(s)
    db.flush()
    audit(db, principal.workspace_id, principal.user_id, "source.created", "source_policy", s.id)
    db.commit()
    return source_out(s)


@router.put("/sources/{source_id}")
def sources_update(source_id: str, body: SourceIn, principal: Principal = P, db: Session = DB):
    s = get_owned(db, SourcePolicy, source_id, principal, "Source")
    check_version(s, body.version, "source policy")
    _apply_source(s, body)
    audit(db, principal.workspace_id, principal.user_id, "source.updated", "source_policy", s.id, version=s.version)
    db.commit()
    return source_out(s)


# =========================================================================== imports
def batch_out(db: Session, b: ImportBatch, with_rows: bool = False) -> dict[str, Any]:
    src = db.get(SourcePolicy, b.source_policy_id)
    out = {"id": str(b.id), "filename": b.filename, "status": b.status, "counts": b.counts, "encoding": b.encoding,
           "mapping": {k: v for k, v in b.mapping.items() if not k.startswith("_")}, "source": src.name,
           "profile": (b.mapping or {}).get("_profile") or None, "source_warnings": imports.source_warnings(src),
           "created_at": iso(b.created_at), "committed_at": iso(b.committed_at), "checksum": b.checksum}
    if with_rows:
        rows = db.scalars(select(ImportRow).where(ImportRow.batch_id == b.id).order_by(ImportRow.row_number).limit(500)).all()
        cand_ids = {r.candidate_location_id for r in rows if r.candidate_location_id}
        cands = {l.id: l for l in db.scalars(select(Location).where(Location.id.in_(cand_ids))).all()} if cand_ids else {}
        out["rows"] = [{"id": str(r.id), "row": r.row_number, "outcome": r.outcome, "messages": r.messages,
                        "trading_name": (r.normalized or {}).get("trading_name"), "country": (r.normalized or {}).get("country"),
                        "postal_code": (r.normalized or {}).get("postal_code"), "address": (r.normalized or {}).get("address"),
                        "registry_id": (r.normalized or {}).get("registry_id"),
                        "email": (r.normalized or {}).get("contact_email"), "identity_key": r.identity_key,
                        "candidate": None if r.candidate_location_id not in cands else {
                            "location_id": str(r.candidate_location_id),
                            "trading_name": cands[r.candidate_location_id].trading_name,
                            "address": cands[r.candidate_location_id].address,
                            "postal_code": cands[r.candidate_location_id].postal_code},
                        "resolution": r.resolution, "resolution_reason": r.resolution_reason} for r in rows]
    return out


@router.post("/imports/preview")
async def imports_preview(
    file: UploadFile = File(...), source_policy_id: str = Form(...), mapping: str | None = Form(None),
    default_country: str | None = Form(None), profile_id: str | None = Form(None), principal: Principal = P,
    db: Session = DB,
):
    data = await file.read(get_settings().import_max_bytes + 1)
    try:
        mapping_d = json.loads(mapping) if mapping else None
    except json.JSONDecodeError:
        raise DomainError("bad_mapping", "Mapping must be JSON.", 422)
    headers, _, _ = imports.parse(data)
    b = imports.preview(db, principal.workspace_id, principal.user_id, filename=file.filename or "upload.csv", data=data,
                        source_policy_id=uuid.UUID(source_policy_id), mapping=mapping_d, default_country=default_country,
                        profile_id=uuid.UUID(profile_id) if profile_id else None)
    db.commit()
    return batch_out(db, b, with_rows=True) | {"headers": headers, "targets": list(imports.TARGETS)}


@router.post("/imports/{batch_id}/commit")
def imports_commit(batch_id: str, principal: Principal = P, db: Session = DB):
    b = imports.commit(db, principal.workspace_id, principal.user_id, uuid.UUID(batch_id))
    db.commit()
    return batch_out(db, b, with_rows=True)


class ProfileIn(BaseModel):
    name: str


@router.post("/imports/{batch_id}/profile")
def imports_save_profile(batch_id: str, body: ProfileIn, principal: Principal = P, db: Session = DB):
    b = get_owned(db, ImportBatch, batch_id, principal, "Import")
    prof = imports.save_profile(db, principal.workspace_id, principal.user_id, b, body.name)
    db.commit()
    return profile_out(prof)


def profile_out(p: ImportMappingProfile) -> dict[str, Any]:
    return {"id": str(p.id), "name": p.name, "headers": p.headers, "mapping": p.mapping, "default_country": p.default_country,
            "source_policy_id": str(p.source_policy_id) if p.source_policy_id else None, "created_at": iso(p.created_at)}


@router.get("/import-profiles")
def import_profiles(principal: Principal = P, db: Session = DB):
    return [profile_out(p) for p in db.scalars(select(ImportMappingProfile).where(
        ImportMappingProfile.workspace_id == principal.workspace_id).order_by(ImportMappingProfile.name)).all()]


class ResolveIn(BaseModel):
    action: str
    reason: str | None = None


@router.post("/import-rows/{row_id}/resolve")
def import_row_resolve(row_id: str, body: ResolveIn, principal: Principal = P, db: Session = DB):
    row = imports.resolve(db, principal.workspace_id, principal.user_id, uuid.UUID(row_id), body.action, body.reason)
    db.commit()
    return {"ok": True, "resolution": row.resolution, "location_id": str(row.location_id) if row.location_id else None}


@router.get("/imports")
def imports_list(principal: Principal = P, db: Session = DB):
    return [batch_out(db, b) for b in db.scalars(select(ImportBatch).where(ImportBatch.workspace_id == principal.workspace_id)
                                                 .order_by(ImportBatch.created_at.desc()).limit(50)).all()]


@router.get("/imports/{batch_id}")
def imports_get(batch_id: str, principal: Principal = P, db: Session = DB):
    return batch_out(db, get_owned(db, ImportBatch, batch_id, principal, "Import"), with_rows=True)


# =========================================================================== opportunities
def latest_qualification(db: Session, opp_id) -> QualificationRun | None:
    return db.scalar(select(QualificationRun).where(QualificationRun.opportunity_id == opp_id)
                     .order_by(QualificationRun.created_at.desc()))


@router.get("/opportunities")
def opps_list(
    q: str | None = None, country: str | None = None, stage: str | None = None, research_state: str | None = None,
    website_status: str | None = None, source_id: str | None = None, page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1), principal: Principal = P, db: Session = DB,
):
    page_size = min(page_size, get_settings().page_size_max)
    stmt = (select(Opportunity, Location, Company).join(Location, Location.id == Opportunity.location_id)
            .join(Company, Company.id == Opportunity.company_id).where(Opportunity.workspace_id == principal.workspace_id))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Location.trading_name.ilike(like), Company.legal_name.ilike(like), Location.locality.ilike(like)))
    if country:
        stmt = stmt.where(Location.country == country.upper())
    if stage:
        stmt = stmt.where(Opportunity.sales_stage == stage)
    if research_state:
        stmt = stmt.where(Opportunity.research_state == research_state)
    if website_status:
        stmt = stmt.where(Location.website_status == website_status)
    if source_id:
        stmt = stmt.where(Company.source_policy_id == uuid.UUID(source_id))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Opportunity.updated_at.desc(), Opportunity.id).offset((page - 1) * page_size).limit(page_size)).all()
    items = []
    for opp, loc, comp in rows:
        qr = latest_qualification(db, opp.id)
        items.append({
            "id": str(opp.id), "trading_name": loc.trading_name, "legal_name": comp.legal_name, "country": loc.country,
            "locality": loc.locality, "activity": loc.activity, "website_status": loc.website_status,
            "research_state": opp.research_state, "sales_stage": opp.sales_stage, "next_action": opp.next_action,
            "points": qr.total_points if qr else None, "rubric": qr.rubric_version if qr else None,
            "is_fixture": opp.is_fixture, "updated_at": iso(opp.updated_at),
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


class ManualProspectIn(BaseModel):
    legal_name: str = Field(min_length=1, max_length=300)
    trading_name: str | None = None
    country: str = Field(min_length=2, max_length=2)
    registry_id: str | None = None
    locality: str | None = None
    postal_code: str | None = None
    address: str | None = None
    activity: str | None = None
    timezone: str | None = None
    source_policy_id: str


@router.post("/opportunities")
def opps_create(body: ManualProspectIn, principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id
    src = get_owned(db, SourcePolicy, body.source_policy_id, principal, "Source")
    country = body.country.upper()
    comp = None
    if body.registry_id:
        comp = db.scalar(select(Company).where(Company.workspace_id == ws, Company.country == country,
                                               Company.registry_id == body.registry_id.strip()))
    if comp is None:
        comp = Company(workspace_id=ws, legal_name=body.legal_name.strip(), country=country,
                       registry_name={"FR": "SIREN", "CH": "UID", "US": "EIN", "DE": "HRB"}.get(country) if body.registry_id else None,
                       registry_id=body.registry_id.strip() if body.registry_id else None, source_policy_id=src.id)
        db.add(comp)
        db.flush()
    if body.timezone:
        outreach.zone(body.timezone)
    loc = Location(workspace_id=ws, company_id=comp.id, trading_name=(body.trading_name or body.legal_name).strip(), country=country,
                   locality=body.locality, postal_code=body.postal_code, address=body.address, activity=body.activity,
                   timezone=body.timezone)
    db.add(loc)
    db.flush()
    opp = Opportunity(workspace_id=ws, company_id=comp.id, location_id=loc.id, next_action="Research the business and record observations.")
    db.add(opp)
    db.flush()
    db.add(Evidence(workspace_id=ws, subject_type="location", subject_id=loc.id, claim_type="identity_record", value=loc.trading_name,
                    kind="operator_observation", source_policy_id=src.id, observed_at=utcnow(),
                    reuse_status="approved" if src.status == "approved" else "unknown", created_by=principal.user_id))
    audit(db, ws, principal.user_id, "prospect.created_manually", "opportunity", opp.id)
    db.commit()
    return {"id": str(opp.id)}


def evidence_out(e: Evidence, sources: dict, conflicts: dict | None = None) -> dict[str, Any]:
    src = sources.get(e.source_policy_id)
    fresh = evidence_rules.freshness(e)
    return {"id": str(e.id), "subject_type": e.subject_type, "subject_id": str(e.subject_id), "claim_type": e.claim_type,
            "value": e.value, "unit": e.unit, "kind": e.kind, "source": src.name if src else None,
            "source_status": src.status if src else None, "source_url": e.source_url, "source_location": e.source_location,
            "observed_at": iso(e.observed_at), "effective_period": e.effective_period, "language": e.language,
            "reuse_status": e.reuse_status, "excerpt": e.excerpt, "verification_state": e.verification_state,
            "conflict_group": e.conflict_group, "stale": fresh["recheck"], "age_days": fresh["age_days"],
            "freshness_note": fresh["freshness_note"], "conflicts_with": (conflicts or {}).get(str(e.id), [])}


def contact_out(db: Session, c: Contact, sender_id) -> dict[str, Any]:
    perms = db.scalars(select(ContactPermission).where(ContactPermission.contact_id == c.id)
                       .order_by(ContactPermission.created_at.desc())).all()
    src = db.get(SourcePolicy, c.source_policy_id) if c.source_policy_id else None
    return {
        "id": str(c.id), "name": c.name, "role": c.role, "email": c.email, "phone": c.phone, "jurisdiction": c.jurisdiction,
        "timezone": c.timezone, "language": c.language, "source": src.name if src else None, "source_note": c.source_note,
        "verified_at": iso(c.verified_at), "version": c.version, "is_fixture": c.is_fixture,
        "suppressed": eligibility.is_suppressed(db, c.workspace_id, sender_id, c.email_key),
        "permissions": [{"id": str(p.id), "purpose": p.purpose, "basis": p.basis, "jurisdictions": p.jurisdictions,
                         "basis_evidence": p.basis_evidence, "professional_role": p.professional_role,
                         "relevance_explanation": p.relevance_explanation, "source_notice_version": p.source_notice_version,
                         "granted_at": iso(p.granted_at), "withdrawn_at": iso(p.withdrawn_at), "expires_at": iso(p.expires_at)}
                        for p in perms],
    }


@router.get("/opportunities/{opp_id}")
def opps_get(opp_id: str, principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    comp = db.get(Company, opp.company_id)
    loc = db.get(Location, opp.location_id)
    sender = outreach.get_sender(db, ws)
    all_locs = {l.id: l for l in db.scalars(select(Location).where(Location.company_id == comp.id)).all()}
    contacts = db.scalars(select(Contact).where(Contact.company_id == comp.id)).all()
    sources = {s.id: s for s in db.scalars(select(SourcePolicy).where(SourcePolicy.workspace_id == ws)).all()}
    subject_ids = [comp.id, loc.id] + [c.id for c in contacts]
    ev = db.scalars(select(Evidence).where(Evidence.workspace_id == ws, Evidence.subject_id.in_(subject_ids))
                    .order_by(Evidence.observed_at.desc())).all()
    conflicts = evidence_rules.conflicts(ev)
    qr = latest_qualification(db, opp.id)
    quotes = db.scalars(select(QuoteVersion).where(QuoteVersion.opportunity_id == opp.id).order_by(QuoteVersion.version_no.desc())).all()
    drafts = db.scalars(select(Draft).where(Draft.opportunity_id == opp.id).order_by(Draft.created_at)).all()
    threads = db.scalars(select(Thread).where(Thread.opportunity_id == opp.id)).all()
    proposals = db.scalars(select(Proposal).where(Proposal.opportunity_id == opp.id).order_by(Proposal.version_no.desc())).all()
    project = db.scalar(select(Project).where(Project.opportunity_id == opp.id))
    times = db.scalars(select(TimeEntry).where(TimeEntry.opportunity_id == opp.id).order_by(TimeEntry.worked_on.desc())).all()
    turnovers = db.scalars(select(TurnoverObservation).where(TurnoverObservation.company_id == comp.id)
                           .order_by(TurnoverObservation.period_end.desc())).all()
    scs = db.scalars(select(RevenueScenario).where(RevenueScenario.company_id == comp.id)
                     .order_by(RevenueScenario.created_at.desc())).all()
    superseded = {sc.supersedes_id for sc in scs if sc.supersedes_id}
    intents = {i.draft_id: i for i in db.scalars(select(SendIntent).where(SendIntent.draft_id.in_([d.id for d in drafts]))).all()} if drafts else {}
    return {
        "opportunity": {
            "id": str(opp.id), "research_state": opp.research_state, "sales_stage": opp.sales_stage, "playbook": opp.playbook,
            "observed_problem": opp.observed_problem, "fit_assessment": opp.fit_assessment, "purchase_intent": opp.purchase_intent,
            "purchase_intent_note": opp.purchase_intent_note, "declared_budget_amount": money_str(opp.declared_budget_amount),
            "declared_budget_currency": opp.declared_budget_currency, "declared_budget_note": opp.declared_budget_note,
            "next_action": opp.next_action, "next_action_due": iso(opp.next_action_due), "loss_reason": opp.loss_reason,
            "acquisition_channel": opp.acquisition_channel, "primary_contact_id": str(opp.primary_contact_id) if opp.primary_contact_id else None,
            "scale_state": opp.scale_state, "scale_note": opp.scale_note,
            "scale_evidence_id": str(opp.scale_evidence_id) if opp.scale_evidence_id else None,
            "erased_at": iso(opp.erased_at), "erasure_reason": opp.erasure_reason,
            "do_not_contact_at": iso(opp.do_not_contact_at),
            "qualification_overrides": opp.qualification_overrides or {},
            "version": opp.version, "is_fixture": opp.is_fixture,
        },
        "company": {"id": str(comp.id), "legal_name": comp.legal_name, "country": comp.country, "legal_form": comp.legal_form,
                    "registry_name": comp.registry_name, "registry_id": comp.registry_id, "operating_status": comp.operating_status,
                    "financial_research_status": comp.financial_research_status,
                    "financial_research_note": comp.financial_research_note, "version": comp.version,
                    "source": sources[comp.source_policy_id].name if comp.source_policy_id in sources else None},
        "location": {"id": str(loc.id), "trading_name": loc.trading_name, "establishment_id": loc.establishment_id,
                     "address": loc.address, "postal_code": loc.postal_code, "locality": loc.locality, "region": loc.region,
                     "country": loc.country, "phone": loc.phone, "mobile": loc.mobile, "opening_hours": loc.opening_hours,
                     "activity": loc.activity, "website_url": loc.website_url,
                     "website_status": loc.website_status, "website_checked_at": iso(loc.website_checked_at),
                     "timezone": loc.timezone, "version": loc.version},
        "website_checks": [sitecheck.check_out(c) for c in db.scalars(
            select(sitecheck.WebsiteCheck).where(sitecheck.WebsiteCheck.location_id == loc.id)
            .order_by(sitecheck.WebsiteCheck.created_at.desc()).limit(5)).all()],
        "website_checks_enabled": sitecheck.enabled(),
        "contact_logs": contactlog.list_for(db, opp),
        "other_locations": [{"id": str(l.id), "trading_name": l.trading_name, "locality": l.locality}
                            for l in all_locs.values() if l.id != loc.id],
        "contacts": [contact_out(db, c, sender.id) for c in contacts],
        "evidence": [evidence_out(e, sources, conflicts) for e in ev],
        "conflicts": conflicts,
        "claim_types": evidence_rules.CLAIM_TYPES,
        "turnover": [financials.turnover_out(db, t, all_locs, turnovers) for t in turnovers],
        "scenarios": [scenarios.scenario_out(sc, superseded) for sc in scs],
        "scenario_models": scenarios.catalog(),
        "qualification": None if qr is None else {
            "id": str(qr.id), "rubric_version": qr.rubric_version, "components": qr.components, "total_points": qr.total_points,
            "max_points": qr.max_points, "evidence_coverage": qr.evidence_coverage, "next_action": qr.next_action,
            "override_note": qr.override_note, "created_at": iso(qr.created_at)},
        "quotes": [commerce.quote_out(db, q) for q in quotes],
        "drafts": [{"id": str(d.id), "step": d.step, "template_key": d.template_key, "language": d.language, "fields": d.fields,
                    "contact_id": str(d.contact_id), "thread_id": str(d.thread_id) if d.thread_id else None,
                    "follow_up_delay_days": d.follow_up_delay_days, "version": d.version, "purpose": d.purpose,
                    "intent": outreach.intent_out(intents[d.id]) if d.id in intents else None} for d in drafts],
        "threads": [inbox.thread_view(db, t) for t in threads],
        "proposals": [commerce.proposal_out(p) | {"rendered_html": None} for p in proposals],
        "project": {"id": str(project.id), "status": project.status} if project else None,
        "time_entries": [{"id": str(t.id), "category": t.category, "minutes": t.minutes, "worked_on": iso(t.worked_on),
                          "note": t.note, "edit_reason": t.edit_reason} for t in times],
        "templates": outreach.template_catalog(),
        "template_fields": OPERATOR_FIELDS,
    }


class OppPatch(BaseModel):
    version: int
    research_state: str | None = None
    sales_stage: str | None = None
    playbook: str | None = None
    observed_problem: str | None = None
    fit_assessment: dict[str, str] | None = None
    purchase_intent: str | None = None
    purchase_intent_note: str | None = None
    declared_budget_amount: str | None = None
    declared_budget_currency: str | None = None
    declared_budget_note: str | None = None
    next_action: str | None = None
    next_action_due: date | None = None
    loss_reason: str | None = None
    primary_contact_id: str | None = None
    acquisition_channel: str | None = None
    scale_state: str | None = None
    scale_note: str | None = None
    scale_evidence_id: str | None = None


MANUAL_STAGES = {"discovery", "lost", "archived", "qualified", "research"}


@router.patch("/opportunities/{opp_id}")
def opps_patch(opp_id: str, body: OppPatch, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    check_version(opp, body.version, "prospect")
    data = body.model_dump(exclude_unset=True)
    data.pop("version")
    if "sales_stage" in data:
        st = data["sales_stage"]
        if st not in MANUAL_STAGES:
            raise DomainError("stage_requires_event",
                              f"'{st}' is set by its event (send accepted, reply, proposal, acceptance), not manually.", 422)
        if st == "lost" and not (data.get("loss_reason") or opp.loss_reason):
            raise DomainError("loss_reason_required", "Record a loss reason.", 422)
    if data.get("purchase_intent") not in (None, "unknown", "observed", "owner_confirmed", "conflicting"):
        raise DomainError("invalid_intent", "Unknown purchase-intent state.", 422)
    if data.get("purchase_intent") == "owner_confirmed" and not (data.get("purchase_intent_note") or "").strip():
        raise DomainError("intent_evidence_required",
                          "Owner-confirmed intent needs the actual statement (who said what, when).", 422)
    if data.get("scale_state") not in (None, "unknown", "observed", "owner_confirmed", "conflicting"):
        raise DomainError("invalid_scale", "Unknown scale state.", 422)
    if data.get("scale_state") in ("observed", "owner_confirmed", "conflicting"):
        if not (data.get("scale_note") or opp.scale_note or "").strip():
            raise DomainError("scale_evidence_required", "Describe what shows the business's scale and where it comes from.", 422)
    if data.get("scale_state") == "unknown":
        data.setdefault("scale_note", None)
        data.setdefault("scale_evidence_id", None)
    if data.get("scale_evidence_id"):
        data["scale_evidence_id"] = get_owned(db, Evidence, data["scale_evidence_id"], principal, "Evidence").id
    if data.get("research_state") not in (None, "unreviewed", "researching", "sufficient", "needs_update", "archived"):
        raise DomainError("invalid_state", "Unknown research state.", 422)
    if "fit_assessment" in data:
        fa = data["fit_assessment"] or {}
        if any(k not in qualification.FIT_KEYS or v not in ("yes", "no", "unknown") for k, v in fa.items()):
            raise DomainError("invalid_fit", "Fit values must be yes, no or unknown.", 422)
    if "declared_budget_amount" in data:
        amt = data.pop("declared_budget_amount")
        if amt in (None, ""):
            opp.declared_budget_amount = None
            opp.declared_budget_currency = None
        else:
            if not (data.get("declared_budget_note") or opp.declared_budget_note):
                raise DomainError("budget_source_required",
                                  "A declared budget must come from an authorized representative: record who said it and when.", 422)
            opp.declared_budget_amount = dec(amt, "declared budget")
            opp.declared_budget_currency = check_currency(data.get("declared_budget_currency") or "EUR")
        data.pop("declared_budget_currency", None)
    if "primary_contact_id" in data and data["primary_contact_id"]:
        c = get_owned(db, Contact, data["primary_contact_id"], principal, "Contact")
        data["primary_contact_id"] = c.id
    for k, v in data.items():
        setattr(opp, k, v)
    audit(db, principal.workspace_id, principal.user_id, "prospect.updated", "opportunity", opp.id, version=opp.version,
          details={k: str(v) for k, v in data.items()})
    db.commit()
    return {"ok": True, "version": opp.version}


@router.post("/opportunities/{opp_id}/qualify")
def opps_qualify(opp_id: str, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    qr = qualification.run(db, opp, principal.user_id)
    opp.next_action = qr.next_action
    if opp.sales_stage == "research" and qr.components[0]["awarded"] > 0:
        opp.sales_stage = "qualified"
    opp.version += 1
    db.commit()
    return {"total_points": qr.total_points, "next_action": qr.next_action}


class OverrideIn(BaseModel):
    version: int
    component: str
    awarded: int | None = None
    reason: str | None = None


@router.post("/opportunities/{opp_id}/qualification/override")
def opps_qual_override(opp_id: str, body: OverrideIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    check_version(opp, body.version, "prospect")
    qualification.set_override(opp, body.component, body.awarded, body.reason, principal.user_id)
    audit(db, principal.workspace_id, principal.user_id,
          "qualification.override_cleared" if body.awarded is None else "qualification.overridden", "opportunity", opp.id,
          reason=body.reason, details={"component": body.component, "awarded": body.awarded})
    qr = qualification.run(db, opp, principal.user_id)
    opp.next_action = qr.next_action
    db.commit()
    return {"ok": True, "version": opp.version, "total_points": qr.total_points}


@router.get("/opportunities/{opp_id}/activity")
def opps_activity(opp_id: str, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    ids = [opp.id, opp.location_id, opp.company_id]
    ids += db.scalars(select(Thread.id).where(Thread.opportunity_id == opp.id)).all()
    ids += db.scalars(select(Proposal.id).where(Proposal.opportunity_id == opp.id)).all()
    ids += db.scalars(select(QuoteVersion.id).where(QuoteVersion.opportunity_id == opp.id)).all()
    ids += db.scalars(select(SendIntent.id).where(SendIntent.thread_id.in_(
        select(Thread.id).where(Thread.opportunity_id == opp.id)))).all()
    ev = db.scalars(select(AuditEvent).where(AuditEvent.workspace_id == principal.workspace_id, AuditEvent.entity_id.in_(ids))
                    .order_by(AuditEvent.created_at.desc()).limit(200)).all()
    return [{"at": iso(e.created_at), "action": e.action, "entity": e.entity_type, "reason": e.reason, "details": e.details}
            for e in ev]


# =========================================================================== locations, contacts, evidence
class LocationPatch(BaseModel):
    version: int
    website_url: str | None = None
    website_status: str | None = None
    timezone: str | None = None
    phone: str | None = None
    address: str | None = None
    activity: str | None = None


@router.patch("/locations/{loc_id}")
def locations_patch(loc_id: str, body: LocationPatch, principal: Principal = P, db: Session = DB):
    loc = get_owned(db, Location, loc_id, principal, "Location")
    check_version(loc, body.version, "location")
    data = body.model_dump(exclude_unset=True)
    data.pop("version")
    if data.get("website_url") and not data["website_url"].lower().startswith(("http://", "https://")):
        raise DomainError("invalid_url", "Website URL must start with http:// or https://.", 422)
    if "website_status" in data:
        if data["website_status"] not in imports.WEBSITE_STATUSES:
            raise DomainError("invalid_status", "Unknown website status.", 422)
        loc.website_checked_at = utcnow()
    if data.get("timezone"):
        outreach.zone(data["timezone"])
    for k, v in data.items():
        setattr(loc, k, v)
    audit(db, principal.workspace_id, principal.user_id, "location.updated", "location", loc.id, version=loc.version,
          details={k: str(v) for k, v in data.items()})
    db.commit()
    return {"ok": True, "version": loc.version}


class ContactIn(BaseModel):
    company_id: str
    location_id: str | None = None
    name: str | None = None
    role: str | None = None
    email: str | None = None
    phone: str | None = None
    jurisdiction: str | None = None
    timezone: str | None = None
    language: str | None = None
    source_policy_id: str | None = None
    source_note: str | None = None
    verified: bool = False


@router.post("/contacts")
def contacts_create(body: ContactIn, principal: Principal = P, db: Session = DB):
    comp = get_owned(db, Company, body.company_id, principal, "Company")
    key = None
    if body.email:
        key = email_key(body.email)
        if key is None:
            raise DomainError("invalid_email", "That is not a valid email address.", 422)
        if db.scalar(select(Contact.id).where(Contact.company_id == comp.id, Contact.email_key == key)):
            raise DomainError("duplicate_contact", "This address already exists for this company.", 409)
    if body.timezone:
        outreach.zone(body.timezone)
    src = get_owned(db, SourcePolicy, body.source_policy_id, principal, "Source") if body.source_policy_id else None
    loc = get_owned(db, Location, body.location_id, principal, "Location") if body.location_id else None
    c = Contact(workspace_id=principal.workspace_id, company_id=comp.id, location_id=loc.id if loc else None, name=body.name,
                role=body.role, email=body.email.strip() if body.email else None, email_key=key, phone=body.phone,
                jurisdiction=(body.jurisdiction or comp.country).upper(), timezone=body.timezone, language=body.language,
                source_policy_id=src.id if src else None, source_note=body.source_note,
                verified_at=utcnow() if body.verified else None)
    db.add(c)
    db.flush()
    opp = db.scalar(select(Opportunity).where(Opportunity.company_id == comp.id, Opportunity.primary_contact_id.is_(None)))
    if opp:
        opp.primary_contact_id = c.id
    audit(db, principal.workspace_id, principal.user_id, "contact.created", "contact", c.id)
    db.commit()
    return {"id": str(c.id)}


class ContactPatch(BaseModel):
    version: int
    name: str | None = None
    role: str | None = None
    timezone: str | None = None
    language: str | None = None
    jurisdiction: str | None = None
    source_note: str | None = None
    verified: bool | None = None


@router.patch("/contacts/{contact_id}")
def contacts_patch(contact_id: str, body: ContactPatch, principal: Principal = P, db: Session = DB):
    c = get_owned(db, Contact, contact_id, principal, "Contact")
    check_version(c, body.version, "contact")
    data = body.model_dump(exclude_unset=True)
    data.pop("version")
    if data.get("timezone"):
        outreach.zone(data["timezone"])
    if "verified" in data:
        c.verified_at = utcnow() if data.pop("verified") else None
    for k, v in data.items():
        setattr(c, k, v.upper() if k == "jurisdiction" and v else v)
    audit(db, principal.workspace_id, principal.user_id, "contact.updated", "contact", c.id, version=c.version)
    db.commit()
    return {"ok": True, "version": c.version}


class EvidenceIn(BaseModel):
    subject_type: str = "location"
    subject_id: str | None = None
    claim_type: str
    value: str | None = None
    kind: str = "operator_observation"
    source_policy_id: str | None = None
    source_url: str | None = None
    source_location: str | None = None
    observed_at: datetime | None = None
    language: str | None = None
    excerpt: str | None = Field(None, max_length=2000)
    conflict_group: str | None = None


@router.post("/opportunities/{opp_id}/evidence")
def evidence_create(opp_id: str, body: EvidenceIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    subject_id = {"location": opp.location_id, "company": opp.company_id}.get(body.subject_type)
    if body.subject_type == "contact":
        subject_id = get_owned(db, Contact, body.subject_id, principal, "Contact").id
    if subject_id is None:
        raise DomainError("invalid_subject", "Evidence must be about the company, location or a contact.", 422)
    if body.kind not in ("fact", "owner_statement", "operator_observation", "assumption"):
        raise DomainError("invalid_kind", "Unknown evidence kind.", 422)
    if not (body.claim_type or "").strip():
        raise DomainError("claim_required", "Name what the evidence claims.", 422)
    src = get_owned(db, SourcePolicy, body.source_policy_id, principal, "Source") if body.source_policy_id else None
    e = Evidence(workspace_id=principal.workspace_id, subject_type=body.subject_type, subject_id=subject_id,
                 claim_type=body.claim_type.strip(), value=body.value, kind=body.kind, source_policy_id=src.id if src else None,
                 source_url=body.source_url, source_location=body.source_location, observed_at=body.observed_at or utcnow(),
                 language=body.language, excerpt=body.excerpt, conflict_group=body.conflict_group,
                 reuse_status=("approved" if src and src.status == "approved" else "restricted" if src and src.status == "restricted"
                               else "unknown") if src else ("approved" if body.kind == "operator_observation" else "unknown"),
                 created_by=principal.user_id, is_fixture=opp.is_fixture)
    db.add(e)
    db.flush()
    audit(db, principal.workspace_id, principal.user_id, "evidence.added", "opportunity", opp.id,
          details={"evidence_id": str(e.id), "claim_type": e.claim_type})
    db.commit()
    return {"id": str(e.id)}


class VerifyIn(BaseModel):
    state: str  # verified|rejected|unverified


@router.post("/evidence/{evidence_id}/verify")
def evidence_verify(evidence_id: str, body: VerifyIn, principal: Principal = P, db: Session = DB):
    e = get_owned(db, Evidence, evidence_id, principal, "Evidence")
    if body.state not in ("verified", "rejected", "unverified"):
        raise DomainError("invalid_state", "Use verified, rejected or unverified.", 422)
    e.verification_state = body.state
    audit(db, principal.workspace_id, principal.user_id, f"evidence.{body.state}", "evidence", e.id)
    db.commit()
    return {"ok": True}


class ConflictIn(BaseModel):
    with_evidence_id: str
    note: str | None = None


@router.post("/evidence/{evidence_id}/conflict")
def evidence_conflict(evidence_id: str, body: ConflictIn, principal: Principal = P, db: Session = DB):
    a = get_owned(db, Evidence, evidence_id, principal, "Evidence")
    b = get_owned(db, Evidence, body.with_evidence_id, principal, "Evidence")
    if a.id == b.id or a.subject_id != b.subject_id:
        raise DomainError("invalid_conflict", "Mark a conflict between two observations about the same subject.", 422)
    group = a.conflict_group or b.conflict_group or evidence_rules.new_conflict_group()
    for e in (a, b):
        if e.conflict_group and e.conflict_group != group:
            for other in db.scalars(select(Evidence).where(Evidence.conflict_group == e.conflict_group)).all():
                other.conflict_group = group
        e.conflict_group = group
    audit(db, principal.workspace_id, principal.user_id, "evidence.conflict_marked", "evidence", a.id, reason=body.note,
          details={"with": str(b.id), "group": group})
    db.commit()
    return {"ok": True, "conflict_group": group}


class TurnoverIn(BaseModel):
    perimeter: str
    location_id: str | None = None
    period_start: date
    period_end: date
    currency: str
    tax_basis: str
    value_kind: str
    amount: str | None = None
    lower_amount: str | None = None
    upper_amount: str | None = None
    assessment: str
    evidence_kind: str  # public_filing|authorized_owner_statement|business_published_fact
    source_url: str | None = None
    source_location: str | None = None
    publisher: str | None = None
    origin_reference: str | None = None
    derivation: str | None = None


@router.post("/companies/{company_id}/turnover")
def turnover_create(company_id: str, body: TurnoverIn, principal: Principal = P, db: Session = DB):
    comp = get_owned(db, Company, company_id, principal, "Company")
    t = financials.record(db, principal.workspace_id, principal.user_id, comp, body.model_dump())
    db.commit()
    return {"id": str(t.id), "status": t.status}


# =========================================================================== planning scenarios
@router.get("/scenario-models")
def scenario_models(principal: Principal = P):
    return {"models": scenarios.catalog(), "planning_label": scenarios.PLANNING_LABEL}


@router.post("/companies/{company_id}/scenarios/preview")
def scenario_preview(company_id: str, body: dict[str, Any], principal: Principal = P, db: Session = DB):
    comp = get_owned(db, Company, company_id, principal, "Company")
    return scenarios.compute(db, principal.workspace_id, comp, body)


@router.post("/companies/{company_id}/scenarios")
def scenario_save(company_id: str, body: dict[str, Any], principal: Principal = P, db: Session = DB):
    comp = get_owned(db, Company, company_id, principal, "Company")
    sc = scenarios.save(db, principal.workspace_id, principal.user_id, comp, body)
    audit(db, principal.workspace_id, principal.user_id, "scenario.saved", "company", comp.id,
          details={"scenario_id": str(sc.id), "model": sc.model, "status": sc.result_status,
                   "supersedes": str(sc.supersedes_id) if sc.supersedes_id else None})
    db.commit()
    return scenarios.scenario_out(sc, set())


class FinStatusIn(BaseModel):
    version: int
    status: str
    note: str | None = None


@router.post("/companies/{company_id}/financial-status")
def company_fin_status(company_id: str, body: FinStatusIn, principal: Principal = P, db: Session = DB):
    comp = get_owned(db, Company, company_id, principal, "Company")
    check_version(comp, body.version, "company")
    if body.status not in ("not_searched", "not_available", "confidential", "source_unlicensed", "found"):
        raise DomainError("invalid_status", "Unknown financial research status.", 422)
    comp.financial_research_status, comp.financial_research_note = body.status, body.note
    db.commit()
    return {"ok": True}


# =========================================================================== permissions & eligibility
class PermissionIn(BaseModel):
    purpose: str = "commercial_prospecting"
    basis: str
    jurisdictions: list[str] | None = None
    basis_evidence: str | None = None
    professional_role: str | None = None
    relevance_explanation: str | None = None
    source_notice_version: str | None = None
    expires_at: datetime | None = None


BASES = ("express_consent", "relevant_b2b_rule", "verified_existing_customer_exception", "requested_response",
         "documented_introduction")


@router.post("/contacts/{contact_id}/permissions")
def permission_create(contact_id: str, body: PermissionIn, principal: Principal = P, db: Session = DB):
    c = get_owned(db, Contact, contact_id, principal, "Contact")
    if body.basis not in BASES:
        raise DomainError("invalid_basis", "Unknown permission basis.", 422)
    if body.purpose not in ("commercial_prospecting", "requested_proposal", "service_delivery"):
        raise DomainError("invalid_purpose", "Unknown purpose.", 422)
    sender = outreach.get_sender(db, principal.workspace_id)
    p = ContactPermission(workspace_id=principal.workspace_id, contact_id=c.id, sender_business_id=sender.id, channel="email",
                          purpose=body.purpose, jurisdictions=[j.upper() for j in (body.jurisdictions or [c.jurisdiction or ""]) if j],
                          basis=body.basis, basis_evidence=body.basis_evidence, professional_role=body.professional_role,
                          relevance_explanation=body.relevance_explanation, source_notice_version=body.source_notice_version,
                          granted_at=utcnow(), expires_at=body.expires_at, assessed_by=principal.user_id)
    db.add(p)
    db.flush()
    audit(db, principal.workspace_id, principal.user_id, "permission.recorded", "contact", c.id, details={"basis": body.basis})
    d = eligibility.evaluate(db, c, sender, purpose=body.purpose)
    eligibility.record_review(db, c, d, purpose=body.purpose, step="initial")
    db.commit()
    return {"id": str(p.id), "decision": d.decision, "explanations": d.explanations}


@router.post("/permissions/{perm_id}/withdraw")
def permission_withdraw(perm_id: str, principal: Principal = P, db: Session = DB):
    p = get_owned(db, ContactPermission, perm_id, principal, "Permission")
    p.withdrawn_at = utcnow()
    audit(db, principal.workspace_id, principal.user_id, "permission.withdrawn", "contact", p.contact_id)
    db.commit()
    return {"ok": True}


@router.get("/contacts/{contact_id}/eligibility")
def contact_eligibility(contact_id: str, purpose: str = "commercial_prospecting", step: str = "initial",
                        principal: Principal = P, db: Session = DB):
    c = get_owned(db, Contact, contact_id, principal, "Contact")
    sender = outreach.get_sender(db, principal.workspace_id)
    d = eligibility.evaluate(db, c, sender, purpose=purpose, step=step)
    history = db.scalars(select(EligibilityReview).where(EligibilityReview.contact_id == c.id)
                         .order_by(EligibilityReview.created_at.desc()).limit(10)).all()
    return {"decision": d.decision, "reason_codes": d.reason_codes, "explanations": d.explanations,
            "rule_pack": d.rule_pack.version_label if d.rule_pack else None,
            "history": [{"at": iso(h.created_at), "decision": h.decision, "reasons": h.reason_codes,
                         "rule_pack": h.rule_pack_version} for h in history]}


# =========================================================================== quotes
class QuoteIn(BaseModel):
    items: list[dict[str, str]]
    acquisition_hours: str | None = None
    discount_amount: str | None = None
    discount_reason: str | None = None
    below_floor_override: str | None = None
    period_fixed_costs: str | None = None


@router.post("/opportunities/{opp_id}/quotes")
def quotes_create(opp_id: str, body: QuoteIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    q = commerce.create_quote(db, principal.workspace_id, principal.user_id, opp, body.model_dump())
    db.commit()
    return commerce.quote_out(db, q)


# =========================================================================== drafts & sending
class DraftIn(BaseModel):
    contact_id: str
    template_key: str
    language: str = "en"
    fields: dict[str, str] = {}
    thread_id: str | None = None
    follow_up_delay_days: int | None = None


@router.get("/map/categories")
def map_categories(principal: Principal = P):
    return [{"key": k, "label": v[0]} for k, v in osm.CATEGORIES.items()]


@router.get("/map/place")
def map_place(q: str, country: str | None = None, principal: Principal = P):
    return osm.find_place(principal.workspace_id, q, country)


@router.get("/map/search")
def map_search(category: str, country: str, south: float, west: float, north: float, east: float,
               principal: Principal = P, db: Session = DB):
    return osm.search(db, principal.workspace_id, category=category, country=country,
                      south=south, west=west, north=north, east=east)


@router.get("/map/prospects")
def map_prospects(south: float, west: float, north: float, east: float, principal: Principal = P, db: Session = DB):
    return osm.prospects_in(db, principal.workspace_id, south=south, west=west, north=north, east=east)


class MapAddIn(BaseModel):
    osm_refs: list[str]
    country: str


@router.post("/map/add", status_code=201)
def map_add(body: MapAddIn, principal: Principal = P, db: Session = DB):
    out = osm.add(db, principal.workspace_id, principal.user_id, osm_refs=body.osm_refs, country=body.country)
    db.commit()
    return out


class ContactLogIn(BaseModel):
    channel: str
    outcome: str
    direction: str = "outbound"
    contact_id: str | None = None
    spoke_with: str | None = None
    note: str | None = None
    happened_at: datetime | None = None
    follow_up_on: date | None = None


@router.post("/opportunities/{opp_id}/contact-logs", status_code=201)
def contact_logs_create(opp_id: str, body: ContactLogIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    log = contactlog.record(db, principal.workspace_id, principal.user_id, opp, body.model_dump())
    db.commit()
    return contactlog.log_out(log)


# ---------------------------------------------------------------- WhatsApp (nothing is sent by the app)
class ExampleLinkIn(BaseModel):
    example_link: str | None = None


@router.get("/opportunities/{opp_id}/whatsapp")
def whatsapp_get(opp_id: str, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    return whatsapp.info(db, principal.workspace_id, opp)


@router.put("/opportunities/{opp_id}/example-link")
def example_link_put(opp_id: str, body: ExampleLinkIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    whatsapp.set_example_link(db, principal.workspace_id, principal.user_id, opp, body.example_link)
    db.commit()
    return whatsapp.info(db, principal.workspace_id, opp)


class TemplateIn(BaseModel):
    name: str
    language: str
    step: str
    body: str


@router.get("/message-templates")
def message_templates_list(principal: Principal = P, db: Session = DB):
    rows = whatsapp.templates(db, principal.workspace_id)
    db.commit()  # the defaults are created on first use
    return [whatsapp.template_out(t) for t in rows]


@router.post("/message-templates", status_code=201)
def message_templates_create(body: TemplateIn, principal: Principal = P, db: Session = DB):
    t = whatsapp.save_template(db, principal.workspace_id, principal.user_id, None, body.model_dump())
    db.commit()
    return whatsapp.template_out(t)


@router.put("/message-templates/{tpl_id}")
def message_templates_update(tpl_id: str, body: TemplateIn, principal: Principal = P, db: Session = DB):
    from .models import MessageTemplate

    t = get_owned(db, MessageTemplate, tpl_id, principal, "Template")
    if t.archived_at:
        raise NotFound("Template")
    whatsapp.save_template(db, principal.workspace_id, principal.user_id, t, body.model_dump())
    db.commit()
    return whatsapp.template_out(t)


@router.delete("/message-templates/{tpl_id}", status_code=204)
def message_templates_archive(tpl_id: str, principal: Principal = P, db: Session = DB):
    from .models import MessageTemplate

    t = get_owned(db, MessageTemplate, tpl_id, principal, "Template")
    t.archived_at = t.archived_at or utcnow()
    audit(db, principal.workspace_id, principal.user_id, "message_template.archived", "message_template", t.id)
    db.commit()
    return Response(status_code=204)


@router.post("/opportunities/{opp_id}/drafts")
def drafts_create(opp_id: str, body: DraftIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    c = get_owned(db, Contact, body.contact_id, principal, "Contact")
    if c.company_id != opp.company_id:
        raise DomainError("contact_mismatch", "That contact belongs to a different business.", 422)
    from .templates import T

    tpl = T.get(body.template_key)
    if tpl is None:
        raise DomainError("unknown_template", "Unknown template.", 422)
    thread_id = None
    if tpl.step in ("follow_up", "reply"):
        th = get_owned(db, Thread, body.thread_id, principal, "Conversation") if body.thread_id else None
        if th is None or th.opportunity_id != opp.id:
            raise DomainError("thread_required", "Follow-ups and replies belong to an existing conversation.", 422)
        thread_id = th.id
    fields = {k: v for k, v in body.fields.items() if k in OPERATOR_FIELDS}
    purpose = "requested_proposal" if tpl.step == "reply" else "commercial_prospecting"
    d = Draft(workspace_id=principal.workspace_id, opportunity_id=opp.id, contact_id=c.id, thread_id=thread_id, step=tpl.step,
              purpose=purpose, template_key=tpl.key, language=body.language if body.language in ("fr", "en") else "en",
              fields=fields, follow_up_delay_days=body.follow_up_delay_days if tpl.step == "follow_up" else None,
              is_fixture=opp.is_fixture)
    db.add(d)
    db.commit()
    return {"id": str(d.id)}


class DraftPatch(BaseModel):
    version: int
    fields: dict[str, str] | None = None
    language: str | None = None
    follow_up_delay_days: int | None = None


@router.patch("/drafts/{draft_id}")
def drafts_patch(draft_id: str, body: DraftPatch, principal: Principal = P, db: Session = DB):
    d = get_owned(db, Draft, draft_id, principal, "Draft")
    check_version(d, body.version, "draft")
    intent = db.scalar(select(SendIntent).where(SendIntent.logical_send_key == f"draft:{d.id}"))
    if intent and intent.state in outreach.FINAL_OR_INFLIGHT:
        raise DomainError("draft_locked", "This message was already submitted; its content cannot change.", 409)
    if body.fields is not None:
        d.fields = {k: v for k, v in body.fields.items() if k in OPERATOR_FIELDS}
    if body.language in ("fr", "en"):
        d.language = body.language
    if body.follow_up_delay_days is not None:
        d.follow_up_delay_days = body.follow_up_delay_days
    if intent and intent.state in ("scheduled", "claimed", "rejected_retryable"):
        # Content changed after approval: the scheduled version must be reviewed again (13.2).
        from .models import MessageApproval

        appr = db.get(MessageApproval, intent.approval_id)
        if appr and appr.invalidated_at is None:
            appr.invalidated_at = utcnow()
            appr.invalidation_reason = "draft edited after approval"
        outreach._transition(db, intent, "needs_review", "draft edited after approval; review and send again")
    db.commit()
    return {"ok": True, "version": d.version}


@router.get("/drafts/{draft_id}/preview")
def drafts_preview(draft_id: str, principal: Principal = P, db: Session = DB):
    d = get_owned(db, Draft, draft_id, principal, "Draft")
    return outreach.composer_state(db, principal, d)


class SendIn(BaseModel):
    not_before: datetime | None = None


@router.post("/drafts/{draft_id}/send")
def drafts_send(draft_id: str, body: SendIn, idempotency_key: str | None = Header(None),
                principal: Principal = P, db: Session = DB):
    d = get_owned(db, Draft, draft_id, principal, "Draft")

    def run():
        intent = outreach.send_draft(db, principal, d.id, not_before=body.not_before)
        db.flush()
        return outreach.intent_out(intent)

    return idempotent(db, principal, "draft_send", idempotency_key,
                      {"draft": draft_id, "version": d.version, "not_before": iso(body.not_before)}, run)


def outbox_row(db: Session, i: SendIntent) -> dict[str, Any]:
    mv = db.get(MessageVersion, i.approved_version_id)
    c = db.get(Contact, i.contact_id)
    th = db.get(Thread, i.thread_id)
    attempts = db.scalars(select(SendAttempt).where(SendAttempt.intent_id == i.id).order_by(SendAttempt.attempt_no)).all()
    return outreach.intent_out(i) | {
        "recipient": c.email, "subject": mv.subject, "opportunity_id": str(th.opportunity_id), "is_fixture": i.is_fixture,
        "attempts_detail": [{"no": a.attempt_no, "phase": a.phase, "outcome": a.outcome, "code": a.smtp_code,
                             "enhanced": a.enhanced_code, "response": a.response, "at": iso(a.created_at)} for a in attempts],
        "campaign_id": str(i.campaign_id) if i.campaign_id else None,
        "events": [{"kind": e.kind, "status_code": e.status_code, "diagnostic": e.diagnostic, "trusted": e.trusted,
                    "at": iso(e.created_at)} for e in db.scalars(select(DeliveryEvent).where(DeliveryEvent.intent_id == i.id)
                                                                  .order_by(DeliveryEvent.created_at)).all()],
    }


@router.get("/outbox")
def outbox_list(state: str | None = None, principal: Principal = P, db: Session = DB):
    stmt = select(SendIntent).where(SendIntent.workspace_id == principal.workspace_id)
    if state:
        stmt = stmt.where(SendIntent.state == state)
    return [outbox_row(db, i) for i in db.scalars(stmt.order_by(SendIntent.updated_at.desc()).limit(200)).all()]


class ReasonIn(BaseModel):
    reason: str | None = None


@router.post("/outbox/{intent_id}/cancel")
def outbox_cancel(intent_id: str, body: ReasonIn, principal: Principal = P, db: Session = DB):
    i = outreach.cancel_intent(db, principal, uuid.UUID(intent_id), body.reason or "canceled by operator")
    db.commit()
    return outreach.intent_out(i)


# =========================================================================== inbox
@router.get("/inbox/threads")
def inbox_threads(principal: Principal = P, db: Session = DB):
    threads = db.scalars(select(Thread).where(Thread.workspace_id == principal.workspace_id)
                         .order_by(func.coalesce(Thread.last_in_at, Thread.last_out_at, Thread.created_at).desc()).limit(200)).all()
    out = []
    for t in threads:
        opp = db.get(Opportunity, t.opportunity_id)
        loc = db.get(Location, opp.location_id)
        c = db.get(Contact, t.contact_id)
        out.append({"id": str(t.id), "subject": t.subject, "status": t.status, "automation_paused": t.automation_paused,
                    "business": loc.trading_name, "contact": c.email, "opportunity_id": str(opp.id),
                    "last_in_at": iso(t.last_in_at), "last_out_at": iso(t.last_out_at)})
    unmatched = db.scalars(select(InboundMessage).where(InboundMessage.workspace_id == principal.workspace_id,
                                                        InboundMessage.thread_id.is_(None))).all()
    return {"threads": out, "unmatched": [{"id": str(m.id), "from": m.from_email, "subject": m.subject, "body": m.body_text,
                                           "classification": m.classification, "received_at": iso(m.received_at)} for m in unmatched]}


@router.get("/inbox/threads/{thread_id}")
def inbox_thread(thread_id: str, principal: Principal = P, db: Session = DB):
    return inbox.thread_view(db, get_owned(db, Thread, thread_id, principal, "Conversation"))


class ThreadPatch(BaseModel):
    status: str | None = None
    automation_paused: bool | None = None


@router.patch("/inbox/threads/{thread_id}")
def inbox_thread_patch(thread_id: str, body: ThreadPatch, principal: Principal = P, db: Session = DB):
    t = get_owned(db, Thread, thread_id, principal, "Conversation")
    if body.status in ("open", "awaiting_response", "closed"):
        t.status = body.status
    if body.automation_paused is not None:
        t.automation_paused = body.automation_paused
    audit(db, principal.workspace_id, principal.user_id, "thread.updated", "thread", t.id, details=body.model_dump())
    db.commit()
    return {"ok": True}


class ClassifyIn(BaseModel):
    classification: str
    thread_id: str | None = None


@router.post("/inbox/messages/{msg_id}/classify")
def inbox_classify(msg_id: str, body: ClassifyIn, principal: Principal = P, db: Session = DB):
    inbox.reclassify(db, principal.workspace_id, principal.user_id, uuid.UUID(msg_id), body.classification,
                     uuid.UUID(body.thread_id) if body.thread_id else None)
    db.commit()
    return {"ok": True}


class DevInboundIn(BaseModel):
    from_email: str
    subject: str | None = None
    body: str = Field(max_length=50_000)
    thread_id: str | None = None
    auto_submitted: str | None = None
    content_type: str | None = None


@router.post("/dev/inbound")
def dev_inbound(body: DevInboundIn, principal: Principal = P, db: Session = DB):
    """Development-only synthetic reply: feeds the same validated ingestion service as IMAP will."""
    if get_settings().is_production:
        raise DomainError("not_available", "Synthetic inbound messages are disabled in production.", 404)
    in_reply_to = None
    if body.thread_id:
        t = get_owned(db, Thread, body.thread_id, principal, "Conversation")
        in_reply_to = inbox.last_attempt_message_id(db, t.id)
    msg = inbox.ingest(db, principal.workspace_id, mailbox="dev-fixture", uid_validity=1, uid=inbox.next_dev_uid(db, "dev-fixture"),
                       from_email=body.from_email, subject=body.subject, body=body.body, message_id=f"<{uuid.uuid4()}@dev.invalid>",
                       in_reply_to=in_reply_to, auto_submitted=body.auto_submitted, content_type=body.content_type,
                       is_fixture=True)
    db.commit()
    return {"id": str(msg.id), "classification": msg.classification, "match_method": msg.match_method,
            "thread_id": str(msg.thread_id) if msg.thread_id else None}


@router.get("/suppressions")
def suppressions_list(principal: Principal = P, db: Session = DB):
    return [{"id": str(s.id), "email_key": s.email_key, "reason": s.reason, "scope": s.scope, "source_event": s.source_event,
             "created_at": iso(s.created_at)}
            for s in db.scalars(select(Suppression).where(Suppression.workspace_id == principal.workspace_id)
                                .order_by(Suppression.created_at.desc())).all()]


class SuppressIn(BaseModel):
    email: str
    reason: str = "operator_request"


@router.post("/suppressions")
def suppressions_create(body: SuppressIn, principal: Principal = P, db: Session = DB):
    key = email_key(body.email)
    if key is None:
        raise DomainError("invalid_email", "That is not a valid email address.", 422)
    sender = outreach.get_sender(db, principal.workspace_id)
    n = outreach.suppress(db, principal.workspace_id, sender.id, key, body.reason, "manual", principal.user_id)
    db.commit()
    return {"ok": True, "canceled_messages": n}


# =========================================================================== proposals
class ProposalIn(BaseModel):
    quote_id: str
    language: str = "en"
    valid_days: int = 30
    terms: dict[str, Any] | None = None


@router.post("/opportunities/{opp_id}/proposals")
def proposals_create(opp_id: str, body: ProposalIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    p = commerce.create_proposal(db, principal.workspace_id, principal.user_id, opp, uuid.UUID(body.quote_id), body.model_dump())
    db.commit()
    return commerce.proposal_out(p)


@router.get("/proposals/{proposal_id}")
def proposals_get(proposal_id: str, principal: Principal = P, db: Session = DB):
    return commerce.proposal_out(get_owned(db, Proposal, proposal_id, principal, "Proposal"))


class ProposalAction(BaseModel):
    method: str | None = None
    evidence: str | None = None
    inbound_message_id: str | None = None


@router.post("/proposals/{proposal_id}/{action}")
def proposals_action(proposal_id: str, action: str, body: ProposalAction, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Proposal, proposal_id, principal, "Proposal")
    if action not in ("mark_sent", "accept", "decline"):
        raise DomainError("unknown_action", "Unknown proposal action.", 404)
    project = commerce.proposal_transition(db, principal.workspace_id, principal.user_id, p, action, body.model_dump())
    db.commit()
    return commerce.proposal_out(p) | {"project_id": str(project.id) if project else None}


# =========================================================================== projects, invoices, payments
def invoice_out(db: Session, inv: Invoice) -> dict[str, Any]:
    bal = commerce.invoice_balance(db, inv)
    return {"id": str(inv.id), "invoice_no": inv.invoice_no, "kind": inv.kind, "currency": inv.currency,
            "net_amount": str(inv.net_amount), "tax_amount": str(inv.tax_amount), "total": str(inv.total), "status": inv.status,
            "issued_on": iso(inv.issued_on), "due_on": iso(inv.due_on), "settled": money_str(bal["settled"]),
            "outstanding": money_str(bal["outstanding"]), "snapshot": inv.snapshot,
            "void_reason": inv.void_reason, "period_start": iso(inv.period_start), "period_end": iso(inv.period_end),
            "change_request_id": str(inv.change_request_id) if inv.change_request_id else None,
            "care_plan_id": str(inv.care_plan_id) if inv.care_plan_id else None, "project_id": str(inv.project_id)}


def payment_out(db: Session, pe: PaymentEntry) -> dict[str, Any]:
    allocs = db.scalars(select(PaymentAllocation).where(PaymentAllocation.payment_entry_id == pe.id)).all()
    allocated = sum((a.amount for a in allocs), Decimal("0"))
    return {"id": str(pe.id), "entry_type": pe.entry_type, "currency": pe.currency, "gross_amount": str(pe.gross_amount),
            "fee_amount": str(pe.fee_amount), "net_amount": str(pe.net_amount), "received_on": iso(pe.received_on),
            "method": pe.method, "reference": pe.reference, "evidence_note": pe.evidence_note, "status": pe.status,
            "verified_at": iso(pe.verified_at), "project_id": str(pe.project_id) if pe.project_id else None,
            "reversed_at": iso(pe.reversed_at), "reversal_reason": pe.reversal_reason,
            "allocated": money_str(allocated), "unallocated": money_str(pe.gross_amount - allocated),
            "allocations": [{"invoice_id": str(a.invoice_id), "amount": str(a.amount), "net_sale_amount": str(a.net_sale_amount),
                             "tax_amount": str(a.tax_amount)} for a in allocs]}


@router.get("/projects")
def projects_list(principal: Principal = P, db: Session = DB):
    out = []
    for p in db.scalars(select(Project).where(Project.workspace_id == principal.workspace_id).order_by(Project.created_at.desc())).all():
        ds = commerce.deposit_status(db, p)
        out.append({"id": str(p.id), "name": p.name, "status": p.status, "currency": p.currency,
                    "contract_total": str(p.contract_total), "deposit_required": str(p.deposit_required),
                    "deposit_settled": money_str(ds["settled"]), "deposit_satisfied": ds["satisfied"],
                    "opportunity_id": str(p.opportunity_id), "is_fixture": p.is_fixture})
    return out


@router.get("/projects/{project_id}")
def projects_get(project_id: str, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    tasks = db.scalars(select(Task).where(Task.project_id == p.id).order_by(Task.milestone_order.nulls_last(), Task.created_at)).all()
    invoices = db.scalars(select(Invoice).where(Invoice.project_id == p.id).order_by(Invoice.created_at)).all()
    payments = db.scalars(select(PaymentEntry).where(PaymentEntry.project_id == p.id).order_by(PaymentEntry.created_at)).all()
    times = db.scalars(select(TimeEntry).where(or_(TimeEntry.project_id == p.id, TimeEntry.opportunity_id == p.opportunity_id))
                       .order_by(TimeEntry.worked_on.desc())).all()
    expenses = db.scalars(select(Expense).where(Expense.project_id == p.id)).all()
    proposal = db.get(Proposal, p.proposal_id)
    pr = commerce.payment_readiness(db, principal.workspace_id)
    return {
        "id": str(p.id), "name": p.name, "status": p.status, "currency": p.currency, "contract_total": str(p.contract_total),
        "deposit_required": str(p.deposit_required), "deposit_waiver_reason": p.deposit_waiver_reason, "version": p.version,
        "opportunity_id": str(p.opportunity_id), "proposal": {"id": str(proposal.id), "version_no": proposal.version_no},
        "payment_readiness": pr.status if pr else "unverified", "is_fixture": p.is_fixture,
        "tasks": [{"id": str(t.id), "title": t.title, "status": t.status, "kind": t.kind, "due_on": iso(t.due_on),
                   "status_reason": t.status_reason} for t in tasks],
        "invoices": [invoice_out(db, i) for i in invoices],
        "payments": [payment_out(db, pe) for pe in payments],
        "time_entries": [{"id": str(t.id), "category": t.category, "minutes": t.minutes, "worked_on": iso(t.worked_on),
                          "note": t.note, "edit_reason": t.edit_reason, "project_id": str(t.project_id) if t.project_id else None}
                         for t in times],
        "expenses": [{"id": str(e.id), "amount": str(e.amount), "currency": e.currency, "description": e.description,
                      "category": e.category, "evidence_note": e.evidence_note,
                      "incurred_on": iso(e.incurred_on)} for e in expenses],
        "economics": commerce.economics(db, principal.workspace_id, p),
        "transitions": sorted(commerce.PROJECT_TRANSITIONS.get(p.status, set())),
        **_delivery_out(db, p),
    }


def _delivery_out(db: Session, p: Project) -> dict[str, Any]:
    from .models import CarePlan, ChangeRequest, ContentItem, RevisionRound

    crs = db.scalars(select(ChangeRequest).where(ChangeRequest.project_id == p.id).order_by(ChangeRequest.number)).all()
    items = db.scalars(select(ContentItem).where(ContentItem.project_id == p.id).order_by(ContentItem.created_at)).all()
    rounds = db.scalars(select(RevisionRound).where(RevisionRound.project_id == p.id).order_by(RevisionRound.round_no)).all()
    plans = db.scalars(select(CarePlan).where(CarePlan.project_id == p.id).order_by(CarePlan.created_at.desc())).all()
    h = db.scalar(select(delivery.Handover).where(delivery.Handover.project_id == p.id))
    return {
        "content": {**delivery.content_status(db, p), "items": [
            {"id": str(i.id), "label": i.label, "kind": i.kind, "required": i.required, "status": i.status,
             "due_on": iso(i.due_on), "received_on": iso(i.received_on), "use_basis": i.use_basis,
             "use_basis_note": i.use_basis_note, "note": i.note, "version": i.version} for i in items]},
        "change_requests": [{"id": str(c.id), "number": c.number, "title": c.title, "description": c.description,
                             "est_hours": str(c.est_hours), "price": str(c.price), "currency": c.currency, "status": c.status,
                             "decision_method": c.decision_method, "decision_evidence": c.decision_evidence,
                             "decided_at": iso(c.decided_at), "version": c.version} for c in crs],
        "revisions": {"allowance": delivery.revision_allowance(db, p), "rounds": [
            {"id": str(r.id), "round_no": r.round_no, "summary": r.summary, "status": r.status, "requested_on": iso(r.requested_on),
             "within_allowance": r.within_allowance, "change_request_id": str(r.change_request_id) if r.change_request_id else None,
             "overage_reason": r.overage_reason} for r in rounds]},
        "client_acceptance": {"accepted_at": iso(p.client_accepted_at), "method": p.client_acceptance_method,
                              "evidence": p.client_acceptance_evidence},
        "handover": {"exists": h is not None, "version": h.version if h else 1, "domain_owner": h.domain_owner if h else None,
                     "hosting_owner": h.hosting_owner if h else None, "access_confirmed": bool(h and h.access_confirmed),
                     "backup_location": h.backup_location if h else None, "guide_delivered": bool(h and h.guide_delivered),
                     "care_decision": h.care_decision if h else "undecided", "notes": h.notes if h else None,
                     "completed_at": iso(h.completed_at) if h else None,
                     "missing": delivery.handover_missing(db, p, h or delivery.Handover(care_decision="undecided"))},
        "care_plans": [care.plan_out(db, c) for c in plans],
    }


class TransitionIn(BaseModel):
    to: str
    reason: str | None = None


@router.post("/projects/{project_id}/transition")
def projects_transition(project_id: str, body: TransitionIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    commerce.project_transition(db, principal.workspace_id, principal.user_id, p, body.to, body.reason)
    db.commit()
    return {"ok": True, "status": p.status}


@router.post("/projects/{project_id}/balance-invoice")
def projects_balance_invoice(project_id: str, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    inv = commerce.create_balance_invoice(db, principal.workspace_id, principal.user_id, p)
    db.commit()
    return invoice_out(db, inv)


class IssueIn(BaseModel):
    tax_amount: str | None = None
    due_days: int | None = None


@router.post("/invoices/{invoice_id}/issue")
def invoices_issue(invoice_id: str, body: IssueIn, principal: Principal = P, db: Session = DB):
    inv = get_owned(db, Invoice, invoice_id, principal, "Invoice")
    commerce.issue_invoice(db, principal.workspace_id, principal.user_id, inv, body.model_dump())
    db.commit()
    return invoice_out(db, inv)


class TaskPatch(BaseModel):
    status: str | None = None
    reason: str | None = None
    due_on: date | None = None


@router.patch("/tasks/{task_id}")
def tasks_patch(task_id: str, body: TaskPatch, principal: Principal = P, db: Session = DB):
    t = get_owned(db, Task, task_id, principal, "Task")
    if body.due_on is not None:
        t.due_on = body.due_on
    if body.status is not None:
        delivery.set_task_status(db, principal.workspace_id, principal.user_id, t, body.status, body.reason)
    db.commit()
    return {"ok": True, "status": t.status}


@router.get("/tasks")
def tasks_list(principal: Principal = P, db: Session = DB):
    rows = db.scalars(select(Task).where(Task.workspace_id == principal.workspace_id, Task.status.in_(("todo", "doing")),
                                         Task.kind != "milestone")
                      .order_by(Task.due_on.nulls_last(), Task.created_at.desc()).limit(100)).all()
    opp_ids = {t.opportunity_id for t in rows if t.opportunity_id}
    names = dict(db.execute(select(Opportunity.id, Location.trading_name).join(Location, Location.id == Opportunity.location_id)
                            .where(Opportunity.id.in_(opp_ids))).all()) if opp_ids else {}
    return [{"id": str(t.id), "title": t.title, "kind": t.kind, "status": t.status, "due_on": iso(t.due_on),
             "business": names.get(t.opportunity_id),
             "opportunity_id": str(t.opportunity_id) if t.opportunity_id else None,
             "project_id": str(t.project_id) if t.project_id else None, "created_at": iso(t.created_at)} for t in rows]


@router.get("/payments")
def payments_list(principal: Principal = P, db: Session = DB):
    return [payment_out(db, pe) for pe in db.scalars(select(PaymentEntry).where(PaymentEntry.workspace_id == principal.workspace_id)
                                                     .order_by(PaymentEntry.created_at.desc()).limit(200)).all()]


class PaymentIn(BaseModel):
    project_id: str | None = None
    entry_type: str = "receipt"
    currency: str | None = None
    gross_amount: str
    fee_amount: str | None = "0"
    received_on: date | None = None
    method: str | None = None
    reference: str | None = None
    evidence_note: str | None = None


@router.post("/payments")
def payments_create(body: PaymentIn, principal: Principal = P, db: Session = DB):
    data = body.model_dump()
    data["received_on"] = iso(body.received_on)
    pe = commerce.record_payment(db, principal.workspace_id, principal.user_id, data)
    db.commit()
    return payment_out(db, pe)


class PaymentVerifyIn(BaseModel):
    action: str = "verify"
    evidence_note: str | None = None


@router.post("/payments/{payment_id}/verify")
def payments_verify(payment_id: str, body: PaymentVerifyIn, principal: Principal = P, db: Session = DB):
    pe = get_owned(db, PaymentEntry, payment_id, principal, "Payment")
    commerce.verify_payment(db, principal.workspace_id, principal.user_id, pe, body.model_dump())
    db.commit()
    return payment_out(db, pe)


class AllocateIn(BaseModel):
    invoice_id: str
    amount: str


@router.post("/payments/{payment_id}/allocate")
def payments_allocate(payment_id: str, body: AllocateIn, principal: Principal = P, db: Session = DB):
    pe = get_owned(db, PaymentEntry, payment_id, principal, "Payment")
    commerce.allocate(db, principal.workspace_id, principal.user_id, pe, body.model_dump())
    db.commit()
    return payment_out(db, pe)


class TimeIn(BaseModel):
    opportunity_id: str | None = None
    project_id: str | None = None
    category: str
    minutes: int
    worked_on: date | None = None
    note: str | None = None


@router.post("/time-entries")
def time_create(body: TimeIn, principal: Principal = P, db: Session = DB):
    data = body.model_dump()
    data["worked_on"] = iso(body.worked_on)
    te = commerce.add_time(db, principal.workspace_id, principal.user_id, data)
    db.commit()
    return {"id": str(te.id)}


class TimePatch(BaseModel):
    minutes: int
    reason: str


@router.patch("/time-entries/{entry_id}")
def time_patch(entry_id: str, body: TimePatch, principal: Principal = P, db: Session = DB):
    te = get_owned(db, TimeEntry, entry_id, principal, "Time entry")
    commerce.edit_time(db, principal.workspace_id, principal.user_id, te, body.minutes, body.reason)
    db.commit()
    return {"ok": True}


class ExpenseIn(BaseModel):
    project_id: str | None = None
    opportunity_id: str | None = None
    category: str = "other"
    evidence_note: str | None = None
    amount: str
    currency: str | None = None
    description: str
    incurred_on: date | None = None


@router.post("/expenses")
def expenses_create(body: ExpenseIn, principal: Principal = P, db: Session = DB):
    data = body.model_dump()
    data["incurred_on"] = iso(body.incurred_on)
    ex = commerce.add_expense(db, principal.workspace_id, principal.user_id, data)
    db.commit()
    return {"id": str(ex.id)}


# =========================================================================== overview & reports
@router.get("/overview")
def overview(principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id
    sender = outreach.get_sender(db, ws)
    replies = db.scalar(select(func.count()).select_from(Thread).where(Thread.workspace_id == ws, Thread.status == "awaiting_response"))
    proposals = db.scalars(select(Proposal).where(Proposal.workspace_id == ws, Proposal.status == "sent")).all()
    issued = db.scalars(select(Invoice).where(Invoice.workspace_id == ws, Invoice.status == "issued")).all()
    due = []
    for inv in issued:
        bal = commerce.invoice_balance(db, inv)
        if bal["outstanding"] > 0:
            due.append({"invoice_no": inv.invoice_no, "kind": inv.kind, "currency": inv.currency,
                        "outstanding": money_str(bal["outstanding"]), "due_on": iso(inv.due_on), "project_id": str(inv.project_id)})
    collected: dict[str, Decimal] = {}
    for pe in db.scalars(select(PaymentEntry).where(PaymentEntry.workspace_id == ws, PaymentEntry.status == "verified")).all():
        sign = 1 if pe.entry_type == "receipt" else -1
        collected[pe.currency] = collected.get(pe.currency, Decimal("0")) + sign * pe.gross_amount
    deadlines = db.scalars(select(Task).where(Task.workspace_id == ws, Task.status != "done", Task.due_on.is_not(None))
                           .order_by(Task.due_on).limit(10)).all()
    uncertain = db.scalar(select(func.count()).select_from(SendIntent).where(SendIntent.workspace_id == ws,
                                                                            SendIntent.state == "delivery_unknown"))
    needs_review = db.scalar(select(func.count()).select_from(SendIntent).where(SendIntent.workspace_id == ws,
                                                                               SendIntent.state == "needs_review"))
    prospects = db.scalar(select(func.count()).select_from(Opportunity).where(Opportunity.workspace_id == ws))
    return {
        "transport": eligibility.transport_status(sender),
        "prospect_count": prospects,
        "tasks": tasks_list(principal, db),
        "replies_awaiting": replies,
        "proposals_awaiting": [{"id": str(p.id), "opportunity_id": str(p.opportunity_id), "total": str(p.total),
                                "currency": p.currency, "expires_on": iso(p.expires_on)} for p in proposals],
        "money_due": due,
        "collected_by_currency": {k: money_str(v) for k, v in collected.items()},
        "deadlines": [{"title": t.title, "due_on": iso(t.due_on), "project_id": str(t.project_id) if t.project_id else None}
                      for t in deadlines],
        "uncertain_sends": uncertain,
        "sends_needing_review": needs_review,
    }


@router.get("/reports/funnel")
def report_funnel(principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id

    def count(stmt):
        return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    opps = select(Opportunity.id).where(Opportunity.workspace_id == ws)
    stages_after = lambda *s: opps.where(Opportunity.sales_stage.in_(s))
    researched = count(opps.where(Opportunity.research_state.in_(("sufficient", "needs_update"))))
    qualified = count(select(QualificationRun.opportunity_id).where(QualificationRun.workspace_id == ws).distinct())
    eligible = count(select(EligibilityReview.contact_id).where(EligibilityReview.workspace_id == ws,
                                                                EligibilityReview.decision == "eligible").distinct())
    attempted = count(select(SendAttempt.intent_id).join(SendIntent, SendIntent.id == SendAttempt.intent_id)
                      .where(SendIntent.workspace_id == ws, SendIntent.step == "initial").distinct())
    accepted = count(select(SendIntent.id).where(SendIntent.workspace_id == ws, SendIntent.step == "initial",
                                                 SendIntent.state == "accepted_by_transport"))
    replied = count(select(InboundMessage.thread_id).where(InboundMessage.workspace_id == ws, InboundMessage.classification.in_(
        ("human_reply", "interested", "declined", "opt_out"))).distinct())
    interested = count(select(InboundMessage.thread_id).where(InboundMessage.workspace_id == ws,
                                                              InboundMessage.classification == "interested").distinct())
    proposed = count(select(Proposal.opportunity_id).where(Proposal.workspace_id == ws, Proposal.status != "draft").distinct())
    won = count(select(Proposal.opportunity_id).where(Proposal.workspace_id == ws, Proposal.status == "accepted").distinct())
    projects = db.scalars(select(Project).where(Project.workspace_id == ws)).all()
    deposit = sum(1 for p in projects if commerce.deposit_status(db, p)["settled"] >= p.deposit_required and p.deposit_required > 0)
    fully_paid = sum(1 for p in projects if commerce.project_financials(db, p)["outstanding_total"] <= 0)
    completed = sum(1 for p in projects if p.status == "completed")
    total = count(opps)
    steps = [("Prospects recorded", total), ("Researched", researched), ("Qualified (scored)", qualified),
             ("Contacts eligible", eligible), ("Initial messages attempted", attempted),
             ("Accepted by mail server (not inbox proof)", accepted), ("Replied", replied), ("Interested", interested),
             ("Proposal sent", proposed), ("Proposal accepted", won), ("Deposit received", deposit),
             ("Fully paid", fully_paid), ("Completed", completed)]
    return {"steps": [{"label": l, "count": c} for l, c in steps], "denominator": total,
            "small_sample": total < 30,
            "note": "Operational counts, not revenue or proof of demand. Samples under 30 are too small for rates."}


@router.get("/reports/economics")
def report_economics(principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id
    rows = []
    for p in db.scalars(select(Project).where(Project.workspace_id == ws)).all():
        rows.append({"project_id": str(p.id), "name": p.name, "status": p.status, "is_fixture": p.is_fixture,
                     **commerce.economics(db, ws, p)})
    unconverted = db.scalar(select(func.coalesce(func.sum(TimeEntry.minutes), 0)).where(
        TimeEntry.workspace_id == ws, TimeEntry.project_id.is_(None),
        TimeEntry.opportunity_id.not_in(select(Project.opportunity_id).where(Project.workspace_id == ws)))) or 0
    return {"projects": rows, "acquisition_minutes_without_sale": unconverted}


# =========================================================================== diagnostics & tools
def _inbox_diag(db: Session, principal: Principal) -> dict[str, Any]:
    sender = outreach.get_sender(db, principal.workspace_id)
    try:
        cfg = mailconfig.sync_imap(db, sender)
    except DomainError as e:
        return {"imap": f"Configuration unreadable: {e.message}", "mailboxes": []}
    states = db.scalars(select(MailboxSyncState).where(MailboxSyncState.workspace_id == principal.workspace_id)).all()
    return {"imap": ("Not configured." if cfg is None else f"{cfg.kind.replace('_', ' ')}: {cfg.host}:{cfg.port} "
                     f"({cfg.security}), mailbox {cfg.mailbox}, read-only"),
            "sync_interval_seconds": get_settings().imap_sync_seconds,
            "mailboxes": [{"account": st.account, "mailbox": st.mailbox, "uid_validity": st.uid_validity,
                           "last_uid": st.last_uid, "last_sync_at": iso(st.last_sync_at), "last_error": st.last_error,
                           "rescans": st.rescans} for st in states]}


@router.get("/diagnostics")
def diagnostics(principal: Principal = P, db: Session = DB):
    ws = principal.workspace_id
    s = get_settings()
    hb = db.scalars(select(WorkerHeartbeat).order_by(WorkerHeartbeat.seen_at.desc())).all()
    now = utcnow()
    oldest = db.scalar(select(func.min(SendIntent.scheduled_for)).where(SendIntent.workspace_id == ws, SendIntent.state == "scheduled"))
    states = dict(db.execute(select(SendIntent.state, func.count()).where(SendIntent.workspace_id == ws).group_by(SendIntent.state)).all())
    return {
        "app_env": s.app_env,
        "database": "ok",
        "workers": [{"id": h.worker_id, "seen_at": iso(h.seen_at), "alive": (now - h.seen_at).total_seconds() < 60,
                     "details": h.details} for h in hb if (now - h.seen_at).total_seconds() < 600],
        "older_workers": sum(1 for h in hb if (now - h.seen_at).total_seconds() >= 600),
        "mail": {"transport": eligibility.transport_status(outreach.get_sender(db, ws)), "smtp_host": s.smtp_host,
                 "smtp_port": s.smtp_port, "smtp_security": s.smtp_security, "daily_limit": s.mail_daily_limit,
                 "send_window": s.send_window or "disabled", "outbox_states": states,
                 "oldest_scheduled": iso(oldest)},
        "inbox": _inbox_diag(db, principal),
        "website_checks": ("Enabled: bounded checks of a prospect's own site, run by the worker behind the destination policy."
                           if sitecheck.enabled() else "Automated fetching is disabled. URL safety validation only."),
        "backups": _backup_diag(db),
        "exports_pending": db.scalar(select(func.count()).select_from(exports.ExportJob).where(
            exports.ExportJob.workspace_id == ws, exports.ExportJob.status.in_(("queued", "running")))) or 0,
        "limits": {"import_max_bytes": s.import_max_bytes, "import_max_rows": s.import_max_rows, "page_size_max": s.page_size_max},
    }


class UrlIn(BaseModel):
    url: str
    redirects: list[str] = []


@router.post("/tools/url-safety")
def tools_url_safety(body: UrlIn, principal: Principal = P):
    try:
        url_guard.check_redirect_chain(body.url, body.redirects)
        return {"allowed": True, "message": "This URL passes the destination policy. No request was made."}
    except DomainError as e:
        return {"allowed": False, "message": e.message}


@router.post("/locations/{location_id}/website-check", status_code=202)
def request_website_check(location_id: uuid.UUID, principal: Principal = P, db: Session = DB):
    job = sitecheck.request_check(db, principal.workspace_id, location_id, principal.user_id)
    db.commit()
    return sitecheck.check_out(job)


@router.get("/website-checks/{check_id}")
def get_website_check(check_id: uuid.UUID, principal: Principal = P, db: Session = DB):
    c = db.get(sitecheck.WebsiteCheck, check_id)
    if c is None or c.workspace_id != principal.workspace_id:
        raise DomainError("not_found", "Check not found.", 404)
    return sitecheck.check_out(c)


# =========================================================================== production mail (Phase 3)
def _sender(db: Session, principal: Principal):
    return outreach.get_sender(db, principal.workspace_id)


def check_out(c) -> dict[str, Any] | None:
    if c is None:
        return None
    return {"id": str(c.id), "kind": c.kind, "status": c.status, "summary": c.summary, "details": c.details,
            "test_message_id": c.test_message_id, "created_at": iso(c.created_at), "completed_at": iso(c.completed_at)}


def _mail_state(db: Session, principal: Principal) -> dict[str, Any]:
    sender = _sender(db, principal)
    row = mailconfig.get_row(db, sender)
    checks = mailconfig.latest_checks(db, sender)
    return {"transport": mailconfig.transport_out(db, sender, row), "readiness": mailconfig.readiness(db, sender),
            "checks": {k: check_out(v) for k, v in checks.items()}, "limits": mailconfig.limits(db, sender),
            "status": eligibility.transport_status(sender), "app_env": get_settings().app_env,
            "dispatch_target": "provider" if get_settings().is_production else "local sink (Mailpit)"}


@router.get("/mail/transport")
def mail_transport_get(principal: Principal = P, db: Session = DB):
    return _mail_state(db, principal)


@router.put("/mail/transport")
def mail_transport_put(body: dict[str, Any], principal: Principal = P, db: Session = DB):
    mailconfig.save(db, principal.workspace_id, principal.user_id, _sender(db, principal), body)
    db.commit()
    return _mail_state(db, principal)


def _require_row(db: Session, principal: Principal):
    sender = _sender(db, principal)
    row = mailconfig.get_row(db, sender)
    if row is None:
        raise DomainError("transport_not_configured", "Save the provider settings first.", 409)
    return sender, row


@router.post("/mail/transport/check-smtp")
def mail_check_smtp(principal: Principal = P, db: Session = DB):
    sender, row = _require_row(db, principal)
    cfg = mailconfig.provider_smtp(row)
    if cfg is None:
        raise DomainError("transport_not_configured", "Enter the SMTP host first.", 409)
    db.commit()  # no transaction held open during network I/O
    result = mailconfig.probe_smtp(cfg)
    c = mailconfig.record_check(db, principal.workspace_id, principal.user_id, sender, "smtp", result)
    db.commit()
    return check_out(c)


@router.post("/mail/transport/check-imap")
def mail_check_imap(principal: Principal = P, db: Session = DB):
    sender, row = _require_row(db, principal)
    cfg = mailconfig.provider_imap(row)
    if cfg is None:
        raise DomainError("transport_not_configured", "Enter the IMAP host first.", 409)
    db.commit()
    result = mailconfig.probe_imap(cfg)
    c = mailconfig.record_check(db, principal.workspace_id, principal.user_id, sender, "imap", result)
    db.commit()
    return check_out(c)


@router.post("/mail/transport/check-dns")
def mail_check_dns(principal: Principal = P, db: Session = DB):
    sender, row = _require_row(db, principal)
    if not sender.from_email:
        raise DomainError("no_sender", "Set the sender address first.", 422)
    db.commit()
    result = dnscheck.check_domain(sender.from_email.rsplit("@", 1)[-1], row.dkim_selector)
    c = mailconfig.record_check(db, principal.workspace_id, principal.user_id, sender, "dns", result)
    db.commit()
    return check_out(c)


@router.post("/mail/transport/readiness-test")
def mail_readiness_test(principal: Principal = P, db: Session = DB):
    """Operator-triggered: one test message to the operator's own controlled recipient through the provider SMTP."""
    sender, _row = _require_row(db, principal)
    out = mailops.send_readiness_test(db, principal.workspace_id, principal.user_id, sender)
    db.commit()
    return {"accepted": out["accepted"], "check": check_out(out["check"])}


class HeadersIn(BaseModel):
    raw: str = Field(min_length=10, max_length=200_000)


@router.post("/mail/transport/readiness-test/headers")
def mail_readiness_headers(body: HeadersIn, principal: Principal = P, db: Session = DB):
    """The operator pastes the received test message's headers when the test mailbox is not synchronized."""
    sender, _row = _require_row(db, principal)
    p = mailparse.parse(body.raw.replace("\r\n", "\n").encode("utf-8", "replace"))
    pending = db.scalars(select(ReadinessCheck).where(ReadinessCheck.sender_business_id == sender.id,
                                                      ReadinessCheck.kind == "auth_test",
                                                      ReadinessCheck.status == "pending")
                         .order_by(ReadinessCheck.created_at.desc())).all()
    rc = next((c for c in pending if p.message_id and c.test_message_id == p.message_id), None)
    if rc is None:
        raise DomainError("no_matching_test", "These headers do not belong to a pending readiness test message "
                                              "(the Message-ID does not match). Send a new test and paste its headers.", 409)
    mailsync.complete_auth_test(db, rc, sender, p)
    rc.details = {**rc.details, "source": "pasted headers"}
    db.commit()
    return check_out(rc)


class LiveIn(BaseModel):
    enabled: bool


@router.post("/mail/transport/live")
def mail_live(body: LiveIn, principal: Principal = P, db: Session = DB):
    mailconfig.set_live(db, principal.workspace_id, principal.user_id, _sender(db, principal), body.enabled)
    db.commit()
    return _mail_state(db, principal)


@router.post("/mail/sync-now")
def mail_sync_now(principal: Principal = P, db: Session = DB):
    sender = _sender(db, principal)
    db.commit()
    return mailsync.sync_sender(sender.id)


@router.get("/mail/sync-state")
def mail_sync_state(principal: Principal = P, db: Session = DB):
    return [{"account": s.account, "mailbox": s.mailbox, "uid_validity": s.uid_validity, "last_uid": s.last_uid,
             "last_sync_at": iso(s.last_sync_at), "last_error": s.last_error, "rescans": s.rescans}
            for s in db.scalars(select(MailboxSyncState).where(MailboxSyncState.workspace_id == principal.workspace_id)).all()]


def event_out(e: DeliveryEvent) -> dict[str, Any]:
    return {"id": str(e.id), "kind": e.kind, "intent_id": str(e.intent_id) if e.intent_id else None,
            "recipient_key": e.recipient_key, "status_code": e.status_code, "diagnostic": e.diagnostic,
            "trusted": e.trusted, "details": e.details, "created_at": iso(e.created_at),
            "inbound_message_id": str(e.inbound_message_id) if e.inbound_message_id else None}


@router.get("/mail/events")
def mail_events(kind: str | None = None, principal: Principal = P, db: Session = DB):
    stmt = select(DeliveryEvent).where(DeliveryEvent.workspace_id == principal.workspace_id)
    if kind:
        stmt = stmt.where(DeliveryEvent.kind == kind)
    return [event_out(e) for e in db.scalars(stmt.order_by(DeliveryEvent.created_at.desc()).limit(200)).all()]


class LiftIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/suppressions/{suppression_id}/lift")
def suppressions_lift(suppression_id: str, body: LiftIn, principal: Principal = P, db: Session = DB):
    s = get_owned(db, Suppression, suppression_id, principal, "Suppression")
    if s.scope != "paused":
        raise DomainError("not_liftable", "Only a temporary pause (repeated soft bounces) can be lifted. Unsubscribes, "
                                          "objections, hard bounces and complaints are permanent.", 409)
    audit(db, principal.workspace_id, principal.user_id, "suppression.lifted", "suppression", s.id, reason=body.reason,
          details={"email_key": s.email_key, "reason": s.reason})
    db.delete(s)
    db.commit()
    return {"lifted": True}


# --------------------------------------------------------------------------- campaigns
@router.get("/campaigns")
def campaigns_list(principal: Principal = P, db: Session = DB):
    return [campaigns.campaign_out(db, c) for c in db.scalars(
        select(Campaign).where(Campaign.workspace_id == principal.workspace_id).order_by(Campaign.created_at.desc())).all()]


@router.get("/campaigns/candidates")
def campaigns_candidates(principal: Principal = P, db: Session = DB):
    """Unscheduled first-contact and follow-up drafts the operator may put in a campaign."""
    ws = principal.workspace_id
    taken = select(SendIntent.draft_id).where(SendIntent.workspace_id == ws, SendIntent.state != "canceled")
    in_campaign = {d for c in db.scalars(select(Campaign).where(Campaign.workspace_id == ws,
                                                                Campaign.status == "draft")).all() for d in c.draft_ids}
    out = []
    for d in db.scalars(select(Draft).where(Draft.workspace_id == ws, Draft.step != "reply", Draft.id.notin_(taken))
                        .order_by(Draft.created_at.desc()).limit(300)).all():
        c = db.get(Contact, d.contact_id)
        o = db.get(Opportunity, d.opportunity_id)
        co = db.get(Company, o.company_id) if o else None
        out.append({"draft_id": str(d.id), "opportunity_id": str(d.opportunity_id), "step": d.step,
                    "recipient": c.email if c else None, "company": co.legal_name if co else None,
                    "in_draft_campaign": str(d.id) in in_campaign, "created_at": iso(d.created_at)})
    return out


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    daily_cap: int = Field(default=5, ge=1, le=1000)
    draft_ids: list[str] = []
    note: str | None = None


@router.post("/campaigns")
def campaigns_create(body: CampaignIn, principal: Principal = P, db: Session = DB):
    c = campaigns.create(db, principal.workspace_id, principal.user_id, body.model_dump())
    db.commit()
    return campaigns.campaign_out(db, c)


@router.get("/campaigns/{campaign_id}")
def campaigns_get(campaign_id: str, principal: Principal = P, db: Session = DB):
    c = get_owned(db, Campaign, campaign_id, principal, "Campaign")
    return campaigns.campaign_out(db, c, campaigns.check(db, principal, c))


class CampaignPatch(BaseModel):
    version: int
    name: str | None = None
    daily_cap: int | None = Field(default=None, ge=1, le=1000)
    draft_ids: list[str] | None = None


@router.patch("/campaigns/{campaign_id}")
def campaigns_patch(campaign_id: str, body: CampaignPatch, principal: Principal = P, db: Session = DB):
    c = get_owned(db, Campaign, campaign_id, principal, "Campaign")
    c = campaigns.update(db, principal.workspace_id, principal.user_id, c.id, body.model_dump(exclude_unset=True))
    db.commit()
    return campaigns.campaign_out(db, c, campaigns.check(db, principal, c))


@router.post("/campaigns/{campaign_id}/approve")
def campaigns_approve(campaign_id: str, idempotency_key: str | None = Header(None), principal: Principal = P,
                      db: Session = DB):
    c = get_owned(db, Campaign, campaign_id, principal, "Campaign")

    def run():
        out = campaigns.approve(db, principal, c.id)
        db.flush()
        return campaigns.campaign_out(db, out)

    return idempotent(db, principal, "campaign_approve", idempotency_key, {"campaign": campaign_id}, run)


@router.post("/campaigns/{campaign_id}/{action}")
def campaigns_action(campaign_id: str, action: str, body: ReasonIn, principal: Principal = P, db: Session = DB):
    c = get_owned(db, Campaign, campaign_id, principal, "Campaign")
    c = campaigns.set_status(db, principal, c.id, action, body.reason)
    db.commit()
    return campaigns.campaign_out(db, c)


# --------------------------------------------------------------------------- development fixtures (local sink only)
class DevMailIn(BaseModel):
    kind: str  # reply|auto_reply|unsubscribe_reply|hard_bounce|soft_bounce|policy_bounce|complaint|unmatched_bounce
    intent_id: str | None = None
    body: str | None = Field(default=None, max_length=20_000)


@router.post("/dev/mail-fixture")
def dev_mail_fixture(body: DevMailIn, principal: Principal = P, db: Session = DB):
    """Deliver a fixture reply, DSN or feedback report through the local sink to the sender mailbox, which the IMAP
    fixture then serves to the normal read-only synchronization. Never available in production."""
    if get_settings().is_production:
        raise DomainError("not_available", "Fixture mail is disabled in production.", 404)
    sender = _sender(db, principal)
    if not sender.from_email:
        raise DomainError("no_sender", "Set the sender address first.", 422)
    original_mid, recipient = None, "nobody@fixture.invalid"
    if body.intent_id:
        i = get_owned(db, SendIntent, body.intent_id, principal, "Outbox message")
        original_mid = db.scalar(select(SendAttempt.message_id_header).where(SendAttempt.intent_id == i.id)
                                 .order_by(SendAttempt.created_at.desc())) or i.message_id_header
        recipient = db.get(Contact, i.contact_id).email
    elif body.kind != "unmatched_bounce":
        raise DomainError("intent_required", "Choose the sent message this fixture responds to.", 422)
    to = sender.from_email
    k = body.kind
    if k in ("reply", "auto_reply", "unsubscribe_reply"):
        text_body = body.body or {"reply": "Thanks, this sounds interesting. Can you tell me more?",
                                  "auto_reply": "I am out of the office until Monday.",
                                  "unsubscribe_reply": "Please remove me from your list."}[k]
        mime = mailops.fixture_reply(to, recipient, ("Automatic reply: " if k == "auto_reply" else "Re: ") + "your message",
                                     text_body, original_mid, auto_submitted="auto-replied" if k == "auto_reply" else None)
        env_from = "" if k == "auto_reply" else recipient
    elif k in ("hard_bounce", "soft_bounce", "policy_bounce", "unmatched_bounce"):
        status = {"hard_bounce": "5.1.1", "soft_bounce": "4.2.0", "policy_bounce": "5.7.26", "unmatched_bounce": "5.1.1"}[k]
        mid = original_mid if k != "unmatched_bounce" else "<not-ours@fixture.invalid>"
        diag = "smtp; 550 5.7.26 unauthenticated mail is prohibited" if k == "policy_bounce" else None
        mime = mailops.fixture_dsn(to, recipient, status, mid, action="delayed" if k == "soft_bounce" else "failed",
                                   diagnostic=diag)
        env_from = ""
    elif k == "complaint":
        mime = mailops.fixture_arf(to, recipient, original_mid)
        env_from = ""
    else:
        raise DomainError("invalid_kind", "Unknown fixture kind.", 422)
    db.commit()
    mailops.submit_fixture(mime, env_from, to)
    return {"delivered_to": to, "kind": k, "note": "Delivered to the local sink. Run 'Sync now' or wait for the worker."}


# =========================================================================== Phase 4: delivery operations and learning
def _backup_diag(db: Session) -> dict[str, Any]:
    from .models import BackupRun

    def last(kind, status=None):
        q = select(BackupRun).where(BackupRun.kind == kind)
        if status:
            q = q.where(BackupRun.status == status)
        return db.scalar(q.order_by(BackupRun.created_at.desc()).limit(1))

    now = utcnow()
    b, r, rf = last("backup", "ok"), last("restore_check", "ok"), last("restore_check")

    def age(x):
        return None if x is None else round((now - x.created_at).total_seconds() / 3600, 1)

    warnings = []
    if b is None:
        warnings.append("No backup recorded. Run: docker compose run --rm backup backup")
    elif age(b) > 24 * 7:
        warnings.append(f"Last backup is {age(b) / 24:.0f} days old.")
    if r is None:
        warnings.append("No successful restore check. Run: docker compose run --rm backup verify <file.dump>")
    elif b is not None and r.created_at < b.created_at:
        warnings.append("The latest backup has not been restore-checked yet.")
    if rf is not None and rf.status == "failed":
        warnings.append(f"The latest restore check failed: {rf.details}")
    return {"last_backup": {"file": b.filename, "at": iso(b.created_at), "age_hours": age(b), "size_bytes": b.size_bytes,
                            "sha256": b.sha256} if b else None,
            "last_restore_check": {"file": r.filename, "at": iso(r.created_at), "age_hours": age(r), "details": r.details} if r else None,
            "warnings": warnings}


class ReasonIn(BaseModel):
    reason: str | None = None


@router.post("/payments/{payment_id}/reverse")
def payments_reverse(payment_id: str, body: ReasonIn, principal: Principal = P, db: Session = DB):
    pe = get_owned(db, PaymentEntry, payment_id, principal, "Payment")
    commerce.reverse_payment(db, principal.workspace_id, principal.user_id, pe, body.reason)
    db.commit()
    return payment_out(db, pe)


@router.post("/invoices/{invoice_id}/void")
def invoices_void(invoice_id: str, body: ReasonIn, principal: Principal = P, db: Session = DB):
    inv = get_owned(db, Invoice, invoice_id, principal, "Invoice")
    commerce.void_invoice(db, principal.workspace_id, principal.user_id, inv, body.reason)
    db.commit()
    return invoice_out(db, inv)


@router.get("/invoices")
def invoices_list(principal: Principal = P, db: Session = DB):
    rows = db.scalars(select(Invoice).where(Invoice.workspace_id == principal.workspace_id)
                      .order_by(Invoice.created_at.desc()).limit(300)).all()
    return [invoice_out(db, i) for i in rows]


@router.get("/reconciliation")
def reconciliation_get(principal: Principal = P, db: Session = DB):
    return commerce.reconciliation(db, principal.workspace_id)


# --- change requests
class ChangeRequestIn(BaseModel):
    title: str = Field(max_length=300)
    description: str = Field(max_length=10000)
    est_hours: str | None = "0"
    price: str


class DecisionIn(BaseModel):
    version: int | None = None
    method: str | None = None
    evidence: str | None = None


@router.post("/projects/{project_id}/change-requests")
def change_requests_create(project_id: str, body: ChangeRequestIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    cr = delivery.create_change_request(db, principal.workspace_id, principal.user_id, p, body.model_dump())
    db.commit()
    return {"id": str(cr.id), "number": cr.number}


@router.post("/change-requests/{cr_id}/{action}")
def change_requests_decide(cr_id: str, action: str, body: DecisionIn, principal: Principal = P, db: Session = DB):
    from .models import ChangeRequest

    cr = get_owned(db, ChangeRequest, cr_id, principal, "Change request")
    delivery.decide_change_request(db, principal.workspace_id, principal.user_id, cr, action, body.model_dump())
    db.commit()
    return {"ok": True, "status": cr.status}


# --- content intake
class ContentIn(BaseModel):
    label: str = Field(max_length=300)
    kind: str = "other"
    required: bool = True
    due_on: date | None = None


class ContentPatch(BaseModel):
    version: int | None = None
    status: str | None = None
    use_basis: str | None = None
    use_basis_note: str | None = None
    note: str | None = None


@router.post("/projects/{project_id}/content")
def content_create(project_id: str, body: ContentIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    data = body.model_dump()
    data["due_on"] = iso(body.due_on)
    item = delivery.add_content_item(db, principal.workspace_id, principal.user_id, p, data)
    db.commit()
    return {"id": str(item.id)}


@router.patch("/content/{item_id}")
def content_patch(item_id: str, body: ContentPatch, principal: Principal = P, db: Session = DB):
    from .models import ContentItem

    item = get_owned(db, ContentItem, item_id, principal, "Content item")
    delivery.update_content_item(db, principal.workspace_id, principal.user_id, item, body.model_dump(exclude_unset=True))
    db.commit()
    return {"ok": True, "status": item.status}


# --- revisions, acceptance, handover, tasks
class RevisionIn(BaseModel):
    summary: str = Field(max_length=10000)
    change_request_id: str | None = None
    overage_reason: str | None = None


@router.post("/projects/{project_id}/revisions")
def revisions_create(project_id: str, body: RevisionIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    r = delivery.add_revision_round(db, principal.workspace_id, principal.user_id, p, body.model_dump())
    db.commit()
    return {"id": str(r.id), "round_no": r.round_no, "within_allowance": r.within_allowance}


@router.post("/revisions/{round_id}/done")
def revisions_done(round_id: str, principal: Principal = P, db: Session = DB):
    from .models import RevisionRound

    r = get_owned(db, RevisionRound, round_id, principal, "Revision round")
    delivery.complete_revision_round(db, principal.workspace_id, principal.user_id, r)
    db.commit()
    return {"ok": True}


@router.post("/projects/{project_id}/client-acceptance")
def projects_client_acceptance(project_id: str, body: DecisionIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    delivery.record_client_acceptance(db, principal.workspace_id, principal.user_id, p, body.model_dump())
    db.commit()
    return {"ok": True}


class HandoverIn(BaseModel):
    version: int | None = None
    domain_owner: str | None = None
    hosting_owner: str | None = None
    access_confirmed: bool | None = None
    backup_location: str | None = None
    guide_delivered: bool | None = None
    care_decision: str | None = None
    notes: str | None = None


@router.put("/projects/{project_id}/handover")
def handover_put(project_id: str, body: HandoverIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    h = delivery.update_handover(db, principal.workspace_id, principal.user_id, p, body.model_dump(exclude_unset=True))
    db.commit()
    return {"ok": True, "version": h.version}


@router.post("/projects/{project_id}/handover/complete")
def handover_complete(project_id: str, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    delivery.complete_handover(db, principal.workspace_id, principal.user_id, p)
    db.commit()
    return {"ok": True}


class TaskIn(BaseModel):
    title: str = Field(max_length=500)
    due_on: date | None = None


@router.post("/projects/{project_id}/tasks")
def projects_task_create(project_id: str, body: TaskIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    t = delivery.create_task(db, principal.workspace_id, principal.user_id, p, {"title": body.title, "due_on": iso(body.due_on)})
    db.commit()
    return {"id": str(t.id)}


# --- care plans
class CarePlanIn(BaseModel):
    version: int | None = None
    duties: str | None = None
    response_expectation: str | None = None
    included_minutes: int | None = None
    exclusions: str | None = None
    cadence: str | None = None
    price: str | None = None
    currency: str | None = None
    starts_on: date | None = None
    renewal_terms: str | None = None
    cancellation_terms: str | None = None
    subscriptions_owner: str | None = None


def _care_payload(body: CarePlanIn) -> dict[str, Any]:
    data = body.model_dump(exclude_unset=True)
    if body.starts_on:
        data["starts_on"] = body.starts_on.isoformat()
    return data


@router.post("/projects/{project_id}/care-plans")
def care_create(project_id: str, body: CarePlanIn, principal: Principal = P, db: Session = DB):
    p = get_owned(db, Project, project_id, principal, "Project")
    plan = care.create_plan(db, principal.workspace_id, principal.user_id, p, _care_payload(body))
    db.commit()
    return care.plan_out(db, plan)


@router.patch("/care-plans/{plan_id}")
def care_patch(plan_id: str, body: CarePlanIn, principal: Principal = P, db: Session = DB):
    plan = care.get_plan(db, principal.workspace_id, plan_id)
    care.update_plan(db, principal.workspace_id, principal.user_id, plan, _care_payload(body))
    db.commit()
    return care.plan_out(db, plan)


class OverageIn(BaseModel):
    period_start: date
    decision: str
    reason: str
    amount: str | None = None


@router.post("/care-plans/{plan_id}/overage")
def care_overage(plan_id: str, body: OverageIn, principal: Principal = P, db: Session = DB):
    plan = care.get_plan(db, principal.workspace_id, plan_id)
    data = body.model_dump()
    data["period_start"] = body.period_start.isoformat()
    care.decide_overage(db, principal.workspace_id, principal.user_id, plan, data)
    db.commit()
    return care.plan_out(db, plan)


class CareActionIn(BaseModel):
    agreement_evidence: str | None = None
    reason: str | None = None
    ends_on: date | None = None


@router.post("/care-plans/{plan_id}/{action}")
def care_action(plan_id: str, action: str, body: CareActionIn, principal: Principal = P, db: Session = DB):
    plan = care.get_plan(db, principal.workspace_id, plan_id)
    if action == "generate":
        n = care.generate_due(db, principal.workspace_id)
        db.commit()
        return {"created_periods": n}
    data = body.model_dump()
    data["ends_on"] = iso(body.ends_on)
    care.transition(db, principal.workspace_id, principal.user_id, plan, action, data)
    if plan.status == "active":
        care.generate_due(db, principal.workspace_id)
    db.commit()
    return care.plan_out(db, plan)


# --- timer
class TimerIn(BaseModel):
    project_id: str | None = None
    opportunity_id: str | None = None
    category: str | None = None
    note: str | None = None


@router.get("/timer")
def timer_get(principal: Principal = P, db: Session = DB):
    from .models import WorkTimer

    return {"timer": delivery.timer_out(db.scalar(select(WorkTimer).where(WorkTimer.user_id == principal.user_id)))}


@router.post("/timer/{action}")
def timer_post(action: str, body: TimerIn, principal: Principal = P, db: Session = DB):
    t, te = delivery.timer_action(db, principal.workspace_id, principal.user_id, action, body.model_dump())
    db.commit()
    return {"timer": delivery.timer_out(t), "time_entry": {"id": str(te.id), "minutes": te.minutes} if te else None}


# --- reports
@router.get("/reports/cohorts")
def report_cohorts(by: str = Query("channel"), fixtures: bool = Query(True), principal: Principal = P, db: Session = DB):
    return reports.cohorts(db, principal.workspace_id, by, include_fixtures=fixtures)


# --- exports
class ExportIn(BaseModel):
    kind: str


@router.post("/exports")
def exports_create(body: ExportIn, principal: Principal = P, db: Session = DB):
    job = exports.request_export(db, principal.workspace_id, principal.user_id, body.kind)
    db.commit()
    return exports.job_out(job)


@router.get("/exports")
def exports_list(principal: Principal = P, db: Session = DB):
    rows = db.scalars(select(exports.ExportJob).where(exports.ExportJob.workspace_id == principal.workspace_id)
                      .order_by(exports.ExportJob.created_at.desc()).limit(50)).all()
    return [exports.job_out(j) for j in rows]


@router.get("/jobs/{job_id}")
def jobs_get(job_id: str, principal: Principal = P, db: Session = DB):
    return exports.job_out(get_owned(db, exports.ExportJob, job_id, principal, "Export"))


@router.get("/exports/{job_id}/download")
def exports_download(job_id: str, principal: Principal = P, db: Session = DB):
    j = get_owned(db, exports.ExportJob, job_id, principal, "Export")
    if j.status != "done" or j.content is None:
        raise DomainError("export_not_ready", "This export is not available (still running, failed or expired).", 409)
    audit(db, principal.workspace_id, principal.user_id, "export.downloaded", "export_job", j.id)
    db.commit()
    return Response(content=j.content, media_type=j.content_type,
                    headers={"Content-Disposition": f'attachment; filename="{j.filename}"', "Cache-Control": "no-store",
                             "X-Content-SHA256": j.sha256 or ""})


# --- retention and erasure
def _retention_out(db: Session, ws) -> dict[str, Any]:
    from .models import RetentionRun

    pol = retention.policies(db, ws)
    runs = db.scalars(select(RetentionRun).where(RetentionRun.workspace_id == ws).order_by(RetentionRun.created_at.desc()).limit(10)).all()
    return {"policies": [{"data_class": p.data_class, **{k: v for k, v in retention.CLASSES[p.data_class].items()
                                                          if k in ("label", "effect")},
                          "keep_days": p.keep_days, "basis": p.basis, "version": p.version} for p in pol],
            "preview": retention.preview(db, ws), "never": retention.NEVER,
            "runs": [{"id": str(r.id), "at": iso(r.created_at), "trigger": r.trigger, "counts": r.counts} for r in runs]}


@router.get("/retention")
def retention_get(principal: Principal = P, db: Session = DB):
    out = _retention_out(db, principal.workspace_id)
    db.commit()
    return out


class RetentionPolicyIn(BaseModel):
    version: int | None = None
    keep_days: int | None = None
    basis: str | None = None


@router.put("/retention/{data_class}")
def retention_put(data_class: str, body: RetentionPolicyIn, principal: Principal = P, db: Session = DB):
    retention.set_policy(db, principal.workspace_id, principal.user_id, data_class, body.model_dump())
    db.commit()
    return _retention_out(db, principal.workspace_id)


@router.post("/retention/run")
def retention_run(principal: Principal = P, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), db: Session = DB):
    def go():
        run = retention.execute(db, principal.workspace_id, principal.user_id, "manual")
        return {"id": str(run.id), "counts": run.counts}

    return idempotent(db, principal, "retention.run", idempotency_key, {}, go)


class EraseIn(BaseModel):
    reason: str = Field(max_length=2000)
    suppress: bool = True


@router.post("/opportunities/{opp_id}/erase")
def opportunities_erase(opp_id: str, body: EraseIn, principal: Principal = P, db: Session = DB):
    opp = get_owned(db, Opportunity, opp_id, principal, "Prospect")
    if not body.reason.strip():
        raise DomainError("reason_required", "Record why this prospect is erased (request, retention...).", 422)
    counts = retention.erase_prospect(db, principal.workspace_id, principal.user_id, opp, body.reason.strip(), body.suppress)
    db.commit()
    return counts
