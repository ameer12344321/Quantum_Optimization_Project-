"""Regenerating from recorded seed + generator_version gives byte-identical CSVs."""

import json
import sys
from pathlib import Path

V2_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2_ROOT))

from datagen.generator import CSV_FILES, render_instance_files, spec_from_meta  # noqa: E402

INSTANCES = V2_ROOT / "instances"

SAMPLE = (
    "small_4x3_seed42",
    "exact_9x4_seed104",
    "qaoa_6x4_seed42",
    "large_100x61_seed42",
    "stress_500x100_seed101",
    "edge-e1-uniformfees_8x4_seed42",
    "edge-e3-volskew_8x4_seed42",
    "edge-e5-singlecheap_8x4_seed42",
    "edge-e6-tiny_1x1_seed42",
    "invalid-missingrow_4x3_seed42",
    "invalid-zerovolume_4x3_seed42",
)


def test_regeneration_byte_identical():
    for name in SAMPLE:
        folder = INSTANCES / name
        meta = json.loads((folder / "instance.json").read_text(encoding="utf-8"))
        regenerated = render_instance_files(spec_from_meta(meta), meta["created_utc"])
        for fname in CSV_FILES:
            on_disk = (folder / fname).read_bytes()
            rebuilt = regenerated[fname].encode("utf-8")
            assert on_disk == rebuilt, f"{name}/{fname}: bytes differ on regeneration"
        print(f"PASS {name}: all CSVs byte-identical")


if __name__ == "__main__":
    test_regeneration_byte_identical()
    print("ALL REGENERATION TESTS PASS")
