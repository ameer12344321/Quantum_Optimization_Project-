"""Strict instance loader (SYNTHETIC_DATA_SPEC section 10).

``load_instance(path)`` reads the four files of an instance folder, runs the
*structural* integrity checks that make an instance unloadable, and pivots
fees.csv into the (N, M) cost matrix of a ``v2core.ProblemInstance``.

Structural checks (loader) vs recipe QA (validator): edge-case instances
deliberately violate recipe rules (flat fees, volume 60, 1-dp fees) but must
still LOAD; the two intentionally invalid instances (missing fee row, zero
volume) must be REJECTED here with a clear error.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import numpy as np

from v2core.problem import ProblemInstance

REQUIRED_FILES = ("instance.json", "payments.csv", "routes.csv", "fees.csv")
REQUIRED_META_KEYS = (
    "schema_version", "instance_id", "tier", "n_payments", "n_routes",
    "lambda_mode", "lambda_value", "seed", "generator_version", "created_utc",
)
HEADERS = {
    "payments.csv": ["payment_id", "volume"],
    "routes.csv": ["route_id", "route_name", "base_fee"],
    "fees.csv": ["payment_id", "route_id", "fee"],
}


class InstanceLoadError(ValueError):
    """A dataset instance failed a structural integrity check."""


@dataclass
class LoadedInstance:
    problem: ProblemInstance
    meta: dict
    path: Path


def _read_rows(folder: Path, fname: str) -> List[List[str]]:
    with open(folder / fname, "r", encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        raise InstanceLoadError(f"{fname}: file is empty")
    if rows[0] != HEADERS[fname]:
        raise InstanceLoadError(
            f"{fname}: bad header {rows[0]!r}, expected {HEADERS[fname]!r}"
        )
    return rows[1:]


def _parse_int(fname: str, row_no: int, field: str, value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise InstanceLoadError(
            f"{fname} row {row_no}: {field} {value!r} is not an integer"
        ) from None


def _parse_float(fname: str, row_no: int, field: str, value: str) -> float:
    try:
        x = float(value)
    except ValueError:
        raise InstanceLoadError(
            f"{fname} row {row_no}: {field} {value!r} is not a number"
        ) from None
    if math.isnan(x) or math.isinf(x):
        raise InstanceLoadError(f"{fname} row {row_no}: {field} is {value!r}")
    return x


def _check_contiguous_ids(fname: str, ids: List[int], expected_n: int, label: str) -> None:
    if sorted(ids) != list(range(expected_n)):
        raise InstanceLoadError(
            f"{fname}: {label} values must be exactly 0..{expected_n - 1} "
            f"(contiguous, no gaps/duplicates); got {sorted(set(ids))[:10]}..."
            if len(ids) > 10 else
            f"{fname}: {label} values must be exactly 0..{expected_n - 1}; got {sorted(ids)}"
        )


def load_instance(path) -> LoadedInstance:
    """Load and structurally validate one instance folder."""
    folder = Path(path)
    if not folder.is_dir():
        raise InstanceLoadError(f"instance folder not found: {folder}")
    for fname in REQUIRED_FILES:
        if not (folder / fname).is_file():
            raise InstanceLoadError(f"{folder.name}: missing required file {fname}")

    # --- instance.json ------------------------------------------------------
    try:
        meta = json.loads((folder / "instance.json").read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise InstanceLoadError(f"instance.json: invalid JSON ({e})") from None
    if not isinstance(meta, dict):
        raise InstanceLoadError(
            f"instance.json: top level must be a JSON object, got {type(meta).__name__}"
        )
    missing = [k for k in REQUIRED_META_KEYS if k not in meta]
    if missing:
        raise InstanceLoadError(f"instance.json: missing keys {missing}")
    n_payments, n_routes = meta["n_payments"], meta["n_routes"]
    # NB: bool is a subclass of int in Python -- exclude it explicitly.
    if not (isinstance(n_payments, int) and not isinstance(n_payments, bool)
            and n_payments >= 1):
        raise InstanceLoadError(f"instance.json: n_payments must be an int >= 1, got {n_payments!r}")
    if not (isinstance(n_routes, int) and not isinstance(n_routes, bool)
            and n_routes >= 1):
        raise InstanceLoadError(f"instance.json: n_routes must be an int >= 1, got {n_routes!r}")
    if meta["lambda_mode"] not in ("auto", "fixed"):
        raise InstanceLoadError(
            f"instance.json: lambda_mode must be 'auto' or 'fixed', got {meta['lambda_mode']!r}"
        )
    lam = meta["lambda_value"]
    if not (isinstance(lam, (int, float)) and not isinstance(lam, bool)
            and lam > 0 and math.isfinite(lam)):
        raise InstanceLoadError(f"instance.json: lambda_value must be > 0, got {lam!r}")

    # --- payments.csv (sorted by id) ----------------------------------------
    rows = _read_rows(folder, "payments.csv")
    if len(rows) != n_payments:
        raise InstanceLoadError(
            f"payments.csv: {len(rows)} rows but instance.json says n_payments={n_payments}"
        )
    pay_ids, volumes = [], {}
    for k, row in enumerate(rows, start=2):
        if len(row) != 2:
            raise InstanceLoadError(f"payments.csv row {k}: expected 2 fields, got {len(row)}")
        pid = _parse_int("payments.csv", k, "payment_id", row[0])
        vol = _parse_float("payments.csv", k, "volume", row[1])
        if vol <= 0:
            raise InstanceLoadError(
                f"payments.csv row {k}: volume must be > 0, got {vol} (payment_id {pid})"
            )
        pay_ids.append(pid)
        volumes[pid] = vol
    _check_contiguous_ids("payments.csv", pay_ids, n_payments, "payment_id")
    volume = np.array([volumes[i] for i in range(n_payments)], dtype=float)

    # --- routes.csv (sorted by id) ------------------------------------------
    rows = _read_rows(folder, "routes.csv")
    if len(rows) != n_routes:
        raise InstanceLoadError(
            f"routes.csv: {len(rows)} rows but instance.json says n_routes={n_routes}"
        )
    route_ids, names = [], {}
    for k, row in enumerate(rows, start=2):
        if len(row) != 3:
            raise InstanceLoadError(f"routes.csv row {k}: expected 3 fields, got {len(row)}")
        rid = _parse_int("routes.csv", k, "route_id", row[0])
        if not row[1]:
            raise InstanceLoadError(f"routes.csv row {k}: empty route_name")
        _parse_float("routes.csv", k, "base_fee", row[2])
        route_ids.append(rid)
        names[rid] = row[1]
    _check_contiguous_ids("routes.csv", route_ids, n_routes, "route_id")
    route_names = [names[r] for r in range(n_routes)]

    # --- fees.csv: dense N x M pivot ----------------------------------------
    rows = _read_rows(folder, "fees.csv")
    if len(rows) != n_payments * n_routes:
        raise InstanceLoadError(
            f"fees.csv: expected exactly {n_payments} x {n_routes} = "
            f"{n_payments * n_routes} rows (dense matrix), got {len(rows)}"
        )
    cost = np.full((n_payments, n_routes), np.nan)
    for k, row in enumerate(rows, start=2):
        if len(row) != 3:
            raise InstanceLoadError(f"fees.csv row {k}: expected 3 fields, got {len(row)}")
        pid = _parse_int("fees.csv", k, "payment_id", row[0])
        rid = _parse_int("fees.csv", k, "route_id", row[1])
        fee = _parse_float("fees.csv", k, "fee", row[2])
        if not (0 <= pid < n_payments) or not (0 <= rid < n_routes):
            raise InstanceLoadError(
                f"fees.csv row {k}: ({pid}, {rid}) outside 0..{n_payments - 1} x 0..{n_routes - 1}"
            )
        if fee <= 0:
            raise InstanceLoadError(f"fees.csv row {k}: fee must be > 0, got {fee}")
        if not np.isnan(cost[pid, rid]):
            raise InstanceLoadError(
                f"fees.csv row {k}: duplicate (payment_id, route_id) = ({pid}, {rid})"
            )
        cost[pid, rid] = fee
    if np.isnan(cost).any():
        missing_pairs = np.argwhere(np.isnan(cost))[:5].tolist()
        raise InstanceLoadError(
            f"fees.csv: dense matrix incomplete -- missing (payment_id, route_id) "
            f"pairs, e.g. {missing_pairs}"
        )

    problem = ProblemInstance(
        n_payments=n_payments,
        n_routes=n_routes,
        cost=cost,
        volume=volume,
        route_names=route_names,
        lam=float(lam),
    )
    return LoadedInstance(problem=problem, meta=meta, path=folder)


def iter_instance_folders(instances_dir) -> List[Path]:
    """All instance folders (containing an instance.json), sorted by name."""
    root = Path(instances_dir)
    return sorted(
        (p for p in root.iterdir() if p.is_dir() and (p / "instance.json").is_file()),
        key=lambda p: p.name,
    )
