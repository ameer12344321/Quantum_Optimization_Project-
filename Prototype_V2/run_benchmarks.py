"""Run every solver on the generated dataset instances -> results/results.json.

The quantum-inspired categorical simulated annealer is the headline solver and
runs on EVERY instance (up to 500x100 = 50,000 binary variables). Gate-model
QAOA runs as an additional quantum data point on small instances only (default
cap 16 qubits; raise with --qaoa-max-qubits, hard cap 24). Classical exact
brute force, greedy and the lower bound provide the validation baselines.

Usage:
    python run_benchmarks.py                          # full sweep
    python run_benchmarks.py --only "small_*"         # subset by folder glob
    python run_benchmarks.py --skip-qaoa              # fastest full sweep
    python run_benchmarks.py --qaoa-max-qubits 24     # opt-in slow QAOA sizes
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

V2_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(V2_ROOT))

from datagen.loader import InstanceLoadError, iter_instance_folders, load_instance  # noqa: E402
from v2core.annealing_solver import solve_annealing  # noqa: E402
from v2core.classical_solver import (  # noqa: E402
    MAX_EXACT_ASSIGNMENTS,
    brute_force_exact,
    brute_force_qubo,
    greedy,
    lower_bound,
)
from v2core.problem import route_loads  # noqa: E402
from v2core.qubo import build_qubo  # noqa: E402
from v2core.validate import validate  # noqa: E402

MAX_QUBO_SCAN_VARS = 16      # brute-force QUBO cross-check cap (2^n scan)
MAX_EMBED_MATRIX_VARS = 6100  # include fee matrix in JSON up to this size
ANNEALING_SEED = 1
QAOA_SEED = 7
MATCH_TOL = 1e-6


def annealing_params(tier: str, n_payments: int, overrides) -> tuple:
    """(n_restarts, sweeps) per tier; CLI overrides win."""
    if tier == "large":
        restarts, sweeps = 12, 2000
    elif tier == "stress":
        restarts, sweeps = (8, 2500) if n_payments <= 200 else (6, 3000)
    else:
        restarts, sweeps = 8, 1500
    if overrides.restarts is not None:
        restarts = overrides.restarts
    if overrides.sweeps is not None:
        sweeps = overrides.sweeps
    return restarts, sweeps


def downsample(trace, max_pts: int = 400) -> dict:
    """Stride-downsample a convergence trace, always keeping the final value."""
    values = [float(v) for v in trace]
    n = len(values)
    if n > max_pts:
        stride = math.ceil(n / max_pts)
        kept = values[::stride]
        if kept[-1] != values[-1]:
            kept.append(values[-1])
    else:
        stride, kept = 1, values
    return {"n_original": n, "stride": stride, "values": [round(v, 6) for v in kept]}


def solver_block(res, problem) -> dict:
    """Common serialization for any result with assignment/total/fee/congestion."""
    feasible = bool(getattr(res, "feasible_onehot", True))
    loads = route_loads(res.assignment, problem) if feasible else None
    return {
        "total": res.total_cost,
        "fee": res.fee,
        "congestion": res.congestion,
        "feasible": feasible,
        "loads": None if loads is None else [round(float(x), 4) for x in loads],
    }


def sanitize(obj):
    """numpy -> python, NaN/inf -> None, recursively (json-safe)."""
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        obj = float(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, np.ndarray):
        return sanitize(obj.tolist())
    return obj


def run_instance(folder: Path, args) -> dict:
    loaded = load_instance(folder)
    problem, meta = loaded.problem, loaded.meta
    tier = meta["tier"]
    rec = {
        "instance_id": meta["instance_id"],
        "tier": tier,
        "edge_case": meta.get("edge_case"),
        "n_payments": problem.n_payments,
        "n_routes": problem.n_routes,
        "n_vars": problem.n_vars,
        "lambda_mode": meta["lambda_mode"],
        "lambda_value": problem.lam,
        "seed": meta["seed"],
        "total_volume": problem.total_volume,
        "route_names": problem.route_names,
        "fee_matrix": problem.cost.tolist() if problem.n_vars <= MAX_EMBED_MATRIX_VARS else None,
        "volumes": problem.volume.tolist() if problem.n_vars <= MAX_EMBED_MATRIX_VARS else None,
        "solvers": {},
    }
    solvers = rec["solvers"]

    # --- classical baselines (always) ----------------------------------------
    t = time.perf_counter()
    greedy_res = greedy(problem)
    solvers["greedy"] = {**solver_block(greedy_res, problem),
                         "runtime_s": time.perf_counter() - t}

    lb = lower_bound(problem)
    solvers["lower_bound"] = {"total": lb.total, "fee_lb": lb.fee_lb,
                              "congestion_lb": lb.congestion_lb}

    # --- exact brute force (small only) --------------------------------------
    exact_res = None
    if problem.n_routes ** problem.n_payments <= MAX_EXACT_ASSIGNMENTS:
        t = time.perf_counter()
        exact_res = brute_force_exact(problem)
        solvers["exact"] = {**solver_block(exact_res, problem),
                            "runtime_s": time.perf_counter() - t}

    # --- QUBO 2^n scan cross-check (tiny only) --------------------------------
    Q = const = None
    if problem.n_vars <= MAX_QUBO_SCAN_VARS and exact_res is not None:
        Q, const = build_qubo(problem, lam=problem.lam)
        scan = brute_force_qubo(problem, Q, const)
        solvers["qubo_scan"] = {
            "total": scan.total_cost,
            "matches_exact": (math.isfinite(scan.total_cost)
                              and abs(scan.total_cost - exact_res.total_cost) < MATCH_TOL),
        }

    # --- quantum-inspired annealing (headline, always) ------------------------
    restarts, sweeps = annealing_params(tier, problem.n_payments, args)
    ann = solve_annealing(problem, n_restarts=restarts, sweeps=sweeps, seed=ANNEALING_SEED)
    solvers["annealing"] = {
        **solver_block(ann, problem),
        "runtime_s": ann.runtime_s,
        "n_restarts": restarts,
        "sweeps": sweeps,
        "convergence": downsample(ann.convergence),
    }

    # --- gate-model QAOA (small instances) ------------------------------------
    if not args.skip_qaoa and problem.n_vars <= args.qaoa_max_qubits:
        from v2core.quantum_solver import solve_qaoa  # deferred: pennylane import is slow

        if Q is None:
            Q, const = build_qubo(problem, lam=problem.lam)
        t = time.perf_counter()
        qa = solve_qaoa(problem, Q, const, p_layers=3, shots=4000, seed=QAOA_SEED)
        solvers["qaoa"] = {
            **solver_block(qa, problem),
            "runtime_s": time.perf_counter() - t,
            "p_layers": qa.p_layers,
            "shots": 4000,
            "best_qubo_energy": qa.best_qubo_energy,
            "convergence": downsample(qa.convergence),
            "n_feasible_samples": len(qa.sampled_costs),
            "sampled_costs": [round(float(c), 4) for c in qa.sampled_costs],
        }

    # --- validation (headline solver vs classical references) -----------------
    report = validate(problem, ann, greedy_res, "annealing",
                      exact=exact_res, lb=None if exact_res else lb)
    rec["validation"] = {
        "savings_vs_greedy_pct": report.savings_vs_greedy_pct,
        "approximation_ratio": report.approximation_ratio,
        "matched_exact": report.matched_exact,
        "gap_to_bound_pct": report.gap_to_bound_pct,
        "routes_used": int(np.count_nonzero(report.solver_loads)),
        "verdict": ("PASS" if (report.matched_exact
                               if report.matched_exact is not None
                               else report.feasible) else "REVIEW"),
    }

    # --- acceptance flags (spec section 9) -------------------------------------
    acceptance = {}
    if meta["instance_id"] == "small_4x3_seed42":
        acceptance["appendix_a_cost_859"] = (
            exact_res is not None and abs(exact_res.total_cost - 8.59) < MATCH_TOL
            and abs(ann.total_cost - 8.59) < MATCH_TOL
        )
        acceptance["appendix_a_greedy_1019"] = abs(greedy_res.total_cost - 10.19) < MATCH_TOL
    if tier == "large":
        acceptance["beats_greedy_50pct"] = report.savings_vs_greedy_pct > 50.0
        acceptance["spread_of_routes"] = rec["validation"]["routes_used"] > problem.n_routes // 2
    if exact_res is not None:
        acceptance["annealing_matched_exact"] = bool(report.matched_exact)
    rec["acceptance"] = acceptance
    return rec


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instances-dir", default=str(V2_ROOT / "instances"))
    parser.add_argument("--out", default=str(V2_ROOT / "results" / "results.json"))
    parser.add_argument("--only", default=None, help="glob over instance folder names")
    parser.add_argument("--qaoa-max-qubits", type=int, default=16,
                        help="run QAOA when N*M <= this (default 16; hard cap 24)")
    parser.add_argument("--skip-qaoa", action="store_true")
    parser.add_argument("--sweeps", type=int, default=None, help="override annealing sweeps")
    parser.add_argument("--restarts", type=int, default=None, help="override annealing restarts")
    args = parser.parse_args(argv)
    args.qaoa_max_qubits = min(args.qaoa_max_qubits, 24)

    if not args.skip_qaoa and args.qaoa_max_qubits > 16:
        print(f"WARNING: QAOA at {args.qaoa_max_qubits} qubits (statevector) can take "
              "tens of minutes to hours per instance.", flush=True)

    folders = iter_instance_folders(args.instances_dir)
    if args.only:
        folders = [f for f in folders if fnmatch.fnmatch(f.name, args.only)]
        if not folders:
            print(f"no instances match {args.only!r}")
            return 2

    records, skipped_invalid = [], []
    start = time.perf_counter()
    for k, folder in enumerate(folders, 1):
        label = f"[{k}/{len(folders)}] {folder.name}"
        try:
            rec = run_instance(folder, args)
        except InstanceLoadError as e:
            skipped_invalid.append({"instance_id": folder.name, "error": str(e)})
            print(f"{label}: REJECTED by loader (expected for tier invalid): {e}",
                  flush=True)
            continue
        records.append(rec)
        v = rec["validation"]
        ann_total = rec["solvers"]["annealing"]["total"]
        extra = (f"matched_exact={v['matched_exact']}" if v["matched_exact"] is not None
                 else f"gap<= {v['gap_to_bound_pct']:.1f}%")
        print(f"{label}: annealing {ann_total:.2f}  "
              f"savings {v['savings_vs_greedy_pct']:+.1f}%  {extra}  [{v['verdict']}]",
              flush=True)

    wall = time.perf_counter() - start
    exact_recs = [r for r in records if r["validation"]["matched_exact"] is not None]
    large_recs = [r for r in records if r["tier"] == "large"]
    summary = {
        "t1_all_matched_exact": (
            bool(exact_recs)
            and all(r["validation"]["matched_exact"] for r in exact_recs)
        ),
        "n_matched_exact": sum(bool(r["validation"]["matched_exact"]) for r in exact_recs),
        "n_exact_checked": len(exact_recs),
        "t3_all_beat_greedy_50": (
            bool(large_recs)
            and all(r["validation"]["savings_vs_greedy_pct"] > 50 for r in large_recs)
        ),
        "invalid_rejected": len(skipped_invalid),
        "total_wall_time_s": round(wall, 2),
    }

    out = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config": {
            "qaoa_max_qubits": None if args.skip_qaoa else args.qaoa_max_qubits,
            "annealing_seed": ANNEALING_SEED,
            "qaoa_seed": QAOA_SEED,
            "sweeps_override": args.sweeps,
            "restarts_override": args.restarts,
        },
        "instances": records,
        "skipped_invalid": skipped_invalid,
        "summary": summary,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        json.dump(sanitize(out), f, indent=1)
        f.write("\n")

    print(f"\nwrote {out_path}  ({len(records)} instances, {wall:.1f}s)", flush=True)
    print(f"summary: {json.dumps(summary)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
