"""Estimated AI cost.

The free tier costs nothing, so these are *estimates at list price*, used to show what the same
traffic would cost on a paid plan. Prices are USD per 1 million tokens and can be overridden in
one place. Cost is computed with Decimal, like every other money figure in the app."""
from decimal import Decimal

PER_MILLION = Decimal(1_000_000)

# (input, output) USD per 1M tokens. Assumed list prices; adjust when the provider's price changes.
MODEL_PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "gemini-3.5-flash": (Decimal("0.30"), Decimal("2.50")),
    "gemini-3.5-flash-lite": (Decimal("0.10"), Decimal("0.40")),
    "gemini-embedding-2": (Decimal("0.15"), Decimal("0")),
    "mock": (Decimal("0"), Decimal("0")),
}
DEFAULT_PRICE = (Decimal("0.30"), Decimal("2.50"))


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    price_in, price_out = MODEL_PRICES.get(model, DEFAULT_PRICE)
    cost = (Decimal(input_tokens) * price_in + Decimal(output_tokens) * price_out) / PER_MILLION
    return cost.quantize(Decimal("0.000001"))
