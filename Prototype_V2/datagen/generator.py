"""Turn an InstanceSpec into an instance folder on disk (spec section 3).

``render_instance_files`` is the single rendering path: the generator writes
its output and the validator regenerates through the *same* function for the
byte-identical check (spec section 8.6). Corruption for the two intentionally
invalid instances happens at the rendered-content level, so even those folders
regenerate byte-for-byte.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from datagen.recipe import (
    GENERATOR_VERSION,
    SCHEMA_VERSION,
    GeneratedArrays,
    generate_arrays,
    route_names,
)
from datagen.tiers import InstanceSpec, default_specs
from datagen.writer import (
    render_fees_csv,
    render_instance_json,
    render_payments_csv,
    render_routes_csv,
    write_text,
)

CSV_FILES = ("payments.csv", "routes.csv", "fees.csv")


def build_meta(spec: InstanceSpec, arrays: GeneratedArrays, created_utc: str) -> dict:
    """instance.json content: the ten spec keys (in spec order) + documented extras."""
    meta = {
        "schema_version": SCHEMA_VERSION,
        "instance_id": spec.folder_name,
        "tier": spec.tier,
        "n_payments": spec.n_payments,
        "n_routes": spec.n_routes,
        "lambda_mode": arrays.lambda_mode,
        "lambda_value": arrays.lam,
        "seed": spec.seed,
        "generator_version": GENERATOR_VERSION,
        "created_utc": created_utc,
    }
    if spec.edge_case is not None:
        meta["edge_case"] = spec.edge_case
    if spec.corruption is not None:
        meta["corruption"] = spec.corruption
    return meta


def corrupt_fees_missing_row(content: str) -> str:
    """Drop the last data row of fees.csv -> dense-matrix check must fail."""
    lines = content.rstrip("\n").split("\n")
    return "\n".join(lines[:-1]) + "\n"


def corrupt_payments_zero_volume(content: str) -> str:
    """Set payment 0's volume to 0.0 -> positive-volume check must fail."""
    lines = content.rstrip("\n").split("\n")
    pid, _ = lines[1].split(",", 1)
    lines[1] = f"{pid},0.0"
    return "\n".join(lines) + "\n"


def render_instance_files(spec: InstanceSpec, created_utc: str) -> Dict[str, str]:
    """Render all four files (post-corruption) as filename -> content strings."""
    arrays = generate_arrays(
        spec.n_payments,
        spec.n_routes,
        spec.seed,
        lambda_mode=spec.lambda_mode,
        lambda_value=spec.lambda_value,
        edge_case=spec.edge_case,
    )
    files = {
        "instance.json": render_instance_json(build_meta(spec, arrays, created_utc)),
        "payments.csv": render_payments_csv(arrays.volume),
        "routes.csv": render_routes_csv(arrays.base_fee, route_names(spec.n_routes)),
        "fees.csv": render_fees_csv(arrays.fee),
    }
    if spec.corruption == "missing_row":
        files["fees.csv"] = corrupt_fees_missing_row(files["fees.csv"])
    elif spec.corruption == "zero_volume":
        files["payments.csv"] = corrupt_payments_zero_volume(files["payments.csv"])
    elif spec.corruption is not None:
        raise ValueError(f"unknown corruption {spec.corruption!r}")
    return files


def generate_instance(spec: InstanceSpec, instances_dir: Path) -> Path:
    """Write one instance folder; returns its path."""
    created_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    folder = Path(instances_dir) / spec.folder_name
    folder.mkdir(parents=True, exist_ok=True)
    for fname, content in render_instance_files(spec, created_utc).items():
        write_text(folder / fname, content)
    return folder


def generate_all(instances_dir: Path, specs: Optional[List[InstanceSpec]] = None) -> List[Path]:
    specs = default_specs() if specs is None else specs
    return [generate_instance(spec, instances_dir) for spec in specs]


def spec_from_meta(meta: dict) -> InstanceSpec:
    """Reconstruct the InstanceSpec recorded in an instance.json (for regeneration)."""
    instance_id = meta["instance_id"]
    tier_token = instance_id.split("_", 1)[0]
    tag = tier_token.split("-", 1)[1] if "-" in tier_token else None
    return InstanceSpec(
        tier=meta["tier"],
        n_payments=meta["n_payments"],
        n_routes=meta["n_routes"],
        seed=meta["seed"],
        lambda_mode=meta["lambda_mode"],
        lambda_value=meta["lambda_value"] if meta["lambda_mode"] == "fixed" else None,
        edge_case=meta.get("edge_case"),
        tag=tag,
        corruption=meta.get("corruption"),
    )
