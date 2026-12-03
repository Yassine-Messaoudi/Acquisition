from datetime import date
from decimal import Decimal

import pytest

from app import commerce, pricing
from app.models import TurnoverObservation
from app.shared import DomainError, dec

from factories import prospect

D = Decimal
P = pricing.PriceParams(D("20"), D("0.10"), D("0.25"), D("0"), D("25"))
TOY = [pricing.Line("build", "Build", D("1"), D("0"), D("24"), D("50"))]


def test_toy_quote_rounds_up_from_unrounded_decimal():
    r = pricing.calculate(P, TOY, D("6"))
    assert r.base_cost == D("650.00")
    assert r.cost_with_contingency == D("715.00")
    assert str(r.raw_price_floor).startswith("953.333")
    assert r.price_floor == D("975.00")
    assert r.final_price == D("975.00")


def test_invalid_denominator_rejected():
    with pytest.raises(DomainError) as e:
        pricing.calculate(pricing.PriceParams(D("20"), D("0.1"), D("0.8"), D("0.2"), D("25")), TOY, D("6"))
    assert e.value.code in ("invalid_margin_denominator", "invalid_fraction")


def test_budget_below_floor_recommends_scope_reduction():
    r = pricing.calculate(P, TOY, D("6"), declared_budget=D("600"), declared_budget_currency="EUR", currency="EUR")
    assert r.recommendation == "reduce_scope_or_decline"


def test_discount_below_floor_needs_explicit_decision():
    with pytest.raises(DomainError) as e:
        pricing.calculate(P, TOY, D("6"), discount_amount=D("100"), discount_reason="friend")
    assert e.value.code == "below_floor"
    r = pricing.calculate(P, TOY, D("6"), discount_amount=D("100"), discount_reason="friend",
                          below_floor_override="Accepting a loss for a portfolio piece")
    assert r.final_price == D("875.00") and r.margin_fraction_at_final < D("0.25")


def test_floats_are_refused():
    with pytest.raises(DomainError):
        dec(0.1)


def test_revenue_scenario_or_turnover_does_not_change_quote(db, owner):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    q1 = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    db.add(TurnoverObservation(workspace_id=ws, company_id=comp.id, perimeter="legal_entity", period_start=date(2024, 1, 1),
                               period_end=date(2024, 12, 31), currency="EUR", tax_basis="excluding_vat", value_kind="exact",
                               amount=D("2400000"), evidence_id=ev.id, assessment="reported_not_audited"))
    db.flush()
    q2 = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    assert q1.final_price == q2.final_price == D("975.00")  # floor wins over the EUR 750 example price
    assert "below the viable floor" in q2.warnings[0]
    q3 = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"},
                                                                  {"item_key": "extra_page", "quantity": "1"}]})
    assert q3.final_price > q2.final_price  # a scope change does change the price


def test_turnover_shape_constraint_rejects_exact_with_range(db, owner):
    from sqlalchemy.exc import IntegrityError

    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    db.add(TurnoverObservation(workspace_id=ws, company_id=comp.id, perimeter="legal_entity", period_start=date(2024, 1, 1),
                               period_end=date(2024, 12, 31), currency="EUR", tax_basis="excluding_vat", value_kind="exact",
                               amount=D("1"), lower_amount=D("0"), upper_amount=D("2"), evidence_id=ev.id,
                               assessment="reported_not_audited"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_establishment_turnover_requires_location(db, owner):
    from sqlalchemy.exc import IntegrityError

    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    db.add(TurnoverObservation(workspace_id=ws, company_id=comp.id, perimeter="establishment", period_start=date(2024, 1, 1),
                               period_end=date(2024, 12, 31), currency="EUR", tax_basis="excluding_vat", value_kind="exact",
                               amount=D("600000"), evidence_id=ev.id, assessment="reported_not_audited"))
    with pytest.raises(IntegrityError):
        db.flush()


# --------------------------------------------------------------------------- payments
def _accepted_project(db, owner, verified=True):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    q = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    p = commerce.create_proposal(db, ws, owner.id, opp, q.id, {"language": "en"})
    commerce.proposal_transition(db, ws, owner.id, p, "mark_sent", {})
    project = commerce.proposal_transition(db, ws, owner.id, p, "accept", {"method": "written_reply", "evidence": "Reply of 3 Dec"})
    if verified:
        pr = commerce.payment_readiness(db, ws)
        pr.status = "verified"
        pr.payment_instructions = "TEST ONLY"
    db.flush()
    return project


def _pay(db, owner, project, gross, fee="0", invoice=None, entry_type="receipt"):
    ws = owner.workspace_id
    pe = commerce.record_payment(db, ws, owner.id, {"project_id": str(project.id), "gross_amount": gross, "fee_amount": fee,
                                                    "reference": "T", "entry_type": entry_type})
    commerce.verify_payment(db, ws, owner.id, pe, {})
    if invoice is not None:
        commerce.allocate(db, ws, owner.id, pe, {"invoice_id": str(invoice.id), "amount": gross})
    return pe


def test_invoice_requires_verified_payment_readiness(db, owner):
    project = _accepted_project(db, owner, verified=False)
    inv = db.query(commerce.Invoice).filter_by(project_id=project.id).one()
    with pytest.raises(DomainError) as e:
        commerce.issue_invoice(db, owner.workspace_id, owner.id, inv, {})
    assert e.value.code == "payment_not_ready"


def test_partial_then_complete_deposit_with_recipient_fee(db, owner):
    ws = owner.workspace_id
    project = _accepted_project(db, owner)
    inv = db.query(commerce.Invoice).filter_by(project_id=project.id, kind="deposit").one()
    commerce.issue_invoice(db, ws, owner.id, inv, {})
    assert inv.total == D("487.50")
    _pay(db, owner, project, "200.00", "5.00", inv)
    ds = commerce.deposit_status(db, project)
    assert ds["settled"] == D("200.00") and not ds["satisfied"] and project.status == "planned"
    # Client settles the rest; the recipient-borne fee does not make it look underpaid.
    _pay(db, owner, project, "287.50", "10.00", inv)
    assert commerce.deposit_status(db, project)["satisfied"] and project.status == "ready"
    assert commerce.invoice_balance(db, inv)["outstanding"] == D("0")
    econ = commerce.economics(db, ws, project)
    eur = econ["currency_results"]["EUR"]
    assert eur["net_sale_collected"] == "487.50" and eur["fees_withheld"] == "15.00"
    assert eur["contribution"] == "472.50"  # fees subtracted once
    assert eur["cash_received_net"] == "472.50"


def test_over_allocation_currency_mismatch_and_refund(db, owner):
    ws = owner.workspace_id
    project = _accepted_project(db, owner)
    inv = db.query(commerce.Invoice).filter_by(project_id=project.id, kind="deposit").one()
    commerce.issue_invoice(db, ws, owner.id, inv, {})
    pe = commerce.record_payment(db, ws, owner.id, {"project_id": str(project.id), "gross_amount": "600", "reference": "x"})
    commerce.verify_payment(db, ws, owner.id, pe, {})
    with pytest.raises(DomainError):
        commerce.allocate(db, ws, owner.id, pe, {"invoice_id": str(inv.id), "amount": "600"})  # > outstanding
    chf = commerce.record_payment(db, ws, owner.id, {"project_id": str(project.id), "gross_amount": "100", "currency": "CHF",
                                                     "reference": "y"})
    commerce.verify_payment(db, ws, owner.id, chf, {})
    with pytest.raises(DomainError) as e:
        commerce.allocate(db, ws, owner.id, chf, {"invoice_id": str(inv.id), "amount": "100"})
    assert e.value.code == "currency_mismatch"
    commerce.allocate(db, ws, owner.id, pe, {"invoice_id": str(inv.id), "amount": "487.50"})
    assert project.status == "ready"
    _pay(db, owner, project, "100.00", invoice=inv, entry_type="refund")
    assert commerce.invoice_balance(db, inv)["settled"] == D("387.50")
    assert project.status == "planned"  # readiness follows the refund; the receipt is never deleted


def test_completion_blocked_while_balance_outstanding(db, owner):
    ws = owner.workspace_id
    project = _accepted_project(db, owner)
    project.status = "client_review"
    with pytest.raises(DomainError) as e:
        commerce.project_transition(db, ws, owner.id, project, "completed", None)
    assert e.value.code == "balance_outstanding"
