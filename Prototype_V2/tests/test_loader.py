"""Loader round-trip on valid instances + rejection of the invalid pair."""

import sys
from pathlib import Path

import numpy as np

V2_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2_ROOT))

from datagen.loader import InstanceLoadError, load_instance  # noqa: E402
from datagen.recipe import generate_arrays  # noqa: E402

INSTANCES = V2_ROOT / "instances"


def test_roundtrip_small():
    loaded = load_instance(INSTANCES / "small_4x3_seed42")
    p = loaded.problem
    a = generate_arrays(4, 3, 42, lambda_mode="fixed", lambda_value=0.02)
    assert np.array_equal(p.cost, a.fee)
    assert np.array_equal(p.volume, a.volume)
    assert p.lam == 0.02
    assert p.route_names == ["RouteA", "RouteB", "RouteC"]
    assert loaded.meta["tier"] == "small"
    print("PASS test_roundtrip_small")


def test_roundtrip_large():
    loaded = load_instance(INSTANCES / "large_100x61_seed42")
    p = loaded.problem
    a = generate_arrays(100, 61, 42, lambda_mode="auto")
    assert np.array_equal(p.cost, a.fee)
    assert np.array_equal(p.volume, a.volume)
    assert abs(p.lam - a.lam) <= 1e-15
    assert p.n_vars == 6100
    print("PASS test_roundtrip_large")


def test_roundtrip_tiny_edges():
    for name in ("edge-e6-tiny_1x1_seed42", "edge-e6-tiny_2x2_seed42"):
        p = load_instance(INSTANCES / name).problem
        assert p.cost.shape == (p.n_payments, p.n_routes)
    print("PASS test_roundtrip_tiny_edges")


def test_invalid_instances_rejected():
    for name, expect in (
        ("invalid-missingrow_4x3_seed42", "fees.csv"),
        ("invalid-zerovolume_4x3_seed42", "volume"),
    ):
        try:
            load_instance(INSTANCES / name)
        except InstanceLoadError as e:
            assert expect in str(e), f"{name}: error should mention {expect!r}, got: {e}"
            print(f"PASS {name} rejected: {e}")
        else:
            raise AssertionError(f"{name} was NOT rejected by the loader")


if __name__ == "__main__":
    test_roundtrip_small()
    test_roundtrip_large()
    test_roundtrip_tiny_edges()
    test_invalid_instances_rejected()
    print("ALL LOADER TESTS PASS")
