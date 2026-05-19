from decimal import Decimal

# Per-million-token rates: (prompt_per_1m, completion_per_1m)
_RATES: dict[str, tuple[Decimal, Decimal]] = {
    "gpt-4o": (Decimal("5.00"), Decimal("15.00")),
    "gpt-4o-mini": (Decimal("0.150"), Decimal("0.600")),
    "gpt-4-turbo": (Decimal("10.00"), Decimal("30.00")),
    "gpt-3.5-turbo": (Decimal("0.50"), Decimal("1.50")),
}


def cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> Decimal:
    prompt_rate, completion_rate = _RATES[model]
    return (prompt_rate * prompt_tokens + completion_rate * completion_tokens) / Decimal("1_000_000")
