"""Deterministic money calculations.

This is the only place totals are computed. Quotation totals, purchase-order totals, savings and
(later) supplier-comparison costs all come from here, using Decimal with explicit rounding. An LLM
may *extract* numbers from a document, but it never adds them up: the extracted line items are fed
through `price_lines` and the result is what the application trusts.

Rounding: each line total and each line's tax is rounded to 2 dp (ROUND_HALF_UP), and totals are
sums of rounded lines, which matches how invoices are normally printed.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0")


class PricingError(ValueError):
    pass


def money(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LineInput:
    quantity: Decimal
    unit_price: Decimal
    tax_rate: Decimal = ZERO  # fraction, e.g. 0.18 for 18% GST


@dataclass(frozen=True)
class LineResult:
    line_total: Decimal  # quantity x unit price, before tax
    tax: Decimal


@dataclass(frozen=True)
class Totals:
    lines: list[LineResult]
    subtotal: Decimal
    tax_total: Decimal
    shipping_cost: Decimal
    total: Decimal


def price_line(line: LineInput) -> LineResult:
    if line.quantity <= 0:
        raise PricingError("Quantity must be positive")
    if line.unit_price < 0:
        raise PricingError("Unit price cannot be negative")
    if not (ZERO <= line.tax_rate <= Decimal("1")):
        raise PricingError("Tax rate must be between 0 and 1")
    line_total = money(line.quantity * line.unit_price)
    return LineResult(line_total=line_total, tax=money(line_total * line.tax_rate))


def price_lines(lines: list[LineInput], shipping_cost: Decimal = ZERO) -> Totals:
    if not lines:
        raise PricingError("At least one line item is required")
    if shipping_cost < 0:
        raise PricingError("Shipping cost cannot be negative")
    results = [price_line(line) for line in lines]
    subtotal = sum((r.line_total for r in results), ZERO)
    tax_total = sum((r.tax for r in results), ZERO)
    shipping = money(shipping_cost)
    return Totals(
        lines=results,
        subtotal=money(subtotal),
        tax_total=money(tax_total),
        shipping_cost=shipping,
        total=money(subtotal + tax_total + shipping),
    )


def savings_against(baseline: Decimal, actual: Decimal) -> Decimal:
    """Cost avoided versus a baseline; never negative (overspend is not 'negative savings')."""
    return max(ZERO, money(baseline - actual))
