"""Classical optimizers: ground-truth (small), lower bound (any size), baseline.

All solvers optimize / bound the SAME objective the QUBO encodes --
``total_cost`` (fees + congestion) from ``problem.py`` -- so quantum and
annealing results can be validated apples-to-apples.

- ``brute_force_exact``: enumerate every one-route-per-payment assignment
  (M^N) and return the minimum-total-cost solution. Exact optimum; small only.
- ``brute_force_qubo``: scan all 2^n bitstrings; QUBO-encoding sanity check. Tiny only.
- ``fee_optimal``: each payment -> cheapest-fee route. Exact fee optimum, O(N*M).
- ``lower_bound``: a valid, cheap lower bound on the true optimum at ANY size,
  used to bound the annealer's optimality gap for large instances.
- ``greedy``: naive fee-only baseline (== fee_optimal assignment) the optimizer beats.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np

from .problem import (
    ProblemInstance,
    congestion_cost,
    decode,
    routing_fee,
    total_cost,
)
from .qubo import qubo_energy

# Guards so nobody triggers an astronomical enumeration by accident.
MAX_EXACT_ASSIGNMENTS = 2_000_000  # M^N cap for brute_force_exact
MAX_QUBO_SCAN_QUBITS = 22          # 2^n cap for brute_force_qubo


@dataclass
class ClassicalResult:
    assignment: Dict[int, int]
    total_cost: float
    fee: float
    congestion: float
    label: str


@dataclass
class LowerBound:
    total: float
    fee_lb: float
    congestion_lb: float


def _result(assignment: Dict[int, int], problem: ProblemInstance, lam: Optional[float], label: str) -> ClassicalResult:
    return ClassicalResult(
        assignment=assignment,
        total_cost=total_cost(assignment, problem, lam),
        fee=routing_fee(assignment, problem),
        congestion=congestion_cost(assignment, problem, lam),
        label=label,
    )


def brute_force_exact(problem: ProblemInstance, lam: Optional[float] = None) -> ClassicalResult:
    """Exact optimum: minimum total cost over all M^N one-route-per-payment assignments."""
    n_combos = problem.n_routes ** problem.n_payments
    if n_combos > MAX_EXACT_ASSIGNMENTS:
        raise ValueError(
            f"brute_force_exact would enumerate {problem.n_routes}^{problem.n_payments} "
            f"= {n_combos:.3g} assignments (> {MAX_EXACT_ASSIGNMENTS}). Use annealing + lower_bound instead."
        )
    best_combo = None
    best_total = float("inf")
    for combo in itertools.product(range(problem.n_routes), repeat=problem.n_payments):
        assignment = dict(enumerate(combo))
        t = total_cost(assignment, problem, lam)
        if t < best_total:
            best_total = t
            best_combo = combo
    return _result(dict(enumerate(best_combo)), problem, lam, "exact")


def brute_force_qubo(
    problem: ProblemInstance, Q: np.ndarray, const: float, lam: Optional[float] = None
) -> ClassicalResult:
    """Global minimizer of the QUBO energy over all 2^n bitstrings (encoding sanity check)."""
    n = problem.n_vars
    if n > MAX_QUBO_SCAN_QUBITS:
        raise ValueError(
            f"brute_force_qubo would scan 2^{n} bitstrings (> 2^{MAX_QUBO_SCAN_QUBITS}). Skipped."
        )
    best_bits = None
    best_energy = np.inf
    for bits in itertools.product((0, 1), repeat=n):
        e = qubo_energy(Q, const, bits)
        if e < best_energy:
            best_energy = e
            best_bits = np.array(bits, dtype=int)

    assignment = decode(best_bits, problem)
    feasible_onehot = all(r >= 0 for r in assignment.values())
    if feasible_onehot:
        return _result(assignment, problem, lam, "qubo-min")
    return ClassicalResult(assignment, float("nan"), float("nan"), float("nan"), "qubo-min")


def fee_optimal(problem: ProblemInstance, lam: Optional[float] = None) -> ClassicalResult:
    """Each payment on its cheapest-fee route: the exact minimum-fee assignment."""
    assignment = {i: int(np.argmin(problem.cost[i])) for i in range(problem.n_payments)}
    return _result(assignment, problem, lam, "fee-opt")


def lower_bound(problem: ProblemInstance, lam: Optional[float] = None) -> LowerBound:
    """A valid lower bound on the true optimum, computable at any scale.

    fees      >= sum_i min_r fee[i,r]            (each payment independently cheapest)
    congestion = LAMBDA * sum_r load_r^2 >= LAMBDA * total_vol^2 / M   (perfectly balanced)

    Both bounds are individually valid, so their sum lower-bounds total_cost. It is
    loose (the two minimizers conflict), but it rigorously caps the annealer's gap:
    true_gap <= (annealer_cost - lower_bound) / lower_bound.
    """
    if lam is None:
        lam = problem.lam
    fee_lb = float(np.sum(np.min(problem.cost, axis=1)))
    congestion_lb = lam * (problem.total_volume ** 2) / problem.n_routes
    return LowerBound(total=fee_lb + congestion_lb, fee_lb=fee_lb, congestion_lb=congestion_lb)


def greedy(problem: ProblemInstance, lam: Optional[float] = None) -> ClassicalResult:
    """Naive baseline: each payment takes its cheapest-fee route, ignoring congestion."""
    assignment = {i: int(np.argmin(problem.cost[i])) for i in range(problem.n_payments)}
    return _result(assignment, problem, lam, "greedy")
