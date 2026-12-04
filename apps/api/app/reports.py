"""Cohort reporting (Section 8.6).

Every count is per prospect, with its denominator. Contribution comes from verified allocations net of refunds,
withheld fees and actual expenses, each counted once. Hours are all actual acquisition and delivery time allocated to
the cohort, including prospects that never bought. Currencies are never summed.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session

from . import commerce
from .models import (
    EligibilityReview,
    Expense,
    InboundMessage,
    Location,
    Opportunity,
    PaymentAllocation,
    PaymentEntry,
    Invoice,
    Project,
    Proposal,
    QualificationRun,
    SendAttempt,
    SendIntent,
    Thread,
    TimeEntry,
)
from .shared import money_str

ZERO = Decimal("0")
SMALL_SAMPLE = 30
TOO_SMALL = 10
STEPS = [
    ("prospects", "Prospects recorded"), ("researched", "Researched"), ("qualified", "Qualified (scored)"),
    ("eligible", "Contact eligible"), ("attempted", "First message attempted"),
    ("accepted", "Accepted by mail server (not inbox proof)"), ("replied", "Replied"), ("interested", "Interested"),
    ("proposed", "Proposal sent"), ("won", "Proposal accepted"), ("deposit", "Deposit received"),
    ("fully_paid", "Fully paid"), ("completed", "Completed"),
]
DIMENSIONS = {
    "channel": "Acquisition channel", "niche": "Niche (activity)", "market": "Market (country)",
    "month": "First-contact month",
}


def _flags(db: Session, ws) -> dict[uuid.UUID, set[str]]:
    opps = db.scalars(select(Opportunity).where(Opportunity.workspace_id == ws)).all()
    flags: dict[uuid.UUID, set[str]] = {o.id: {"prospects"} for o in opps}
    for o in opps:
        if o.research_state in ("sufficient", "needs_update"):
            flags[o.id].add("researched")
    for oid in db.scalars(select(QualificationRun.opportunity_id).where(QualificationRun.workspace_id == ws).distinct()):
        flags.get(oid, set()).add("qualified")
    contact_opps: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for o in opps:
        if o.primary_contact_id:
            contact_opps[o.primary_contact_id].add(o.id)
    thread_opp = {}
    for t in db.scalars(select(Thread).where(Thread.workspace_id == ws)).all():
        contact_opps[t.contact_id].add(t.opportunity_id)
        thread_opp[t.id] = t.opportunity_id
    for cid in db.scalars(select(EligibilityReview.contact_id).where(EligibilityReview.workspace_id == ws,
                                                                    EligibilityReview.decision == "eligible").distinct()):
        for oid in contact_opps.get(cid, ()):
            flags[oid].add("eligible")
    for tid in db.scalars(select(SendIntent.thread_id).join(SendAttempt, SendAttempt.intent_id == SendIntent.id).where(
            SendIntent.workspace_id == ws, SendIntent.step == "initial").distinct()):
        if tid in thread_opp:
            flags[thread_opp[tid]].add("attempted")
    for tid in db.scalars(select(SendIntent.thread_id).where(SendIntent.workspace_id == ws, SendIntent.step == "initial",
                                                             SendIntent.state == "accepted_by_transport").distinct()):
        if tid in thread_opp:
            flags[thread_opp[tid]].add("accepted")
    for tid, cls in db.execute(select(InboundMessage.thread_id, InboundMessage.classification).where(
            InboundMessage.workspace_id == ws, InboundMessage.thread_id.is_not(None))).all():
        oid = thread_opp.get(tid)
        if oid and cls in ("human_reply", "interested", "declined", "opt_out"):
            flags[oid].add("replied")
        if oid and cls == "interested":
            flags[oid].add("interested")
    for oid, status in db.execute(select(Proposal.opportunity_id, Proposal.status).where(Proposal.workspace_id == ws)).all():
        if status not in ("draft",):
            flags[oid].add("proposed")
        if status == "accepted":
            flags[oid].add("won")
    for p in db.scalars(select(Project).where(Project.workspace_id == ws)).all():
        ds = commerce.deposit_status(db, p)
        if p.deposit_required > 0 and ds["settled"] >= p.deposit_required:
            flags[p.opportunity_id].add("deposit")
        if commerce.project_financials(db, p)["outstanding_total"] <= 0:
            flags[p.opportunity_id].add("fully_paid")
        if p.status == "completed":
            flags[p.opportunity_id].add("completed")
    return flags


def _key(dim: str, o: Opportunity, loc: Location | None) -> str:
    if dim == "channel":
        return o.acquisition_channel or "unknown"
    if dim == "niche":
        return (loc.activity if loc and loc.activity else "unknown").strip().lower()
    if dim == "market":
        return loc.country if loc else "unknown"
    if dim == "month":
        return o.first_contact_at.strftime("%Y-%m") if o.first_contact_at else "not contacted"
    raise ValueError(dim)


def cohorts(db: Session, ws, dim: str, include_fixtures: bool = True) -> dict[str, Any]:
    if dim not in DIMENSIONS:
        from .shared import DomainError

        raise DomainError("invalid_dimension", f"Group by one of: {', '.join(DIMENSIONS)}.", 422)
    flags = _flags(db, ws)
    opps = db.scalars(select(Opportunity).where(Opportunity.workspace_id == ws)).all()
    if not include_fixtures:
        opps = [o for o in opps if not o.is_fixture]
    locs = {l.id: l for l in db.scalars(select(Location).where(Location.workspace_id == ws)).all()}
    groups: dict[str, list[Opportunity]] = defaultdict(list)
    for o in opps:
        groups[_key(dim, o, locs.get(o.location_id))].append(o)
    projects = db.scalars(select(Project).where(Project.workspace_id == ws)).all()
    by_opp_projects: dict[uuid.UUID, list[Project]] = defaultdict(list)
    for p in projects:
        by_opp_projects[p.opportunity_id].append(p)

    rows = []
    for key, members in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        ids = [o.id for o in members]
        proj = [p for o in members for p in by_opp_projects.get(o.id, [])]
        proj_ids = [p.id for p in proj]
        n = len(members)
        counts = {k: sum(1 for o in members if k in flags.get(o.id, ())) for k, _ in STEPS}
        money = _cohort_money(db, ws, ids, proj_ids)
        minutes = sum(t.minutes for t in db.scalars(select(TimeEntry).where(
            TimeEntry.workspace_id == ws,
            or_(TimeEntry.opportunity_id.in_(ids), TimeEntry.project_id.in_(proj_ids) if proj_ids else false()))).all())
        hours = Decimal(minutes) / 60
        currencies = {}
        for cur, v in money.items():
            contribution = v["net_sale"] - v["fees"] - v["expenses"]
            currencies[cur] = {"net_sale_collected": money_str(v["net_sale"]), "fees_withheld": money_str(v["fees"]),
                               "expenses": money_str(v["expenses"]), "contribution": money_str(contribution),
                               "per_actual_hour": money_str(contribution / hours) if hours > 0 else None}
        warnings = []
        if minutes == 0:
            warnings.append("No time logged: hourly contribution unknown.")
        if proj and not any(v["expenses"] for v in money.values()):
            warnings.append("No expenses recorded for this cohort; contribution may be overstated.")
        rows.append({
            "key": key, "denominator": n, "fixtures": sum(1 for o in members if o.is_fixture),
            "sample": "too_small" if n < TOO_SMALL else "small" if n < SMALL_SAMPLE else "ok",
            "counts": counts, "hours": str(hours.quantize(Decimal("0.01"))), "currencies": currencies, "warnings": warnings,
        })
    return {"dimension": dim, "dimension_label": DIMENSIONS[dim], "steps": [{"key": k, "label": l} for k, l in STEPS],
            "rows": rows, "thresholds": {"too_small": TOO_SMALL, "small": SMALL_SAMPLE},
            "basis": "Counts are prospects reaching each step; the denominator is the cohort size. Under "
                     f"{TOO_SMALL} prospects no rate is shown; under {SMALL_SAMPLE}, rates are indicative only. Contribution is "
                     "before fixed overhead, income tax and owner compensation; hours include acquisition time on prospects "
                     "that did not buy, each entry counted once."}


def _cohort_money(db: Session, ws, opp_ids: list, proj_ids: list) -> dict[str, dict[str, Decimal]]:
    out: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    if proj_ids:
        for pe, alloc in db.execute(
            select(PaymentEntry, PaymentAllocation).join(PaymentAllocation, PaymentAllocation.payment_entry_id == PaymentEntry.id)
            .join(Invoice, Invoice.id == PaymentAllocation.invoice_id)
            .where(Invoice.project_id.in_(proj_ids), PaymentEntry.status == "verified")
        ).all():
            out[pe.currency]["net_sale"] += (1 if pe.entry_type == "receipt" else -1) * alloc.net_sale_amount
        for pe in db.scalars(select(PaymentEntry).where(PaymentEntry.project_id.in_(proj_ids), PaymentEntry.status == "verified")).all():
            out[pe.currency]["fees"] += pe.fee_amount
    if opp_ids:
        for ex in db.scalars(select(Expense).where(Expense.workspace_id == ws, or_(
                Expense.opportunity_id.in_(opp_ids), Expense.project_id.in_(proj_ids) if proj_ids else false()))).all():
            out[ex.currency]["expenses"] += ex.amount
    return out
