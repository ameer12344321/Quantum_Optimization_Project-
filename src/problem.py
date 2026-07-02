"""Problem definition for money-routing cost optimization.

We model the "money routing" problem as a *payment -> route assignment*:
each payment (a flow of funds, e.g. grouped by currency / corridor) must be
sent through exactly one of several available payment routes (PSPs / rails /
correspondent banks). Every route charges a per-payment processing fee, and
concentrating volume on one route incurs a congestion / liquidity cost. The
goal is to assign payments to routes so the total (fees + congestion) is
minimized.

This module only holds the *data* and index helpers. The mathematical
encoding lives in ``qubo.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Union

import numpy as np

# --- Model / objective coefficients (single source of truth) ---------------
# The total routing cost we minimize is:
#     total = processing_fees + LAMBDA * sum_r (load_r)^2
# where load_r is the total volume pushed through route r. The quadratic term
# is a *real* operational cost (congestion / liquidity strain that grows as you
# concentrate volume on one rail), NOT a soft proxy for a hard constraint --
# so the classical solver and the QUBO optimize the exact same quantity.
DEFAULT_LAMBDA = 0.02
# One-hot penalty weight for "exactly one route per payment". Must dominate any
# realizable objective difference so the constraint is effectively hard.
DEFAULT_A = 50.0


@dataclass
class ProblemInstance:
    """A single money-routing instance.

    Attributes
    ----------
    n_payments : int
        Number of payments (flows) that must each be routed.
    n_routes : int
        Number of available payment routes.
    cost : np.ndarray, shape (n_payments, n_routes)
        ``cost[i, r]`` is the processing fee (in currency units) to send
        payment ``i`` through route ``r``.
    volume : np.ndarray, shape (n_payments,)
        ``volume[i]`` is the size of payment ``i`` (amount / txn count) that
        drives the per-route congestion cost.
    route_names : list[str]
        Human-readable labels for the routes.
    lam : float
        The congestion weight LAMBDA for this instance (auto-scaled for large
        instances so congestion stays comparable to fees). Travels with the
        instance so every solver optimizes the identical objective.
    """

    n_payments: int
    n_routes: int
    cost: np.ndarray
    volume: np.ndarray
    route_names: List[str]
    lam: float = DEFAULT_LAMBDA

    @property
    def n_vars(self) -> int:
        """Number of binary decision variables (one per payment-route pair)."""
        return self.n_payments * self.n_routes

    @property
    def total_volume(self) -> float:
        return float(np.sum(self.volume))


def var_index(i: int, r: int, n_routes: int) -> int:
    """Flat index of decision variable x[i, r] in a length-(n_payments*n_routes) vector."""
    return i * n_routes + r


def _route_name(r: int, n_routes: int) -> str:
    """RouteA/B/C for small M (nicer output); R00.. for large M."""
    if n_routes <= 26:
        return f"Route{chr(65 + r)}"
    return f"R{r:02d}"


def auto_lambda(cost: np.ndarray, volume: np.ndarray, n_routes: int) -> float:
    """Pick LAMBDA so the congestion term is comparable to the fee term.

    Balanced congestion ~ LAMBDA * total_vol^2 / M; typical total fees ~ N * mean_fee.
    Setting them equal gives LAMBDA ~ mean_fee * M / (N * mean_vol^2).
    """
    n_payments = cost.shape[0]
    mean_fee = float(np.mean(cost))
    mean_vol_sq = float(np.mean(volume ** 2))
    return mean_fee * n_routes / (n_payments * mean_vol_sq)


def make_instance(
    n_payments: int = 4,
    n_routes: int = 3,
    seed: int = 42,
    lam: Optional[Union[float, str]] = None,
) -> ProblemInstance:
    """Build a fixed, reproducible N-payment x M-route instance.

    Fees are structured so cheaper routes are cheapest for most payments, so a
    naive "cheapest fee" router piles volume onto a few routes. Congestion cost
    grows with the square of a route's load, so the true optimum spreads volume.
    This keeps the optimization non-trivial and lets the optimizer beat greedy.

    lam:
        None    -> use DEFAULT_LAMBDA (preserves the validated small demo).
        "auto"  -> auto-scale so congestion is comparable to fees at any size.
        float   -> use that value.
    """
    rng = np.random.default_rng(seed)
    route_names = [_route_name(r, n_routes) for r in range(n_routes)]

    # Per-route base fee levels rising from cheap to expensive, plus per-payment
    # jitter so payments differ. Scales to any M.
    base = np.linspace(1.0, 3.0, n_routes)
    jitter = rng.uniform(-0.3, 0.3, size=(n_payments, n_routes))
    cost = np.round(base[None, :] + jitter, 2)

    # Payment volumes in "units" (e.g. tens of thousands of USD), 1..6.
    volume = rng.integers(1, 7, size=n_payments).astype(float)

    if lam is None:
        resolved_lam = DEFAULT_LAMBDA
    elif isinstance(lam, str) and lam == "auto":
        resolved_lam = auto_lambda(cost, volume, n_routes)
    else:
        resolved_lam = float(lam)

    return ProblemInstance(
        n_payments=n_payments,
        n_routes=n_routes,
        cost=cost,
        volume=volume,
        route_names=route_names,
        lam=resolved_lam,
    )


def decode(bitstring: Sequence[int], problem: ProblemInstance) -> Dict[int, int]:
    """Decode a flat bitstring into a ``{payment_index: route_index}`` mapping.

    If a payment has zero or multiple bits set (a constraint violation), we
    record ``-1`` for that payment so callers can flag infeasibility.
    """
    assignment: Dict[int, int] = {}
    for i in range(problem.n_payments):
        chosen = [
            r
            for r in range(problem.n_routes)
            if bitstring[var_index(i, r, problem.n_routes)] == 1
        ]
        assignment[i] = chosen[0] if len(chosen) == 1 else -1
    return assignment


def assignment_to_bitstring(assignment: Dict[int, int], problem: ProblemInstance) -> np.ndarray:
    """Inverse of :func:`decode` for a valid one-route-per-payment assignment."""
    x = np.zeros(problem.n_vars, dtype=int)
    for i, r in assignment.items():
        if r >= 0:
            x[var_index(i, r, problem.n_routes)] = 1
    return x


def routing_fee(assignment: Dict[int, int], problem: ProblemInstance) -> float:
    """Total processing fee of a one-route-per-payment assignment."""
    return float(sum(problem.cost[i, r] for i, r in assignment.items() if r >= 0))


def route_loads(assignment: Dict[int, int], problem: ProblemInstance) -> np.ndarray:
    """Total volume landing on each route under an assignment."""
    loads = np.zeros(problem.n_routes)
    for i, r in assignment.items():
        if r >= 0:
            loads[r] += problem.volume[i]
    return loads


def congestion_cost(
    assignment: Dict[int, int],
    problem: ProblemInstance,
    lam: Optional[float] = None,
) -> float:
    """Congestion / liquidity cost: LAMBDA * sum_r (load_r)^2."""
    if lam is None:
        lam = problem.lam
    loads = route_loads(assignment, problem)
    return float(lam * np.sum(loads ** 2))


def total_cost(
    assignment: Dict[int, int],
    problem: ProblemInstance,
    lam: Optional[float] = None,
) -> float:
    """The quantity being optimized: processing fees + congestion cost.

    This is the single source of truth for "cost" -- the QUBO, the classical
    exact solver, and the validator all evaluate this same function so they are
    guaranteed to be optimizing the same objective.
    """
    if lam is None:
        lam = problem.lam
    return routing_fee(assignment, problem) + congestion_cost(assignment, problem, lam)
