"""Section-8 QA checks -> per-instance validation reports.

Split of responsibilities (see loader.py): the loader rejects structurally
broken instances; this validator additionally enforces the *recipe* rules for
default-recipe instances, per-variant expectations for edge instances, the
auto-lambda formula, byte-identical regeneration, and -- for the two
intentionally invalid instances -- that the loader rejects them.

Outputs: <instance>/validation_report.json per instance and
instances/validation_summary.json overall.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

import numpy as np

from v2core.problem import auto_lambda
from datagen.generator import CSV_FILES, render_instance_files, spec_from_meta
from datagen.loader import (
    InstanceLoadError,
    iter_instance_folders,
    load_instance,
)
from datagen.writer import write_text

DEFAULT_RECIPE_TIERS = ("small", "exact", "qaoa", "large", "stress")
QAOA_CAP_TIERS = ("small", "qaoa")
MAX_QAOA_QUBITS = 24

# Appendix A / B reference anchors (seed 42).
APPENDIX_A_FEES = [
    [1.16, 1.96, 3.22],
    [1.12, 1.76, 3.29],
    [1.16, 2.17, 2.78],
    [0.97, 1.92, 3.26],
]
APPENDIX_A_VOLUMES = [5.0, 4.0, 3.0, 5.0]
APPENDIX_B_LAMBDA = 0.086925
APPENDIX_B_TOTAL_VOLUME = 333.0
APPENDIX_B_FEE_RANGE = (0.70, 3.30)


def _check(checks: List[dict], check_id: str, passed: bool, detail: str) -> None:
    checks.append({"check_id": check_id, "passed": bool(passed), "detail": detail})


def _read_csv_cells(folder: Path, fname: str) -> List[List[str]]:
    text = (folder / fname).read_text(encoding="utf-8")
    return [line.split(",") for line in text.rstrip("\n").split("\n")[1:]]


def _fees_max_decimals(folder: Path) -> int:
    """Max number of digits after '.' across fee strings (string-level check)."""
    max_dp = 0
    for row in _read_csv_cells(folder, "fees.csv"):
        token = row[2]
        dp = len(token.split(".", 1)[1]) if "." in token else 0
        max_dp = max(max_dp, dp)
    return max_dp


def _regen_check(folder: Path, meta: dict, checks: List[dict]) -> None:
    """C6: regenerating from the recorded seed reproduces byte-identical CSVs."""
    try:
        spec = spec_from_meta(meta)
        regenerated = render_instance_files(spec, created_utc=meta["created_utc"])
    except Exception as e:  # noqa: BLE001 - report, don't crash the sweep
        _check(checks, "C6_regen_byte_identical", False, f"regeneration failed: {e}")
        return
    diffs = []
    for fname in CSV_FILES:
        on_disk = (folder / fname).read_bytes()
        rebuilt = regenerated[fname].encode("utf-8")
        if on_disk != rebuilt:
            diffs.append(fname)
    _check(
        checks, "C6_regen_byte_identical", not diffs,
        "all CSVs byte-identical on regeneration" if not diffs
        else f"regenerated content differs: {diffs}",
    )


def _edge_expectations(edge_case: str, cost: np.ndarray, volume: np.ndarray,
                       base_fee: np.ndarray, checks: List[dict]) -> None:
    """C4 replacement for tier 'edge': assert the one deliberate deviation."""
    if edge_case == "E1_uniform_fees":
        ok = np.unique(cost).size == 1
        _check(checks, "C4_edge_expectation", ok,
               f"E1: all fees equal -> {ok} (unique values: {np.unique(cost)[:3]})")
    elif edge_case == "E2_flat_routes":
        flat = np.unique(base_fee).size == 1
        jittered = np.unique(cost).size > 1
        _check(checks, "C4_edge_expectation", flat and jittered,
               f"E2: base_fee flat={flat}, jitter kept={jittered}")
    elif edge_case == "E3_vol_skew":
        n_outliers = int(np.sum(volume == 60.0))
        rest_ok = np.all(np.isin(volume[volume != 60.0], np.arange(1.0, 7.0)))
        _check(checks, "C4_edge_expectation", n_outliers == 1 and bool(rest_ok),
               f"E3: exactly one volume==60 ({n_outliers}), rest in 1..6 ({rest_ok})")
    elif edge_case == "E4_fee_ties":
        one_dp = np.allclose(cost * 10, np.round(cost * 10))
        _check(checks, "C4_edge_expectation", bool(one_dp),
               f"E4: all fees at 1 dp resolution -> {one_dp}")
    elif edge_case == "E5_single_cheap":
        cheap = np.all(cost[:, 0] == 0.10)
        others = cost[:, 1:].min() >= 3.0 if cost.shape[1] > 1 else True
        _check(checks, "C4_edge_expectation", bool(cheap and others),
               f"E5: route0 all 0.10 ({cheap}), other fees >= 3.0 ({others})")
    elif edge_case == "E6_tiny":
        _check(checks, "C4_edge_expectation", cost.size in (1, 4),
               f"E6: tiny instance with {cost.shape[0]}x{cost.shape[1]} cells")
    else:
        _check(checks, "C4_edge_expectation", False, f"unknown edge_case {edge_case!r}")


def _reference_anchors(meta: dict, cost: np.ndarray, volume: np.ndarray,
                       lam: float, checks: List[dict]) -> None:
    """Acceptance-criteria anchors for the two seed-42 reference instances."""
    if meta["instance_id"] == "small_4x3_seed42":
        fees_ok = np.array_equal(cost, np.array(APPENDIX_A_FEES))
        vols_ok = np.array_equal(volume, np.array(APPENDIX_A_VOLUMES))
        _check(checks, "REF_appendix_a", fees_ok and vols_ok,
               f"Appendix A fee matrix exact={fees_ok}, volumes exact={vols_ok}")
    if meta["instance_id"] == "large_100x61_seed42":
        lam_ok = round(lam, 6) == APPENDIX_B_LAMBDA
        range_ok = (float(cost.min()), float(cost.max())) == APPENDIX_B_FEE_RANGE
        vol_ok = float(volume.sum()) == APPENDIX_B_TOTAL_VOLUME
        _check(checks, "REF_appendix_b", lam_ok and range_ok and vol_ok,
               f"lambda->0.086925: {lam_ok}, fee range [0.7,3.3]: {range_ok}, "
               f"total volume 333: {vol_ok}")


def validate_instance(folder: Path) -> dict:
    """Run all applicable checks on one instance folder; write its report."""
    folder = Path(folder)
    meta = json.loads((folder / "instance.json").read_text(encoding="utf-8"))
    tier = meta.get("tier", "?")
    checks: List[dict] = []

    if tier == "invalid":
        # Negative test: the loader MUST reject this instance.
        try:
            load_instance(folder)
            _check(checks, "R1_loader_rejects", False,
                   "loader accepted an intentionally invalid instance")
        except InstanceLoadError as e:
            _check(checks, "R1_loader_rejects", True, f"rejected: {e}")
        _regen_check(folder, meta, checks)
    else:
        # C1+C2+C3+C8: the loader enforces density, unique composite key,
        # contiguous ids, positivity, no NaN, and count consistency.
        try:
            loaded = load_instance(folder)
        except InstanceLoadError as e:
            _check(checks, "C1_C3_C8_loader_roundtrip", False, f"loader rejected: {e}")
            loaded = None
        if loaded is not None:
            problem = loaded.problem
            cost, volume, lam = problem.cost, problem.volume, problem.lam
            base_fee = np.array(
                [float(r[2]) for r in _read_csv_cells(folder, "routes.csv")]
            )
            _check(checks, "C1_C3_C8_loader_roundtrip", True,
                   f"dense {problem.n_payments}x{problem.n_routes} loaded; "
                   "ids contiguous; fees/volumes positive, no NaN")

            max_dp = _fees_max_decimals(folder)
            _check(checks, "C3b_fees_2dp", max_dp <= 2,
                   f"max decimals in fees.csv = {max_dp}")

            if tier in DEFAULT_RECIPE_TIERS:
                fees_ok = bool(cost.min() >= 0.5 and cost.max() <= 3.5)
                vols_ok = bool(np.all(np.isin(volume, np.arange(1.0, 7.0))))
                mono_ok = bool(np.all(np.diff(base_fee) > 0)) if len(base_fee) > 1 else True
                _check(checks, "C4_recipe_ranges", fees_ok and vols_ok and mono_ok,
                       f"fees in [0.5,3.5]: {fees_ok}, volumes in 1..6: {vols_ok}, "
                       f"base_fee strictly increasing: {mono_ok}")
            elif tier == "edge":
                _edge_expectations(meta.get("edge_case"), cost, volume, base_fee, checks)

            if meta["lambda_mode"] == "auto":
                expected = auto_lambda(cost, volume, problem.n_routes)
                ok = abs(lam - expected) <= 1e-9
                _check(checks, "C5_auto_lambda", ok,
                       f"lambda_value {lam!r} vs formula {expected!r} (tol 1e-9)")
            else:
                _check(checks, "C5_auto_lambda", lam > 0,
                       f"fixed lambda_value = {lam}")

            if tier in QAOA_CAP_TIERS:
                _check(checks, "C7_t2_qubit_cap", problem.n_vars <= MAX_QAOA_QUBITS,
                       f"N x M = {problem.n_vars} <= {MAX_QAOA_QUBITS}")

            _reference_anchors(meta, cost, volume, lam, checks)

        _regen_check(folder, meta, checks)

    report = {
        "instance_id": meta.get("instance_id", folder.name),
        "tier": tier,
        "all_passed": all(c["passed"] for c in checks),
        "checks": checks,
    }
    write_text(folder / "validation_report.json", json.dumps(report, indent=2) + "\n")
    return report


def validate_all(instances_dir) -> dict:
    """Validate every instance folder; write the summary; return it."""
    instances_dir = Path(instances_dir)
    reports = [validate_instance(f) for f in iter_instance_folders(instances_dir)]
    failures = [r for r in reports if not r["all_passed"]]
    summary = {
        "n_instances": len(reports),
        "n_passed": len(reports) - len(failures),
        "n_failed": len(failures),
        "failed_instances": [r["instance_id"] for r in failures],
        "reports": reports,
    }
    write_text(instances_dir / "validation_summary.json",
               json.dumps(summary, indent=2) + "\n")
    return summary


def format_summary_table(summary: dict) -> str:
    lines = [
        f"{'instance':42s} {'tier':8s} {'checks':7s} result",
        "-" * 72,
    ]
    for r in summary["reports"]:
        n_ok = sum(c["passed"] for c in r["checks"])
        lines.append(
            f"{r['instance_id']:42s} {r['tier']:8s} {n_ok}/{len(r['checks']):<5d} "
            f"{'PASS' if r['all_passed'] else 'FAIL'}"
        )
    lines.append("-" * 72)
    lines.append(
        f"total: {summary['n_passed']}/{summary['n_instances']} instances passed"
        + (f"  FAILED: {summary['failed_instances']}" if summary["n_failed"] else "")
    )
    return "\n".join(lines)
