"""Deterministic quote calculation (Section 10, 'Pricing: scope and economics first').

Revenue scenarios, reviews, headcount or salary clues are deliberately NOT inputs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal

from .shared import DomainError, money

CALC_VERSION = "quote-calc-2"
ZERO = Decimal("0")


@dataclass(frozen=True)
class PriceParams:
    internal_hourly_cost: Decimal
    contingency_fraction: Decimal
    target_margin_fraction: Decimal
    payment_fee_fraction: Decimal
    price_step: Decimal
    # Fees charged on an amount other than the net price (e.g. a tax-inclusive gross): fee = price × fraction × multiplier.
    fee_base_multiplier: Decimal = Decimal("1")


@dataclass(frozen=True)
class Line:
    key: str
    label: str
    quantity: Decimal
    unit_price: Decimal
    hours: Decimal  # per unit
    fixed_cost: Decimal  # per unit


@dataclass
class QuoteResult:
    labor_hours: Decimal
    labor_cost: Decimal
    acquisition_cost: Decimal
    fixed_costs: Decimal
    base_cost: Decimal
    cost_with_contingency: Decimal
    raw_price_floor: Decimal
    price_floor: Decimal
    scope_price: Decimal
    pre_discount_price: Decimal
    discount_amount: Decimal
    final_price: Decimal
    margin_fraction_at_final: Decimal
    recommendation: str
    warnings: list[str] = field(default_factory=list)
    line_totals: dict[str, Decimal] = field(default_factory=dict)
    fee_at_final: Decimal = ZERO
    contribution_at_final: Decimal = ZERO
    break_even_jobs: int | None = None


def round_up_to_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        raise DomainError("invalid_price_step", "The price step must be positive.", 422)
    units = (value / step).to_integral_value(rounding=ROUND_CEILING)
    return units * step


def _fraction(v: Decimal, name: str) -> None:
    if v < 0 or v >= 1:
        raise DomainError("invalid_fraction", f"{name} must be at least 0 and below 1.", 422)


def calculate(
    params: PriceParams,
    lines: list[Line],
    acquisition_hours: Decimal,
    *,
    discount_amount: Decimal = ZERO,
    discount_reason: str | None = None,
    below_floor_override: str | None = None,
    declared_budget: Decimal | None = None,
    declared_budget_currency: str | None = None,
    currency: str = "EUR",
    tax_configured: bool = True,
    period_fixed_costs: Decimal | None = None,
) -> QuoteResult:
    if not lines:
        raise DomainError("empty_scope", "Select at least one scope item.", 422)
    if params.internal_hourly_cost < 0 or acquisition_hours < 0:
        raise DomainError("negative_input", "Hours and hourly cost cannot be negative.", 422)
    _fraction(params.contingency_fraction, "Contingency")
    _fraction(params.target_margin_fraction, "Target margin")
    _fraction(params.payment_fee_fraction, "Payment fee")
    if params.fee_base_multiplier < 1 or params.fee_base_multiplier > 2:
        raise DomainError("invalid_fee_base", "The fee base multiplier must be between 1 and 2.", 422)
    if period_fixed_costs is not None and period_fixed_costs < 0:
        raise DomainError("negative_input", "Fixed costs cannot be negative.", 422)
    for ln in lines:
        if ln.quantity < 0 or ln.hours < 0 or ln.fixed_cost < 0 or ln.unit_price < 0:
            raise DomainError("negative_input", f"Scope item {ln.label} has a negative value.", 422)
    if discount_amount < 0:
        raise DomainError("negative_discount", "A discount cannot be negative.", 422)

    labor_hours = sum((ln.hours * ln.quantity for ln in lines), ZERO)
    labor_cost = labor_hours * params.internal_hourly_cost
    acquisition_cost = acquisition_hours * params.internal_hourly_cost
    fixed_costs = sum((ln.fixed_cost * ln.quantity for ln in lines), ZERO)
    base_cost = labor_cost + acquisition_cost + fixed_costs
    cost_with_contingency = base_cost * (1 + params.contingency_fraction)
    effective_fee = params.payment_fee_fraction * params.fee_base_multiplier
    denominator = 1 - params.target_margin_fraction - effective_fee
    if denominator <= 0:
        raise DomainError(
            "invalid_margin_denominator",
            "Target margin plus payment fee must be below 100%; the price floor cannot be computed.",
            422,
        )
    raw_floor = cost_with_contingency / denominator  # unrounded Decimal
    price_floor = round_up_to_step(raw_floor, params.price_step)

    line_totals = {ln.key: money(ln.unit_price * ln.quantity) for ln in lines}
    scope_price = sum(line_totals.values(), ZERO)
    warnings: list[str] = []
    if labor_hours == 0:
        warnings.append("The selected scope has zero estimated hours: check the price-book item estimates.")
    if acquisition_hours == 0:
        warnings.append("No acquisition time is included: research, calls and proposal time are unpriced.")
    if not tax_configured:
        warnings.append("Tax treatment is not configured: the price is shown without a confirmed tax treatment.")
    if scope_price < price_floor:
        warnings.append(
            "The price-book amount for this scope is below the viable floor; the floor is used instead."
        )
    pre_discount = max(scope_price, price_floor)

    if discount_amount > 0 and not (discount_reason or "").strip():
        raise DomainError("discount_reason_required", "Record why a discount is given.", 422)
    final = pre_discount - discount_amount
    if final <= 0:
        raise DomainError("invalid_discount", "The discount cannot reduce the price to zero or below.", 422)
    if final < price_floor and not (below_floor_override or "").strip():
        raise DomainError(
            "below_floor",
            f"This discount puts the price below the viable floor ({money(price_floor)} {currency}). "
            "Reduce scope, remove the discount, or record an explicit below-floor decision.",
            422,
            {"price_floor": str(money(price_floor))},
        )
    if final < price_floor:
        warnings.append("Price is below the viable floor by explicit operator decision.")

    fee = final * effective_fee
    contribution = final - fee - cost_with_contingency
    margin = contribution / final
    if margin < params.target_margin_fraction:
        warnings.append(f"Margin at this price is {(margin * 100).quantize(Decimal('0.1'))}%, below the "
                        f"{(params.target_margin_fraction * 100).quantize(Decimal('0.1'))}% target.")
    break_even = None
    if period_fixed_costs is not None:
        if contribution > 0:
            break_even = int((period_fixed_costs / contribution).to_integral_value(rounding=ROUND_CEILING))
        else:
            warnings.append("This price makes no contribution, so no number of jobs covers the fixed costs.")

    recommendation = "proceed"
    if declared_budget is not None:
        if declared_budget_currency and declared_budget_currency != currency:
            warnings.append(
                f"Declared budget is in {declared_budget_currency}; it is not compared with a {currency} quote without a dated conversion."
            )
        elif declared_budget < price_floor:
            recommendation = "reduce_scope_or_decline"
            warnings.append("Declared budget is below the viable floor: reduce scope or decline.")

    return QuoteResult(
        labor_hours=labor_hours,
        labor_cost=money(labor_cost),
        acquisition_cost=money(acquisition_cost),
        fixed_costs=money(fixed_costs),
        base_cost=money(base_cost),
        cost_with_contingency=money(cost_with_contingency),
        raw_price_floor=raw_floor,
        price_floor=money(price_floor),
        scope_price=money(scope_price),
        pre_discount_price=money(pre_discount),
        discount_amount=money(discount_amount),
        final_price=money(final),
        margin_fraction_at_final=margin.quantize(Decimal("0.0001")),
        recommendation=recommendation,
        warnings=warnings,
        line_totals=line_totals,
        fee_at_final=money(fee),
        contribution_at_final=money(contribution),
        break_even_jobs=break_even,
    )
