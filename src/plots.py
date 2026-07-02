"""Shared plotting helpers (used by both main.py and report.py)."""

from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")  # headless-safe backend
import matplotlib.pyplot as plt
import numpy as np


def plot_convergence(trace, title: str, xlabel: str, fname: str, results_dir: str) -> str:
    """Plot a solver's best-cost-vs-iteration convergence trace."""
    path = os.path.join(results_dir, fname)
    plt.figure(figsize=(7, 4))
    plt.plot(trace, lw=1.5)
    plt.xlabel(xlabel)
    plt.ylabel("Total cost  (fees + congestion)")
    plt.title(title)
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(path, dpi=130)
    plt.close()
    return path


def plot_comparison_large(report, lb, results_dir: str,
                          fname: str = "cost_comparison_large.png") -> str:
    """Bar chart: annealing vs greedy vs lower bound (total cost)."""
    path = os.path.join(results_dir, fname)
    labels = ["Annealing\n(quantum-inspired)", "Greedy\n(baseline)", "Lower bound\n(floor)"]
    values = [report.solver_total, report.greedy_total, lb.total]
    colors = ["#2ca02c", "#ff7f0e", "#7f7f7f"]
    plt.figure(figsize=(6, 4))
    bars = plt.bar(labels, values, color=colors, alpha=0.85)
    for b, v in zip(bars, values):
        plt.text(b.get_x() + b.get_width() / 2, v, f"{v:.0f}",
                 ha="center", va="bottom", fontsize=10)
    plt.ylabel("Total routing cost (lower is better)")
    plt.title("Routing cost: annealing vs greedy vs lower bound")
    plt.tight_layout()
    plt.savefig(path, dpi=130)
    plt.close()
    return path


def plot_load_distribution(loads, problem, results_dir: str,
                           fname: str = "route_loads.png") -> str:
    """Bar chart of volume load per route (sorted), showing how volume spreads."""
    path = os.path.join(results_dir, fname)
    plt.figure(figsize=(7, 4))
    plt.bar(range(len(loads)), np.sort(loads)[::-1], color="#4c72b0", alpha=0.85)
    plt.xlabel(f"route (sorted by load), {problem.n_routes} routes")
    plt.ylabel("volume load")
    plt.title("How annealing spreads volume across routes")
    plt.tight_layout()
    plt.savefig(path, dpi=130)
    plt.close()
    return path
