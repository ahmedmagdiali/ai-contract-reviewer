"""Estimated cost of an AI request, from configurable per-model prices.

Prices are USD per 1M tokens. The defaults below are OpenAI's list prices as checked on
2026-11-30 (see docs/CHAT_MODEL_EVALUATION.md for sources); operators override or extend them with
AI_MODEL_PRICES, e.g. AI_MODEL_PRICES='{"gpt-5-mini": {"input": 0.25, "cached_input": 0.025, "output": 2.0}}'.
A dated snapshot ("gpt-5-mini-2025-08-07") uses the price of its base name. Unknown models, and
requests whose token counts are unknown, have no estimate (None), never a guessed one.
"""

from pydantic import BaseModel


class ModelPrice(BaseModel):
    input: float
    cached_input: float
    output: float


DEFAULT_PRICES: dict[str, ModelPrice] = {
    "gpt-5-mini": ModelPrice(input=0.25, cached_input=0.025, output=2.00),
    "gpt-5-nano": ModelPrice(input=0.05, cached_input=0.005, output=0.40),
    "gpt-5.4-mini": ModelPrice(input=0.75, cached_input=0.075, output=4.50),
    "gpt-5.4-nano": ModelPrice(input=0.20, cached_input=0.02, output=1.25),
    "gpt-6-luna": ModelPrice(input=0.10, cached_input=0.01, output=0.50),
}


def price_for(model: str, overrides: dict[str, ModelPrice] | None = None) -> ModelPrice | None:
    prices = {**DEFAULT_PRICES, **(overrides or {})}
    if model in prices:
        return prices[model]
    # Longest base name that the model id extends with a dated suffix.
    candidates = [name for name in prices if model.startswith(f"{name}-") and model[len(name) + 1 : len(name) + 2].isdigit()]
    return prices[max(candidates, key=len)] if candidates else None


def estimate_cost_usd(
    model: str,
    *,
    input_tokens: int | None,
    cached_input_tokens: int | None,
    output_tokens: int | None,
    overrides: dict[str, ModelPrice] | None = None,
) -> float | None:
    price = price_for(model, overrides)
    if price is None or input_tokens is None or output_tokens is None:
        return None
    cached = min(cached_input_tokens or 0, input_tokens)
    total = (input_tokens - cached) * price.input + cached * price.cached_input + output_tokens * price.output
    return round(total / 1_000_000, 6)
