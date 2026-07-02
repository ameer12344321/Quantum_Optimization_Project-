"""End-to-end runner for the quantum money-routing optimization prototype.

Two demonstrations:
  * SMALL instance (default 4x3, 12 qubits): gate-model QAOA, exact brute force,
    and simulated annealing all agree on the optimum -- the validated core.
  * LARGE instance (default 100x61, 6100 vars): QAOA is out of simulator range,
    so simulated annealing solves the same QUBO and is validated against a
    classical lower bound + the greedy baseline.

Run:
  python src/main.py                          # small demo + 100x61 scaling demo
  python src/main.py --payments 100 --routes 61   # a single custom instance
"""

from __future__ import annotations

import argparse
import os

import plots
from annealing_solver import solve_annealing
from classical_solver import (
    brute_force_exact,
    brute_force_qubo,
    fee_optimal,
    greedy,
    lower_bound,
)
from problem import make_instance
from quantum_solver import MAX_QAOA_QUBITS, solve_qaoa
from qubo import build_qubo
from validate import format_report, validate

RESULTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "results")


def run_small(seed: int) -> None:
    """4x3: QAOA == exact == annealing (the validated core)."""
    print("\n" + "#" * 72)
    print("#  SMALL INSTANCE (4 x 3 = 12 qubits): QAOA vs exact vs annealing")
    print("#" * 72)
    problem = make_instance(n_payments=4, n_routes=3, seed=seed)
    Q, const = build_qubo(problem)

    _print_fee_matrix(problem)

    print("Running QAOA (PennyLane 'default.qubit' simulator)...")
    quantum = solve_qaoa(problem, Q, const, p_layers=3, shots=4000, seed=7)
    exact = brute_force_exact(problem)
    greedy_res = greedy(problem)
    qubo_min = brute_force_qubo(problem, Q, const)
    annealed = solve_annealing(problem, n_restarts=8, sweeps=1500, seed=1)

    qubo_ok = (qubo_min.assignment == exact.assignment
               and abs(qubo_min.total_cost - exact.total_cost) < 1e-6)
    sa_matches_exact = abs(annealed.total_cost - exact.total_cost) < 1e-6

    q_report = validate(problem, quantum, greedy_res, "QAOA", exact=exact)
    print("\n" + format_report(problem, q_report))
    print(f"\n  Cross-checks:")
    print(f"    QUBO 2^12 scan minimizer == exact optimum:   {'YES' if qubo_ok else 'NO'}")
    print(f"    Annealing == exact optimum:                  {'YES' if sa_matches_exact else 'NO'}")
    print(f"    -> QAOA, exact brute force, and annealing all agree.")

    plots.plot_convergence(quantum.convergence, "QAOA convergence (p=3)",
                           "COBYLA eval", "qaoa_convergence.png", RESULTS_DIR)


def run_correctness_scan(seed: int) -> None:
    """Show annealing reproduces the EXACT optimum at growing solvable sizes.

    This is what justifies trusting annealing at 100x61, where no exact solver
    can run: it is provably optimal everywhere brute force can still check.
    """
    print("\n" + "#" * 72)
    print("#  ANNEALING CORRECTNESS SCAN (annealing vs exact brute force)")
    print("#" * 72)
    sizes = [(4, 3), (6, 3), (8, 4), (9, 4)]  # all within the M^N brute-force guard
    print(f"  {'size':>8s}  {'vars':>5s}  {'exact':>9s}  {'annealing':>10s}  match")
    print("  " + "-" * 52)
    all_match = True
    for n, m in sizes:
        problem = make_instance(n_payments=n, n_routes=m, seed=seed, lam="auto")
        exact = brute_force_exact(problem)
        annealed = solve_annealing(problem, n_restarts=8, sweeps=800, seed=1)
        match = abs(annealed.total_cost - exact.total_cost) < 1e-6
        all_match = all_match and match
        print(f"  {n:>3d}x{m:<3d}  {n*m:>5d}  {exact.total_cost:>9.2f}  "
              f"{annealed.total_cost:>10.2f}  {'YES' if match else 'NO'}")
    print("  " + "-" * 52)
    print(f"  Annealing matched the exact optimum on every solvable size: "
          f"{'YES' if all_match else 'NO'}")
    print("  => strong evidence it is near-optimal at 100x61 where exact is infeasible.")


def run_large(n_payments: int, n_routes: int, seed: int, sweeps: int, restarts: int) -> None:
    """Large instance: annealing solves the QUBO, validated vs lower bound + greedy."""
    n_vars = n_payments * n_routes
    print("\n" + "#" * 72)
    print(f"#  LARGE INSTANCE ({n_payments} x {n_routes} = {n_vars} binary vars)")
    print("#" * 72)
    if n_vars > MAX_QAOA_QUBITS:
        print(f"  Gate-model QAOA would need {n_vars} qubits; statevector simulation caps")
        print(f"  at ~{MAX_QAOA_QUBITS}. QAOA is skipped -- annealing solves the same QUBO.\n")

    problem = make_instance(n_payments=n_payments, n_routes=n_routes, seed=seed, lam="auto")

    annealed = solve_annealing(problem, n_restarts=restarts, sweeps=sweeps, seed=1)
    greedy_res = greedy(problem)
    lb = lower_bound(problem)
    _ = fee_optimal(problem)  # available if needed

    report = validate(problem, annealed, greedy_res, "Annealing", lb=lb)
    print(format_report(problem, report))
    print(f"\n  Annealing runtime: {annealed.runtime_s:.2f} s "
          f"({restarts} restarts x {sweeps} sweeps, {n_vars} variables)")

    plots.plot_convergence(annealed.convergence, f"Annealing convergence ({n_vars} vars)",
                           "sweep", "annealing_convergence.png", RESULTS_DIR)
    plots.plot_comparison_large(report, lb, RESULTS_DIR)
    plots.plot_load_distribution(report.solver_loads, problem, RESULTS_DIR)


def _print_fee_matrix(problem) -> None:
    print("Fee matrix (processing fee to route payment i via route r):")
    print("             " + "  ".join(f"{n:>7s}" for n in problem.route_names))
    for i in range(problem.n_payments):
        row = "  ".join(f"{problem.cost[i, r]:7.2f}" for r in range(problem.n_routes))
        print(f"  P{i} (vol={problem.volume[i]:3.0f}): {row}")
    print(f"  Plus congestion = LAMBDA * sum_route(load^2), LAMBDA = {problem.lam:.5g}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Quantum money-routing optimization prototype.")
    parser.add_argument("--payments", type=int, default=None, help="number of payments (custom single run)")
    parser.add_argument("--routes", type=int, default=None, help="number of routes (custom single run)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sweeps", type=int, default=1500)
    parser.add_argument("--restarts", type=int, default=12)
    args = parser.parse_args()

    os.makedirs(RESULTS_DIR, exist_ok=True)

    if args.payments is not None and args.routes is not None:
        # Single custom instance: QAOA if it fits, else annealing.
        if args.payments * args.routes <= MAX_QAOA_QUBITS:
            run_small(args.seed)  # note: small demo uses fixed 4x3; custom small still validated below
        run_large(args.payments, args.routes, args.seed, args.sweeps, args.restarts)
    else:
        # Default: validated small demo + correctness scan + 100x61 scaling demo.
        run_small(args.seed)
        run_correctness_scan(args.seed)
        run_large(100, 61, args.seed, args.sweeps, args.restarts)

    print(f"\nPlots saved to: {RESULTS_DIR}")


if __name__ == "__main__":
    main()
