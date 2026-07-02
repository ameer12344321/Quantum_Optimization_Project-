---
name: project-v2-money-routing
description: Prototype_V2 money-routing optimization model, objective conventions, and how to independently validate results.json
metadata:
  type: project
---

Prototype_V2 (`c:/Users/ameer/Quantum_Optimization_Project/Prototype_V2`) is a "money routing" payment→route assignment problem. Each of N payments goes on exactly one of M routes.

Objective (MINIMIZED, single source of truth in `v2core/problem.py`):
`total = fees + lambda * sum_r load_r^2`, where `fee = sum_i cost[i, route[i]]`, `load_r = sum of volumes on route r`. No constant offset. One-hot "exactly one route per payment" is enforced structurally in the categorical annealer (not via penalty), so annealing solutions are always feasible.

Key conventions verified:
- `lambda` auto-scaled per instance (`auto_lambda`), travels in `instance.json`/results as `lambda_value`. All solvers use the same lam.
- `lower_bound.total = fee_lb + cong_lb` where `fee_lb = sum_i min_r cost[i,r]`, `cong_lb = lambda*V^2/M` (V=total volume). Both individually valid → sum is a valid floor. Loose but rigorous.
- `greedy` == fee_optimal == each payment on argmin fee route (ignores congestion).
- `savings_vs_greedy_pct = 100*(greedy_total - ann_total)/greedy_total`; `gap_to_bound_pct = 100*(ann_total - lb_total)/lb_total`; `approximation_ratio = ann_total/exact_total`.
- Exact brute force reported when `M^N <= 2,000,000`.
- Two intentionally invalid instances (invalid-missingrow: 11 fee rows not 12; invalid-zerovolume: volume 0) are REJECTED by `datagen.loader` → `summary.invalid_rejected=2`.

**Why:** This is a read-only audit target; results.json is benchmark output validated against classical ground truth.
**How to apply:** To independently validate, `sys.path.insert(0, prototype_v2_root)` then `from datagen.loader import load_instance`. Reimplement objective/brute-force from scratch (do NOT import v2core solvers — that would be circular). Full brute force of all 33 exact-reported instances is feasible (max N=9,M=4 → 262k combos).

Audit result (2026-07-02): results.json is fully self-consistent and correct. All 33 exact instances brute-force-match true optimum for BOTH exact and annealing; large/stress annealing >= lower_bound; all summary claims (t1_all_matched_exact=true, n_matched_exact=33, t3_all_beat_greedy_50=true, invalid_rejected=2) hold. Zero defects found.
