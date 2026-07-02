"""Quantum solver: QAOA on the money-routing QUBO (PennyLane, simulator).

Pipeline
--------
1. Map the QUBO matrix ``Q`` (+ offset) to an Ising *cost Hamiltonian* whose
   expectation value equals the QUBO energy, using ``x_i = (1 - z_i) / 2``.
2. Build a p-layer QAOA ansatz (Hadamard init -> alternating cost/mixer layers).
3. Optimize the 2p variational angles with scipy COBYLA against the analytic
   expectation value of the cost Hamiltonian.
4. Sample many bitstrings from the optimized circuit and return the one with
   the lowest QUBO energy, plus the sampled cost distribution and the
   optimizer's convergence trace.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np
import pennylane as qml
from scipy.optimize import minimize

from .problem import (
    ProblemInstance,
    congestion_cost,
    decode,
    routing_fee,
    total_cost,
)
from .qubo import qubo_energy

# Statevector simulation of QAOA is exponential in qubit count. ~24 qubits
# (2^24 amplitudes) is already ~0.5 GB; beyond this a laptop simulator is
# infeasible. 100x61 = 6100 qubits is ~1800 orders of magnitude past this.
MAX_QAOA_QUBITS = 24


@dataclass
class QAOAResult:
    best_bitstring: np.ndarray
    best_qubo_energy: float
    assignment: dict
    total_cost: float
    fee: float
    congestion: float
    feasible_onehot: bool
    convergence: List[float] = field(default_factory=list)
    sampled_costs: List[float] = field(default_factory=list)
    params: np.ndarray = None
    p_layers: int = 0


def build_cost_hamiltonian(Q: np.ndarray, const: float) -> qml.Hamiltonian:
    """Convert a symmetric QUBO matrix to a PennyLane Ising cost Hamiltonian.

    QUBO energy = sum_i Q_ii x_i + sum_{i<j} 2 Q_ij x_i x_j + const, with
    x_i = (1 - z_i)/2. Expanding gives Identity, Z_i and Z_i Z_j terms whose
    expectation reproduces the QUBO energy exactly.
    """
    n = Q.shape[0]
    coeffs: List[float] = []
    ops: List[qml.operation.Operator] = []

    # Start the identity coefficient with the QUBO offset.
    identity_coeff = const

    # Linear terms: Q_ii x_i = Q_ii/2 (I) - Q_ii/2 Z_i
    for i in range(n):
        qii = Q[i, i]
        identity_coeff += qii / 2.0
        coeffs.append(-qii / 2.0)
        ops.append(qml.PauliZ(i))

    # Quadratic terms: 2 Q_ij x_i x_j = (Q_ij/2)(I - Z_i - Z_j + Z_i Z_j)
    z_lin = np.zeros(n)  # accumulate extra single-Z contributions
    for i in range(n):
        for j in range(i + 1, n):
            qij = Q[i, j]
            if qij == 0.0:
                continue
            identity_coeff += qij / 2.0
            z_lin[i] += -qij / 2.0
            z_lin[j] += -qij / 2.0
            coeffs.append(qij / 2.0)
            ops.append(qml.PauliZ(i) @ qml.PauliZ(j))

    # Fold the accumulated single-Z contributions from the quadratic expansion.
    for i in range(n):
        if z_lin[i] != 0.0:
            coeffs.append(z_lin[i])
            ops.append(qml.PauliZ(i))

    coeffs.append(identity_coeff)
    ops.append(qml.Identity(0))

    return qml.Hamiltonian(coeffs, ops)


def solve_qaoa(
    problem: ProblemInstance,
    Q: np.ndarray,
    const: float,
    p_layers: int = 3,
    shots: int = 4000,
    seed: int = 7,
    maxiter: int = 300,
    lam: Optional[float] = None,
) -> QAOAResult:
    """Run QAOA and return the best sampled routing plus diagnostics."""
    n = problem.n_vars
    if n > MAX_QAOA_QUBITS:
        raise ValueError(
            f"QAOA needs {n} qubits ({problem.n_payments} payments x {problem.n_routes} "
            f"routes, one-hot), but statevector simulation caps at ~{MAX_QAOA_QUBITS}. "
            f"Gate-model QAOA cannot run at this scale -- use solve_annealing() instead."
        )
    cost_h = build_cost_hamiltonian(Q, const)
    mixer_h = qml.qaoa.x_mixer(range(n))

    def qaoa_layer(gamma, beta):
        qml.qaoa.cost_layer(gamma, cost_h)
        qml.qaoa.mixer_layer(beta, mixer_h)

    def ansatz(params):
        for w in range(n):
            qml.Hadamard(wires=w)
        gammas = params[:p_layers]
        betas = params[p_layers:]
        for layer in range(p_layers):
            qaoa_layer(gammas[layer], betas[layer])

    # Analytic device for optimizing the expectation value.
    dev_exp = qml.device("default.qubit", wires=n)

    @qml.qnode(dev_exp)
    def expval_circuit(params):
        ansatz(params)
        return qml.expval(cost_h)

    convergence: List[float] = []

    def objective(params):
        val = float(expval_circuit(params))
        convergence.append(val)
        return val

    rng = np.random.default_rng(seed)
    init = rng.uniform(0.0, np.pi, size=2 * p_layers)
    res = minimize(
        objective,
        init,
        method="COBYLA",
        options={"maxiter": maxiter, "rhobeg": 0.5, "tol": 1e-4},
    )
    opt_params = res.x

    # Sampling device to extract concrete bitstrings from the optimized circuit.
    # Seeded for reproducible sampling across runs.
    dev_sample = qml.device("default.qubit", wires=n, shots=shots, seed=seed)

    @qml.qnode(dev_sample)
    def sample_circuit(params):
        ansatz(params)
        return qml.sample(wires=range(n))

    # reshape(-1, n): qml.sample returns shape (shots,) when n == 1, which
    # atleast_2d would flip into a single 4000-bit row.
    samples = np.asarray(sample_circuit(opt_params)).astype(int).reshape(-1, n)

    # Rank unique samples by QUBO energy; the lowest-energy bitstring wins.
    best_bits = None
    best_energy = np.inf
    sampled_costs: List[float] = []
    for bits in samples:
        e = qubo_energy(Q, const, bits)
        if e < best_energy:
            best_energy = e
            best_bits = bits
        assignment = decode(bits, problem)
        if all(r >= 0 for r in assignment.values()):
            sampled_costs.append(total_cost(assignment, problem, lam))

    assignment = decode(best_bits, problem)
    feasible_onehot = all(r >= 0 for r in assignment.values())
    if feasible_onehot:
        t_cost = total_cost(assignment, problem, lam)
        fee = routing_fee(assignment, problem)
        cong = congestion_cost(assignment, problem, lam)
    else:
        t_cost = fee = cong = float("nan")

    return QAOAResult(
        best_bitstring=best_bits,
        best_qubo_energy=float(best_energy),
        assignment=assignment,
        total_cost=t_cost,
        fee=fee,
        congestion=cong,
        feasible_onehot=feasible_onehot,
        convergence=convergence,
        sampled_costs=sampled_costs,
        params=opt_params,
        p_layers=p_layers,
    )
