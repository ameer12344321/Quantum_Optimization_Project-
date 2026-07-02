"""v2core — self-contained solver core for Prototype V2.

A port of the validated V1 solver stack (``../src``) with one deliberate
difference: no in-code instance generation. Instances are loaded from the
external synthetic dataset files specified in SYNTHETIC_DATA_SPEC.docx via
``datagen.loader.load_instance``.

Modules
-------
problem            ProblemInstance + the single-source-of-truth objective
qubo               QUBO matrix assembly (fees + congestion + one-hot penalty)
annealing_solver   quantum-inspired categorical simulated annealing (headline)
quantum_solver     gate-model QAOA (PennyLane, <= MAX_QAOA_QUBITS)
classical_solver   exact brute force, QUBO scan, greedy, lower bound
validate           apples-to-apples validation reports
"""

from .problem import (
    DEFAULT_A,
    DEFAULT_LAMBDA,
    ProblemInstance,
    assignment_to_bitstring,
    auto_lambda,
    congestion_cost,
    decode,
    route_loads,
    routing_fee,
    total_cost,
    var_index,
)
from .qubo import build_qubo, qubo_energy

__all__ = [
    "DEFAULT_A",
    "DEFAULT_LAMBDA",
    "ProblemInstance",
    "assignment_to_bitstring",
    "auto_lambda",
    "congestion_cost",
    "decode",
    "route_loads",
    "routing_fee",
    "total_cost",
    "var_index",
    "build_qubo",
    "qubo_energy",
]
