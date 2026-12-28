# Copyright 2026 PhysEng-Harness Contributors
# SPDX-License-Identifier: Apache-2.0
"""Per-request Stage 2 token accounting, separate from unmetered calls.

Source: Kaggle competition discussion 761530, staff table and limit clarification.
Do not interpret an estimate as a bill. Prompt tokens already include cache reads.
An N/A cached price receives no discount. Unknown routes stay unpriced.
"""
from __future__ import annotations

import dataclasses
from typing import Any

# (input_per_1M, output_per_1M, cached_input_per_1M) in USD
STAGE2_PRICING_USD: dict[str, tuple[float, float, float]] = {
    "gemini-4-neon": (3.00, 15.00, 0.15),
    "gemini-4-carbon": (4.00, 20.00, 0.20),
    "gemini-4-hydrogen": (1.50, 7.50, 0.075),
    "gemini-4-argon": (4.00, 20.00, 0.20),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "gemini-3.8-flash": (1.50, 7.50, 0.15),
    "gemini-3.1-pro-preview": (2.00, 12.00, 0.20),
    "glm-5.2": (1.40, 4.40, 0.14),
    "llama-4-maverick": (0.35, 1.15, 0.35),
    "gemma-4-26b": (0.15, 0.60, 0.015),
    "gpt-oss-120b": (0.09, 0.36, 0.09),
}

TOKEN_LIMIT = 100_000_000
# Leave headroom for the gateway tokenizer, retries and the final response.
PACKAGE_AT = 80_000_000
SOFT_LIMIT = 98_000_000


def pricing_for_model(model_name: str, prompt: int = 0) -> tuple[float, float, float] | None:
  """Return input, output and cache prices for ONE request, or no quote."""
  key = (model_name or "").strip().lower().removeprefix("google-cloud/")
  if key == "gemini-3.1-pro-preview" and prompt > 200_000:
    return (4.00, 18.00, 0.40)
  return STAGE2_PRICING_USD.get(key)


def price_nano_usd(model: str, inp: int, out: int, cached: int) -> int | None:
  """Integer billionths of a dollar. Aggregate only for flat-rate models."""
  if not all(type(v) is int and v >= 0 for v in (inp, out, cached)) or cached > inp:
    raise ValueError("expected nonnegative integer tokens with cache <= input")
  rates = pricing_for_model(model, inp)
  if rates is None:
    return None
  uncached_price, out_price, cached_price = (round(p * 1000) for p in rates)
  return (inp - cached) * uncached_price + out * out_price + cached * cached_price


@dataclasses.dataclass
class CostTracker:
  """One task-wide ledger shared by worker, summaries, probes and reviewer."""

  model_name: str
  calls: int = 0
  input_tokens: int = 0
  output_tokens: int = 0
  cache_read_tokens: int = 0
  unmetered_attempts: int = 0
  unmetered_reserve: int = 0
  by_phase: dict[str, dict[str, int]] = dataclasses.field(default_factory=dict)

  def record(self, input_tokens: int, output_tokens: int,
             cache_read_tokens: int = 0, phase: str = "worker") -> float | None:
    inp = max(0, int(input_tokens))
    out = max(0, int(output_tokens))
    cached = min(inp, max(0, int(cache_read_tokens)))
    cost = price_nano_usd(self.model_name, inp, out, cached)
    self.calls += 1
    self.input_tokens += inp
    self.output_tokens += out
    self.cache_read_tokens += cached
    bucket = self.by_phase.setdefault(
        phase, dict(calls=0, input_tokens=0, output_tokens=0, cache_read_tokens=0, nano_usd=0)
    )
    for name, amount in (("calls", 1), ("input_tokens", inp), ("output_tokens", out),
                         ("cache_read_tokens", cached), ("nano_usd", cost or 0)):
      bucket[name] += amount
    return None if cost is None else cost / 1e9

  def reserve_unknown(self, tokens: int) -> None:
    """Account locally for an attempt with no usage. Never fabricate protocol frames."""
    self.unmetered_attempts += 1
    self.unmetered_reserve += max(0, int(tokens))

  @property
  def accounted_tokens(self) -> int:
    return self.input_tokens + self.output_tokens + self.unmetered_reserve

  @property
  def total_usd(self) -> float | None:
    if pricing_for_model(self.model_name) is None:
      return None
    return sum(b["nano_usd"] for b in self.by_phase.values()) / 1e9

  @property
  def cache_hit_rate(self) -> float:
    return self.cache_read_tokens / self.input_tokens if self.input_tokens else 0.0

  def summary(self) -> dict[str, Any]:
    total = self.total_usd
    phases: dict[str, dict[str, int | float | None]] = {}
    for phase, row in self.by_phase.items():
      phases[phase] = {k: v for k, v in row.items() if k != "nano_usd"}
      phases[phase]["usd"] = None if total is None else round(row["nano_usd"] / 1e9, 6)
    return {
        "model": self.model_name, "calls": self.calls,
        "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
        "cache_read_tokens": self.cache_read_tokens,
        "cache_hit_pct": round(self.cache_hit_rate * 100.0, 2),
        "estimated_usd": None if total is None else round(total, 4),
        "price_basis": "unpriced" if total is None else "Kaggle 761530, reported usage only",
        "unmetered_attempts": self.unmetered_attempts,
        "unmetered_token_reserve": self.unmetered_reserve,
        "budget_tokens": self.accounted_tokens, "by_phase": phases,
    }
