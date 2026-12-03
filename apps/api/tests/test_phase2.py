"""Phase 2: Section 10 meaningful test cases (reported financials, planning scenarios, evidence, imports, pricing)."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app import commerce, financials, imports, pricing, qualification, scenarios
from app.db import utcnow
from app.models import AuditEvent, Company, Evidence, Location, RevenueScenario, TurnoverObservation
from app.shared import DomainError

from factories import prospect, source

D = Decimal
YEAR = {"period_start": "2025-01-01", "period_end": "2025-12-31"}


def _sc_payload(**over):
    """The toy service-capacity scenario from Section 10 (fictional inputs)."""
    p = {
        "model": "service_capacity", "perimeter": "service_line", "currency": "EUR", "tax_basis": "excluding_vat", **YEAR,
        "parameters": [
            {"key": "billable_worker_fte", "low": "1.5", "base": "2", "high": "2.5", "assumption_reason": "two mechanics seen"},
            {"key": "workable_hours_per_week", "low": "35", "base": "35", "high": "35", "assumption_reason": "legal week"},
            {"key": "working_weeks", "low": "46", "base": "46", "high": "46", "assumption_reason": "closures and leave"},
            {"key": "billable_utilization", "low": "0.6", "base": "0.72", "high": "0.75", "assumption_reason": "workshop norm"},
            {"key": "realized_hourly_price", "low": "45", "base": "50", "high": "60", "tax_basis": "excluding_vat",
             "assumption_reason": "posted rate, discounted"},
        ],
    }
    p.update(over)
    return p


def _set(payload, key, **vals):
    for prm in payload["parameters"]:
        if prm["key"] == key:
            prm.update(vals)
    return payload


# --------------------------------------------------------------------------- scenarios
def test_toy_scenario_values(db, owner):
    comp, *_ = prospect(db, owner.workspace_id)
    r = scenarios.compute(db, owner.workspace_id, comp, _sc_payload())
    assert r["result_status"] == "computed_scenario", r
    assert (r["low_output"], r["base_output"], r["high_output"]) == ("65205.00", "115920.00", "181125.00")
    assert r["evidence_strength"] == "assumptions_only"
    assert any("Planning scenario" in x for x in r["limitations"])


def test_missing_price_stays_unknown_not_zero(db, owner):
    comp, *_ = prospect(db, owner.workspace_id)
    p = _set(_sc_payload(), "realized_hourly_price", high="")
    r = scenarios.compute(db, owner.workspace_id, comp, p)
    assert r["result_status"] == "insufficient_inputs"
    assert r["low_output"] is r["base_output"] is r["high_output"] is None
    p["parameters"] = [x for x in p["parameters"] if x["key"] != "realized_hourly_price"]
    r = scenarios.compute(db, owner.workspace_id, comp, p)
    assert r["result_status"] == "insufficient_inputs" and any("hourly price" in m for m in r["missing"])


def test_reviews_and_headcount_abstain(db, owner, client):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    for claim, value in (("headcount", "8 employees (directory listing)"), ("other", "312 reviews, 4.7 stars")):
        db.add(Evidence(workspace_id=ws, subject_type="location", subject_id=loc.id, claim_type=claim, value=value,
                        kind="fact", observed_at=utcnow(), reuse_status="approved", verification_state="verified"))
    db.commit()
    detail = client.get(f"/api/v1/opportunities/{opp.id}").json()
    assert detail["turnover"] == [] and detail["scenarios"] == []  # nothing is estimated automatically
    # Headcount alone gives one input; every other input is unknown, so no figure is produced.
    hc = next(e for e in detail["evidence"] if e["claim_type"] == "headcount")
    r = client.post(f"/api/v1/companies/{comp.id}/scenarios/preview", json={
        "model": "service_capacity", "perimeter": "service_line", **YEAR,
        "parameters": [{"key": "billable_worker_fte", "low": "8", "base": "8", "high": "8", "evidence_ids": [hc["id"]]}]}).json()
    assert r["result_status"] == "insufficient_inputs" and r["base_output"] is None
    assert len(r["missing"]) == 4


def test_tax_basis_unknown_or_inclusive_needs_explicit_conversion(db, owner):
    comp, *_ = prospect(db, owner.workspace_id)
    r = scenarios.compute(db, owner.workspace_id, comp, _set(_sc_payload(), "realized_hourly_price", tax_basis="unknown"))
    assert r["result_status"] == "insufficient_inputs" and any("tax basis" in m for m in r["missing"])
    p = _set(_sc_payload(), "realized_hourly_price", tax_basis="including_vat", low="54", base="60", high="72")
    r = scenarios.compute(db, owner.workspace_id, comp, p)
    assert r["result_status"] == "insufficient_inputs" and any("VAT rate" in m for m in r["missing"])
    p["parameters"].append({"key": "vat_rate", "low": "0.2", "base": "0.2", "high": "0.2", "assumption_reason": "FR standard rate"})
    r = scenarios.compute(db, owner.workspace_id, comp, p)
    assert r["result_status"] == "computed_scenario"
    assert (r["low_output"], r["base_output"], r["high_output"]) == ("65205.00", "115920.00", "181125.00")


def test_unordered_bundles_are_invalid_not_resorted(db, owner):
    comp, *_ = prospect(db, owner.workspace_id)
    p = _set(_sc_payload(), "billable_worker_fte", low="3", base="2", high="2.5")
    r = scenarios.compute(db, owner.workspace_id, comp, p)
    assert r["result_status"] == "invalid" and r["base_output"] is None
    assert r["parameters"][0]["low"] == "3"  # inputs kept exactly as entered
    with pytest.raises(DomainError):
        scenarios.save(db, owner.workspace_id, owner.id, comp, p)


def test_assumption_needs_evidence_or_reason_and_weeks_fit_period(db, owner):
    comp, *_ = prospect(db, owner.workspace_id)
    r = scenarios.compute(db, owner.workspace_id, comp, _set(_sc_payload(), "working_weeks", assumption_reason=""))
    assert r["result_status"] == "invalid"
    r = scenarios.compute(db, owner.workspace_id, comp, _sc_payload(period_start="2025-01-01", period_end="2025-03-31"))
    assert r["result_status"] == "invalid" and any("exceed" in e for e in r["errors"])


def test_partial_period_is_not_annualized(db, owner):
    comp, *_ = prospect(db, owner.workspace_id)
    p = _sc_payload(period_start="2025-01-01", period_end="2025-06-30")
    for k in ("low", "base", "high"):
        _set(p, "working_weeks", **{k: "20"})
    r = scenarios.compute(db, owner.workspace_id, comp, p)
    assert r["result_status"] == "computed_scenario"
    assert any("not annualized" in x for x in r["limitations"])
    assert D(r["base_output"]) == D("2") * 35 * 20 * D("0.72") * 50


def test_scenario_versions_are_immutable(db, owner, client):
    comp, *_ = prospect(db, owner.workspace_id)
    db.commit()
    s1 = client.post(f"/api/v1/companies/{comp.id}/scenarios", json=_sc_payload(label="first")).json()
    s2 = client.post(f"/api/v1/companies/{comp.id}/scenarios",
                     json=_set(_sc_payload(label="revised", supersedes_id=s1["id"]), "working_weeks", low="44", base="44", high="44")).json()
    assert s2["supersedes_id"] == s1["id"]
    row1 = db.get(RevenueScenario, s1["id"])
    assert row1.base_output == D("115920.00") and row1.content_hash == s1["content_hash"]
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE revenue_scenarios SET base_output = 1 WHERE id = :i"), {"i": s1["id"]})
    db.rollback()
    opp_id = db.scalar(text("select id from opportunities limit 1"))
    listed = {s["id"]: s for s in client.get(f"/api/v1/opportunities/{opp_id}").json()["scenarios"]}
    assert listed[s1["id"]]["is_current"] is False and listed[s2["id"]]["is_current"] is True


def test_quote_unchanged_by_scenarios_and_reported_turnover(db, owner):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    q1 = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    scenarios.save(db, ws, owner.id, comp, _sc_payload())
    financials.record(db, ws, owner.id, comp, _turnover(amount="900000"))
    q2 = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    assert q1.final_price == q2.final_price
    assert q1.inputs == q2.inputs  # no scenario or turnover value enters the calculation


# --------------------------------------------------------------------------- reported financials
def _turnover(**kw):
    t = {"perimeter": "legal_entity", "period_start": "2024-01-01", "period_end": "2024-12-31", "currency": "EUR",
         "tax_basis": "excluding_vat", "value_kind": "exact", "amount": "480000.00", "assessment": "reported_not_audited",
         "evidence_kind": "public_filing", "publisher": "Registry (fictional)", "origin_reference": "filing-2024-001"}
    t.update(kw)
    return t


def test_reported_financials_retain_entity_year_and_perimeter(db, owner, client):
    comp, loc, c, opp, ev = prospect(db, owner.workspace_id)
    db.commit()
    r = client.post(f"/api/v1/companies/{comp.id}/turnover", json=_turnover())
    assert r.status_code == 200, r.text
    t = client.get(f"/api/v1/opportunities/{opp.id}").json()["turnover"][0]
    assert t["perimeter"] == "legal_entity" and "not any single location" in t["scope_label"]
    assert (t["period_start"], t["period_end"], t["amount"]) == ("2024-01-01", "2024-12-31", "480000.00")
    assert t["origin_reference"] == "filing-2024-001" and t["publisher"] == "Registry (fictional)"


def test_group_figure_divided_by_branches_is_rejected(db, owner):
    ws = owner.workspace_id
    comp, loc, *_ = prospect(db, ws)
    financials.record(db, ws, owner.id, comp, _turnover(perimeter="consolidated_group", amount="3000000"))
    with pytest.raises(DomainError) as e:
        financials.record(db, ws, owner.id, comp, _turnover(perimeter="establishment", location_id=str(loc.id), amount="1000000",
                                                            derivation="group total / 3 branches"))
    assert e.value.code == "derived_value"
    with pytest.raises(DomainError) as e:  # same filing, other perimeter, no page/field that states it
        financials.record(db, ws, owner.id, comp, _turnover(perimeter="establishment", location_id=str(loc.id), amount="1000000"))
    assert e.value.code == "perimeter_from_other_figure"
    t = financials.record(db, ws, owner.id, comp, _turnover(perimeter="establishment", location_id=str(loc.id), amount="1100000",
                                                            source_location="Note 12, segment table, row 'Valence'"))
    assert t.location_id == loc.id


def test_confidential_accounts_block_filing_extraction(db, owner):
    ws = owner.workspace_id
    comp, *_ = prospect(db, ws)
    comp.financial_research_status = "confidential"
    with pytest.raises(DomainError) as e:
        financials.record(db, ws, owner.id, comp, _turnover())
    assert e.value.code == "accounts_confidential"
    t = financials.record(db, ws, owner.id, comp, _turnover(evidence_kind="authorized_owner_statement", assessment="owner_reported",
                                                            origin_reference="call 2026-11-30"))
    assert t.assessment == "owner_reported"


def test_assumption_or_benchmark_is_not_reported_turnover(db, owner):
    comp, *_ = prospect(db, owner.workspace_id)
    for kind in ("assumption", "benchmark", "operator_observation"):
        with pytest.raises(DomainError) as e:
            financials.record(db, owner.workspace_id, owner.id, comp, _turnover(evidence_kind=kind))
        assert e.value.code == "not_reported_turnover"


def test_conflicts_shown_never_averaged_and_reposts_not_independent(db, owner):
    ws = owner.workspace_id
    comp, loc, *_ = prospect(db, ws)
    a = financials.record(db, ws, owner.id, comp, _turnover(amount="480000"))
    repost = financials.record(db, ws, owner.id, comp, _turnover(amount="480000", publisher="Aggregator (fictional)",
                                                                 origin_reference="FILING-2024-001 "))
    assert repost.origin_id == a.origin_id and a.status == "known"
    b = financials.record(db, ws, owner.id, comp, _turnover(amount="510000", evidence_kind="authorized_owner_statement",
                                                            assessment="owner_reported", origin_reference="owner call"))
    db.flush()
    rows = db.scalars(select(TurnoverObservation).where(TurnoverObservation.company_id == comp.id)).all()
    assert {r.status for r in rows} == {"conflicting"} and {r.amount for r in rows} == {D("480000.00"), D("510000.00")}
    out = financials.turnover_out(db, a, {loc.id: loc}, rows)
    assert out["independent_sources_for_this_period"] == 2
    assert any("repeat the same original source" in w for w in out["warnings"])
    assert any("nothing is averaged" in w for w in out["warnings"])
    assert b.amount == D("510000.00")


def test_partial_year_unknown_tax_and_stale_are_flagged_not_changed(db, owner):
    ws = owner.workspace_id
    comp, loc, *_ = prospect(db, ws)
    t = financials.record(db, ws, owner.id, comp, _turnover(period_start="2021-07-01", period_end="2021-12-31",
                                                            tax_basis="unknown", amount="120000"))
    out = financials.turnover_out(db, t, {}, [t])
    joined = " ".join(out["warnings"])
    assert "not annualized" in joined and "stale for current use" in joined and "Tax basis is unknown" in joined
    assert out["amount"] == "120000.00" and out["display_status"] == "stale"


# --------------------------------------------------------------------------- evidence and qualification
def _ev(db, ws, loc, claim, value, state="verified", observed=None):
    e = Evidence(workspace_id=ws, subject_type="location", subject_id=loc.id, claim_type=claim, value=value,
                 kind="operator_observation", observed_at=observed or utcnow(), reuse_status="approved",
                 verification_state=state)
    db.add(e)
    db.flush()
    return e


def test_contradicted_problem_earns_nothing_and_both_are_kept(db, owner):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    qr = qualification.run(db, opp, owner.id)
    assert qr.components[0]["awarded"] == 20
    other = _ev(db, ws, loc, "independent_site_found", "garage-test.example found on 2026-11-30")
    qr = qualification.run(db, opp, owner.id)
    assert qr.components[0]["awarded"] == 0 and qr.components[0]["knowledge_state"] == "conflicting"
    assert qr.components[4]["awarded"] == 0
    assert db.get(Evidence, ev.id) is not None and db.get(Evidence, other.id) is not None
    other.verification_state = "rejected"
    assert qualification.run(db, opp, owner.id).components[0]["awarded"] == 20


def test_single_valued_and_manual_conflicts(db, owner, client):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    p1 = _ev(db, ws, loc, "phone", "+33 4 75 00 00 01")
    p2 = _ev(db, ws, loc, "phone", "+33 4 75 00 00 02")
    a = _ev(db, ws, loc, "opening_hours", "Mon–Fri 8–18")
    b = _ev(db, ws, loc, "service_offered", "No weekend service")
    old = _ev(db, ws, loc, "service_offered", "Tyres", observed=utcnow() - timedelta(days=200))
    db.commit()
    r = client.post(f"/api/v1/evidence/{a.id}/conflict", json={"with_evidence_id": str(b.id), "note": "contradicts"})
    assert r.status_code == 200, r.text
    detail = {e["id"]: e for e in client.get(f"/api/v1/opportunities/{opp.id}").json()["evidence"]}
    assert detail[str(p1.id)]["conflicts_with"] == [str(p2.id)]
    assert detail[str(a.id)]["conflicts_with"] == [str(b.id)]
    assert detail[str(old.id)]["stale"] is True and "recheck" in detail[str(old.id)]["freshness_note"]
    assert detail[str(ev.id)]["stale"] is False


def test_qualification_override_needs_reason_and_is_kept(db, owner, client):
    comp, loc, c, opp, ev = prospect(db, owner.workspace_id)
    db.commit()
    url = f"/api/v1/opportunities/{opp.id}/qualification/override"
    r = client.post(url, json={"version": opp.version, "component": "offer_fit", "awarded": 20})
    assert r.status_code == 422 and r.json()["error"]["code"] == "reason_required"
    r = client.post(url, json={"version": opp.version, "component": "offer_fit", "awarded": 99, "reason": "x"})
    assert r.status_code == 422
    r = client.post(url, json={"version": opp.version, "component": "offer_fit", "awarded": 20, "reason": "Owner showed the brief"})
    assert r.status_code == 200, r.text
    client.post(f"/api/v1/opportunities/{opp.id}/qualify")
    q = client.get(f"/api/v1/opportunities/{opp.id}").json()["qualification"]
    fit = next(x for x in q["components"] if x["key"] == "offer_fit")
    assert fit["awarded"] == 20 and fit["computed_awarded"] == 0 and "Owner showed the brief" in fit["reason"]
    assert "Owner showed the brief" in q["override_note"]
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "qualification.overridden")).reason == "Owner showed the brief"


def test_scale_state_needs_a_description(db, owner, client):
    comp, loc, c, opp, ev = prospect(db, owner.workspace_id)
    db.commit()
    r = client.patch(f"/api/v1/opportunities/{opp.id}", json={"version": opp.version, "scale_state": "observed"})
    assert r.status_code == 422
    r = client.patch(f"/api/v1/opportunities/{opp.id}", json={"version": opp.version, "scale_state": "observed",
                                                               "scale_note": "Two service bays seen on 2026-11-20"})
    assert r.status_code == 200
    assert client.get(f"/api/v1/opportunities/{opp.id}").json()["opportunity"]["scale_state"] == "observed"


# --------------------------------------------------------------------------- imports
HEAD = "raison_sociale;enseigne;siren;adresse;code_postal;ville;telephone;pays\n"


def _csv(*rows):
    return (HEAD + "".join(r + "\n" for r in rows)).encode("utf-8")


def test_normalized_name_and_address_duplicates_are_flagged_not_merged(db, owner):
    ws = owner.workspace_id
    src = source(db, ws)
    b = imports.preview(db, ws, owner.id, filename="a.csv", source_policy_id=src.id, mapping=None, default_country="FR",
                        data=_csv("Garage Élan SARL;Garage Élan;;12 av. de la Gare;26000;Valence;;FR"))
    imports.commit(db, ws, owner.id, b.id)
    b2 = imports.preview(db, ws, owner.id, filename="b.csv", source_policy_id=src.id, mapping=None, default_country="FR",
                         data=_csv("GARAGE ELAN;garage elan sarl;;1 rue Neuve;26000;Valence;;FR",
                                   "Autre Nom SAS;Atelier Autre;;12 Avenue de la Gare;26000;Valence;;FR",
                                   "Garage Élan SARL;Garage Élan;;99 rue Loin;26100;Romans;;FR"))
    assert b2.counts["conflicting"] == 2 and b2.counts["new"] == 1
    imports.commit(db, ws, owner.id, b2.id)
    assert len(db.scalars(select(Location)).all()) == 2  # one original + the row in another postal code


def test_registry_id_with_other_legal_name_and_in_file_duplicates(db, owner):
    ws = owner.workspace_id
    src = source(db, ws)
    b = imports.preview(db, ws, owner.id, filename="a.csv", source_policy_id=src.id, mapping=None, default_country="FR",
                        data=_csv("Garage Un SARL;Garage Un;900000201;;26000;Valence;;FR"))
    imports.commit(db, ws, owner.id, b.id)
    b2 = imports.preview(db, ws, owner.id, filename="b.csv", source_policy_id=src.id, mapping=None, default_country="FR",
                         data=_csv("Carrosserie Deux SAS;Carrosserie Deux;900000201;;26000;Valence;;FR",
                                   "Atelier Trois;Atelier Trois;;5 rue A;26200;Montélimar;;FR",
                                   "Atelier Trois;Atelier Trois;;5 rue A;26200;Montélimar;;FR"))
    msgs = {r.row_number: (r.outcome, " ".join(r.messages)) for r in b2_rows(db, b2)}
    assert msgs[1][0] == "conflicting" and "already belongs to" in msgs[1][1]
    assert msgs[2][0] == "new" and msgs[3][0] == "conflicting" and "Duplicate of row 2" in msgs[3][1]
    imports.commit(db, ws, owner.id, b2.id)
    assert len(db.scalars(select(Location)).all()) == 2


def b2_rows(db, batch):
    from app.models import ImportRow
    return db.scalars(select(ImportRow).where(ImportRow.batch_id == batch.id).order_by(ImportRow.row_number)).all()


def test_conflict_resolution_is_explicit_and_audited(db, owner):
    ws = owner.workspace_id
    src = source(db, ws)
    b = imports.preview(db, ws, owner.id, filename="a.csv", source_policy_id=src.id, mapping=None, default_country="FR",
                        data=_csv("Garage Élan SARL;Garage Élan;;;26000;Valence;;FR"))
    imports.commit(db, ws, owner.id, b.id)
    b2 = imports.preview(db, ws, owner.id, filename="b.csv", source_policy_id=src.id, mapping=None, default_country="FR",
                         data=_csv("Garage Elan;Garage Elan;;3 place X;26000;Valence;04 75 00 00 00;FR",
                                   "Garage Élan SARL;Garage Élan;;;26000;Valence;;FR"))
    imports.commit(db, ws, owner.id, b2.id)
    r1, r2 = b2_rows(db, b2)
    assert r1.outcome == "conflicting" and r1.candidate_location_id is not None
    with pytest.raises(DomainError) as e:
        imports.resolve(db, ws, owner.id, r1.id, "link_existing", None)
    assert e.value.code == "reason_required"
    imports.resolve(db, ws, owner.id, r1.id, "link_existing", "Same garage; accents differ in the source")
    loc = db.get(Location, r1.candidate_location_id)
    assert loc.address == "3 place X" and loc.trading_name == "Garage Élan"  # empty fields filled, name not overwritten
    with pytest.raises(DomainError):
        imports.resolve(db, ws, owner.id, r1.id, "ignore", None)  # already resolved
    imports.resolve(db, ws, owner.id, r2.id, "ignore", None)
    assert len(db.scalars(select(Location)).all()) == 1
    acts = db.scalars(select(AuditEvent.action).where(AuditEvent.action == "import.duplicate_resolved")).all()
    assert len(acts) == 2


def test_mapping_profile_is_reapplied_and_allowed_fields_enforced(db, owner):
    ws = owner.workspace_id
    src = source(db, ws, allowed_fields=["postal_code", "locality"], review_due=date.today() - timedelta(days=1))
    data = "Nom;Ville;Tel;CP\nGarage P;Valence;0475000000;26000\n".encode("utf-8")
    mapping = {"trading_name": "Nom", "legal_name": "Nom", "locality": "Ville", "phone": "Tel", "postal_code": "CP"}
    b = imports.preview(db, ws, owner.id, filename="p.csv", data=data, source_policy_id=src.id, mapping=mapping,
                        default_country="FR")
    assert "phone" not in b.mapping  # not allowed by the source
    assert any("was due" in w for w in imports.source_warnings(src))
    imports.save_profile(db, ws, owner.id, b, "Chamber export")
    b2 = imports.preview(db, ws, owner.id, filename="p2.csv", data=data, source_policy_id=src.id, mapping=None,
                         default_country=None)
    assert b2.mapping["_profile"] == "Chamber export" and b2.mapping["locality"] == "Ville"
    assert b2.mapping["_default_country"] == "FR"
    imports.commit(db, ws, owner.id, b2.id)
    assert db.scalar(select(Location)).phone is None


# --------------------------------------------------------------------------- pricing (quote-calc-2)
P = pricing.PriceParams(D("20"), D("0.10"), D("0.25"), D("0"), D("25"))
TOY = [pricing.Line("build", "Build", D("1"), D("0"), D("24"), D("50"))]


def test_fee_base_multiplier_enters_the_denominator():
    p = pricing.PriceParams(D("20"), D("0.10"), D("0.25"), D("0.03"), D("25"), D("1.2"))
    r = pricing.calculate(p, TOY, D("6"))
    assert r.raw_price_floor == D("715.00") / (1 - D("0.25") - D("0.036"))
    assert r.fee_at_final == (r.final_price * D("0.036")).quantize(D("0.01"))
    with pytest.raises(DomainError):
        pricing.calculate(pricing.PriceParams(D("20"), D("0.1"), D("0.25"), D("0.03"), D("25"), D("0.5")), TOY, D("6"))


def test_quote_warnings_and_break_even():
    r = pricing.calculate(P, TOY, D("0"), tax_configured=False, period_fixed_costs=D("1500"))
    joined = " ".join(r.warnings)
    assert "No acquisition time" in joined and "Tax treatment is not configured" in joined
    assert r.break_even_jobs == 7  # floor 800, cost 583 → contribution 217 per job → ceil(1500 / 217)
    r = pricing.calculate(P, TOY, D("6"), discount_amount=D("100"), discount_reason="x", below_floor_override="portfolio")
    assert any("below the 25.0% target" in w for w in r.warnings)
    z = pricing.calculate(P, [pricing.Line("x", "X", D("1"), D("100"), D("0"), D("0"))], D("1"))
    assert any("zero estimated hours" in w for w in z.warnings)


def test_proposal_versions_stay_immutable(db, owner):
    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    q = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    p1 = commerce.create_proposal(db, ws, owner.id, opp, q.id, {"language": "fr"})
    h1, html1 = p1.content_hash, p1.rendered_html
    commerce.publish_price_book_version(db, ws, owner.id, {**commerce.price_book_out(db, commerce.latest_price_book_version(db, ws)),
                                                           "internal_hourly_cost": "40"})
    q2 = commerce.create_quote(db, ws, owner.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    p2 = commerce.create_proposal(db, ws, owner.id, opp, q2.id, {"language": "fr"})
    db.flush()
    db.refresh(p1)
    assert p1.status == "superseded" and p1.content_hash == h1 and p1.rendered_html == html1
    assert p2.total > p1.total
    db.commit()
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE proposals SET total = 1 WHERE id = :i"), {"i": p1.id})
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE quote_versions SET final_price = 1 WHERE id = :i"), {"i": q.id})
    db.rollback()
