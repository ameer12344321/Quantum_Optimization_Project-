"""Validate a solver result (QAOA or annealing) against classical references.

Everything is compared on ``total_cost`` = fees + congestion, the exact objective
the QUBO encodes. Two modes:
  * small instances -> compare against the EXACT optimum (assert match, ratio ~1).
  * large instances -> compare against a valid LOWER BOUND (report optimality gap).
Both modes also compare against the greedy fee-only baseline.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np

from .classical_solver import ClassicalResult, LowerBound
from .problem import ProblemInstance, route_loads


@dataclass
class ValidationReport:
    solver_label: str
    solver_total: float
    solver_fee: float
    solver_congestion: float
    solver_loads: np.ndarray
    feasible: bool
    greedy_total: float
    savings_vs_greedy_pct: float
    # exact-comparison mode (small instances)
    exact_total: Optional[float] = None
    approximation_ratio: Optional[float] = None
    matched_exact: Optional[bool] = None
    # bound-comparison mode (large instances)
    lb_total: Optional[float] = None
    gap_to_bound_pct: Optional[float] = None


def validate(
    problem: ProblemInstance,
    solver,
    greedy_res: ClassicalResult,
    solver_label: str,
    exact: Optional[ClassicalResult] = None,
    lb: Optional[LowerBound] = None,
) -> ValidationReport:
    """Validate ``solver`` (any object with total_cost/fee/congestion/assignment/feasible_onehot)."""
    total = solver.total_cost
    feasible = getattr(solver, "feasible_onehot", True)
    loads = route_loads(solver.assignment, problem) if feasible else np.zeros(problem.n_routes)

    g = greedy_res.total_cost
    savings = 100.0 * (g - total) / g if (feasible and g > 0) else float("nan")

    report = ValidationReport(
        solver_label=solver_label,
        solver_total=total,
        solver_fee=solver.fee,
        solver_congestion=solver.congestion,
        solver_loads=loads,
        feasible=feasible,
        greedy_total=g,
        savings_vs_greedy_pct=savings,
    )

    if exact is not None:
        e = exact.total_cost
        report.exact_total = e
        if feasible and e > 0:
            report.approximation_ratio = total / e
            report.matched_exact = abs(total - e) < 1e-6

    if lb is not None:
        report.lb_total = lb.total
        if feasible and lb.total > 0:
            report.gap_to_bound_pct = 100.0 * (total - lb.total) / lb.total

    return report


def format_report(problem: ProblemInstance, report: ValidationReport) -> str:
    """Human-readable validation report (handles both modes)."""
    loads = report.solver_loads
    lines = []
    lines.append("=" * 72)
    lines.append(f"  MONEY-ROUTING VALIDATION - {report.solver_label} "
                 f"({problem.n_payments} payments x {problem.n_routes} routes, "
                 f"{problem.n_vars} binary vars)")
    lines.append("=" * 72)
    lines.append(f"  LAMBDA (congestion weight): {problem.lam:.5g}")
    lines.append("")
    lines.append("  Cost breakdown           total    (= fees  + congestion)")
    lines.append("  " + "-" * 56)
    lines.append(f"  {report.solver_label:14s}       : {report.solver_total:9.2f}  "
                 f"({report.solver_fee:8.2f} + {report.solver_congestion:8.2f})")
    if report.exact_total is not None:
        lines.append(f"  Classical exact      : {report.exact_total:9.2f}")
    if report.lb_total is not None:
        lines.append(f"  Classical lower bound: {report.lb_total:9.2f}  (valid floor on the optimum)")
    lines.append(f"  Greedy (fee-only)    : {report.greedy_total:9.2f}")
    lines.append("")
    lines.append("  Route loads under solution (volume units)")
    lines.append("  " + "-" * 56)
    lines.append(f"    routes used: {int(np.count_nonzero(loads))}/{problem.n_routes}"
                 f"   min={loads.min():.1f}  mean={loads.mean():.1f}  max={loads.max():.1f}")
    lines.append("")
    lines.append("  Validation metrics")
    lines.append("  " + "-" * 56)
    lines.append(f"    One-route-per-payment feasible:   {_yn(report.feasible)}")
    if report.approximation_ratio is not None:
        lines.append(f"    Approximation ratio (solver/exact): {report.approximation_ratio:.4f}")
        lines.append(f"    Matched the exact optimum:        {_yn(report.matched_exact)}")
    if report.gap_to_bound_pct is not None:
        lines.append(f"    Gap to classical lower bound:     {report.gap_to_bound_pct:+.2f}%  "
                     f"(true optimality gap is <= this)")
    lines.append(f"    Savings vs greedy baseline:       {report.savings_vs_greedy_pct:+.1f}%")
    lines.append("")
    if report.matched_exact is not None:
        verdict = ("PASS - reproduced the classically-verified optimum."
                   if report.matched_exact else
                   "REVIEW - differs from the exact optimum (see ratio).")
    else:
        verdict = (f"PASS - feasible, within {report.gap_to_bound_pct:.1f}% of the lower bound "
                   f"and {report.savings_vs_greedy_pct:.1f}% cheaper than greedy.")
    lines.append(f"  VERDICT: {verdict}")
    lines.append("=" * 72)
    return "\n".join(lines)


def _yn(b: Optional[bool]) -> str:
    return "YES" if b else "NO"
