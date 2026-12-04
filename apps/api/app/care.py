"""Care plans (Section 8.5): written duties and allowance; periods produce draft invoices and review tasks.

Nothing is charged silently: a period invoice is a draft the operator issues. Support time beyond the included
allowance needs a recorded decision (bill separately, absorb with a reason, or change the scope).
"""
from __future__ import annotations

import calendar
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import SessionLocal, utcnow
from .models import CareOverageDecision, CarePlan, Invoice, Project, Task, TimeEntry
from .shared import DomainError, audit, check_currency, dec, money, money_str

MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}
MAX_BACKFILL = 12
TEXT_FIELDS = ("duties", "response_expectation", "exclusions", "renewal_terms", "cancellation_terms", "subscriptions_owner")


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def periods(plan: CarePlan, until: date) -> list[tuple[date, date]]:
    """Periods that have started on or before `until` (and before the plan ended)."""
    out, start, i = [], plan.starts_on, 0
    step = MONTHS[plan.cadence]
    while start <= until and (plan.ends_on is None or start < plan.ends_on):
        i += 1
        nxt = add_months(plan.starts_on, step * i)
        out.append((start, nxt - timedelta(days=1)))
        start = nxt
    return out


def _apply(plan: CarePlan, payload: dict[str, Any]) -> None:
    for k in TEXT_FIELDS:
        if k in payload:
            setattr(plan, k, (payload[k] or "").strip())
    if "included_minutes" in payload:
        m = int(payload["included_minutes"])
        if m < 0:
            raise DomainError("invalid_minutes", "Included time cannot be negative.", 422)
        plan.included_minutes = m
    if "cadence" in payload:
        if payload["cadence"] not in MONTHS:
            raise DomainError("invalid_cadence", "Use monthly, quarterly or yearly.", 422)
        plan.cadence = payload["cadence"]
    if "price" in payload:
        plan.price = money(dec(payload["price"], "price"))
        if plan.price < 0:
            raise DomainError("negative_amount", "Price cannot be negative.", 422)
    if payload.get("starts_on"):
        plan.starts_on = date.fromisoformat(payload["starts_on"])
    missing = [k for k in TEXT_FIELDS if not (getattr(plan, k, None) or "").strip()]
    if missing:
        raise DomainError("care_terms_missing", "Fill in every term of the care plan: " + ", ".join(m.replace("_", " ") for m in missing) + ".",
                          422, {"missing": missing})


def create_plan(db: Session, ws, actor, project: Project, payload: dict[str, Any]) -> CarePlan:
    if project.status == "cancelled":
        raise DomainError("project_closed", "This project is cancelled.", 409)
    plan = CarePlan(workspace_id=ws, project_id=project.id, status="draft", currency=check_currency(payload.get("currency") or project.currency),
                    cadence="monthly", included_minutes=0, price=Decimal("0"), starts_on=utcnow().date(),
                    is_fixture=project.is_fixture)
    _apply(plan, payload)
    db.add(plan)
    db.flush()
    audit(db, ws, actor, "care_plan.drafted", "care_plan", plan.id)
    return plan


def update_plan(db: Session, ws, actor, plan: CarePlan, payload: dict[str, Any]) -> CarePlan:
    if plan.status != "draft":
        raise DomainError("care_plan_frozen", "An active care plan's terms are fixed. Cancel it and agree a new one.", 409)
    from .delivery import _expect_version

    _expect_version(plan, payload.get("version"), "care plan")
    _apply(plan, payload)  # raises before any commit; the API rolls the session back on error
    plan.version += 1
    audit(db, ws, actor, "care_plan.updated", "care_plan", plan.id, version=plan.version)
    return plan


def transition(db: Session, ws, actor, plan: CarePlan, action: str, payload: dict[str, Any]) -> CarePlan:
    if action == "activate":
        if plan.status != "draft":
            raise DomainError("bad_transition", "Only a draft plan can be activated.", 409)
        evidence = (payload.get("agreement_evidence") or "").strip()
        if not evidence:
            raise DomainError("agreement_required", "Record the client's written agreement to these care terms.", 422)
        if db.scalar(select(CarePlan.id).where(CarePlan.project_id == plan.project_id, CarePlan.status == "active")):
            raise DomainError("care_plan_active", "This project already has an active care plan.", 409)
        plan.status, plan.agreement_evidence, plan.activated_at = "active", evidence, utcnow()
    elif action == "cancel":
        if plan.status == "cancelled":
            raise DomainError("bad_transition", "Already cancelled.", 409)
        reason = (payload.get("reason") or "").strip()
        if not reason:
            raise DomainError("reason_required", "Record why the care plan ends (client notice, terms...).", 422)
        plan.status, plan.cancel_reason = "cancelled", reason
        plan.ends_on = date.fromisoformat(payload["ends_on"]) if payload.get("ends_on") else utcnow().date()
    else:
        raise DomainError("unknown_action", "Use activate or cancel.", 422)
    plan.version += 1
    audit(db, ws, actor, f"care_plan.{plan.status}", "care_plan", plan.id, reason=payload.get("reason"))
    return plan


def used_minutes(db: Session, plan: CarePlan, start: date, end: date) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(TimeEntry.minutes), 0)).where(
        TimeEntry.project_id == plan.project_id, TimeEntry.category == "support",
        TimeEntry.worked_on >= start, TimeEntry.worked_on <= end)) or 0)


def ensure_period(db: Session, plan: CarePlan, start: date, end: date) -> bool:
    """Create the draft invoice and review task for one period. Idempotent through the partial unique index."""
    title_prefix = f"Care {start.isoformat()} → {end.isoformat()}:"
    if db.scalar(select(Invoice.id).where(Invoice.care_plan_id == plan.id, Invoice.kind == "care",
                                          Invoice.period_start == start)) or db.scalar(
            select(Task.id).where(Task.project_id == plan.project_id, Task.kind == "care", Task.title.startswith(title_prefix))):
        return False  # already generated (a voided period invoice is not recreated automatically)
    project = db.get(Project, plan.project_id)
    try:
        with db.begin_nested():
            if plan.price > 0:
                db.add(Invoice(workspace_id=plan.workspace_id, project_id=project.id, proposal_id=project.proposal_id,
                               kind="care", care_plan_id=plan.id, period_start=start, period_end=end, currency=plan.currency,
                               net_amount=plan.price, tax_amount=Decimal("0"), total=plan.price, status="draft",
                               is_fixture=plan.is_fixture))
            db.add(Task(workspace_id=plan.workspace_id, project_id=project.id, kind="care",
                        title=f"Care {start.isoformat()} → {end.isoformat()}: carry out duties, review included time"
                              + (", issue the draft invoice" if plan.price > 0 else ""),
                        due_on=end, is_fixture=plan.is_fixture))
            db.flush()
    except IntegrityError:
        return False  # another worker created it
    return True


def generate_due(db: Session, ws=None, today: date | None = None) -> int:
    today = today or utcnow().date()
    q = select(CarePlan).where(CarePlan.status.in_(("active", "cancelled")))
    if ws is not None:
        q = q.where(CarePlan.workspace_id == ws)
    made = 0
    for plan in db.scalars(q).all():
        if plan.status == "cancelled" and plan.ends_on is None:
            continue
        for start, end in periods(plan, today)[-MAX_BACKFILL:]:
            made += ensure_period(db, plan, start, end)
        for start, end in periods(plan, today):
            over = used_minutes(db, plan, start, end) - plan.included_minutes
            if over > 0 and not db.scalar(select(CareOverageDecision.id).where(
                    CareOverageDecision.care_plan_id == plan.id, CareOverageDecision.period_start == start)):
                title = f"Care time over allowance ({start.isoformat()}): decide how to handle {over} min"
                if not db.scalar(select(Task.id).where(Task.project_id == plan.project_id, Task.title == title)):
                    db.add(Task(workspace_id=plan.workspace_id, project_id=plan.project_id, kind="care", title=title,
                                is_fixture=plan.is_fixture))
    return made


def run_due() -> int:
    with SessionLocal() as db:
        n = generate_due(db)
        db.commit()
        return n


def decide_overage(db: Session, ws, actor, plan: CarePlan, payload: dict[str, Any]) -> CareOverageDecision:
    start = date.fromisoformat(payload["period_start"]) if payload.get("period_start") else None
    match = [p for p in periods(plan, utcnow().date()) if p[0] == start]
    if not match:
        raise DomainError("unknown_period", "Choose one of the plan's started periods.", 422)
    end = match[0][1]
    over = used_minutes(db, plan, start, end) - plan.included_minutes
    if over <= 0:
        raise DomainError("no_overage", "Support time in this period is within the included allowance.", 409)
    decision = payload.get("decision")
    reason = (payload.get("reason") or "").strip()
    if decision not in ("bill_separately", "absorbed", "scope_change") or not reason:
        raise DomainError("decision_required", "Choose bill separately, absorb or scope change, and record the reason or agreement.", 422)
    amount = None
    inv_id = None
    if decision == "bill_separately":
        amount = money(dec(payload.get("amount"), "amount"))
        if amount <= 0:
            raise DomainError("invalid_amount", "The separately agreed charge must be positive.", 422)
        project = db.get(Project, plan.project_id)
        inv = Invoice(workspace_id=ws, project_id=project.id, proposal_id=project.proposal_id, kind="care_extra",
                      care_plan_id=plan.id, period_start=start, period_end=end, currency=plan.currency, net_amount=amount,
                      tax_amount=Decimal("0"), total=amount, status="draft", is_fixture=plan.is_fixture)
        db.add(inv)
        db.flush()
        inv_id = inv.id
    d = CareOverageDecision(workspace_id=ws, care_plan_id=plan.id, period_start=start, over_minutes=over, decision=decision,
                            amount=amount, reason=reason, invoice_id=inv_id, decided_by=actor)
    db.add(d)
    try:
        db.flush()
    except IntegrityError:
        raise DomainError("already_decided", "This period's overage was already decided.", 409)
    for t in db.scalars(select(Task).where(Task.project_id == plan.project_id, Task.kind == "care", Task.status != "done",
                                           Task.title.like(f"Care time over allowance ({start.isoformat()})%"))).all():
        t.status, t.completed_at = "done", utcnow()
    audit(db, ws, actor, "care_plan.overage_decided", "care_plan", plan.id, reason=reason,
          details={"period_start": start.isoformat(), "over_minutes": over, "decision": decision, "amount": money_str(amount)})
    return d


def plan_out(db: Session, plan: CarePlan) -> dict[str, Any]:
    today = utcnow().date()
    ps = []
    decisions = {d.period_start: d for d in db.scalars(select(CareOverageDecision).where(CareOverageDecision.care_plan_id == plan.id)).all()}
    for start, end in periods(plan, today)[-MAX_BACKFILL:]:
        used = used_minutes(db, plan, start, end)
        inv = db.scalar(select(Invoice).where(Invoice.care_plan_id == plan.id, Invoice.kind == "care", Invoice.period_start == start,
                                              Invoice.status != "void"))
        d = decisions.get(start)
        ps.append({"start": start.isoformat(), "end": end.isoformat(), "used_minutes": used, "included_minutes": plan.included_minutes,
                   "over_minutes": max(used - plan.included_minutes, 0),
                   "invoice": {"id": str(inv.id), "status": inv.status, "invoice_no": inv.invoice_no} if inv else None,
                   "decision": {"decision": d.decision, "reason": d.reason, "amount": money_str(d.amount)} if d else None})
    return {"id": str(plan.id), "project_id": str(plan.project_id), "status": plan.status, "version": plan.version,
            **{k: getattr(plan, k) for k in TEXT_FIELDS}, "included_minutes": plan.included_minutes, "cadence": plan.cadence,
            "price": str(plan.price), "currency": plan.currency, "starts_on": plan.starts_on.isoformat(),
            "ends_on": plan.ends_on.isoformat() if plan.ends_on else None, "agreement_evidence": plan.agreement_evidence,
            "cancel_reason": plan.cancel_reason, "periods": list(reversed(ps)), "is_fixture": plan.is_fixture}


def get_plan(db: Session, ws, plan_id) -> CarePlan:
    from .shared import NotFound

    try:
        pid = uuid.UUID(str(plan_id))
    except ValueError:
        raise NotFound("Care plan")
    plan = db.get(CarePlan, pid)
    if plan is None or plan.workspace_id != ws:
        raise NotFound("Care plan")
    return plan
