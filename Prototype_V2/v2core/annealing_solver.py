"""Quantum-inspired simulated annealing for the money-routing QUBO.

This solves the SAME objective as the QUBO (``problem.total_cost`` = fees +
LAMBDA * sum_r load_r^2), but scales to thousands of variables where gate-model
QAOA cannot run. The identical QUBO is what a quantum annealer (D-Wave) or a
discrete quadratic model (DQM) would consume -- simulated annealing is the
classical, quantum-inspired stand-in.

Why it scales: we anneal in the *one-hot-feasible domain*. Instead of 100x61 =
6100 raw bits, the state is one categorical variable per payment,
``route[i] in {0..M-1}``, so "exactly one route per payment" holds by
construction (no penalty, no infeasible states). Reassigning one payment has an
O(1) energy delta via incremental route-load updates, so a full sweep is O(N)
regardless of M -- no dense 6100x6100 matrix is ever formed.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List

import numpy as np

from .problem import (
    ProblemInstance,
    congestion_cost,
    routing_fee,
    total_cost,
)


@dataclass
class AnnealingResult:
    assignment: Dict[int, int]
    total_cost: float
    fee: float
    congestion: float
    feasible_onehot: bool
    convergence: List[float] = field(default_factory=list)
    runtime_s: float = 0.0
    n_vars: int = 0
    n_restarts: int = 0
    sweeps: int = 0


def _energy(route: np.ndarray, loads: np.ndarray, cost: np.ndarray, lam: float) -> float:
    fees = float(cost[np.arange(len(route)), route].sum())
    return fees + lam * float(np.dot(loads, loads))


def _loads_of(route: np.ndarray, volume: np.ndarray, n_routes: int) -> np.ndarray:
    loads = np.zeros(n_routes)
    np.add.at(loads, route, volume)
    return loads


def _anneal_once(
    problem: ProblemInstance,
    init_route: np.ndarray,
    sweeps: int,
    rng: random.Random,
    t0: float,
    t1: float,
):
    """One SA run from a given start. Returns (best_route, best_energy, trace)."""
    cost = problem.cost
    volume = problem.volume
    lam = problem.lam
    n, m = problem.n_payments, problem.n_routes

    route = init_route.copy()
    loads = _loads_of(route, volume, m)
    energy = _energy(route, loads, cost, lam)

    best_route = route.copy()
    best_energy = energy
    trace: List[float] = []

    # Geometric cooling from t0 to t1 across sweeps.
    ratio = (t1 / t0) ** (1.0 / max(1, sweeps - 1)) if sweeps > 1 else 1.0
    temp = t0

    randrange = rng.randrange
    rnd = rng.random
    for _ in range(sweeps):
        for _ in range(n):  # one sweep = N proposed single-payment moves
            i = randrange(n)
            a = route[i]
            b = randrange(m)
            if b == a:
                continue
            v = volume[i]
            la, lb = loads[a], loads[b]
            d_fee = cost[i, b] - cost[i, a]
            d_cong = lam * ((lb + v) ** 2 - lb * lb + (la - v) ** 2 - la * la)
            delta = d_fee + d_cong
            if delta <= 0.0 or rnd() < math.exp(-delta / temp):
                route[i] = b
                loads[a] = la - v
                loads[b] = lb + v
                energy += delta
                if energy < best_energy:
                    best_energy = energy
                    best_route = route.copy()
        trace.append(best_energy)
        temp *= ratio

    return best_route, best_energy, trace


def _calibrate_t0(problem: ProblemInstance, rng: random.Random, samples: int = 400) -> float:
    """Set the starting temperature from the scale of random move deltas."""
    cost, volume, lam = problem.cost, problem.volume, problem.lam
    n, m = problem.n_payments, problem.n_routes
    route = np.array([rng.randrange(m) for _ in range(n)])
    loads = _loads_of(route, volume, m)
    mags = []
    for _ in range(samples):
        i = rng.randrange(n)
        a = route[i]
        b = rng.randrange(m)
        if b == a:
            continue
        v = volume[i]
        la, lb = loads[a], loads[b]
        d = (cost[i, b] - cost[i, a]) + lam * ((lb + v) ** 2 - lb * lb + (la - v) ** 2 - la * la)
        mags.append(abs(d))
    mean_mag = float(np.mean(mags)) if mags else 1.0
    return max(mean_mag, 1e-6)


def solve_annealing(
    problem: ProblemInstance,
    n_restarts: int = 8,
    sweeps: int = 2000,
    seed: int = 0,
) -> AnnealingResult:
    """Multi-restart simulated annealing over the categorical route assignment."""
    import time

    n, m = problem.n_payments, problem.n_routes
    rng = random.Random(seed)
    t0 = _calibrate_t0(problem, rng)
    t1 = t0 * 1e-3

    # Warm start: each payment on its cheapest-fee route (the greedy solution).
    greedy_route = np.argmin(problem.cost, axis=1)

    best_route = None
    best_energy = math.inf
    best_trace: List[float] = []

    start = time.perf_counter()
    for k in range(n_restarts):
        if k == 0:
            init = greedy_route.copy()  # one restart from the greedy warm start
        else:
            init = np.array([rng.randrange(m) for _ in range(n)])
        route_k, energy_k, trace_k = _anneal_once(problem, init, sweeps, rng, t0, t1)
        if energy_k < best_energy:
            best_energy = energy_k
            best_route = route_k
            best_trace = trace_k
    runtime = time.perf_counter() - start

    assignment = {i: int(best_route[i]) for i in range(n)}
    return AnnealingResult(
        assignment=assignment,
        total_cost=total_cost(assignment, problem),
        fee=routing_fee(assignment, problem),
        congestion=congestion_cost(assignment, problem),
        feasible_onehot=True,  # guaranteed by the categorical encoding
        convergence=best_trace,
        runtime_s=runtime,
        n_vars=problem.n_vars,
        n_restarts=n_restarts,
        sweeps=sweeps,
    )
