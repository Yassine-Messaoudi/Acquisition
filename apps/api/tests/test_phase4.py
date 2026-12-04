"""Phase 4: reconciliation, change requests, content, revisions, milestones, handover, care plans, timer,
cohort reporting, exports with provenance, retention and erasure."""
import json
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import care, commerce, delivery, exports, reports, retention
from app.db import utcnow
from app.models import (
    CarePlan, Contact, Evidence, ExportJob, Invoice, Opportunity, Project, Suppression, Task, TimeEntry, WorkTimer,
)
from app.outreach import get_sender
from app.shared import DomainError

from factories import prospect, source

D = Decimal


def _project(db, owner, name="Garage Test", email=None, channel="direct_local"):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws, name=name, email=email or f"{uuid.uuid4().hex[:6]}@garage-test.example")
    opp.acquisition_channel = channel
    q = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    p = commerce.create_proposal(db, ws, owner.id, opp, q.id, {"language": "en"})
    commerce.proposal_transition(db, ws, owner.id, p, "mark_sent", {})
    project = commerce.proposal_transition(db, ws, owner.id, p, "accept", {"method": "written_reply", "evidence": "Reply"})
    pr = commerce.payment_readiness(db, ws)
    pr.status, pr.payment_instructions = "verified", "TEST ONLY"
    db.flush()
    return project


def _pay(db, owner, project, gross, fee="0", invoice=None, entry_type="receipt", amount=None):
    ws = owner.workspace_id
    pe = commerce.record_payment(db, ws, owner.id, {"project_id": str(project.id), "gross_amount": gross, "fee_amount": fee,
                                                    "reference": "T", "entry_type": entry_type})
    commerce.verify_payment(db, ws, owner.id, pe, {})
    if invoice is not None:
        commerce.allocate(db, ws, owner.id, pe, {"invoice_id": str(invoice.id), "amount": amount or gross})
    return pe


def _deposit(db, project):
    return db.scalar(select(Invoice).where(Invoice.project_id == project.id, Invoice.kind == "deposit"))


# --------------------------------------------------------------------------- reconciliation
def test_partial_payments_refund_and_reversal_reconcile(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    dep = _deposit(db, project)
    commerce.issue_invoice(db, ws, owner.id, dep, {})
    a = _pay(db, owner, project, "200.00", "5.00", dep)
    b = _pay(db, owner, project, "287.50", "10.00", dep)
    assert project.status == "ready"
    _pay(db, owner, project, "50.00", "0", dep, entry_type="refund")
    assert commerce.invoice_balance(db, dep) == {"settled": D("437.50"), "outstanding": D("50.00")}
    assert project.status == "planned"
    # A returned transfer: the entry stays in the ledger, reversed; its allocation no longer counts.
    with pytest.raises(DomainError):
        commerce.reverse_payment(db, ws, owner.id, a, "")
    commerce.reverse_payment(db, ws, owner.id, a, "Transfer returned by the bank")
    assert a.status == "reversed"
    assert commerce.invoice_balance(db, dep)["settled"] == D("237.50")
    rec = commerce.reconciliation(db, ws)["currencies"]["EUR"]
    assert rec["balanced"] is True
    assert rec["receipts_gross"] == "287.50" and rec["refunds_gross"] == "50.00" and rec["fees_withheld"] == "10.00"
    assert rec["net_cash"] == "227.50"  # 287.50 − 10 fee − 50 refund
    assert rec["invoices_settled"] == "237.50" and rec["invoices_outstanding"] == "250.00"
    assert rec["reversed_count"] == 1
    econ = commerce.economics(db, ws, project)["currency_results"]["EUR"]
    assert econ["net_sale_collected"] == "237.50" and econ["fees_withheld"] == "10.00"
    # An invoice with verified money on it cannot be voided.
    with pytest.raises(DomainError) as e:
        commerce.void_invoice(db, ws, owner.id, dep, "mistake")
    assert e.value.code == "invoice_has_payments"
    assert b.status == "verified"


def test_void_draft_invoice_keeps_number_sequence(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    bal = commerce.create_balance_invoice(db, ws, owner.id, project)
    commerce.issue_invoice(db, ws, owner.id, bal, {})
    no = bal.invoice_no
    commerce.void_invoice(db, ws, owner.id, bal, "Issued with the wrong amount")
    assert bal.status == "void" and bal.invoice_no == no
    dep = _deposit(db, project)
    commerce.issue_invoice(db, ws, owner.id, dep, {})
    assert dep.invoice_no != no


# --------------------------------------------------------------------------- change requests
def test_change_request_is_separate_from_the_accepted_proposal(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    cr = delivery.create_change_request(db, ws, owner.id, project, {"title": "Extra page", "description": "Menu page",
                                                                     "price": "150", "est_hours": "3"})
    with pytest.raises(DomainError) as e:
        delivery.decide_change_request(db, ws, owner.id, cr, "accept", {"version": 1, "method": "written_reply"})
    assert e.value.code == "acceptance_evidence_required"
    delivery.decide_change_request(db, ws, owner.id, cr, "accept", {"version": 1, "method": "written_reply", "evidence": "Mail 4 Dec"})
    fin = commerce.project_financials(db, project)
    assert fin["agreed_total"] == D("1125.00") and fin["accepted_changes"] == D("150.00")
    ch = db.scalar(select(Invoice).where(Invoice.change_request_id == cr.id))
    assert ch.kind == "change" and ch.total == D("150.00") and ch.status == "draft"
    # The balance invoice covers only the proposal; the change is invoiced on its own.
    bal = commerce.create_balance_invoice(db, ws, owner.id, project)
    assert bal.total == D("487.50")
    assert commerce.project_financials(db, project)["uninvoiced"] == D("0")
    assert project.contract_total == D("975.00")  # the accepted proposal value never changes
    with pytest.raises(DomainError):
        delivery.decide_change_request(db, ws, owner.id, cr, "decline", {"version": cr.version})


# --------------------------------------------------------------------------- content, revisions, milestones, handover
def test_content_intake_rules(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    cs = delivery.content_status(db, project)
    assert cs["tracked"] and not cs["ready"] and len(cs["outstanding"]) == 5
    items = {i.kind: i for i in db.scalars(select(delivery.ContentItem).where(delivery.ContentItem.project_id == project.id))}
    with pytest.raises(DomainError) as e:
        delivery.update_content_item(db, ws, owner.id, items["logo"], {"version": 1, "status": "accepted"})
    assert e.value.code == "use_basis_required"
    with pytest.raises(DomainError) as e:
        delivery.update_content_item(db, ws, owner.id, items["image"], {"version": 1, "status": "not_needed"})
    assert e.value.code == "reason_required" and items["image"].version == 1  # a refused edit does not consume the version
    delivery.update_content_item(db, ws, owner.id, items["image"], {"version": 1, "status": "not_needed", "note": "Client has no photos; text-only layout"})
    delivery.update_content_item(db, ws, owner.id, items["logo"], {"version": 1, "status": "accepted", "use_basis": "client_owned"})
    for k in ("business_details", "text", "access"):
        delivery.update_content_item(db, ws, owner.id, items[k], {"version": items[k].version, "status": "accepted"})
    assert project.content_ready is True


def test_revision_rounds_beyond_the_agreed_limit(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    assert delivery.revision_allowance(db, project) == 2
    r1 = delivery.add_revision_round(db, ws, owner.id, project, {"summary": "Colours"})
    with pytest.raises(DomainError) as e:
        delivery.add_revision_round(db, ws, owner.id, project, {"summary": "More"})
    assert e.value.code == "round_open"
    delivery.complete_revision_round(db, ws, owner.id, r1)
    r2 = delivery.add_revision_round(db, ws, owner.id, project, {"summary": "Texts"})
    delivery.complete_revision_round(db, ws, owner.id, r2)
    with pytest.raises(DomainError) as e:
        delivery.add_revision_round(db, ws, owner.id, project, {"summary": "Third"})
    assert e.value.code == "revision_limit_reached"
    cr = delivery.create_change_request(db, ws, owner.id, project, {"title": "Round 3", "description": "x", "price": "80"})
    with pytest.raises(DomainError) as e:
        delivery.add_revision_round(db, ws, owner.id, project, {"summary": "Third", "change_request_id": str(cr.id)})
    assert e.value.code == "change_request_not_accepted"
    delivery.decide_change_request(db, ws, owner.id, cr, "accept", {"version": 1, "method": "manual_record", "evidence": "Call notes"})
    r3 = delivery.add_revision_round(db, ws, owner.id, project, {"summary": "Third", "change_request_id": str(cr.id)})
    assert r3.within_allowance is False and r3.change_request_id == cr.id
    delivery.complete_revision_round(db, ws, owner.id, r3)
    r4 = delivery.add_revision_round(db, ws, owner.id, project, {"summary": "Typo", "overage_reason": "Two-minute fix, goodwill"})
    assert r4.overage_reason and not r4.within_allowance


def _milestone(db, project, title):
    return db.scalar(select(Task).where(Task.project_id == project.id, Task.kind == "milestone", Task.title == title))


def test_milestones_follow_order_and_gates_then_handover(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    with pytest.raises(DomainError) as e:
        delivery.set_task_status(db, ws, owner.id, _milestone(db, project, "Build"), "done", None)
    assert e.value.code == "milestone_order"
    intake = _milestone(db, project, "Intake")
    delivery.set_task_status(db, ws, owner.id, intake, "done", None)
    with pytest.raises(DomainError) as e:
        delivery.set_task_status(db, ws, owner.id, _milestone(db, project, "Content ready"), "done", None)
    assert e.value.code == "milestone_blocked"
    project.content_override_reason = "Client sends texts during build"
    for t in ("Content ready", "Build", "Internal checks", "Client review"):
        delivery.set_task_status(db, ws, owner.id, _milestone(db, project, t), "done", None)
    with pytest.raises(DomainError):
        delivery.set_task_status(db, ws, owner.id, _milestone(db, project, "Agreed revisions"), "not_applicable", "")
    delivery.set_task_status(db, ws, owner.id, _milestone(db, project, "Agreed revisions"), "not_applicable", "No changes requested")
    acc = _milestone(db, project, "Acceptance")
    with pytest.raises(DomainError) as e:
        delivery.set_task_status(db, ws, owner.id, acc, "not_applicable", "skip")
    assert e.value.code == "milestone_required"
    with pytest.raises(DomainError) as e:
        delivery.set_task_status(db, ws, owner.id, acc, "done", None)
    assert e.value.code == "milestone_blocked"
    delivery.record_client_acceptance(db, ws, owner.id, project, {"method": "written_reply", "evidence": "Looks good, thanks"})
    delivery.set_task_status(db, ws, owner.id, acc, "done", None)
    with pytest.raises(DomainError) as e:
        delivery.set_task_status(db, ws, owner.id, _milestone(db, project, "Final payment"), "done", None)
    assert e.value.code == "milestone_blocked"
    # Pay everything, then the payment milestone opens.
    dep = _deposit(db, project)
    commerce.issue_invoice(db, ws, owner.id, dep, {})
    _pay(db, owner, project, "487.50", invoice=dep)
    bal = commerce.create_balance_invoice(db, ws, owner.id, project)
    commerce.issue_invoice(db, ws, owner.id, bal, {})
    _pay(db, owner, project, "487.50", invoice=bal)
    delivery.set_task_status(db, ws, owner.id, _milestone(db, project, "Final payment"), "done", None)
    # Handover checklist
    with pytest.raises(DomainError) as e:
        delivery.complete_handover(db, ws, owner.id, project)
    assert e.value.code == "handover_incomplete" and len(e.value.details["missing"]) == 6
    h = delivery.get_handover(db, project)
    delivery.update_handover(db, ws, owner.id, project, {"version": h.version, "domain_owner": "Client (registrar account in their name)",
                                                        "hosting_owner": "Client", "access_confirmed": True,
                                                        "backup_location": "Client's cloud drive /site-backup", "guide_delivered": True,
                                                        "care_decision": "care_plan"})
    with pytest.raises(DomainError) as e:
        delivery.complete_handover(db, ws, owner.id, project)
    assert "Activate the care plan" in e.value.message
    delivery.update_handover(db, ws, owner.id, project, {"version": h.version, "care_decision": "none"})
    assert h.version == 3
    delivery.complete_handover(db, ws, owner.id, project)
    assert _milestone(db, project, "Launch / handover").status == "done"
    delivery.set_task_status(db, ws, owner.id, _milestone(db, project, "Care"), "done", None)


# --------------------------------------------------------------------------- care plans
CARE = {"duties": "Monthly updates and security patches", "response_expectation": "Reply within 2 working days",
        "included_minutes": 60, "exclusions": "New pages, redesign", "cadence": "monthly", "price": "40",
        "renewal_terms": "Renews monthly", "cancellation_terms": "One month notice", "subscriptions_owner": "Client pays hosting and domain"}


def test_care_plan_periods_invoices_and_overage(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    with pytest.raises(DomainError) as e:
        care.create_plan(db, ws, owner.id, project, {**CARE, "duties": ""})
    assert e.value.code == "care_terms_missing"
    today = utcnow().date()
    start = care.add_months(today, -2)
    plan = care.create_plan(db, ws, owner.id, project, {**CARE, "starts_on": start.isoformat()})
    assert care.generate_due(db, ws) == 0  # draft plans never invoice
    with pytest.raises(DomainError):
        care.transition(db, ws, owner.id, plan, "activate", {})
    care.transition(db, ws, owner.id, plan, "activate", {"agreement_evidence": "Signed care agreement 1 Oct"})
    assert care.generate_due(db, ws) == 3
    assert care.generate_due(db, ws) == 0  # idempotent
    invs = db.scalars(select(Invoice).where(Invoice.care_plan_id == plan.id)).all()
    assert len(invs) == 3 and all(i.status == "draft" and i.kind == "care" and i.total == D("40.00") for i in invs)
    # Care invoices are not part of the build contract figures.
    assert commerce.project_financials(db, project)["outstanding_total"] == D("975.00")
    # Support time over the allowance in the first period needs a decision.
    db.add(TimeEntry(workspace_id=ws, project_id=project.id, category="support", minutes=90, worked_on=start))
    db.flush()
    care.generate_due(db, ws)
    over_tasks = db.scalars(select(Task).where(Task.project_id == project.id, Task.title.like("Care time over allowance%"))).all()
    assert len(over_tasks) == 1
    with pytest.raises(DomainError):
        care.decide_overage(db, ws, owner.id, plan, {"period_start": start.isoformat(), "decision": "bill_separately", "reason": "ok"})
    care.decide_overage(db, ws, owner.id, plan, {"period_start": start.isoformat(), "decision": "bill_separately",
                                                 "reason": "Client agreed by mail", "amount": "25"})
    extra = db.scalar(select(Invoice).where(Invoice.care_plan_id == plan.id, Invoice.kind == "care_extra"))
    assert extra.total == D("25.00") and extra.status == "draft"
    assert over_tasks[0].status == "done"
    out = care.plan_out(db, plan)
    first = [p for p in out["periods"] if p["start"] == start.isoformat()][0]
    assert first["over_minutes"] == 30 and first["decision"]["decision"] == "bill_separately"
    with pytest.raises(DomainError):
        care.update_plan(db, ws, owner.id, plan, {"version": plan.version, "price": "10"})


# --------------------------------------------------------------------------- timer and expenses
def test_timer_pause_resume_stop_logs_actual_time(db, owner, principal):
    ws = owner.workspace_id
    project = _project(db, owner)
    t, _ = delivery.timer_action(db, ws, owner.id, "start", {"project_id": str(project.id), "category": "implementation"})
    with pytest.raises(DomainError) as e:
        delivery.timer_action(db, ws, owner.id, "start", {"project_id": str(project.id), "category": "implementation"})
    assert e.value.code == "timer_exists"
    t.running_since = utcnow() - timedelta(minutes=20)
    delivery.timer_action(db, ws, owner.id, "pause", {})
    assert 1195 <= t.accumulated_seconds <= 1205 and t.running_since is None
    delivery.timer_action(db, ws, owner.id, "resume", {})
    t.running_since = utcnow() - timedelta(minutes=10)
    _, te = delivery.timer_action(db, ws, owner.id, "stop", {"note": "Header layout"})
    assert te.minutes in (30, 31) and te.category == "implementation" and te.project_id == project.id
    assert db.scalar(select(WorkTimer).where(WorkTimer.user_id == owner.id)) is None


def test_acquisition_expense_without_project_counts_once(db, owner):
    ws = owner.workspace_id
    project = _project(db, owner)
    commerce.add_expense(db, ws, owner.id, {"opportunity_id": str(project.opportunity_id), "amount": "20", "currency": "EUR",
                                            "category": "travel", "description": "Visit"})
    commerce.add_expense(db, ws, owner.id, {"project_id": str(project.id), "amount": "12", "category": "stock_media",
                                            "description": "Photo licence"})
    dep = _deposit(db, project)
    commerce.issue_invoice(db, ws, owner.id, dep, {})
    _pay(db, owner, project, "487.50", invoice=dep)
    eur = commerce.economics(db, ws, project)["currency_results"]["EUR"]
    assert eur["direct_expenses"] == "32.00" and eur["contribution"] == "455.50"
    with pytest.raises(DomainError):
        commerce.add_expense(db, ws, owner.id, {"amount": "5", "currency": "EUR"})


# --------------------------------------------------------------------------- cohort reporting
def test_cohorts_count_all_acquisition_hours_once(db, owner):
    ws = owner.workspace_id
    won = _project(db, owner, name="Won Garage", channel="direct_local")
    lost = prospect(db, ws, name="Lost Garage", email="lost@garage-test.example")[3]
    lost.acquisition_channel = "direct_local"
    other = prospect(db, ws, name="Referral Garage", email="ref@garage-test.example")[3]
    other.acquisition_channel = "referral"
    db.add_all([
        TimeEntry(workspace_id=ws, opportunity_id=won.opportunity_id, category="sales", minutes=60, worked_on=utcnow().date()),
        # Linked to both the prospect and its project: counted once.
        TimeEntry(workspace_id=ws, opportunity_id=won.opportunity_id, project_id=won.id, category="implementation", minutes=600,
                  worked_on=utcnow().date()),
        TimeEntry(workspace_id=ws, opportunity_id=lost.id, category="research", minutes=120, worked_on=utcnow().date()),
    ])
    dep = _deposit(db, won)
    commerce.issue_invoice(db, ws, owner.id, dep, {})
    _pay(db, owner, won, "487.50", "7.50", invoice=dep)
    db.flush()
    r = reports.cohorts(db, ws, "channel")
    rows = {x["key"]: x for x in r["rows"]}
    direct = rows["direct_local"]
    assert direct["denominator"] == 2 and direct["sample"] == "too_small"
    assert direct["counts"]["won"] == 1 and direct["counts"]["deposit"] == 1 and direct["counts"]["prospects"] == 2
    assert direct["hours"] == "13.00"  # 1 + 10 + 2 (the lost prospect's research included)
    assert direct["currencies"]["EUR"]["contribution"] == "480.00"
    assert direct["currencies"]["EUR"]["per_actual_hour"] == "36.92"
    assert rows["referral"]["counts"]["won"] == 0
    with pytest.raises(DomainError):
        reports.cohorts(db, ws, "zodiac")
    assert {x["key"] for x in reports.cohorts(db, ws, "month")["rows"]} == {"not contacted"}


# --------------------------------------------------------------------------- exports
def test_full_export_has_provenance_and_suppressions_but_no_secrets(db, owner):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    sender = get_sender(db, ws)
    db.add(Suppression(workspace_id=ws, sender_business_id=sender.id, email_key="gone@example.com", reason="unsubscribe"))
    db.flush()
    content, counts = exports.build_full_json(db, ws)
    doc = json.loads(content)
    assert doc["format"] == "caw-export/1" and doc["schema_revision"]
    assert counts["suppressions"] == 1 and doc["tables"]["suppressions"][0]["email_key"] == "gone@example.com"
    assert doc["tables"]["evidence"][0]["source_policy_id"] == str(ev.source_policy_id)
    assert doc["tables"]["source_policies"][0]["perm_export"] == "yes"
    raw = content.decode()
    assert "password_hash" not in raw and "token_hash" not in raw and "users" not in doc["tables"]


def test_csv_export_neutralizes_formulas_and_respects_source_terms(db, owner):
    ws = owner.workspace_id
    prospect(db, ws, name="=HYPERLINK(\"http://evil.example\")", email="a@garage-test.example")
    s2 = source(db, ws, name="Restricted")
    s2.perm_export = "no"
    prospect(db, ws, name="Hidden Garage", email="b@garage-test.example", src=s2)
    content, counts = exports.build_prospects_csv(db, ws)
    text = content.decode("utf-8-sig")
    assert "'=HYPERLINK" in text and "\n=HYPERLINK" not in text and ",=HYPERLINK" not in text
    assert "Hidden Garage" not in text and counts == {"rows": 1, "withheld_by_source_terms": 1}
    assert exports.safe_cell("-12.50") == "-12.50" and exports.safe_cell("-1+cmd") == "'-1+cmd"


def test_export_job_runs_in_worker_and_download_is_workspace_scoped(client, db, owner):
    r = client.post("/api/v1/exports", json={"kind": "suppressions_csv"})
    assert r.status_code == 200 and r.json()["status"] == "queued"
    jid = r.json()["id"]
    assert client.get(f"/api/v1/exports/{jid}/download").status_code == 409
    assert exports.run_once() is True
    job = client.get(f"/api/v1/jobs/{jid}").json()
    assert job["status"] == "done" and job["sha256"]
    d = client.get(f"/api/v1/exports/{jid}/download")
    assert d.status_code == 200 and d.headers["content-disposition"].startswith("attachment;")
    assert d.content.decode("utf-8-sig").startswith("email,scope,reason")
    # An export of another workspace is invisible (same answer as a missing one).
    ws2 = _other_workspace(db)
    foreign = exports.request_export(db, ws2, None, "suppressions_csv")
    db.commit()
    assert client.get(f"/api/v1/exports/{foreign.id}/download").status_code == 404
    assert client.get(f"/api/v1/jobs/{foreign.id}").status_code == 404
    assert client.post("/api/v1/exports", json={"kind": "everything"}).status_code == 422


def test_stale_export_lease_is_requeued(db, owner):
    job = exports.request_export(db, owner.workspace_id, owner.id, "ledger_csv")
    job.status, job.attempts, job.lease_until = "running", 1, utcnow() - timedelta(minutes=1)
    db.commit()
    assert exports.run_once() is True
    db.refresh(job)
    assert job.status == "done" and job.attempts == 2


# --------------------------------------------------------------------------- retention and erasure
def test_erasure_keeps_only_the_suppression(db, owner):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws, email="erase-me@garage-test.example")
    counts = retention.erase_prospect(db, ws, owner.id, opp, "Owner asked to be forgotten", suppress=True)
    assert counts["suppressions_added"] == 1 and counts["contacts"] == 1
    db.flush()
    db.refresh(c)
    db.refresh(ev)
    assert c.email is None and c.email_key is None and ev.value is None
    assert loc.trading_name == "[erased]" and opp.erased_at is not None
    assert db.scalar(select(Suppression).where(Suppression.email_key == "erase-me@garage-test.example")).reason == "erasure_request"
    with pytest.raises(DomainError):
        retention.erase_prospect(db, ws, owner.id, opp, "again", suppress=True)
    project = _project(db, owner)
    with pytest.raises(DomainError) as e:
        retention.erase_prospect(db, ws, owner.id, db.get(Opportunity, project.opportunity_id), "x", suppress=False)
    assert e.value.code == "client_record"


def test_retention_runs_only_configured_classes_and_never_touches_suppressions(db, owner):
    ws = owner.workspace_id
    pols = {p.data_class: p for p in retention.policies(db, ws)}
    assert pols["inactive_prospects"].keep_days is None and pols["export_files"].keep_days == 7
    comp, loc, c, opp, ev = prospect(db, ws, email="old@garage-test.example")
    opp.sales_stage = "lost"
    sender = get_sender(db, ws)
    db.add(Suppression(workspace_id=ws, sender_business_id=sender.id, email_key="old@garage-test.example", reason="unsubscribe"))
    db.flush()
    db.execute(Opportunity.__table__.update().where(Opportunity.id == opp.id).values(updated_at=utcnow() - timedelta(days=400)))
    assert "inactive_prospects" not in retention.preview(db, ws)
    with pytest.raises(DomainError) as e:
        retention.set_policy(db, ws, owner.id, "inactive_prospects", {"version": 1, "keep_days": 365})
    assert e.value.code == "basis_required"
    pols["inactive_prospects"].version = 1
    retention.set_policy(db, ws, owner.id, "inactive_prospects", {"version": 1, "keep_days": 365, "basis": "Research purpose lapses after a year"})
    assert retention.preview(db, ws)["inactive_prospects"] == 1
    run = retention.execute(db, ws, owner.id)
    assert run.counts["inactive_prospects"] == 1
    db.refresh(opp)
    assert opp.erased_at is not None
    assert db.scalar(select(Suppression).where(Suppression.email_key == "old@garage-test.example")) is not None
    assert retention.preview(db, ws)["inactive_prospects"] == 0


def _other_workspace(db):
    """A second workspace created directly (the product supports one owner)."""
    from app.models import SenderBusiness, Workspace

    w = Workspace(name="other")
    db.add(w)
    db.flush()
    db.add(SenderBusiness(workspace_id=w.id))
    db.flush()
    return w.id


def test_suppressions_import_into_a_fresh_workspace_never_weakens(db, owner):
    ws = owner.workspace_id
    sender = get_sender(db, ws)
    db.add_all([Suppression(workspace_id=ws, sender_business_id=sender.id, email_key="a@example.com", reason="complaint"),
                Suppression(workspace_id=ws, sender_business_id=sender.id, email_key="b@example.com", reason="soft", scope="paused")])
    db.flush()
    doc = json.loads(exports.build_full_json(db, ws)[0])
    ws2 = _other_workspace(db)
    s2 = get_sender(db, ws2)
    db.add(Suppression(workspace_id=ws2, sender_business_id=s2.id, email_key="a@example.com", reason="manual"))
    db.flush()
    assert exports.import_suppressions(db, ws2, doc) == {"added": 1, "upgraded": 0, "unchanged": 1}
    assert exports.import_suppressions(db, ws2, doc) == {"added": 0, "upgraded": 0, "unchanged": 2}
    with pytest.raises(DomainError):
        exports.import_suppressions(db, ws2, {"format": "other"})


def test_phase4_api_round_trip(client, db, owner):
    """Project detail exposes delivery state; task PATCH enforces milestone gates over HTTP."""
    from app.models import User

    user = db.scalar(select(User).where(User.email == owner.email))
    project = _project(db, user)
    db.commit()
    d = client.get(f"/api/v1/projects/{project.id}").json()
    assert d["revisions"]["allowance"] == 2 and len(d["content"]["items"]) == 5 and d["handover"]["care_decision"] == "undecided"
    content_ms = [t for t in d["tasks"] if t["title"] == "Content ready"][0]
    r = client.patch(f"/api/v1/tasks/{content_ms['id']}", json={"status": "done"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "milestone_order"
    r = client.post(f"/api/v1/projects/{project.id}/change-requests", json={"title": "Map", "description": "Embed", "price": "60"})
    assert r.status_code == 200
    assert client.get("/api/v1/reconciliation").status_code == 200
    assert client.get("/api/v1/reports/cohorts?by=niche").json()["dimension"] == "niche"
    assert client.get("/api/v1/retention").json()["policies"][0]["data_class"] == "inactive_prospects"
    assert client.post("/api/v1/retention/run").status_code == 428  # needs an Idempotency-Key
    t = client.post("/api/v1/timer/start", json={"project_id": str(project.id), "category": "meetings"}).json()
    assert t["timer"]["running"] is True
    assert client.post("/api/v1/timer/stop", json={}).json()["time_entry"]["minutes"] == 1
    diag = client.get("/api/v1/diagnostics").json()
    assert diag["backups"]["last_backup"] is None and diag["backups"]["warnings"]
