# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Environment-driven configuration, ablation switches, and model quirk guards."""

from __future__ import annotations

import dataclasses
import os

RESPONSES_API_PREFIXES = ("gpt-6",)


def _flag(name: str, default: bool) -> bool:
  raw = os.environ.get(name)
  if raw is None or raw == "":
    return default
  return raw.strip().lower() not in ("0", "false", "no", "off")


def _int_env(name: str, default: int) -> int:
  raw = os.environ.get(name)
  if raw is None or not raw.strip():
    return default
  try:
    return int(raw.strip())
  except ValueError:
    return default


def resolve_reasoning_effort(model_name: str, requested: str) -> str | None:
  """Resolves safe `reasoning_effort` for the active model family.

  CRITICAL (Stage 2 PLE Gateway / `effort_default.py`):
  When `requested == "auto"`, we return `None` (omit `reasoning_effort` from the
  request) so the official Stage 2 gateway and `kit/model_proxy` automatically
  inject each model's true highest reasoning tier:
    - `XHIGH` for Gemini 4 Neon, Gemini 4 Hydrogen & Gemini Helium (explicit `"high"` would
      DOWNGRADE Neon/Hydrogen!),
    - `HIGH` for Gemini 4 Carbon / Argon / 3.8 Flash / 3.1 Pro,
    - `max` for Claude Opus 5.5 & GLM 5.2.
  When the user explicitly requests a tier (`low`, `medium`, `high`, `max`) for
  efficiency ablations, we guard Gemini models against unsupported `"max"`.
  """
  req = (requested or "auto").strip().lower()
  if req in ("auto", "default", "none", "off", "disabled"):
    return None
  lower = (model_name or "").lower()
  if "gemini" in lower and req == "max":
    return "high"
  return req


@dataclasses.dataclass(frozen=True)
class HarnessConfig:
  """Runtime harness settings and zero-code ablation switches."""

  model_name: str
  model_base_url: str | None
  model_api_key: str
  reasoning_effort: str | None
  enable_preflight: bool = True
  enable_planner: bool = False  # Use an initial worker ledger by default.
  enable_domain_tools: bool = True
  enable_vision: bool = True
  enable_subtasks: bool = True
  enable_verifier: bool = True
  enable_deliverable_gate: bool = True
  max_verify_rounds: int = 1
  # Start compaction at 75% of an assumed 1M context,
  # automatically scaled down if a smaller context window is learned from a 400 error.
  compact_at_tokens: int = 750_000
  max_output_tokens: int = 32_000
  http_timeout_sec: int = 1800
  bash_spill_bytes: int = 33_000
  tool_result_chars: int = 32_000
  direct_mcp_chars: int = 40_000
  max_tools: int = 128
  keep_recent_results: int = 16
  plan_time_share: float = 0.08
  verify_time_share: float = 0.18
  checkpoint_elapsed_share: float = 0.80
  finish_margin_sec: int = 300
  min_step_sec: int = 120
  max_turns_planner: int = 20
  max_turns_worker: int = 400
  max_turns_verifier: int = 36
  max_turns_subtask: int = 25
  max_subtasks: int = 6
  log_level: str = "info"

  @property
  def is_claude(self) -> bool:
    return "claude" in self.model_name.lower()

  @property
  def is_gemini(self) -> bool:
    return "gemini" in self.model_name.lower()

  @property
  def use_responses_default(self) -> bool:
    return self.model_name.lower().startswith(RESPONSES_API_PREFIXES)

  @classmethod
  def from_env(cls) -> HarnessConfig:
    model_name = (
        os.environ.get("MODEL_NAME")
        or os.environ.get("OPENAI_MODEL")
        or "gemini-4-neon"
    )
    base_url = (
        os.environ.get("MODEL_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or None
    )
    api_key = (
        os.environ.get("MODEL_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or "none"
    )
    effort = resolve_reasoning_effort(
        model_name, os.environ.get("REASONING_EFFORT", "auto")
    )
    return cls(
        model_name=model_name,
        model_base_url=base_url,
        model_api_key=api_key,
        reasoning_effort=effort,
        enable_preflight=_flag("ENABLE_PREFLIGHT", True),
        enable_planner=_flag("ENABLE_PLANNER", False),
        enable_domain_tools=_flag("ENABLE_DOMAIN_TOOLS", True),
        enable_vision=_flag("ENABLE_VISION", True),
        enable_subtasks=_flag("ENABLE_SUBTASKS", True),
        enable_verifier=_flag("ENABLE_VERIFIER", True),
        enable_deliverable_gate=_flag("ENABLE_DELIVERABLE_GATE", True),
        max_verify_rounds=max(0, _int_env("MAX_VERIFY_ROUNDS", 1)),
        compact_at_tokens=max(8_000, _int_env("COMPACT_AT_TOKENS", 750_000)),
        max_output_tokens=max(1_024, _int_env("MAX_OUTPUT_TOKENS", 32_000)),
        http_timeout_sec=max(60, _int_env("HTTP_TIMEOUT_SEC", 1800)),
        max_turns_worker=max(10, _int_env("MAX_TURNS_WORKER", 400)),
        log_level=(os.environ.get("LOG_LEVEL", "info").strip().lower()),
    )
