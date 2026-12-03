"""Planning scenarios (Section 10, B and C). Sensitivity scenarios from explicit inputs — never measured turnover.

Design rules enforced here:
- Every required input must be present for all three bundles, otherwise the result is `insufficient_inputs`
  with null outputs. There are no hidden defaults.
- Inputs with impossible values, unknown keys, or missing provenance make the result `invalid`.
- Low/base/high are operator-reviewed bundles. They are never sorted independently; outputs must come out
  ordered, otherwise the operator must relabel the bundles.
- A gross (tax-inclusive) price can only enter an excluding-VAT model through an explicit VAT-rate input.
- Nothing in this module is read by pricing, qualification or outreach templates.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Company, Evidence, Location, RevenueScenario
from .shared import DomainError, canonical_hash, check_currency, money, money_str

BUNDLES = ("low", "base", "high")
PERIMETERS = ("legal_entity", "consolidated_group", "establishment", "service_line")
TAX_BASES = ("excluding_vat", "including_vat", "mixed", "unknown")
PLANNING_LABEL = "Planning scenario based on listed assumptions"


@dataclass(frozen=True)
class Param:
    key: str
    label: str
    unit: str
    kind: str  # count|hours|weeks|fraction|money
    max_value: Decimal | None = None


MODELS: dict[str, dict[str, Any]] = {
    "service_capacity": {
        "version": "service-capacity-1",
        "label": "Service capacity (one homogeneous service line)",
        "formula": "billable worker FTE × workable hours/week × working weeks × billable utilization × realized hourly price",
        "params": [
            Param("billable_worker_fte", "Billable worker FTE (not total employees)", "FTE", "count"),
            Param("workable_hours_per_week", "Workable hours per week per FTE", "hours/week/FTE", "hours", Decimal("168")),
            Param("working_weeks", "Working weeks in the period (after closures and leave)", "weeks", "weeks"),
            Param("billable_utilization", "Billable utilization (0–1; do not subtract leave twice)", "fraction", "fraction", Decimal("1")),
            Param("realized_hourly_price", "Realized hourly price (not the advertised maximum)", "currency/hour", "money"),
        ],
        "scope_limitation": "Covers labor-service sales of this service line only; parts resale and other service lines are "
                            "absent, so total business turnover remains unknown.",
    },
    "transactions_and_average_sale": {
        "version": "transactions-1",
        "label": "Completed transactions × realized average sale",
        "formula": "completed transactions in the period × realized average sale",
        "params": [
            Param("completed_transactions", "Completed (paid) transactions in the period", "transactions", "count"),
            Param("realized_average_sale", "Realized average sale (not an advertised starting price)", "currency/transaction", "money"),
        ],
        "scope_limitation": "Covers the transactions counted for this perimeter and period only. Review counts are not "
                            "transactions; cancelled appointments and unpaid quotes are not sales.",
    },
}
# Optional input used only to convert a tax-inclusive price parameter.
VAT_PARAM = Param("vat_rate", "VAT rate used to convert a tax-inclusive price (0–1)", "fraction", "fraction", Decimal("1"))


def catalog() -> list[dict[str, Any]]:
    return [{"model": k, "version": m["version"], "label": m["label"], "formula": m["formula"],
             "scope_limitation": m["scope_limitation"],
             "params": [{"key": p.key, "label": p.label, "unit": p.unit, "kind": p.kind} for p in m["params"]],
             "optional_params": [{"key": VAT_PARAM.key, "label": VAT_PARAM.label, "unit": VAT_PARAM.unit, "kind": "fraction"}]}
            for k, m in MODELS.items()]


def _num(raw: Any) -> tuple[Decimal | None, str | None]:
    """Parse one bundle value. Returns (value, error). Blank means missing (not zero)."""
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return None, None
    if isinstance(raw, float):
        return None, "must be a decimal string, not a float"
    try:
        d = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None, "is not a number"
    if not d.is_finite():
        return None, "must be finite"
    return d, None


def _period_weeks(start: date, end: date) -> Decimal:
    return Decimal((end - start).days + 1) / Decimal(7)


def compute(db: Session, ws, company: Company, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and compute without saving. Always returns a result; raises only for malformed envelopes."""
    model_key = payload.get("model")
    model = MODELS.get(model_key or "")
    if model is None:
        raise DomainError("unknown_model", "Choose a scenario model.", 422)
    perimeter = payload.get("perimeter") or "legal_entity"
    if perimeter not in PERIMETERS:
        raise DomainError("invalid_perimeter", "Unknown perimeter.", 422)
    target_tax = payload.get("tax_basis") or "excluding_vat"
    if target_tax not in ("excluding_vat", "including_vat"):
        raise DomainError("invalid_tax_basis", "A scenario result is either excluding or including VAT.", 422)
    currency = check_currency(payload.get("currency") or "EUR")
    try:
        p_start = date.fromisoformat(str(payload.get("period_start")))
        p_end = date.fromisoformat(str(payload.get("period_end")))
    except ValueError:
        raise DomainError("invalid_period", "Give the modeled period start and end dates.", 422)
    if p_end < p_start:
        raise DomainError("invalid_period", "Period end is before period start.", 422)
    location_id = payload.get("location_id")
    if perimeter == "establishment":
        loc = db.scalar(select(Location).where(Location.id == uuid.UUID(str(location_id)), Location.company_id == company.id)) \
            if location_id else None
        if loc is None:
            raise DomainError("location_required", "An establishment scenario needs one of this company's establishments.", 422)

    errors: list[str] = []
    missing: list[str] = []
    limitations: list[str] = [PLANNING_LABEL + ".", model["scope_limitation"],
                              "Low and high are outputs of the listed inputs, not guaranteed bounds or a confidence interval."]
    allowed = {p.key: p for p in model["params"]} | {VAT_PARAM.key: VAT_PARAM}
    raw_params = payload.get("parameters") or []
    seen: dict[str, dict[str, Any]] = {}
    for rp in raw_params:
        key = rp.get("key")
        if key not in allowed:
            errors.append(f"Unknown input '{key}' for this model.")
            continue
        if key in seen:
            errors.append(f"Input '{key}' appears twice.")
            continue
        seen[key] = rp

    # Evidence ids must resolve to this company or its establishments.
    subject_ids = {company.id} | {l.id for l in db.scalars(select(Location).where(Location.company_id == company.id)).all()}
    valid_evidence = {str(e.id) for e in db.scalars(select(Evidence).where(
        Evidence.workspace_id == ws, Evidence.subject_id.in_(subject_ids), Evidence.verification_state != "rejected")).all()}

    values: dict[str, dict[str, Decimal]] = {}
    clean_params: list[dict[str, Any]] = []
    supported = assumed = 0
    weeks_in_period = _period_weeks(p_start, p_end)
    for key, rp in seen.items():
        spec = allowed[key]
        ev_ids = [str(x) for x in (rp.get("evidence_ids") or []) if str(x).strip()]
        reason = (rp.get("assumption_reason") or "").strip() or None
        bad_ev = [x for x in ev_ids if x not in valid_evidence]
        if bad_ev:
            errors.append(f"{spec.label}: evidence must belong to this business and not be rejected.")
        vals: dict[str, Decimal] = {}
        blank = False
        for b in BUNDLES:
            d, err = _num(rp.get(b))
            if err:
                errors.append(f"{spec.label} ({b}) {err}.")
            elif d is None:
                blank = True
            else:
                if d < 0:
                    errors.append(f"{spec.label} ({b}) cannot be negative.")
                if spec.max_value is not None and d > spec.max_value:
                    errors.append(f"{spec.label} ({b}) cannot exceed {spec.max_value}.")
                if spec.key == "working_weeks" and d > weeks_in_period:
                    errors.append(f"Working weeks ({b}) exceed the {weeks_in_period.quantize(Decimal('0.1'))} weeks in the modeled period.")
                vals[b] = d
        if blank:
            missing.append(spec.label)
        if not ev_ids and not reason and not blank:
            errors.append(f"{spec.label}: link evidence or write why this assumption is reasonable.")
        if ev_ids:
            supported += 1
        elif reason:
            assumed += 1
        tax = rp.get("tax_basis") if spec.kind == "money" else None
        if spec.kind == "money" and tax not in TAX_BASES:
            tax = "unknown"
        values[key] = vals
        clean_params.append({"key": key, "label": spec.label, "unit": spec.unit,
                             **{b: (format(vals[b], "f") if b in vals else None) for b in BUNDLES},
                             "evidence_ids": ev_ids, "assumption_reason": reason, "tax_basis": tax,
                             "dependency_group": (rp.get("dependency_group") or None)})

    for p in model["params"]:
        if p.key not in seen:
            missing.append(p.label)

    # Tax basis of monetary inputs must match the result basis or be converted explicitly.
    vat = values.get("vat_rate") or {}
    conversions: dict[str, str] = {}
    for p in model["params"]:
        if p.kind != "money" or p.key not in seen:
            continue
        basis = next((c["tax_basis"] for c in clean_params if c["key"] == p.key), "unknown")
        if basis == target_tax:
            continue
        if basis in ("unknown", "mixed"):
            missing.append(f"tax basis of {p.label}")
            limitations.append(f"The tax basis of '{p.label}' is {basis}; it cannot be combined with a {target_tax.replace('_', ' ')} "
                               "model until it is resolved.")
        elif len(vat) < 3:
            missing.append("VAT rate for converting the tax-inclusive price")
            limitations.append(f"'{p.label}' is {basis.replace('_', ' ')}: a VAT rate is needed for an explicit conversion; "
                               "no rate is assumed.")
        else:
            conversions[p.key] = basis
            limitations.append(f"'{p.label}' converted from {basis.replace('_', ' ')} with the listed VAT rate.")

    days = (p_end - p_start).days + 1
    if not (365 <= days <= 366):
        limitations.append(f"The modeled period covers {days} days. It is not annualized; any annual figure needs its own "
                           "scenario with seasonality stated.")
    groups = {c["dependency_group"] for c in clean_params if c["dependency_group"]}
    if groups and not (payload.get("dependency_note") or "").strip():
        errors.append("Explain why the grouped inputs move together (dependency note).")

    n = len(clean_params) or 1
    strength = "supported_inputs" if supported == n else ("assumptions_only" if supported == 0 else "mixed_inputs")
    outputs: dict[str, Decimal | None] = {b: None for b in BUNDLES}
    if errors:
        status = "invalid"
    elif missing:
        status = "insufficient_inputs"
    else:
        status = "computed_scenario"
        for b in BUNDLES:
            total = Decimal(1)
            for p in model["params"]:
                v = values[p.key][b]
                if p.key in conversions:
                    rate = vat[b]
                    v = v / (1 + rate) if target_tax == "excluding_vat" else v * (1 + rate)
                total *= v
            outputs[b] = money(total)
        if not (outputs["low"] <= outputs["base"] <= outputs["high"]):
            status = "invalid"
            errors.append("The bundles produce unordered results (low > base or base > high). Relabel the bundles; "
                          "inputs are never re-sorted independently because they may depend on each other.")
            outputs = {b: None for b in BUNDLES}

    return {
        "model": model_key, "model_version": model["version"], "formula": model["formula"], "perimeter": perimeter,
        "location_id": str(location_id) if perimeter == "establishment" and location_id else None,
        "period_start": p_start.isoformat(), "period_end": p_end.isoformat(), "currency": currency, "tax_basis": target_tax,
        "parameters": clean_params, "dependency_note": (payload.get("dependency_note") or "").strip() or None,
        "label": (payload.get("label") or "").strip() or None,
        "result_status": status, "low_output": money_str(outputs["low"]), "base_output": money_str(outputs["base"]),
        "high_output": money_str(outputs["high"]), "evidence_strength": strength, "limitations": limitations,
        "errors": errors, "missing": missing, "planning_label": PLANNING_LABEL,
    }


def save(db: Session, ws, actor, company: Company, payload: dict[str, Any]) -> RevenueScenario:
    r = compute(db, ws, company, payload)
    if r["result_status"] == "invalid":
        raise DomainError("invalid_scenario", "Fix the scenario inputs before saving: " + " ".join(r["errors"]), 422,
                          {"errors": r["errors"]})
    supersedes = payload.get("supersedes_id")
    if supersedes:
        prev = db.scalar(select(RevenueScenario).where(RevenueScenario.id == uuid.UUID(str(supersedes)),
                                                       RevenueScenario.company_id == company.id))
        if prev is None:
            raise DomainError("unknown_scenario", "The scenario being revised does not belong to this business.", 422)
    hashed = {k: r[k] for k in ("model", "model_version", "perimeter", "location_id", "period_start", "period_end", "currency",
                                "tax_basis", "parameters", "dependency_note", "low_output", "base_output", "high_output")}
    sc = RevenueScenario(
        workspace_id=ws, company_id=company.id,
        location_id=uuid.UUID(r["location_id"]) if r["location_id"] else None,
        supersedes_id=uuid.UUID(str(supersedes)) if supersedes else None, label=r["label"], model=r["model"],
        model_version=r["model_version"], perimeter=r["perimeter"], period_start=date.fromisoformat(r["period_start"]),
        period_end=date.fromisoformat(r["period_end"]), currency=r["currency"], tax_basis=r["tax_basis"],
        parameters=r["parameters"], dependency_note=r["dependency_note"],
        low_output=Decimal(r["low_output"]) if r["low_output"] else None,
        base_output=Decimal(r["base_output"]) if r["base_output"] else None,
        high_output=Decimal(r["high_output"]) if r["high_output"] else None,
        result_status=r["result_status"], evidence_strength=r["evidence_strength"], limitations=r["limitations"],
        content_hash=canonical_hash(hashed), created_by=actor,
    )
    db.add(sc)
    db.flush()
    return sc


def scenario_out(sc: RevenueScenario, superseded: set) -> dict[str, Any]:
    return {
        "id": str(sc.id), "label": sc.label, "model": sc.model, "model_version": sc.model_version,
        "formula": MODELS.get(sc.model, {}).get("formula"), "perimeter": sc.perimeter,
        "location_id": str(sc.location_id) if sc.location_id else None,
        "period_start": sc.period_start.isoformat(), "period_end": sc.period_end.isoformat(), "currency": sc.currency,
        "tax_basis": sc.tax_basis, "parameters": sc.parameters, "dependency_note": sc.dependency_note,
        "low_output": money_str(sc.low_output), "base_output": money_str(sc.base_output), "high_output": money_str(sc.high_output),
        "result_status": sc.result_status, "evidence_strength": sc.evidence_strength, "limitations": sc.limitations,
        "content_hash": sc.content_hash, "supersedes_id": str(sc.supersedes_id) if sc.supersedes_id else None,
        "is_current": sc.id not in superseded, "created_at": sc.created_at.isoformat(), "planning_label": PLANNING_LABEL,
    }
