"""Background exports with provenance (Section 12.10).

* full_json: the workspace's essential records for moving systems, including source policies, evidence provenance and
  every suppression, so contact restrictions survive a migration. Secrets are never exported: password hashes,
  sessions, encrypted mail credentials, unsubscribe token hashes and idempotency receipts are left out.
* prospects_csv: one row per prospect with its source and export permission. Rows whose source forbids export are
  withheld and counted.
* suppressions_csv, ledger_csv: flat files for review elsewhere.

CSV cells are neutralized against spreadsheet formula execution.
"""
from __future__ import annotations

import csv
import io
import json
import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .db import SessionLocal, utcnow
from .models import (
    Campaign, CareOverageDecision, CarePlan, ChangeRequest, Company, Contact, ContactPermission, ContentItem,
    DeliveryEvent, EligibilityReview, Evidence, Expense, ExportJob, Handover, ImportBatch, Invoice, Location,
    MarketRulePack, MessageApproval, MessageVersion, Opportunity, PaymentAllocation, PaymentEntry, PaymentReadiness,
    PriceBook, PriceBookItem, PriceBookVersion, Project, Proposal, QualificationRun, QuoteItem, QuoteVersion,
    RetentionPolicy, RevenueScenario, RevisionRound, SenderBusiness, SendIntent, SourcePolicy, Suppression, Task, Thread,
    WebsiteCheck,
    ContactLog,
    TimeEntry, TurnoverObservation,
)
from .shared import DomainError, audit, sha256_hex

KINDS = {"full_json": "application/json", "prospects_csv": "text/csv", "suppressions_csv": "text/csv",
         "ledger_csv": "text/csv"}
MAX_BYTES = 50 * 1024 * 1024
LEASE = timedelta(minutes=10)
MAX_ATTEMPTS = 3
EXPORT_FORMAT = "caw-export/1"

# Workspace-owned tables in the full bundle. Inbound message bodies and send attempts are operational detail and stay out.
WS_TABLES = [
    SenderBusiness, PaymentReadiness, MarketRulePack, SourcePolicy, ImportBatch, Company, Location, Contact, Evidence,
    TurnoverObservation, RevenueScenario, Opportunity, QualificationRun, ContactPermission, EligibilityReview, Suppression,
    Thread, MessageVersion, SendIntent, DeliveryEvent, Campaign, PriceBook, PriceBookVersion, QuoteVersion,
    Proposal, Project, Invoice, PaymentEntry, Task, TimeEntry, Expense, ChangeRequest, ContentItem, RevisionRound, Handover,
    CarePlan, CareOverageDecision, RetentionPolicy, WebsiteCheck, ContactLog,
]
# Child tables without workspace_id, exported through their parent.
CHILD_TABLES = [(PriceBookItem, "version_id", PriceBookVersion), (QuoteItem, "quote_version_id", QuoteVersion),
                (PaymentAllocation, "payment_entry_id", PaymentEntry), (MessageApproval, "message_version_id", MessageVersion)]
NEVER_EXPORT = {"password_hash", "smtp_password_enc", "imap_password_enc", "token_hash"}
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def safe_cell(v: Any) -> str:
    """Neutralize spreadsheet formulas: a text cell starting with = + - @ or a control character gets a leading quote."""
    if v is None:
        return ""
    s = v.isoformat() if isinstance(v, (date, datetime)) else str(v)
    if s and s[0] in "=+-@\t\r" and not _NUMBER.match(s):
        return "'" + s
    return s


def _jsonable(v: Any) -> Any:
    if isinstance(v, (uuid.UUID, Decimal)):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, bytes):
        return None
    return v


def _rows(db: Session, model, where) -> list[dict[str, Any]]:
    cols = [c for c in model.__table__.columns if c.name not in NEVER_EXPORT]
    return [{c.name: _jsonable(getattr(o, c.key)) for c in cols}
            for o in db.scalars(select(model).where(where).order_by(model.created_at)).all()]


def build_full_json(db: Session, ws) -> tuple[bytes, dict[str, int]]:
    tables: dict[str, list] = {}
    for m in WS_TABLES:
        tables[m.__tablename__] = _rows(db, m, m.workspace_id == ws)
    for child, fk, parent in CHILD_TABLES:
        ids = select(parent.id).where(parent.workspace_id == ws)
        tables[child.__tablename__] = _rows(db, child, getattr(child, fk).in_(ids))
    revision = db.execute(text("select version_num from alembic_version")).scalar()
    doc = {
        "format": EXPORT_FORMAT, "generated_at": utcnow().isoformat(), "schema_revision": revision,
        "workspace_id": str(ws),
        "notes": ["Amounts are decimal strings; null means unknown, never zero.",
                  "Suppressions must be imported into any new system before outreach (python -m app.cli import-suppressions).",
                  "Each contact, company and evidence row keeps its source_policy_id; source_policies holds the terms, "
                  "permissions and reviewer.",
                  "Secrets (password hashes, sessions, mail credentials, unsubscribe token hashes) are not exported."],
        "tables": tables,
    }
    return json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"), {k: len(v) for k, v in tables.items()}


def _csv(header: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([safe_cell(v) for v in r])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so spreadsheet tools read UTF-8


def build_prospects_csv(db: Session, ws) -> tuple[bytes, dict[str, int]]:
    policies = {p.id: p for p in db.scalars(select(SourcePolicy).where(SourcePolicy.workspace_id == ws)).all()}
    suppressed = set(db.scalars(select(Suppression.email_key).where(Suppression.workspace_id == ws)).all())
    rows, withheld = [], 0
    for o in db.scalars(select(Opportunity).where(Opportunity.workspace_id == ws).order_by(Opportunity.created_at)).all():
        co, loc = db.get(Company, o.company_id), db.get(Location, o.location_id)
        ct = db.get(Contact, o.primary_contact_id) if o.primary_contact_id else None
        pol = policies.get(co.source_policy_id) if co.source_policy_id else None
        perm = pol.perm_export if pol else "unknown"
        if perm == "no":
            withheld += 1
            continue
        n_ev = db.scalar(select(func.count()).select_from(Evidence).where(
            Evidence.workspace_id == ws, Evidence.subject_id.in_([co.id, loc.id] + ([ct.id] if ct else [])))) or 0
        rows.append([o.id, co.legal_name, loc.trading_name, loc.locality, loc.country, loc.activity, loc.website_status,
                     o.sales_stage, o.research_state, o.acquisition_channel, ct.email if ct else None,
                     "yes" if ct and ct.email_key in suppressed else "no", pol.name if pol else None, perm,
                     pol.terms_url if pol else None, pol.reviewed_at if pol else None, n_ev,
                     "yes" if o.erased_at else "no", "yes" if o.is_fixture else "no"])
    header = ["prospect_id", "legal_name", "trading_name", "locality", "country", "activity", "website_status", "sales_stage",
              "research_state", "acquisition_channel", "contact_email", "suppressed", "source", "source_export_permission",
              "source_terms_url", "source_reviewed_on", "evidence_records", "erased", "fictional_demo"]
    return _csv(header, rows), {"rows": len(rows), "withheld_by_source_terms": withheld}


def build_suppressions_csv(db: Session, ws) -> tuple[bytes, dict[str, int]]:
    rows = [[s.email_key, s.scope, s.reason, s.source_event, s.created_at] for s in db.scalars(
        select(Suppression).where(Suppression.workspace_id == ws).order_by(Suppression.created_at)).all()]
    return _csv(["email", "scope", "reason", "source_event", "recorded_at"], rows), {"rows": len(rows)}


def build_ledger_csv(db: Session, ws) -> tuple[bytes, dict[str, int]]:
    rows = []
    for pe in db.scalars(select(PaymentEntry).where(PaymentEntry.workspace_id == ws).order_by(PaymentEntry.received_on)).all():
        allocs = db.scalars(select(PaymentAllocation).where(PaymentAllocation.payment_entry_id == pe.id)).all()
        inv_nos = ", ".join(f"{(db.get(Invoice, a.invoice_id).invoice_no or 'draft')}:{a.amount}" for a in allocs)
        rows.append([pe.id, pe.received_on, pe.entry_type, pe.status, pe.currency, pe.gross_amount, pe.fee_amount, pe.net_amount,
                     pe.reference, pe.method, pe.evidence_note, pe.verified_at, pe.reversal_reason, inv_nos])
    header = ["entry_id", "received_on", "type", "status", "currency", "gross", "fee_withheld", "net_received", "reference",
              "method", "evidence", "verified_at", "reversal_reason", "allocations"]
    return _csv(header, rows), {"rows": len(rows)}


BUILDERS = {"full_json": build_full_json, "prospects_csv": build_prospects_csv,
            "suppressions_csv": build_suppressions_csv, "ledger_csv": build_ledger_csv}


def request_export(db: Session, ws, actor, kind: str) -> ExportJob:
    if kind not in KINDS:
        raise DomainError("invalid_export", f"Choose one of: {', '.join(KINDS)}.", 422)
    job = ExportJob(workspace_id=ws, kind=kind, status="queued", requested_by=actor)
    db.add(job)
    db.flush()
    audit(db, ws, actor, "export.requested", "export_job", job.id, details={"kind": kind})
    return job


def run_once() -> bool:
    """Claim one export (SKIP LOCKED), build it outside the claim transaction, store the result."""
    now = utcnow()
    with SessionLocal() as db:
        for stale in db.scalars(select(ExportJob).where(ExportJob.status == "running", ExportJob.lease_until < now)
                                .with_for_update(skip_locked=True)).all():
            stale.status = "queued" if stale.attempts < MAX_ATTEMPTS else "failed"
            stale.error = None if stale.status == "queued" else "Worker stopped repeatedly while building this export."
        job = db.scalar(select(ExportJob).where(ExportJob.status == "queued").order_by(ExportJob.created_at)
                        .limit(1).with_for_update(skip_locked=True))
        if job is None:
            db.commit()
            return False
        job.status, job.attempts, job.started_at, job.lease_until = "running", job.attempts + 1, now, now + LEASE
        db.commit()
        job_id, ws, kind = job.id, job.workspace_id, job.kind
    with SessionLocal() as db:
        try:
            content, counts = BUILDERS[kind](db, ws)
            if len(content) > MAX_BYTES:
                raise DomainError("export_too_large", "The export exceeds 50 MB; use a database backup instead.", 413)
            error = None
        except Exception as e:  # noqa: BLE001 - recorded on the job for the operator
            content, counts, error = None, None, getattr(e, "message", None) or type(e).__name__
        job = db.get(ExportJob, job_id)
        if job.status != "running":
            db.commit()
            return True
        if error:
            job.status, job.error = "failed", error
        else:
            stamp = utcnow().strftime("%Y%m%d-%H%M%S")
            ext = "json" if kind == "full_json" else "csv"
            job.status, job.content, job.sha256, job.size_bytes, job.row_counts = "done", content, sha256_hex(content), len(content), counts
            job.filename, job.content_type = f"caw-{kind.replace('_', '-')}-{stamp}.{ext}", KINDS[kind]
        job.finished_at, job.lease_until = utcnow(), None
        db.commit()
    return True


def job_out(j: ExportJob) -> dict[str, Any]:
    return {"id": str(j.id), "kind": j.kind, "status": j.status, "created_at": j.created_at.isoformat(),
            "finished_at": j.finished_at.isoformat() if j.finished_at else None, "error": j.error, "filename": j.filename,
            "sha256": j.sha256, "size_bytes": j.size_bytes, "row_counts": j.row_counts, "attempts": j.attempts}


def import_suppressions(db: Session, ws, doc: dict[str, Any]) -> dict[str, int]:
    """Bring contact restrictions from an export bundle into this workspace. Never weakens an existing suppression."""
    from .outreach import get_sender
    from .shared import email_key

    if doc.get("format") != EXPORT_FORMAT:
        raise DomainError("bad_bundle", "This is not a caw-export/1 bundle.", 422)
    sender = get_sender(db, ws)
    added = kept = upgraded = 0
    for row in doc.get("tables", {}).get("suppressions", []):
        key = email_key(row.get("email_key"))
        if not key:
            continue
        cur = db.scalar(select(Suppression).where(Suppression.workspace_id == ws, Suppression.sender_business_id == sender.id,
                                                  Suppression.email_key == key))
        if cur is None:
            db.add(Suppression(workspace_id=ws, sender_business_id=sender.id, email_key=key, scope=row.get("scope") or "all_marketing",
                               reason=row.get("reason") or "imported", source_event=f"imported: {row.get('source_event') or ''}"[:2000]))
            added += 1
        elif cur.scope == "paused" and row.get("scope") == "all_marketing":
            cur.scope, cur.reason = "all_marketing", row.get("reason") or cur.reason
            upgraded += 1
        else:
            kept += 1
    db.flush()
    return {"added": added, "upgraded": upgraded, "unchanged": kept}
