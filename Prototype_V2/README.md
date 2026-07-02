# Prototype V2 — Data-Driven Quantum Money-Routing Optimization

V2 recreates the V1 quantum optimization system as a **self-contained,
data-driven pipeline**: synthetic business datasets are generated as standalone
versioned files (per [SYNTHETIC_DATA_SPEC.docx](SYNTHETIC_DATA_SPEC.docx)),
loaded through a strict loader, solved by a **quantum-inspired simulated
annealer** (plus gate-model QAOA on small instances) against classical
baselines, and explored in an **interactive static dashboard**.

## The problem

Assign `N` payments to `M` payment routes (PSPs / rails / correspondent banks),
minimizing

```
total_cost = Σ_{i,r} fee[i,r]·x[i,r]  +  λ · Σ_r (Σ_i vol_i·x[i,r])²
subject to  Σ_r x[i,r] = 1  for every payment i
```

Cheap routes attract every payment (greedy piles volume on them), but
congestion grows with the *square* of a route's load — the interesting optimum
pays slightly higher fees to spread volume. Encoded as a QUBO with a one-hot
penalty; solved and cross-validated by every solver on the identical objective.

## Pipeline

```
python generate_data.py       # 1. 44 instance folders + Section-8 validation reports
python run_benchmarks.py      # 2. all solvers on all instances -> results/results.json
python build_dashboard.py     # 3. embed results -> dashboard/results_data.js
start dashboard\index.html    # 4. open the interactive dashboard (no server needed)
```

Runtime: steps 1+3 take seconds. Step 2 is ~2 min with `--skip-qaoa`; the
default run adds gate-model QAOA on instances up to 16 qubits (~15–30 min
total, dominated by the three 16-qubit QAOA instances). `--qaoa-max-qubits 24`
opts into the 20/24-qubit T2 instances (tens of minutes to hours each).

Tests (plain asserts, no pytest):

```
python tests/test_recipe_reference.py     # Appendix A/B reference numbers
python tests/test_loader.py               # round-trip + invalid rejection
python tests/test_regen_byte_identical.py # byte-identical regeneration
```

## Layout

| Path | What it is |
|---|---|
| `datagen/recipe.py` | Normative generation recipe (NumPy PCG64, jitter drawn first) + E1–E6 edge hooks |
| `datagen/tiers.py` | The 44-instance catalogue (T1–T4 + edge + invalid) as data |
| `datagen/writer.py` / `generator.py` | Deterministic LF renderers; regeneration is byte-identical |
| `datagen/loader.py` | `load_instance(path)` — strict structural checks, rejects invalid instances |
| `datagen/validator.py` | Spec Section-8 QA → `validation_report.json` per instance + summary |
| `v2core/` | Solver core ported from V1: problem/QUBO/annealing/QAOA/classical/validate |
| `instances/` | Generated datasets: `instance.json`, `payments.csv`, `routes.csv`, `fees.csv` |
| `results/results.json` | All benchmark output (costs, loads, convergence, verdicts) |
| `dashboard/index.html` | Static interactive dashboard (Plotly.js CDN + embedded results) |

## Dataset tiers

| Tier | Sizes (N×M) | λ | Seeds | Purpose |
|---|---|---|---|---|
| `small` | 4×3 | fixed 0.02 | 42 | Appendix-A reference (optimal 8.59, greedy 10.19) |
| `exact` (T1) | 4×3, 6×3, 8×4, 9×4 | auto | 42,101–104 | Brute force solvable; annealing must match exactly |
| `qaoa` (T2) | 4×4, 5×4, 6×4 (16–24 qubits) | fixed 0.02 | 42,7,123 | Gate-model QAOA demo |
| `large` (T3) | 100×61 (6,100 vars) | auto | 42,101–104 | Annealing scaling demo vs lower bound + greedy |
| `stress` (T4) | 200×80, 500×100 | auto | 42,101 | Headroom (50,000 binary vars) |
| `edge` | E1–E6 deviations | per rule | 42 | Solver robustness (flat fees, volume outlier, ties, greedy trap, tiny) |
| `invalid` | 4×3, corrupted | — | 42 | Loader must reject (missing fee row / zero volume) |

Every instance regenerates **byte-identically** from the seed recorded in its
`instance.json` (`np.random.default_rng(seed)`; jitter drawn before volumes).

## Solvers compared

- **Annealing (quantum-inspired, headline)** — simulated annealing in the
  one-hot-feasible categorical domain (`route[i] ∈ {0..M−1}`), O(1) move
  deltas, geometric cooling, greedy warm start. Runs on every instance up to
  500×100; the identical QUBO is what a D-Wave annealer / DQM would consume.
- **QAOA (gate-model quantum)** — PennyLane statevector, p=3, COBYLA;
  feasible only to ~24 qubits (default cap here: 16).
- **Exact brute force** — ground truth wherever `M^N ≤ 2,000,000`, plus a
  2ⁿ QUBO scan cross-check on tiny instances.
- **Greedy (fee-only)** — the naive baseline every optimizer must beat.
- **Lower bound** — `Σ_i min_r fee + λ·V²/M`, a valid floor at any scale that
  caps the annealer's optimality gap.

## Reference results (seed 42)

- `small_4x3_seed42`: QAOA = exact = annealing = **8.59** (fees 5.21 +
  congestion 3.38); greedy 10.19.
- T1: annealing matches the exact optimum on **all 20** instances.
- `large_100x61_seed42` (λ = 0.086925): annealing ≈ **318**, greedy 1841.58 →
  **82.7% cheaper**, all 61 routes used; lower bound 244.49 (gap ≤ ~30%).
