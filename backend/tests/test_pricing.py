"""Deterministic pricing: the only code allowed to compute money."""
from decimal import Decimal as D

import pytest

from app.services.pricing import LineInput, PricingError, money, price_lines, savings_against


def test_line_totals_tax_and_shipping():
    totals = price_lines(
        [LineInput(D("50"), D("1450.00"), D("0.18")), LineInput(D("3"), D("999.99"), D("0.05"))],
        shipping_cost=D("500"),
    )
    assert [r.line_total for r in totals.lines] == [D("72500.00"), D("2999.97")]
    assert [r.tax for r in totals.lines] == [D("13050.00"), D("150.00")]
    assert totals.subtotal == D("75499.97")
    assert totals.tax_total == D("13200.00")
    assert totals.total == D("89199.97")


def test_rounding_is_half_up_per_line():
    # 0.125 rounds up to 0.13 (banker's rounding would give 0.12)
    totals = price_lines([LineInput(D("1"), D("0.25"), D("0.5"))])
    assert totals.lines[0].tax == D("0.13")
    # fractional quantities (e.g. 2.5 kg)
    assert price_lines([LineInput(D("2.5"), D("3.33"))]).subtotal == D("8.33")


def test_float_noise_never_appears():
    # 0.1 + 0.2 style errors cannot occur with Decimal
    totals = price_lines([LineInput(D("1"), D("0.10")), LineInput(D("1"), D("0.20"))])
    assert totals.total == D("0.30")


@pytest.mark.parametrize("line", [
    LineInput(D("0"), D("10")),
    LineInput(D("-1"), D("10")),
    LineInput(D("1"), D("-5")),
    LineInput(D("1"), D("10"), D("1.5")),
])
def test_invalid_lines_rejected(line):
    with pytest.raises(PricingError):
        price_lines([line])


def test_empty_quotation_and_negative_shipping_rejected():
    with pytest.raises(PricingError):
        price_lines([])
    with pytest.raises(PricingError):
        price_lines([LineInput(D("1"), D("1"))], shipping_cost=D("-1"))


def test_savings_never_negative():
    assert savings_against(D("1000"), D("800")) == D("200.00")
    assert savings_against(D("800"), D("1000")) == D("0")
    assert money("10.005") == D("10.01")
