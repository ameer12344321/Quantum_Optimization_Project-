"""The full instance catalogue (SYNTHETIC_DATA_SPEC sections 6-7) as data.

Folder convention:  instances/<tier[-tag]>_<N>x<M>_seed<S>/
Seed 42 appears in every tier -- it anchors the Appendix A/B reference numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

# Extra seeds beyond the reference seed 42.
_EXTRA_SEEDS = (101, 102, 103, 104)


@dataclass(frozen=True)
class InstanceSpec:
    """Everything needed to (re)generate one instance folder deterministically."""

    tier: str                          # instance.json tier: small|exact|qaoa|large|stress|edge|invalid
    n_payments: int
    n_routes: int
    seed: int
    lambda_mode: str                   # "auto" | "fixed"
    lambda_value: Optional[float] = None   # only meaningful for "fixed"
    edge_case: Optional[str] = None    # E1..E6 recipe deviation
    tag: Optional[str] = None          # folder-name tag, e.g. "e3-volskew"
    corruption: Optional[str] = None   # None | "missing_row" | "zero_volume"

    @property
    def folder_name(self) -> str:
        tier_token = f"{self.tier}-{self.tag}" if self.tag else self.tier
        return f"{tier_token}_{self.n_payments}x{self.n_routes}_seed{self.seed}"


def default_specs() -> List[InstanceSpec]:
    """The 44-instance catalogue: T1-T4 + edge + invalid, seed 42 everywhere."""
    specs: List[InstanceSpec] = []

    # small -- the Appendix-A reference instance (validated fixed-lambda demo).
    specs.append(InstanceSpec("small", 4, 3, 42, "fixed", 0.02))

    # T1 exact-validation: brute force still solvable; annealing must match it.
    for (n, m) in ((4, 3), (6, 3), (8, 4), (9, 4)):
        for seed in (42,) + _EXTRA_SEEDS:
            specs.append(InstanceSpec("exact", n, m, seed, "auto"))

    # T2 QAOA-range: N*M <= 24 qubits, fixed lambda 0.02.
    for seed in (42, 7, 123):
        specs.append(InstanceSpec("qaoa", 4, 4, seed, "fixed", 0.02))
    specs.append(InstanceSpec("qaoa", 5, 4, 42, "fixed", 0.02))
    specs.append(InstanceSpec("qaoa", 6, 4, 42, "fixed", 0.02))

    # T3 scale: the validated 100x61 = 6,100-variable annealing demo.
    for seed in (42,) + _EXTRA_SEEDS:
        specs.append(InstanceSpec("large", 100, 61, seed, "auto"))

    # T4 stress: headroom; annealing is O(N) per sweep so these stay tractable.
    for (n, m) in ((200, 80), (500, 100)):
        for seed in (42, 101):
            specs.append(InstanceSpec("stress", n, m, seed, "auto"))

    # Edge cases: one deliberate deviation each (8x4 = 32 vars -> auto lambda,
    # per spec: auto for every instance with N*M > 24; tiny ones stay fixed).
    edge_8x4 = (
        ("E1_uniform_fees", "e1-uniformfees"),
        ("E2_flat_routes", "e2-flatroutes"),
        ("E3_vol_skew", "e3-volskew"),
        ("E4_fee_ties", "e4-feeties"),
        ("E5_single_cheap", "e5-singlecheap"),
    )
    for edge_case, tag in edge_8x4:
        specs.append(InstanceSpec("edge", 8, 4, 42, "auto", edge_case=edge_case, tag=tag))
    specs.append(InstanceSpec("edge", 1, 1, 42, "fixed", 0.02, edge_case="E6_tiny", tag="e6-tiny"))
    specs.append(InstanceSpec("edge", 2, 2, 42, "fixed", 0.02, edge_case="E6_tiny", tag="e6-tiny"))

    # Intentionally invalid instances for negative-testing the loader.
    specs.append(InstanceSpec("invalid", 4, 3, 42, "fixed", 0.02,
                              tag="missingrow", corruption="missing_row"))
    specs.append(InstanceSpec("invalid", 4, 3, 42, "fixed", 0.02,
                              tag="zerovolume", corruption="zero_volume"))

    return specs
