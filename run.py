"""
Task 6: Benchmarking Script and Instance Generator
Runs CARBA on all required benchmark instances and produces structured results.
"""

import json
import random
import time
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from carba import load_instance, solve, brute_force_optimal, Instance


def generate_instance(n, K, d=4, conflict_density=0.3, seed=42):
    """
    Generate a random MSME Credit Pipeline Scheduling instance.
    Provided by assignment — DO NOT MODIFY.
    """
    random.seed(seed)
    tasks = [f'T{i}' for i in range(n)]
    conflicts = [(i, j) for i in range(n) for j in range(i+1, n)
                 if random.random() < conflict_density]
    cap = [32, 128, 8, 6.0]
    resources = [[random.uniform(1, cap[dim] // (n // K + 1))
                  for dim in range(4)] for _ in range(n)]
    capacities = [cap[:] for _ in range(K)]
    windows = []
    for _ in range(n):
        lo = random.randint(0, K - 2)
        hi = random.randint(lo + 1, K - 1)
        windows.append((lo, hi))
    weights = [random.uniform(1, 10) for _ in range(n)]
    return dict(tasks=tasks, conflicts=conflicts,
                resources=resources, capacities=capacities,
                windows=windows, weights=weights, K=K)


# Benchmark configurations from the assignment
BENCHMARKS = [
    # Small instances (compare against brute-force optimal)
    {"n": 8,   "K": 3,  "density": 0.3, "seed": 1,  "category": "small"},
    {"n": 10,  "K": 4,  "density": 0.4, "seed": 2,  "category": "small"},
    {"n": 12,  "K": 4,  "density": 0.5, "seed": 3,  "category": "small"},
    # Medium instances
    {"n": 50,  "K": 8,  "density": 0.25, "seed": 10, "category": "medium"},
    {"n": 100, "K": 10, "density": 0.30, "seed": 11, "category": "medium"},
    {"n": 150, "K": 12, "density": 0.35, "seed": 12, "category": "medium"},
    # Stress instances
    {"n": 200, "K": 15, "density": 0.40, "seed": 20, "category": "stress"},
    {"n": 200, "K": 5,  "density": 0.60, "seed": 21, "category": "stress"},  # tight K
    {"n": 200, "K": 20, "density": 0.10, "seed": 22, "category": "stress"},  # sparse
]


def run_benchmarks():
    """Run all benchmark instances and collect results."""
    results = []
    print("=" * 90)
    print(f"{'Instance':<20} {'n':>4} {'K':>3} {'dens':>5} {'Penalty':>10} {'Time(ms)':>9} {'Feasible':>8} {'Ratio':>7}")
    print("=" * 90)

    for bench in BENCHMARKS:
        instance_data = generate_instance(
            n=bench["n"], K=bench["K"],
            conflict_density=bench["density"], seed=bench["seed"]
        )

        # Solve with CARBA
        result = solve(instance_data)

        # For small instances, compute brute-force optimal
        ratio = "N/A"
        opt_penalty = None
        if bench["category"] == "small" and result["feasible"]:
            inst = load_instance(instance_data)
            opt_assign, opt_penalty = brute_force_optimal(inst)
            if opt_penalty and opt_penalty > 0:
                ratio = f"{result['penalty'] / opt_penalty:.3f}"

        label = f"n={bench['n']},K={bench['K']},d={bench['density']}"
        print(f"{label:<20} {bench['n']:>4} {bench['K']:>3} {bench['density']:>5.2f} "
              f"{result['penalty']:>10.2f} {result['runtime_ms']:>9} "
              f"{'YES' if result['feasible'] else 'NO':>8} {ratio:>7}")

        results.append({
            "config": bench,
            "penalty": result["penalty"],
            "runtime_ms": result["runtime_ms"],
            "feasible": result["feasible"],
            "violation_reason": result["violation_reason"],
            "optimal_penalty": opt_penalty,
            "approx_ratio": float(ratio) if ratio != "N/A" else None,
            "assignment": result["assignment"]
        })

    print("=" * 90)

    # Summary statistics
    feasible_count = sum(1 for r in results if r["feasible"])
    print(f"\nFeasibility: {feasible_count}/{len(results)} instances solved")

    small_ratios = [r["approx_ratio"] for r in results if r["approx_ratio"] is not None]
    if small_ratios:
        print(f"Approximation ratios (small instances): {small_ratios}")
        print(f"  Mean: {sum(small_ratios)/len(small_ratios):.4f}")
        print(f"  Max:  {max(small_ratios):.4f}")

    return results


def generate_charts(results):
    """Generate penalty vs n and runtime vs n charts."""
    try:
        import matplotlib.pyplot as plt

        feasible_results = [r for r in results if r["feasible"]]
        ns = [r["config"]["n"] for r in feasible_results]
        penalties = [r["penalty"] for r in feasible_results]
        runtimes = [r["runtime_ms"] for r in feasible_results]

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))

        # Penalty vs n
        ax1.scatter(ns, penalties, c='steelblue', s=80, edgecolors='navy', zorder=5)
        ax1.set_xlabel('Number of Tasks (n)')
        ax1.set_ylabel('Total Penalty P(σ)')
        ax1.set_title('CARBA: Penalty vs Problem Size')
        ax1.grid(True, alpha=0.3)

        # Runtime vs n
        ax2.scatter(ns, runtimes, c='coral', s=80, edgecolors='darkred', zorder=5)
        ax2.set_xlabel('Number of Tasks (n)')
        ax2.set_ylabel('Runtime (ms)')
        ax2.set_title('CARBA: Runtime vs Problem Size')
        ax2.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(os.path.join(os.path.dirname(__file__), 'benchmark_charts.png'), dpi=150)
        print("\n✓ Charts saved to benchmark_charts.png")
    except ImportError:
        print("\n⚠ matplotlib not available — skipping chart generation")


def save_results(results):
    """Save detailed results to JSON."""
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'benchmark_results.json')
    # Remove assignment from saved results (too verbose)
    save_data = []
    for r in results:
        entry = {k: v for k, v in r.items() if k != "assignment"}
        save_data.append(entry)
    with open(output_path, 'w') as f:
        json.dump(save_data, f, indent=2)
    print(f"✓ Detailed results saved to benchmark_results.json")


if __name__ == "__main__":
    print("CARBA Benchmark Suite — MSME Pipeline Scheduling")
    print(f"Running {len(BENCHMARKS)} instances...\n")

    results = run_benchmarks()
    save_results(results)
    generate_charts(results)
