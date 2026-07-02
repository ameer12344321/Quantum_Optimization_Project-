"""Build the QUBO for the money-routing problem.

Decision variables ``x[i, r] in {0, 1}`` = 1 iff payment ``i`` is routed via
route ``r`` (flat index ``v = i * n_routes + r``).

Energy of a bitstring ``x`` is ``x^T Q x + const`` where ``Q`` is the symmetric
QUBO matrix assembled here. Minimizing this energy solves the routing problem,
provided the one-hot penalty is large enough to make that constraint binding.

Terms
-----
1. Processing fees (minimize):     sum_{i,r} cost[i,r] * x[i,r]
2. Congestion cost:                LAMBDA * sum_r (sum_i vol_i x[i,r])^2
3. HARD one-route-per-payment (A): A * sum_i (sum_r x[i,r] - 1)^2

Term 2 is a *genuine* operational cost (congestion grows with the square of a
route's load), NOT a soft proxy for an inequality -- so it is optimized
identically by ``build_qubo`` here and by ``total_cost`` in ``problem.py``.
Expanding the square with x_i^2 = x_i (binary):
    (sum_i vol_i x[i,r])^2 = sum_i vol_i^2 x[i,r] + 2 sum_{i<j} vol_i vol_j x[i,r] x[j,r]
so it contributes a diagonal (vol_i^2) part and an off-diagonal (vol_i vol_j) part.
"""

from __future__ import annotations

from typing import Sequence, Tuple

import numpy as np

from .problem import DEFAULT_A, DEFAULT_LAMBDA, ProblemInstance, var_index


def build_qubo(
    problem: ProblemInstance,
    A: float = DEFAULT_A,
    lam: float = DEFAULT_LAMBDA,
) -> Tuple[np.ndarray, float]:
    """Assemble the symmetric QUBO matrix ``Q`` and scalar offset ``const``.

    Returns ``(Q, const)`` such that ``energy(x) = x^T Q x + const``. For any
    bitstring that satisfies the one-hot constraint, ``energy(x) - const`` (with
    the one-hot penalty contributing 0) equals ``total_cost`` from ``problem.py``.
    Diagonal entries carry linear terms (since x_i^2 = x_i for binary x).
    """
    n = problem.n_vars
    Q = np.zeros((n, n))
    const = 0.0
    nr = problem.n_routes

    # 1) Processing fees: linear per selected variable -> diagonal of Q.
    for i in range(problem.n_payments):
        for r in range(nr):
            Q[var_index(i, r, nr), var_index(i, r, nr)] += problem.cost[i, r]

    # 2) Congestion cost LAMBDA * sum_r (sum_i vol_i x[i,r])^2.
    for r in range(nr):
        for i in range(problem.n_payments):
            v = var_index(i, r, nr)
            Q[v, v] += lam * problem.volume[i] ** 2  # diagonal vol_i^2 term
            for j in range(i + 1, problem.n_payments):
                w = var_index(j, r, nr)
                coeff = lam * problem.volume[i] * problem.volume[j]
                Q[v, w] += coeff  # split 2*coeff symmetrically across (v,w),(w,v)
                Q[w, v] += coeff

    # 3) One-hot penalty A * sum_i (sum_r x[i,r] - 1)^2.
    #    (sum_r x_r - 1)^2 = sum_r x_r^2 + 2 sum_{r<s} x_r x_s - 2 sum_r x_r + 1
    #    x_r^2 = x_r (binary), so x_r^2 - 2 x_r = -x_r on the diagonal.
    for i in range(problem.n_payments):
        const += A  # the "+1" per payment
        for r in range(nr):
            v = var_index(i, r, nr)
            Q[v, v] += A * (-1.0)
            for s in range(r + 1, nr):
                w = var_index(i, s, nr)
                Q[v, w] += A  # 2*A split symmetrically
                Q[w, v] += A

    return Q, const


def qubo_energy(Q: np.ndarray, const: float, bitstring: Sequence[int]) -> float:
    """Evaluate ``x^T Q x + const`` for a 0/1 bitstring."""
    x = np.asarray(bitstring, dtype=float)
    return float(x @ Q @ x + const)
