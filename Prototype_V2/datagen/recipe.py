"""Normative synthetic-data generation recipe (SYNTHETIC_DATA_SPEC section 4).

The default recipe must reproduce V1's ``make_instance`` bit-for-bit:

    rng = np.random.default_rng(seed)
    base = np.linspace(1.0, 3.0, M)
    jitter = rng.uniform(-0.3, 0.3, size=(N, M))      # drawn FIRST
    fee = np.round(base[None, :] + jitter, 2)
    volume = rng.integers(1, 7, size=N).astype(float)  # drawn SECOND
    lam_auto = mean(fee) * M / (N * mean(volume**2))

Edge cases (spec section 7) each deviate in exactly one way. The RNG draw
*order* is always preserved (jitter first, volume second) so the parts of an
edge instance that do not deviate stay identical to the default recipe.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from v2core.problem import auto_lambda

GENERATOR_VERSION = "2.0.0"
SCHEMA_VERSION = "1.0"
DEFAULT_FIXED_LAMBDA = 0.02

EDGE_CASES = (
    "E1_uniform_fees",   # all fees equal: single base fee, jitter zeroed
    "E2_flat_routes",    # base_fee identical for all routes, jitter kept
    "E3_vol_skew",       # one payment with volume 60, rest 1..6
    "E4_fee_ties",       # fees rounded to 1 dp so exact ties are common
    "E5_single_cheap",   # route 0 fee 0.1 for all payments, others >= 3
    "E6_tiny",           # minimal sizes (1x1 / 2x2); default recipe otherwise
)


@dataclass(frozen=True)
class GeneratedArrays:
    """The four arrays + resolved lambda that fully define one instance."""

    base_fee: np.ndarray   # (M,)  routes.csv base_fee column
    fee: np.ndarray        # (N, M) fees.csv, already rounded
    volume: np.ndarray     # (N,)  payments.csv, integer-valued floats
    lam: float
    lambda_mode: str       # "auto" | "fixed"


def route_names(n_routes: int) -> list:
    """'RouteA'..'RouteZ' when M <= 26, else zero-padded 'R00', 'R01', ..."""
    if n_routes <= 26:
        return [f"Route{chr(65 + r)}" for r in range(n_routes)]
    width = max(2, len(str(n_routes - 1)))
    return [f"R{r:0{width}d}" for r in range(n_routes)]


def generate_arrays(
    n_payments: int,
    n_routes: int,
    seed: int,
    lambda_mode: str = "auto",
    lambda_value: float = None,
    edge_case: str = None,
) -> GeneratedArrays:
    """Generate one instance's arrays from the normative seeded recipe."""
    if edge_case is not None and edge_case not in EDGE_CASES:
        raise ValueError(f"unknown edge_case {edge_case!r}; expected one of {EDGE_CASES}")

    rng = np.random.default_rng(seed)

    # Base fee levels per route.
    if edge_case in ("E1_uniform_fees", "E2_flat_routes"):
        base = np.full(n_routes, 2.0)
    elif edge_case == "E5_single_cheap":
        # Start high enough that even -0.3 jitter keeps non-cheap routes >= 3.0.
        base = np.linspace(3.4, 5.0, n_routes)
    else:
        base = np.linspace(1.0, 3.0, n_routes)

    # Per-cell jitter -- always DRAWN first so the RNG stream matches the
    # default recipe even when an edge case discards the values.
    jitter = rng.uniform(-0.3, 0.3, size=(n_payments, n_routes))
    if edge_case == "E1_uniform_fees":
        jitter = np.zeros_like(jitter)

    decimals = 1 if edge_case == "E4_fee_ties" else 2
    fee = np.round(base[None, :] + jitter, decimals)

    # Volumes drawn SECOND (order matters for reproducibility).
    volume = rng.integers(1, 7, size=n_payments).astype(float)
    if edge_case == "E3_vol_skew":
        volume[0] = 60.0

    if edge_case == "E5_single_cheap":
        base = base.copy()
        base[0] = 0.10
        fee[:, 0] = 0.10

    # Lambda resolved AFTER all edge deviations, from the final arrays.
    if lambda_mode == "fixed":
        lam = DEFAULT_FIXED_LAMBDA if lambda_value is None else float(lambda_value)
    elif lambda_mode == "auto":
        lam = auto_lambda(fee, volume, n_routes)
    else:
        raise ValueError(f"lambda_mode must be 'auto' or 'fixed', got {lambda_mode!r}")

    return GeneratedArrays(
        base_fee=base, fee=fee, volume=volume, lam=lam, lambda_mode=lambda_mode
    )
