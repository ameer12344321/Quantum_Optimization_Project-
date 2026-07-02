"""Deterministic file rendering (SYNTHETIC_DATA_SPEC section 3).

Every file is rendered to a full content string first, then written with LF
line endings. The validator byte-compares REGENERATED content (same renderers)
against what is on disk, so any formatting drift is caught immediately.

Formatting rules (stable across runs and platforms):
- payments.csv volume:  "{v:.1f}"   -> "5.0", "60.0"
- routes.csv base_fee:  repr(float) -> shortest round-trip decimal, e.g.
                        "1.6666666666666667" (deterministic in CPython/IEEE754)
- fees.csv fee:         "{f:.2f}"   -> exactly 2 decimal places
- instance.json:        json.dumps(indent=2), lambda_value at full precision
- all files:            UTF-8, comma delimiter, dot decimal, LF, header row
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def render_payments_csv(volume: np.ndarray) -> str:
    lines = ["payment_id,volume"]
    for i, v in enumerate(volume):
        lines.append(f"{i},{float(v):.1f}")
    return "\n".join(lines) + "\n"


def render_routes_csv(base_fee: np.ndarray, names: list) -> str:
    lines = ["route_id,route_name,base_fee"]
    for r, (b, name) in enumerate(zip(base_fee, names)):
        lines.append(f"{r},{name},{repr(float(b))}")
    return "\n".join(lines) + "\n"


def render_fees_csv(fee: np.ndarray) -> str:
    n_payments, n_routes = fee.shape
    lines = ["payment_id,route_id,fee"]
    for i in range(n_payments):
        for r in range(n_routes):
            lines.append(f"{i},{r},{fee[i, r]:.2f}")
    return "\n".join(lines) + "\n"


def render_instance_json(meta: dict) -> str:
    return json.dumps(meta, indent=2) + "\n"


def write_text(path: Path, content: str) -> None:
    """Write UTF-8 with LF endings regardless of platform (Windows-safe)."""
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(content)
