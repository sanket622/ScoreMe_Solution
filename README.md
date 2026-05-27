# MSME Pipeline Scheduling — CARBA Solution

## Prerequisites
- Python 3.10+
- No external dependencies required (uses only standard library)
- Optional: `matplotlib` for benchmark charts (`pip install matplotlib`)

## Project Structure
```
ScoreMe_Solution/
├── carba.py                    # Main algorithm implementation (Task 5)
├── run.py                      # Benchmark runner + instance generator (Task 6)
├── task1_np_hardness_proof.md  # NP-Hardness formal proof
├── task2_penalty_function.md   # Extended penalty function design
├── task3_algorithm_design.md   # CARBA algorithm pseudocode + rationale
├── task4_approximation_proof.md# Approximation ratio proof
├── task7_design_journal.md     # Design journal / reflection
├── benchmark_results.json      # Saved benchmark output
└── README.md                   # This file
```

## How to Run

### Unit Tests
```bash
python3 carba.py --test
```

### Full Benchmark Suite (9 instances)
```bash
python3 run.py
```

### Solve a Custom Instance
```bash
python3 carba.py instance.json
```

### Instance JSON Format
```json
{
  "tasks": ["T0", "T1", "T2"],
  "conflicts": [[0, 1], [1, 2]],
  "resources": [[4, 16, 2, 1.0], [8, 32, 1, 2.0], [2, 8, 0, 1.5]],
  "capacities": [[32, 128, 8, 6.0], [32, 128, 8, 6.0]],
  "windows": [[0, 1], [0, 1], [0, 1]],
  "weights": [5.0, 3.0, 2.0],
  "K": 2
}
```

### Generate a Custom Instance
```python
from run import generate_instance
import json

instance = generate_instance(n=20, K=6, conflict_density=0.2, seed=99)
with open("custom_instance.json", "w") as f:
    json.dump(instance, f, indent=2)
```

## Output Format
```json
{
  "assignment": {"T0": 0, "T1": 1, "T2": 0},
  "penalty": 12.45,
  "runtime_ms": 23,
  "feasible": true,
  "violation_reason": ""
}
```

## Algorithm Summary
**CARBA** (Conflict-Aware Resource-Balanced Annealer):
1. **Phase 1 — Greedy Construction:** DSATUR-inspired ordering with resource-aware slot selection. Falls back to randomized restarts if initial greedy fails.
2. **Phase 2 — Simulated Annealing:** Feasibility-preserving swap/shift moves with Metropolis criterion and geometric cooling.

Complexity: O(n² × max(K, d)) — polynomial time.
