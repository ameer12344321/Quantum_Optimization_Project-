# Quantum Optimization Prototype — Money-Routing Cost

A prototype that uses **quantum optimization** to minimize the cost of a
money-routing system, and **validates the result against a classical optimizer**.

Two solvers over the *same* QUBO objective:
- **QAOA** (PennyLane, `default.qubit` simulator) for small instances — validated
  to match the exact optimum.
- **Simulated annealing** (quantum-inspired; the identical QUBO a D-Wave annealer
  would consume) that **scales to 100 payments × 61 routes = 6,100 variables**,
  where gate-model QAOA is impossible. See [Scaling](#scaling-why-gate-model-qaoa-cant-reach-100--61).

Everything runs on a laptop in a few seconds (the 6,100-variable instance in ~3 s).

---

## The problem: payment → route assignment

We must route `N` payments (flows of funds) over `M` payment routes (PSPs /
rails / correspondent banks). The small demo is **4 payments × 3 routes = 12
variables (12 qubits)**; the scaling demo is **100 × 61 = 6,100 variables**.

Binary decision variable: `x[i,r] = 1` iff payment `i` is sent via route `r`.

### Objective — total routing cost (minimize)

```
total_cost =  Σ_{i,r} fee[i,r] · x[i,r]            # processing fees
            +  λ · Σ_r ( Σ_i vol_i · x[i,r] )²       # congestion / liquidity cost
```

- **Fees**: each route charges a per-payment processing fee. RouteA is cheapest
  for every payment, so a naive fee-only router dumps *everything* onto RouteA.
- **Congestion cost**: pushing volume through a single rail strains liquidity —
  a real operational cost that grows with the *square* of a route's load. This
  is a genuine objective term (not a soft proxy for a hard constraint), so the
  quantum QUBO and the classical solver optimize the **exact same quantity** and
  can be compared apples-to-apples.

The tension between cheap-but-congested and spread-but-pricier is what makes the
problem non-trivial: the optimum trades a slightly higher fee to avoid congestion.

### Constraint — one route per payment (hard)

```
Σ_r x[i,r] = 1   for every payment i
```

Enforced in the QUBO with a penalty `A · Σ_i (Σ_r x[i,r] − 1)²`, with `A` chosen
large enough to dominate any objective difference.

### QUBO / Ising form

The objective + penalty are assembled into a symmetric matrix `Q` so that
`energy(x) = xᵀ Q x + const`. For the quantum solver this is mapped to an Ising
**cost Hamiltonian** via `x_i = (1 − z_i)/2`, giving Identity / `Z_i` / `Z_iZ_j`
terms whose expectation reproduces the QUBO energy exactly.

---

## How it works

| Stage | File | What it does |
|-------|------|--------------|
| Problem data | [src/problem.py](src/problem.py) | Parametrized `make_instance(N, M)` + the single-source-of-truth `total_cost` objective (auto-scaled `λ`) |
| QUBO | [src/qubo.py](src/qubo.py) | Builds `Q` (fees + congestion + one-hot penalty) |
| Quantum | [src/quantum_solver.py](src/quantum_solver.py) | QAOA in PennyLane: QUBO→Ising, optimize angles (COBYLA), sample (≤ ~24 qubits) |
| **Annealing** | [src/annealing_solver.py](src/annealing_solver.py) | **Simulated annealing over the same QUBO — scales to thousands of variables** |
| Classical | [src/classical_solver.py](src/classical_solver.py) | Exact brute force, QUBO 2ⁿ scan, `fee_optimal`, `lower_bound`, greedy |
| Validation | [src/validate.py](src/validate.py) | Approximation ratio (small) or gap-to-bound (large), savings vs greedy, verdict |
| Plots | [src/plots.py](src/plots.py) | Shared plotting helpers (used by runner + report) |
| Runner | [src/main.py](src/main.py) | Small demo + correctness scan + 100×61 scaling demo + plots |
| Report | [src/report.py](src/report.py) | Generates the deep-technical **REPORT.docx** from a live run |

**Quantum (QAOA):** Hadamard init → `p=3` alternating cost/mixer layers → the
`2p` variational angles are optimized against the analytic expectation of the
cost Hamiltonian with SciPy **COBYLA** → the optimized circuit is sampled and the
lowest-energy bitstring is decoded into a routing. Limited to **≤ ~24 qubits** by
statevector simulation.

**Annealing (scales):** simulated annealing over one categorical variable per
payment (`route[i] ∈ {0..M-1}`), so the one-hot constraint holds by construction.
Each move is an **O(1)** energy delta (incremental route loads) — a full sweep is
`O(N)` regardless of `M`, and **no dense 6100×6100 matrix is ever built**. This is
the same QUBO a quantum annealer (D-Wave) / DQM would consume.

**Classical validation:**
- **Exact brute force** returns the true minimum-total-cost solution (small only).
- A **2ⁿ QUBO scan** confirms the QUBO's global minimizer equals that optimum.
- A **lower bound** (`Σ_i min_r fee[i,r] + λ·total_vol²/M`) is a valid floor on the
  optimum at *any* size — it caps the annealer's optimality gap.
- A **greedy** fee-only baseline (cheapest route per payment) is the bar to beat.

---

## Running it

```bash
pip install -r requirements.txt   # PennyLane, NumPy, SciPy, matplotlib
python src/main.py                              # small demo + correctness scan + 100×61
python src/main.py --payments 100 --routes 61   # a single custom instance
```

The default run does three things: (1) the **small 4×3 demo** where QAOA, exact
brute force, and annealing all agree; (2) a **correctness scan** showing annealing
reproduces the exact optimum at growing solvable sizes; (3) the **100×61 scaling
demo**. Plots are written to `results/` (QAOA + annealing convergence, cost
comparison, route-load distribution).

### Generating the full report

A deep-technical **Microsoft Word report** is generated directly from a live run,
so every number, table, and figure is captured from the code (never drifts):

```bash
pip install -r requirements.txt   # includes python-docx
python src/report.py              # writes REPORT.docx in the project root
```

`src/report.py` runs all solvers, renders the equations (matplotlib mathtext) and
figures, assembles `REPORT.docx` (formulation, methods, results, validation,
scaling, limitations, reproducibility, appendix), and self-checks the output.

### Sample result — small (QAOA = exact = annealing)

```
  QAOA             :  8.59  (fees 5.21 + congestion 3.38)
  Classical exact  :  8.59
  Greedy (fee-only): 10.19
  Approximation ratio 1.0000 | matched exact: YES | +15.7% vs greedy | VERDICT: PASS
  QUBO 2¹² scan == exact: YES   Annealing == exact: YES
```

### Sample result — scaling to 100 × 61 (6,100 variables)

```
  ANNEALING CORRECTNESS SCAN
    4x3  exact 15.59  annealing 15.59  YES
    6x3  exact 20.32  annealing 20.32  YES
    8x4  exact 25.46  annealing 25.46  YES
    9x4  exact 29.89  annealing 29.89  YES   -> optimal everywhere checkable

  LARGE (100 x 61 = 6100 vars)  — QAOA skipped (needs 6100 qubits)
    Annealing            :  319.39   (61/61 routes used, loads 3–7, well balanced)
    Classical lower bound:  244.49   -> gap ≤ 30.6% (bound is loose)
    Greedy (fee-only)    : 1841.58   -> annealing is 82.7% cheaper
    Feasible: YES   Runtime: ~3 s   VERDICT: PASS
```

Greedy piles everything onto the few cheapest routes (huge congestion); annealing
spreads volume across all 61 routes for an **82.7% lower total cost**, in ~3
seconds. The correctness scan is the key evidence: annealing hits the *exact*
optimum everywhere brute force can still verify, so it is trustworthy at 100×61
where exact solving is impossible.

---

## Scaling: why gate-model QAOA can't reach 100 × 61

The QUBO uses **one qubit per (payment, route) pair**:

| Encoding | Qubits for 100×61 | Simulable? |
|---|---|---|
| One-hot (this QUBO) | 100 × 61 = **6,100** | No — statevector = 2^6100 ≈ 10^1836 |
| Binary/log per payment | 100 × ⌈log₂61⌉ = **600** | No — 2^600 ≈ 10^180 |

A `default.qubit` statevector simulator caps near **~24–30 qubits**; NISQ hardware
can't run meaningful QAOA at 6,100 logical qubits either. This is a ceiling of the
*method*. `solve_qaoa` raises a clear error above `MAX_QAOA_QUBITS` (24) rather
than hanging.

**The scalable path — annealing on the identical QUBO.** Simulated annealing in
the one-hot-feasible domain (above) handles 6,100 variables in seconds and is
validated by (a) exact match on all solvable sizes, and (b) a valid lower bound at
full scale. The *same* QUBO is directly submittable to real quantum-annealing
hardware — **D-Wave's DQM natively supports categorical variables**, or a one-hot
QUBO with chain-strength penalties — the natural next step for actual quantum
execution at this scale.

---

## Tuning

Key knobs:

- CLI: `--payments`, `--routes`, `--seed`, `--sweeps`, `--restarts`.
- `make_instance(N, M, seed, lam=...)` — `lam=None` uses `DEFAULT_LAMBDA`;
  `lam="auto"` scales congestion to match fees at any size; or pass a float.
- `DEFAULT_A` in `problem.py` — one-hot penalty strength (QAOA path).
- `solve_annealing(problem, n_restarts, sweeps, seed)` — anneal effort.
- `solve_qaoa(..., p_layers, shots, maxiter)` — QAOA effort (≤ `MAX_QAOA_QUBITS`).

## Notes & limitations

- QAOA runs on a **noiseless simulator**; it demonstrates the method, not a
  hardware speedup, and is capped at ~24 qubits.
- At 100×61 the "quantum" solver is **quantum-inspired** simulated annealing on
  the QUBO. Its optimality is validated exactly on small sizes and bounded (≤ gap
  to a valid lower bound) at scale; real quantum-annealing execution (D-Wave DQM)
  is the natural next step and consumes the identical model.
- Congestion is modeled as a smooth quadratic cost. A **hard** volume-capacity
  limit (`Σ_i vol_i x[i,r] ≤ Cap_r`) would need extra slack qubits to encode the
  inequality exactly — a natural next extension.
```
