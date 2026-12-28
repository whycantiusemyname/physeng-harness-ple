# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Physics, SymPy/NumPy/SciPy solver sandbox & SI/USCS dimensional unit verifier.

Provides exact SI/USCS dimensional conversion and isolated subprocess execution
(`run_physics_script_isolated`) so LLM-generated verification code can never
block the asyncio event loop, call `os._exit()`, or OOM the serve container.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import math
import os
import signal
import sys
from typing import Any

# Dimension vector: (Mass M, Length L, Time T, Current I)
Dim = tuple[int, int, int, int]

# Exact unit definitions: unit_key -> (scale_to_SI_base, dimension_vector)
UNIT_TABLE: dict[str, tuple[float, Dim]] = {
    # Dimensionless
    "1": (1.0, (0, 0, 0, 0)),
    "ratio": (1.0, (0, 0, 0, 0)),
    "%": (0.01, (0, 0, 0, 0)),
    # Length (L)
    "m": (1.0, (0, 1, 0, 0)),
    "mm": (1e-3, (0, 1, 0, 0)),
    "cm": (1e-2, (0, 1, 0, 0)),
    "km": (1e3, (0, 1, 0, 0)),
    "in": (0.0254, (0, 1, 0, 0)),
    "ft": (0.3048, (0, 1, 0, 0)),
    "yd": (0.9144, (0, 1, 0, 0)),
    "mi": (1609.344, (0, 1, 0, 0)),
    # Area (L^2)
    "m2": (1.0, (0, 2, 0, 0)),
    "mm2": (1e-6, (0, 2, 0, 0)),
    "cm2": (1e-4, (0, 2, 0, 0)),
    "in2": (0.0254**2, (0, 2, 0, 0)),
    "ft2": (0.3048**2, (0, 2, 0, 0)),
    "acre": (4046.8564224, (0, 2, 0, 0)),
    # Volume (L^3)
    "m3": (1.0, (0, 3, 0, 0)),
    "l": (1e-3, (0, 3, 0, 0)),
    "ft3": (0.3048**3, (0, 3, 0, 0)),
    "in3": (0.0254**3, (0, 3, 0, 0)),
    "gal": (0.003785411784, (0, 3, 0, 0)),
    # Time (T)
    "s": (1.0, (0, 0, 1, 0)),
    "min": (60.0, (0, 0, 1, 0)),
    "hr": (3600.0, (0, 0, 1, 0)),
    "h": (3600.0, (0, 0, 1, 0)),
    # Mass (M)
    "kg": (1.0, (1, 0, 0, 0)),
    "g": (1e-3, (1, 0, 0, 0)),
    "lb": (0.45359237, (1, 0, 0, 0)),
    "lbm": (0.45359237, (1, 0, 0, 0)),
    "tonne": (1000.0, (1, 0, 0, 0)),
    "ton_us": (907.18474, (1, 0, 0, 0)),
    # Force (M L T^-2)
    "n": (1.0, (1, 1, -2, 0)),
    "kn": (1e3, (1, 1, -2, 0)),
    "mn": (1e6, (1, 1, -2, 0)),
    "lbf": (4.4482216152605, (1, 1, -2, 0)),
    "kip": (4448.2216152605, (1, 1, -2, 0)),
    "kips": (4448.2216152605, (1, 1, -2, 0)),
    "kgf": (9.80665, (1, 1, -2, 0)),
    # Pressure / Stress (M L^-1 T^-2)
    "pa": (1.0, (1, -1, -2, 0)),
    "kpa": (1e3, (1, -1, -2, 0)),
    "mpa": (1e6, (1, -1, -2, 0)),
    "gpa": (1e9, (1, -1, -2, 0)),
    "bar": (1e5, (1, -1, -2, 0)),
    "atm": (101325.0, (1, -1, -2, 0)),
    "psi": (6894.757293168361, (1, -1, -2, 0)),
    "ksi": (6894757.293168361, (1, -1, -2, 0)),
    "psf": (47.88025898033584, (1, -1, -2, 0)),
    "ksf": (47880.25898033584, (1, -1, -2, 0)),
    "inwc": (249.08891, (1, -1, -2, 0)),
    "fth2o": (2989.06692, (1, -1, -2, 0)),
    # Line Load / Distributed Force (M T^-2)
    "n/m": (1.0, (1, 0, -2, 0)),
    "kn/m": (1e3, (1, 0, -2, 0)),
    "plf": (4.4482216152605 / 0.3048, (1, 0, -2, 0)),
    "klf": (4448.2216152605 / 0.3048, (1, 0, -2, 0)),
    "lbf/ft": (4.4482216152605 / 0.3048, (1, 0, -2, 0)),
    "kip/ft": (4448.2216152605 / 0.3048, (1, 0, -2, 0)),
    # Moment / Torque / Energy (M L^2 T^-2)
    "j": (1.0, (1, 2, -2, 0)),
    "kj": (1e3, (1, 2, -2, 0)),
    "mj": (1e6, (1, 2, -2, 0)),
    "wh": (3600.0, (1, 2, -2, 0)),
    "kwh": (3.6e6, (1, 2, -2, 0)),
    "btu": (1055.05585262, (1, 2, -2, 0)),
    "n*m": (1.0, (1, 2, -2, 0)),
    "kn*m": (1e3, (1, 2, -2, 0)),
    "lbf*ft": (4.4482216152605 * 0.3048, (1, 2, -2, 0)),
    "kip*ft": (4448.2216152605 * 0.3048, (1, 2, -2, 0)),
    "kip*in": (4448.2216152605 * 0.0254, (1, 2, -2, 0)),
    # Power / Cooling Load (M L^2 T^-3)
    "w": (1.0, (1, 2, -3, 0)),
    "kw": (1e3, (1, 2, -3, 0)),
    "mw": (1e6, (1, 2, -3, 0)),
    "hp": (745.6998715822702, (1, 2, -3, 0)),
    "btu/hr": (1055.05585262 / 3600.0, (1, 2, -3, 0)),
    "tr": (3516.8528420667, (1, 2, -3, 0)),
    "ton_ref": (3516.8528420667, (1, 2, -3, 0)),
    # Volumetric Flow (L^3 T^-1)
    "m3/s": (1.0, (0, 3, -1, 0)),
    "l/s": (1e-3, (0, 3, -1, 0)),
    "l/min": (1e-3 / 60.0, (0, 3, -1, 0)),
    "gpm": (0.003785411784 / 60.0, (0, 3, -1, 0)),
    "cfm": ((0.3048**3) / 60.0, (0, 3, -1, 0)),
    "cfs": (0.3048**3, (0, 3, -1, 0)),
    # Velocity (L T^-1)
    "m/s": (1.0, (0, 1, -1, 0)),
    "ft/s": (0.3048, (0, 1, -1, 0)),
    "fpm": (0.3048 / 60.0, (0, 1, -1, 0)),
    "mph": (0.44704, (0, 1, -1, 0)),
    # Density / Unit Weight
    "kg/m3": (1.0, (1, -3, 0, 0)),
    "pcf_mass": (0.45359237 / (0.3048**3), (1, -3, 0, 0)),
    "kn/m3": (1e3, (1, -2, -2, 0)),
    "pcf": (4.4482216152605 / (0.3048**3), (1, -2, -2, 0)),
    # Electrical
    "v": (1.0, (1, 2, -3, -1)),
    "kv": (1e3, (1, 2, -3, -1)),
    "a": (1.0, (0, 0, 0, 1)),
    "ka": (1e3, (0, 0, 0, 1)),
    "ohm": (1.0, (1, 2, -3, -2)),
    "va": (1.0, (1, 2, -3, 0)),
    "kva": (1e3, (1, 2, -3, 0)),
    "mva": (1e6, (1, 2, -3, 0)),
    "hz": (1.0, (0, 0, -1, 0)),
}


def _norm_unit(u: str) -> str:
  return u.strip().lower().replace("^", "").replace(" ", "")


def convert_unit(value: float, from_unit: str, to_unit: str) -> dict[str, Any]:
  """Converts `value` between dimensionally compatible engineering units."""
  fu = _norm_unit(from_unit)
  tu = _norm_unit(to_unit)
  temp_units = {"c", "degc", "f", "degf", "k"}
  if fu in temp_units and tu in temp_units:
    k = (
        value + 273.15
        if fu in ("c", "degc")
        else ((value - 32.0) * 5.0 / 9.0 + 273.15 if fu in ("f", "degf") else value)
    )
    out = (
        k - 273.15
        if tu in ("c", "degc")
        else ((k - 273.15) * 9.0 / 5.0 + 32.0 if tu in ("f", "degf") else k)
    )
    return {
        "ok": True,
        "input": value,
        "from_unit": from_unit,
        "to_unit": to_unit,
        "result": out,
        "dimension": "Temperature",
    }

  if fu not in UNIT_TABLE:
    return {"ok": False, "error": f"Unknown source unit: {from_unit!r}"}
  if tu not in UNIT_TABLE:
    return {"ok": False, "error": f"Unknown target unit: {to_unit!r}"}
  s_from, dim_from = UNIT_TABLE[fu]
  s_to, dim_to = UNIT_TABLE[tu]
  if dim_from != dim_to:
    return {
        "ok": False,
        "error": (
            f"Dimensional mismatch: {from_unit!r} has dim(M,L,T,I)={dim_from} "
            f"but {to_unit!r} has dim(M,L,T,I)={dim_to}"
        ),
    }
  converted = value * (s_from / s_to)
  return {
      "ok": True,
      "input": value,
      "from_unit": from_unit,
      "to_unit": to_unit,
      "result": converted,
      "dimension_MLTI": list(dim_from),
  }


def check_safety_factor(
    capacity: float,
    demand: float,
    required_sf: float = 1.0,
    unit: str = "",
) -> dict[str, Any]:
  """Checks engineering capacity-to-demand ratio (DCR & SF)."""
  if demand < 0 or capacity < 0:
    return {"ok": False, "error": "capacity and demand must be non-negative"}
  if demand == 0:
    return {
        "ok": True,
        "pass": True,
        "safety_factor": math.inf,
        "dcr": 0.0,
        "unit": unit,
    }
  sf = capacity / demand
  dcr = demand / capacity if capacity > 0 else math.inf
  return {
      "ok": True,
      "pass": sf >= required_sf - 1e-12,
      "safety_factor": round(sf, 6),
      "required_sf": required_sf,
      "dcr": round(dcr, 6),
      "margin_pct": round((sf / required_sf - 1.0) * 100.0, 3) if required_sf > 0 else 0.0,
      "unit": unit,
  }


def run_physics_script(code: str) -> dict[str, Any]:
  """Executes a Python verification script in the current process (used by child runner & tests)."""
  namespace: dict[str, Any] = {
      "math": math,
      "convert_unit": convert_unit,
      "check_safety_factor": check_safety_factor,
  }
  for mod_name, alias in (
      ("numpy", "np"),
      ("scipy", "scipy"),
      ("sympy", "sp"),
  ):
    try:
      namespace[alias] = __import__(mod_name)
    except ImportError:
      pass

  stdout_buf = io.StringIO()
  stderr_buf = io.StringIO()
  try:
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
      exec(compile(code, "<physics_sandbox>", "exec"), namespace, namespace)  # noqa: S102
    result_obj = namespace.get("RESULT")
    return {
        "ok": True,
        "stdout": stdout_buf.getvalue(),
        "stderr": stderr_buf.getvalue(),
        "result": repr(result_obj) if result_obj is not None else None,
    }
  except AssertionError as exc:
    return {
        "ok": False,
        "assertion_failed": True,
        "error": f"AssertionError: {exc}",
        "stdout": stdout_buf.getvalue(),
        "stderr": stderr_buf.getvalue(),
    }
  except BaseException as exc:  # pylint: disable=broad-exception-caught
    return {
        "ok": False,
        "error": f"{type(exc).__name__}: {exc}",
        "stdout": stdout_buf.getvalue(),
        "stderr": stderr_buf.getvalue(),
    }


def _cli_worker() -> None:
  """Subprocess entrypoint invoked by `run_physics_script_isolated`."""
  try:
    import resource  # pylint: disable=import-outside-toplevel

    mem_bytes = 1536 * 1024 * 1024  # 1.5 GiB cap inside 4 GB serve container
    with contextlib.suppress(OSError, ValueError):
      resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    with contextlib.suppress(OSError, ValueError):
      resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
  except ImportError:
    pass
  code = sys.stdin.read()
  out = run_physics_script(code)
  sys.stdout.write(json.dumps(out, ensure_ascii=False))
  sys.stdout.flush()


async def run_physics_script_isolated(
    code: str, timeout_sec: float = 60.0
) -> dict[str, Any]:
  """Runs `verify_physics` in a hard-bounded subprocess (non-blocking & OOM/exit-safe)."""
  repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
  env = {
      "PATH": os.environ.get("PATH", ""),
      "PYTHONPATH": repo_root,
      "PYTHONIOENCODING": "utf-8",
      "OPENBLAS_NUM_THREADS": "1",
      "OMP_NUM_THREADS": "1",
  }
  if os.name == "nt":
    for k in ("SYSTEMROOT", "TEMP", "TMP"):
      if k in os.environ:
        env[k] = os.environ[k]

  kwargs: dict[str, Any] = {}
  if os.name != "nt":
    kwargs["start_new_session"] = True

  proc = await asyncio.create_subprocess_exec(
      sys.executable,
      "-c",
      "from ple_harness.tools.physics_sandbox import _cli_worker; _cli_worker()",
      stdin=asyncio.subprocess.PIPE,
      stdout=asyncio.subprocess.PIPE,
      stderr=asyncio.subprocess.PIPE,
      env=env,
      **kwargs,
  )

  def _kill_tree() -> None:
    if proc.returncode is not None:
      return
    with contextlib.suppress(ProcessLookupError, OSError):
      if os.name != "nt":
        os.killpg(proc.pid, signal.SIGKILL)
      else:
        proc.kill()

  try:
    stdout, stderr = await asyncio.wait_for(
        proc.communicate(code.encode("utf-8")),
        timeout=max(1.0, float(timeout_sec)),
    )
  except asyncio.TimeoutError:
    _kill_tree()
    with contextlib.suppress(Exception):
      await asyncio.wait_for(proc.wait(), timeout=2.0)
    return {
        "ok": False,
        "error": f"physics script timed out after {timeout_sec:.0f}s and was terminated",
    }
  except asyncio.CancelledError:
    _kill_tree()
    raise

  raw_out = stdout.decode("utf-8", errors="replace").strip()
  if raw_out:
    try:
      return json.loads(raw_out)
    except ValueError:
      pass
  err_txt = stderr.decode("utf-8", errors="replace").strip()
  return {
      "ok": False,
      "error": f"physics subprocess exited with code {proc.returncode}: {err_txt[:500] or raw_out[:500]}",
  }
