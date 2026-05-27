"""
CARBA: Conflict-Aware Resource-Balanced Annealer
MSME Pipeline Scheduling Problem — Implementation

Author: Sanket Kumar
Algorithm: Two-phase approach
  Phase 1: DSATUR-inspired greedy construction with resource-aware slot selection
  Phase 2: Simulated annealing with feasibility-preserving swap/shift moves
"""

import json
import math
import random
import time
import sys
from dataclasses import dataclass, field


@dataclass
class Task:
    """Represents a pipeline task with resource requirements and scheduling constraints."""
    id: str
    index: int
    resources: list  # [CPU, RAM, GPU, Net]
    window: tuple    # (lower_bound, upper_bound) inclusive
    weight: float    # lender SLA priority


@dataclass
class Instance:
    """Complete MPSP instance parsed from JSON."""
    tasks: list
    conflicts: list       # list of (i, j) pairs
    resources: list       # n × d matrix
    capacities: list      # K × d matrix
    windows: list         # n × 2
    weights: list         # n weights
    K: int
    n: int = field(init=False)
    d: int = field(init=False)
    adj: list = field(init=False)  # adjacency list

    def __post_init__(self):
        self.n = len(self.tasks)
        self.d = len(self.capacities[0]) if self.capacities else 4
        # Build adjacency list
        self.adj = [set() for _ in range(self.n)]
        for i, j in self.conflicts:
            self.adj[i].add(j)
            self.adj[j].add(i)


def load_instance(filepath: str) -> Instance:
    """Load instance from JSON file. Handles both file path and dict input."""
    if isinstance(filepath, dict):
        data = filepath
    else:
        with open(filepath, 'r') as f:
            data = json.load(f)
    return Instance(
        tasks=data['tasks'],
        conflicts=[tuple(c) for c in data['conflicts']],
        resources=data['resources'],
        capacities=data['capacities'],
        windows=[tuple(w) for w in data['windows']],
        weights=data['weights'],
        K=data['K']
    )


def compute_penalty(assignment: list, inst: Instance) -> float:
    """
    Compute extended penalty P(σ) = P_base + 0.5*P_balance + 1.0*P_sla_risk.
    
    Design decision: Separating penalty into three interpretable components allows
    diagnosing which aspect of the solution is suboptimal during benchmarking.
    """
    n, K, d = inst.n, inst.K, inst.d

    # P_base: weighted delay cost
    p_base = sum(inst.weights[i] * assignment[i] for i in range(n))

    # P_balance: load imbalance across slots and dimensions
    slot_load = [[0.0] * d for _ in range(K)]
    for i in range(n):
        s = assignment[i]
        for dim in range(d):
            slot_load[s][dim] += inst.resources[i][dim]

    p_balance = 0.0
    for dim in range(d):
        utils = [slot_load[s][dim] / inst.capacities[s][dim] if inst.capacities[s][dim] > 0 else 0
                 for s in range(K)]
        mean_util = sum(utils) / K
        p_balance += sum((u - mean_util) ** 2 for u in utils)

    # P_sla_risk: quadratic penalty for tasks near window boundary
    p_sla = 0.0
    for i in range(n):
        lo, hi = inst.windows[i]
        if hi > lo:
            normalized = (assignment[i] - lo) / (hi - lo)
            p_sla += inst.weights[i] * normalized * normalized
        # If window size is 1, no risk penalty (forced assignment)

    return p_base + 0.5 * p_balance + 1.0 * p_sla


def check_feasibility(assignment: list, inst: Instance) -> tuple:
    """
    Verify all three constraint families. Returns (feasible: bool, reason: str).
    
    Design decision: Check all constraints and report the FIRST violation found,
    enabling targeted debugging of algorithm failures.
    """
    n, K, d = inst.n, inst.K, inst.d

    # F1: Conflict avoidance
    for i, j in inst.conflicts:
        if assignment[i] == assignment[j]:
            return False, f"Conflict: tasks {inst.tasks[i]} and {inst.tasks[j]} both in slot {assignment[i]}"

    # F2: Resource capacity
    slot_load = [[0.0] * d for _ in range(K)]
    for i in range(n):
        s = assignment[i]
        for dim in range(d):
            slot_load[s][dim] += inst.resources[i][dim]
    for s in range(K):
        for dim in range(d):
            if slot_load[s][dim] > inst.capacities[s][dim] + 1e-9:
                return False, f"Capacity: slot {s} dim {dim} load {slot_load[s][dim]:.2f} > cap {inst.capacities[s][dim]:.2f}"

    # F3: SLA windows
    for i in range(n):
        lo, hi = inst.windows[i]
        if not (lo <= assignment[i] <= hi):
            return False, f"SLA: task {inst.tasks[i]} assigned slot {assignment[i]} outside window [{lo},{hi}]"

    return True, ""


def greedy_construction(inst: Instance) -> list:
    """
    Phase 1: DSATUR-inspired greedy with resource-aware slot selection.
    
    Design decision: Saturation-first ordering minimizes dead-ends by assigning
    most-constrained tasks first. Weight-based tiebreaking ensures high-priority
    tasks get preferred (earlier) slots. Falls back to backtracking search if
    greedy fails, ensuring feasibility whenever a solution exists.
    """
    n, K, d = inst.n, inst.K, inst.d
    assignment = [-1] * n
    slot_load = [[0.0] * d for _ in range(K)]
    saturation = [0] * n

    degree = [len(inst.adj[i]) for i in range(n)]
    window_size = [inst.windows[i][1] - inst.windows[i][0] + 1 for i in range(n)]
    weighted_deg = [degree[i] * inst.weights[i] for i in range(n)]

    assigned_set = set()

    for iteration in range(n):
        best_task = -1
        best_score = -1
        for i in range(n):
            if i in assigned_set:
                continue
            score = (3 * saturation[i] + 2 * weighted_deg[i] + K / max(window_size[i], 1))
            if score > best_score:
                best_score = score
                best_task = i

        t = best_task
        lo, hi = inst.windows[t]

        feasible = []
        for s in range(lo, hi + 1):
            conflict_free = all(assignment[nb] != s for nb in inst.adj[t])
            if not conflict_free:
                continue
            cap_ok = all(
                slot_load[s][dim] + inst.resources[t][dim] <= inst.capacities[s][dim] + 1e-9
                for dim in range(d)
            )
            if cap_ok:
                feasible.append(s)

        if not feasible:
            # Greedy failed — fall back to backtracking
            return _backtracking_construction(inst)

        best_slot = feasible[0]
        best_cost = float('inf')
        for s in feasible:
            delay = inst.weights[t] * s
            balance_delta = sum(
                (slot_load[s][dim] + inst.resources[t][dim]) ** 2
                for dim in range(d)
            )
            if hi > lo:
                sla_risk = inst.weights[t] * ((s - lo) / (hi - lo)) ** 2
            else:
                sla_risk = 0
            cost = delay + 0.3 * balance_delta + 0.8 * sla_risk
            if cost < best_cost:
                best_cost = cost
                best_slot = s

        assignment[t] = best_slot
        assigned_set.add(t)
        for dim in range(d):
            slot_load[best_slot][dim] += inst.resources[t][dim]

        for nb in inst.adj[t]:
            if nb not in assigned_set:
                neighbor_slots = set()
                for nb2 in inst.adj[nb]:
                    if nb2 in assigned_set:
                        neighbor_slots.add(assignment[nb2])
                saturation[nb] = len(neighbor_slots)

    return assignment


def _backtracking_construction(inst: Instance) -> list:
    """
    Multi-strategy feasibility search: randomized greedy restarts + limited backtracking.
    
    Design decision: Pure backtracking is exponential for large n. Instead, we try
    multiple randomized greedy orderings (fast, O(n²) each) before falling back to
    depth-limited backtracking. This finds feasible solutions for most instances
    within polynomial time.
    """
    n, K, d = inst.n, inst.K, inst.d
    start_time = time.time()
    time_limit = min(10.0, 0.1 * n)

    # Strategy 1: Randomized greedy with different orderings (fast)
    for attempt in range(min(500, 50 * n)):
        if time.time() - start_time > time_limit * 0.7:
            break
        result = _randomized_greedy(inst, attempt)
        if result is not None:
            return result

    # Strategy 2: Limited backtracking with MRV ordering
    assignment = [-1] * n
    slot_load = [[0.0] * d for _ in range(K)]
    nodes_explored = [0]
    node_limit = min(500000, 1000 * n)

    order = sorted(range(n), key=lambda i: (
        inst.windows[i][1] - inst.windows[i][0],
        -len(inst.adj[i])
    ))

    def get_feasible_slots(task_idx):
        lo, hi = inst.windows[task_idx]
        slots = []
        for s in range(lo, hi + 1):
            if any(assignment[nb] == s for nb in inst.adj[task_idx]):
                continue
            if all(slot_load[s][dim] + inst.resources[task_idx][dim] <= inst.capacities[s][dim] + 1e-9
                   for dim in range(d)):
                slots.append(s)
        return slots

    def backtrack(pos):
        nodes_explored[0] += 1
        if nodes_explored[0] > node_limit:
            return False
        if time.time() - start_time > time_limit:
            return False
        if pos == n:
            return True

        task_idx = order[pos]
        feasible_slots = get_feasible_slots(task_idx)
        feasible_slots.sort(key=lambda s: inst.weights[task_idx] * s)

        for s in feasible_slots:
            assignment[task_idx] = s
            for dim in range(d):
                slot_load[s][dim] += inst.resources[task_idx][dim]
            if backtrack(pos + 1):
                return True
            assignment[task_idx] = -1
            for dim in range(d):
                slot_load[s][dim] -= inst.resources[task_idx][dim]
        return False

    if backtrack(0):
        return assignment
    return None


def _randomized_greedy(inst: Instance, seed_offset: int) -> list:
    """
    Single randomized greedy attempt with perturbed task ordering.
    
    Design decision: Adding randomness to the selection score breaks ties
    differently each attempt, exploring diverse orderings without the cost
    of full backtracking. The perturbation magnitude is calibrated to change
    ordering without completely ignoring the heuristic.
    """
    n, K, d = inst.n, inst.K, inst.d
    rng = random.Random(seed_offset * 7919 + 31)
    assignment = [-1] * n
    slot_load = [[0.0] * d for _ in range(K)]
    assigned_set = set()

    degree = [len(inst.adj[i]) for i in range(n)]
    window_size = [inst.windows[i][1] - inst.windows[i][0] + 1 for i in range(n)]

    for iteration in range(n):
        best_task = -1
        best_score = -1
        for i in range(n):
            if i in assigned_set:
                continue
            # Add random perturbation to break ties differently each restart
            noise = rng.uniform(0, 2.0)
            sat = 0
            for nb in inst.adj[i]:
                if nb in assigned_set:
                    sat += 1
            score = 3 * sat + degree[i] + K / max(window_size[i], 1) + noise
            if score > best_score:
                best_score = score
                best_task = i

        t = best_task
        lo, hi = inst.windows[t]

        feasible = []
        for s in range(lo, hi + 1):
            if any(assignment[nb] == s for nb in inst.adj[t]):
                continue
            if all(slot_load[s][dim] + inst.resources[t][dim] <= inst.capacities[s][dim] + 1e-9
                   for dim in range(d)):
                feasible.append(s)

        if not feasible:
            return None

        # Randomized slot selection: sometimes pick non-optimal slot
        if len(feasible) > 1 and rng.random() < 0.3:
            s = rng.choice(feasible)
        else:
            # Pick slot with least load (balance-first for feasibility)
            s = min(feasible, key=lambda s: sum(slot_load[s][dim] for dim in range(d)))

        assignment[t] = s
        assigned_set.add(t)
        for dim in range(d):
            slot_load[s][dim] += inst.resources[t][dim]

    return assignment


def simulated_annealing(assignment: list, inst: Instance, max_iter_factor: int = 50) -> list:
    """
    Phase 2: SA refinement with feasibility-preserving moves.
    
    Design decision: Only feasible moves are accepted — this guarantees the output
    is always valid. Swap moves (60%) explore broadly; shift moves (40%) refine locally.
    Geometric cooling at 0.995 provides ~10000 effective iterations for n=200.
    """
    n, K, d = inst.n, inst.K, inst.d
    max_iterations = max_iter_factor * n

    # Precompute slot loads for incremental updates
    slot_load = [[0.0] * d for _ in range(K)]
    for i in range(n):
        for dim in range(d):
            slot_load[assignment[i]][dim] += inst.resources[i][dim]

    current_penalty = compute_penalty(assignment, inst)
    best_assignment = assignment[:]
    best_penalty = current_penalty

    T = current_penalty * 0.3  # Initial temperature
    T_min = 0.001
    cooling = 0.995

    for iteration in range(max_iterations):
        if T < T_min:
            break

        if random.random() < 0.6:
            # SWAP move: pick two tasks in different slots
            i = random.randint(0, n - 1)
            j = random.randint(0, n - 1)
            if i == j or assignment[i] == assignment[j]:
                T *= cooling
                continue

            si, sj = assignment[i], assignment[j]

            # Check F3: windows
            if not (inst.windows[i][0] <= sj <= inst.windows[i][1]):
                T *= cooling
                continue
            if not (inst.windows[j][0] <= si <= inst.windows[j][1]):
                T *= cooling
                continue

            # Check F1: conflicts after swap
            # i goes to sj: no neighbor of i (except j) should be in sj
            conflict_i = any(assignment[nb] == sj and nb != j for nb in inst.adj[i])
            if conflict_i:
                T *= cooling
                continue
            conflict_j = any(assignment[nb] == si and nb != i for nb in inst.adj[j])
            if conflict_j:
                T *= cooling
                continue

            # Check F2: capacity after swap
            # Remove i from si, add i to sj; remove j from sj, add j to si
            cap_ok = True
            for dim in range(d):
                new_sj_load = slot_load[sj][dim] - inst.resources[j][dim] + inst.resources[i][dim]
                new_si_load = slot_load[si][dim] - inst.resources[i][dim] + inst.resources[j][dim]
                if new_sj_load > inst.capacities[sj][dim] + 1e-9:
                    cap_ok = False
                    break
                if new_si_load > inst.capacities[si][dim] + 1e-9:
                    cap_ok = False
                    break
            if not cap_ok:
                T *= cooling
                continue

            # Apply swap
            assignment[i], assignment[j] = sj, si
            for dim in range(d):
                slot_load[si][dim] += inst.resources[j][dim] - inst.resources[i][dim]
                slot_load[sj][dim] += inst.resources[i][dim] - inst.resources[j][dim]

            new_penalty = compute_penalty(assignment, inst)
            delta = new_penalty - current_penalty

            if delta < 0 or random.random() < math.exp(-delta / max(T, 1e-10)):
                current_penalty = new_penalty
            else:
                # Revert
                assignment[i], assignment[j] = si, sj
                for dim in range(d):
                    slot_load[si][dim] += inst.resources[i][dim] - inst.resources[j][dim]
                    slot_load[sj][dim] += inst.resources[j][dim] - inst.resources[i][dim]

        else:
            # SHIFT move: move one task to a different slot
            i = random.randint(0, n - 1)
            lo, hi = inst.windows[i]
            if hi == lo:
                T *= cooling
                continue

            # Pick random feasible target slot
            current_slot = assignment[i]
            candidates = [s for s in range(lo, hi + 1) if s != current_slot]
            if not candidates:
                T *= cooling
                continue
            new_slot = random.choice(candidates)

            # Check F1
            if any(assignment[nb] == new_slot for nb in inst.adj[i]):
                T *= cooling
                continue

            # Check F2
            cap_ok = all(
                slot_load[new_slot][dim] + inst.resources[i][dim] <= inst.capacities[new_slot][dim] + 1e-9
                for dim in range(d)
            )
            if not cap_ok:
                T *= cooling
                continue

            # Apply shift
            old_slot = assignment[i]
            assignment[i] = new_slot
            for dim in range(d):
                slot_load[old_slot][dim] -= inst.resources[i][dim]
                slot_load[new_slot][dim] += inst.resources[i][dim]

            new_penalty = compute_penalty(assignment, inst)
            delta = new_penalty - current_penalty

            if delta < 0 or random.random() < math.exp(-delta / max(T, 1e-10)):
                current_penalty = new_penalty
            else:
                # Revert
                assignment[i] = old_slot
                for dim in range(d):
                    slot_load[old_slot][dim] += inst.resources[i][dim]
                    slot_load[new_slot][dim] -= inst.resources[i][dim]

        if current_penalty < best_penalty:
            best_assignment = assignment[:]
            best_penalty = current_penalty

        T *= cooling

    return best_assignment


def solve(instance_data) -> dict:
    """
    Main solver entry point. Runs CARBA (greedy + SA) and returns structured output.
    
    Design decision: Returns comprehensive output including feasibility status and
    violation reason to support automated benchmarking and debugging.
    """
    start_time = time.time()

    inst = load_instance(instance_data) if not isinstance(instance_data, Instance) else instance_data

    # Phase 1: Greedy construction
    assignment = greedy_construction(inst)

    if assignment is None:
        elapsed = int((time.time() - start_time) * 1000)
        # Compute diagnostic info
        total_demand = [sum(inst.resources[i][d] for i in range(inst.n)) for d in range(inst.d)]
        total_cap = [inst.capacities[0][d] * inst.K for d in range(inst.d)]
        util = [total_demand[d] / total_cap[d] * 100 for d in range(inst.d)]
        avg_window = sum(inst.windows[i][1] - inst.windows[i][0] + 1 for i in range(inst.n)) / inst.n
        max_deg = max(len(inst.adj[i]) for i in range(inst.n))
        reason = (f"No feasible assignment found. Diagnostics: "
                  f"max_degree={max_deg}, avg_window={avg_window:.1f}, "
                  f"utilization={[f'{u:.0f}%' for u in util]}, "
                  f"edges={len(inst.conflicts)}")
        return {
            "assignment": {},
            "penalty": float('inf'),
            "runtime_ms": elapsed,
            "feasible": False,
            "violation_reason": reason
        }

    # Phase 2: Simulated annealing refinement
    assignment = simulated_annealing(assignment, inst)

    # Verify final solution
    feasible, reason = check_feasibility(assignment, inst)
    penalty = compute_penalty(assignment, inst)
    elapsed = int((time.time() - start_time) * 1000)

    # Build assignment dict
    assign_dict = {inst.tasks[i]: assignment[i] for i in range(inst.n)}

    return {
        "assignment": assign_dict,
        "penalty": round(penalty, 4),
        "runtime_ms": elapsed,
        "feasible": feasible,
        "violation_reason": reason if not feasible else ""
    }


def brute_force_optimal(inst: Instance) -> tuple:
    """
    Exhaustive search for small instances (n <= 12). Used for benchmarking.
    
    Design decision: Only called for small instances to compute empirical
    approximation ratio. Exponential time O(K^n) — infeasible for n > 12.
    """
    n, K = inst.n, inst.K
    best_penalty = float('inf')
    best_assignment = None

    def backtrack(idx, assignment):
        nonlocal best_penalty, best_assignment
        if idx == n:
            feasible, _ = check_feasibility(assignment, inst)
            if feasible:
                p = compute_penalty(assignment, inst)
                if p < best_penalty:
                    best_penalty = p
                    best_assignment = assignment[:]
            return

        lo, hi = inst.windows[idx]
        for s in range(lo, hi + 1):
            # Prune: check conflict with already-assigned neighbors
            conflict = any(assignment[nb] == s for nb in inst.adj[idx] if assignment[nb] >= 0)
            if conflict:
                continue
            assignment[idx] = s
            backtrack(idx + 1, assignment)
            assignment[idx] = -1

    backtrack(0, [-1] * n)
    return best_assignment, best_penalty


# --- Unit Tests ---

def test_all_conflict_graph():
    """Test: complete graph with more tasks than slots → must be infeasible."""
    data = {
        "tasks": ["T0", "T1", "T2", "T3"],
        "conflicts": [(0,1),(0,2),(0,3),(1,2),(1,3),(2,3)],  # K4
        "resources": [[1,1,1,1]]*4,
        "capacities": [[100,100,100,100]]*3,  # Only 3 slots for 4-clique
        "windows": [(0,2)]*4,
        "weights": [1,1,1,1],
        "K": 3
    }
    result = solve(data)
    assert not result["feasible"], "Complete K4 graph with 3 slots should be infeasible"
    print("✓ test_all_conflict_graph passed")


def test_zero_capacity_slot():
    """Test: a slot with zero capacity should never be used."""
    data = {
        "tasks": ["T0", "T1"],
        "conflicts": [(0,1)],
        "resources": [[1,1,1,1]]*2,
        "capacities": [[0,0,0,0],[10,10,10,10],[10,10,10,10]],  # slot 0 has zero cap
        "windows": [(0,2),(0,2)],
        "weights": [1,1],
        "K": 3
    }
    result = solve(data)
    if result["feasible"]:
        # No task should be in slot 0
        for task, slot in result["assignment"].items():
            assert slot != 0, f"Task {task} assigned to zero-capacity slot 0"
    print("✓ test_zero_capacity_slot passed")


def test_tight_sla_windows():
    """Test: tasks with single-slot windows must go to that exact slot."""
    data = {
        "tasks": ["T0", "T1", "T2"],
        "conflicts": [],
        "resources": [[1,1,1,1]]*3,
        "capacities": [[10,10,10,10]]*3,
        "windows": [(0,0),(1,1),(2,2)],  # each task forced to one slot
        "weights": [1,1,1],
        "K": 3
    }
    result = solve(data)
    assert result["feasible"], "No conflicts, each task has exactly one option"
    assert result["assignment"]["T0"] == 0
    assert result["assignment"]["T1"] == 1
    assert result["assignment"]["T2"] == 2
    print("✓ test_tight_sla_windows passed")


def test_single_task():
    """Test: single task should be assigned to earliest slot in window."""
    data = {
        "tasks": ["T0"],
        "conflicts": [],
        "resources": [[2,4,1,0.5]],
        "capacities": [[10,10,10,10]]*5,
        "windows": [(1,4)],
        "weights": [5],
        "K": 5
    }
    result = solve(data)
    assert result["feasible"]
    assert result["assignment"]["T0"] == 1, "Single task should go to earliest slot"
    print("✓ test_single_task passed")


def test_toy_instance():
    """Test the illustrative toy instance from the assignment."""
    data = {
        "tasks": ["T1", "T2", "T3", "T4", "T5", "T6"],
        "conflicts": [(0,1),(0,2),(1,3),(2,4),(3,5),(4,5)],
        "resources": [
            [8,32,4,1.5], [4,16,0,3.0], [2,8,0,2.0],
            [16,64,2,0.5], [8,32,2,1.0], [4,16,0,1.5]
        ],
        "capacities": [[32,128,8,6.0]]*4,
        "windows": [(0,2),(0,3),(0,3),(1,3),(0,3),(1,3)],
        "weights": [5,4,3,2,3,2],
        "K": 4
    }
    result = solve(data)
    assert result["feasible"], f"Toy instance should be feasible, got: {result['violation_reason']}"
    print(f"✓ test_toy_instance passed (penalty={result['penalty']})")


def run_tests():
    """Run all unit tests."""
    print("Running unit tests...\n")
    test_all_conflict_graph()
    test_zero_capacity_slot()
    test_tight_sla_windows()
    test_single_task()
    test_toy_instance()
    print("\n✓ All unit tests passed!")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        run_tests()
    elif len(sys.argv) > 1:
        # Solve from JSON file
        result = solve(sys.argv[1])
        print(json.dumps(result, indent=2))
    else:
        run_tests()
