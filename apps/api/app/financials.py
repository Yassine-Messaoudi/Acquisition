"""Reported turnover (Section 10, A). Only what a source explicitly reports, with its entity, period and perimeter.

- Reposts of one filing share an origin and count as one independent source.
- Two independent, compatible observations with different values are both marked `conflicting`; never averaged.
- A figure derived by arithmetic (e.g. a group total divided by branches) is not reported turnover.
- An old period is still that period's value; staleness is a current-use warning only.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import utcnow
from .models import Company, Evidence, Location, TurnoverObservation
from .shared import DomainError, audit, check_currency, dec, money_str

REPORTED_KINDS = ("public_filing", "authorized_owner_statement", "business_published_fact")
PERIMETERS = ("legal_entity", "consolidated_group", "establishment", "service_line")
TAX_BASES = ("excluding_vat", "including_vat", "mixed", "unknown")
ASSESSMENTS = ("reported_not_audited", "audited_filing", "owner_reported")
STALE_AFTER_DAYS = 548  # ~18 months after period end: flag for current use, never rewrite
ORIGIN_NS = uuid.UUID("6f4c2a8e-1d2b-4c5e-9a7f-3b8d0e1f2a3c")


def origin_for(ws, reference: str | None) -> uuid.UUID | None:
    if not reference or not reference.strip():
        return None
    norm = re.sub(r"\s+", " ", reference.strip().lower())
    return uuid.uuid5(ORIGIN_NS, f"{ws}:{norm}")


def record(db: Session, ws, actor, comp: Company, body: dict[str, Any]) -> TurnoverObservation:
    kind = body.get("evidence_kind")
    if kind not in REPORTED_KINDS:
        raise DomainError("not_reported_turnover",
                          "Only a filing, an authorized owner statement or a company-published figure is reported turnover. "
                          "Assumptions and benchmarks belong in a planning scenario.", 422)
    if (body.get("derivation") or "").strip():
        raise DomainError("derived_value",
                          "A value calculated from another figure (for example a group total divided by its branches) is not "
                          "reported turnover. Record the figure the source states, at its own perimeter.", 422)
    if comp.financial_research_status == "confidential" and kind == "public_filing":
        raise DomainError("accounts_confidential",
                          "This company's accounts are marked confidential. Do not extract or reconstruct them from other "
                          "documents; only an authorized owner statement can be recorded.", 409)
    perimeter = body.get("perimeter")
    if perimeter not in PERIMETERS:
        raise DomainError("invalid_perimeter", "Unknown perimeter.", 422)
    tax_basis = body.get("tax_basis")
    if tax_basis not in TAX_BASES:
        raise DomainError("invalid_tax_basis", "Unknown tax basis.", 422)
    assessment = body.get("assessment")
    if assessment not in ASSESSMENTS:
        raise DomainError("invalid_assessment", "Unknown assessment.", 422)
    if assessment == "audited_filing" and kind != "public_filing":
        raise DomainError("audit_source_required", "An audited figure needs an identified audited filing.", 422)
    if assessment == "owner_reported" and kind != "authorized_owner_statement":
        raise DomainError("assessment_mismatch", "'Owner reported' needs an authorized owner statement.", 422)
    p_start, p_end = body["period_start"], body["period_end"]
    if isinstance(p_start, str):
        p_start, p_end = date.fromisoformat(p_start), date.fromisoformat(p_end)
    if p_end < p_start:
        raise DomainError("invalid_period", "Period end is before period start.", 422)

    loc_id = None
    if perimeter == "establishment":
        loc = db.scalar(select(Location).where(Location.id == uuid.UUID(str(body.get("location_id"))),
                                               Location.company_id == comp.id)) if body.get("location_id") else None
        if loc is None:
            raise DomainError("location_mismatch", "Choose one of this company's establishments.", 422)
        loc_id = loc.id

    value_kind = body.get("value_kind")
    amt = dec(body.get("amount"), "amount", allow_none=True)
    lo = dec(body.get("lower_amount"), "lower amount", allow_none=True)
    hi = dec(body.get("upper_amount"), "upper amount", allow_none=True)
    if value_kind == "exact" and (amt is None or lo is not None or hi is not None):
        raise DomainError("invalid_shape", "An exact figure needs an amount and no range.", 422)
    if value_kind == "reported_range" and (amt is not None or lo is None or hi is None or lo > hi):
        raise DomainError("invalid_shape", "A reported range needs ordered lower and upper bounds and no amount.", 422)
    if value_kind not in ("exact", "reported_range"):
        raise DomainError("invalid_shape", "Choose an exact figure or a reported range. A one-sided statement such as "
                                           "'below X' stays as evidence text until its bound is explicit.", 422)
    for v in (amt, lo, hi):
        if v is not None and v < 0:
            raise DomainError("invalid_amount", "Turnover cannot be negative.", 422)

    origin_ref = (body.get("origin_reference") or "").strip() or None
    origin = origin_for(ws, origin_ref)
    source_location = (body.get("source_location") or "").strip() or None
    if origin is not None:
        same_origin = db.scalars(select(TurnoverObservation).where(
            TurnoverObservation.company_id == comp.id, TurnoverObservation.origin_id == origin)).all()
        other_perimeters = {t.perimeter for t in same_origin if t.perimeter != perimeter or t.location_id != loc_id}
        if other_perimeters and not source_location:
            raise DomainError("perimeter_from_other_figure",
                              "This source is already recorded for a different perimeter ("
                              + ", ".join(sorted(other_perimeters)).replace("_", " ")
                              + "). Record an establishment or service-line figure only if the source states it, and give the "
                                "exact field or page where it does.", 422)

    ev = Evidence(workspace_id=ws, subject_type="company", subject_id=comp.id, claim_type="reported_turnover",
                  value=body.get("amount") or f"{body.get('lower_amount')}–{body.get('upper_amount')}",
                  unit=check_currency(body.get("currency")),
                  kind="owner_statement" if kind == "authorized_owner_statement" else "fact",
                  source_url=(body.get("source_url") or None), source_location=source_location, observed_at=utcnow(),
                  effective_period=f"{p_start}/{p_end}", reuse_status="unknown", verification_state="unverified",
                  excerpt=(body.get("publisher") or None), origin_id=origin, created_by=actor)
    db.add(ev)
    db.flush()
    t = TurnoverObservation(workspace_id=ws, company_id=comp.id, location_id=loc_id, perimeter=perimeter,
                            period_start=p_start, period_end=p_end, currency=check_currency(body.get("currency")),
                            tax_basis=tax_basis, value_kind=value_kind, amount=amt, lower_amount=lo, upper_amount=hi,
                            evidence_id=ev.id, status="known", assessment=assessment,
                            origin_id=origin or ev.id, origin_reference=origin_ref)
    db.add(t)
    comp.financial_research_status = "found"
    comp.version += 1
    db.flush()
    refresh_conflicts(db, comp.id)
    audit(db, ws, actor, "turnover.recorded", "company", comp.id, details={"perimeter": perimeter, "origin": origin_ref})
    return t


def _compatible_key(t: TurnoverObservation) -> tuple:
    return (t.perimeter, t.location_id, t.currency, t.tax_basis, t.period_start, t.period_end)


def _same_value(a: TurnoverObservation, b: TurnoverObservation) -> bool:
    if a.value_kind == "exact" and b.value_kind == "exact":
        return a.amount == b.amount
    if a.value_kind == "reported_range" and b.value_kind == "reported_range":
        return a.lower_amount == b.lower_amount and a.upper_amount == b.upper_amount
    # exact vs range: consistent when the exact amount lies in the range
    ex, rg = (a, b) if a.value_kind == "exact" else (b, a)
    return rg.lower_amount <= ex.amount <= rg.upper_amount


def refresh_conflicts(db: Session, company_id) -> None:
    rows = db.scalars(select(TurnoverObservation).where(TurnoverObservation.company_id == company_id)).all()
    groups: dict[tuple, list[TurnoverObservation]] = {}
    for t in rows:
        groups.setdefault(_compatible_key(t), []).append(t)
    for members in groups.values():
        conflicting: set = set()
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                if a.origin_id != b.origin_id and not _same_value(a, b):
                    conflicting |= {a.id, b.id}
        for t in members:
            t.status = "conflicting" if t.id in conflicting else "known"


def turnover_out(db: Session, t: TurnoverObservation, locs: dict, all_rows: list[TurnoverObservation]) -> dict[str, Any]:
    scope_label = {
        "legal_entity": "Legal entity (whole company) — not any single location's figure",
        "consolidated_group": "Consolidated group — not a branch figure",
        "establishment": f"Establishment: {locs[t.location_id].trading_name}" if t.location_id in locs else "Establishment",
        "service_line": "Service line only",
    }[t.perimeter]
    ev = db.get(Evidence, t.evidence_id)
    same_key = [r for r in all_rows if _compatible_key(r) == _compatible_key(t)]
    independent = len({r.origin_id for r in same_key})
    reposts = sum(1 for r in all_rows if r.origin_id == t.origin_id) - 1
    days = (t.period_end - t.period_start).days + 1
    warnings: list[str] = []
    if not (365 <= days <= 366):
        warnings.append(f"Partial or non-annual period ({days} days); not annualized.")
    if t.period_end < (utcnow().date() - timedelta(days=STALE_AFTER_DAYS)):
        warnings.append(f"Historical value for {t.period_start.year if t.period_start.year == t.period_end.year else f'{t.period_start}–{t.period_end}'}; "
                        "stale for current use. The reported amount is not changed or inflated.")
    if t.tax_basis in ("unknown", "mixed"):
        warnings.append("Tax basis is " + t.tax_basis + ": not comparable with excluding-VAT figures.")
    if t.status == "conflicting":
        warnings.append("Conflicts with an independent source for the same entity, perimeter and period. Both are shown; "
                        "nothing is averaged.")
    if reposts > 0:
        warnings.append(f"{reposts} other record(s) repeat the same original source; they are not independent confirmations.")
    display = "conflicting" if t.status == "conflicting" else ("stale" if any("stale" in w for w in warnings) else t.status)
    return {"id": str(t.id), "perimeter": t.perimeter, "scope_label": scope_label, "location_id": str(t.location_id) if t.location_id else None,
            "period_start": t.period_start.isoformat(), "period_end": t.period_end.isoformat(), "period_days": days,
            "currency": t.currency, "tax_basis": t.tax_basis, "value_kind": t.value_kind,
            "amount": money_str(t.amount), "lower_amount": money_str(t.lower_amount), "upper_amount": money_str(t.upper_amount),
            "status": t.status, "display_status": display, "assessment": t.assessment, "evidence_id": str(t.evidence_id),
            "origin_reference": t.origin_reference, "independent_sources_for_this_period": independent,
            "source_url": ev.source_url if ev else None, "source_location": ev.source_location if ev else None,
            "publisher": ev.excerpt if ev else None, "evidence_kind": ev.kind if ev else None,
            "verification_state": ev.verification_state if ev else None, "warnings": warnings}
