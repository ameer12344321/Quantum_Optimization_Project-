"""Appendix A/B reference numbers must reproduce exactly from the recipe."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datagen.recipe import generate_arrays, route_names  # noqa: E402


def test_appendix_a_small_4x3_seed42():
    a = generate_arrays(4, 3, 42, lambda_mode="fixed", lambda_value=0.02)
    expected_fees = np.array([
        [1.16, 1.96, 3.22],
        [1.12, 1.76, 3.29],
        [1.16, 2.17, 2.78],
        [0.97, 1.92, 3.26],
    ])
    assert np.array_equal(a.fee, expected_fees), f"fee matrix mismatch:\n{a.fee}"
    assert np.array_equal(a.volume, np.array([5.0, 4.0, 3.0, 5.0])), a.volume
    assert a.lam == 0.02
    assert route_names(3) == ["RouteA", "RouteB", "RouteC"]
    print("PASS test_appendix_a_small_4x3_seed42")


def test_appendix_b_large_100x61_seed42():
    a = generate_arrays(100, 61, 42, lambda_mode="auto")
    assert round(a.lam, 6) == 0.086925, a.lam
    assert (float(a.fee.min()), float(a.fee.max())) == (0.70, 3.30), (a.fee.min(), a.fee.max())
    assert float(a.volume.sum()) == 333.0, a.volume.sum()
    assert np.all(np.isin(a.volume, np.arange(1.0, 7.0)))
    names = route_names(61)
    assert names[0] == "R00" and names[60] == "R60"
    print("PASS test_appendix_b_large_100x61_seed42")


def test_edge_hooks_deviate_in_one_way():
    default = generate_arrays(8, 4, 42, lambda_mode="auto")
    e1 = generate_arrays(8, 4, 42, lambda_mode="auto", edge_case="E1_uniform_fees")
    assert np.unique(e1.fee).size == 1 and e1.fee[0, 0] == 2.0
    # E1 keeps the volume stream identical to the default recipe (draw order preserved).
    assert np.array_equal(e1.volume, default.volume)

    e2 = generate_arrays(8, 4, 42, lambda_mode="auto", edge_case="E2_flat_routes")
    assert np.unique(e2.base_fee).size == 1 and np.unique(e2.fee).size > 1

    e3 = generate_arrays(8, 4, 42, lambda_mode="auto", edge_case="E3_vol_skew")
    assert e3.volume[0] == 60.0 and np.array_equal(e3.fee, default.fee)
    assert np.array_equal(e3.volume[1:], default.volume[1:])

    e4 = generate_arrays(8, 4, 42, lambda_mode="auto", edge_case="E4_fee_ties")
    assert np.allclose(e4.fee * 10, np.round(e4.fee * 10))

    e5 = generate_arrays(8, 4, 42, lambda_mode="auto", edge_case="E5_single_cheap")
    assert np.all(e5.fee[:, 0] == 0.10) and e5.fee[:, 1:].min() >= 3.0
    assert e5.base_fee[0] == 0.10

    e6 = generate_arrays(1, 1, 42, lambda_mode="fixed", edge_case="E6_tiny")
    assert e6.fee.shape == (1, 1) and e6.volume.shape == (1,)
    print("PASS test_edge_hooks_deviate_in_one_way")


if __name__ == "__main__":
    test_appendix_a_small_4x3_seed42()
    test_appendix_b_large_100x61_seed42()
    test_edge_hooks_deviate_in_one_way()
    print("ALL RECIPE TESTS PASS")
