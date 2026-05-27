# Task 3: Algorithm Design — Conflict-Aware Resource-Balanced Annealer (CARBA)

## Algorithm Name: CARBA
**Conflict-Aware Resource-Balanced Annealer** — A hybrid combining greedy initial construction (DSATUR-inspired) with simulated annealing refinement using a resource-aware neighbourhood function.

---

## Design Rationale

MPSP combines three NP-hard subproblems. No single algorithmic family handles all three well:
- **Graph coloring heuristics** (DSATUR) handle conflicts but ignore resources
- **Bin packing** handles resources but ignores conflict structure
- **Simulated annealing** can optimize any objective but needs a good starting point

CARBA uses a **two-phase approach**: Phase 1 builds a feasible solution using conflict-aware greedy construction; Phase 2 optimizes penalty via simulated annealing with moves that maintain feasibility.

---

## Structured Pseudocode

```
ALGORITHM CARBA(tasks, conflicts, resources, capacities, windows, weights, K)
────────────────────────────────────────────────────────────────────────────────

PHASE 1: GREEDY CONSTRUCTION (DSATUR-inspired with resource awareness)
────────────────────────────────────────────────────────────────────────────────

1.  Build adjacency list adj[] from conflict edges
2.  Initialize assignment σ[i] = UNASSIGNED for all tasks
3.  Initialize slot_load[s][d] = 0 for all slots s, dimensions d
4.  Initialize slot_tasks[s] = {} for all slots s

    // Priority queue ordered by: (saturation_degree DESC, weighted_degree DESC, window_tightness DESC)
5.  Compute for each task i:
        degree[i] = |{j : (i,j) ∈ E}|                    // conflict degree
        window_size[i] = u_i - l_i + 1                    // SLA flexibility
        weighted_degree[i] = degree[i] × w[i]             // priority-weighted conflict pressure

6.  WHILE unassigned tasks remain:
7.      Select task t* with MAXIMUM priority score:
            score(i) = 3×saturation(i) + 2×weighted_degree[i] + (K / window_size[i])
            // Justification: Tasks with high saturation (many neighbors already colored)
            // have fewest options → assign first. Tight windows break ties.
            // Weight factor ensures high-priority tasks get preferred slots.

8.      Compute feasible_slots(t*) = {s ∈ [l_t*, u_t*] :
            (a) ∀ neighbor j of t*: σ[j] ≠ s              // F1: no conflict
            (b) ∀ dim d: slot_load[s][d] + r_d(t*) ≤ C_d(s)  // F2: capacity OK
        }

9.      IF feasible_slots(t*) is EMPTY:
10.         RETURN (INFEASIBLE, "Task t* has no valid slot — conflicts and/or capacity exhaust all windows")

11.     Select best slot s* from feasible_slots(t*) by:
            s* = argmin_{s ∈ feasible_slots} [
                w(t*) × s                                  // minimize delay cost
                + 0.5 × Δ_balance(s, t*)                   // prefer balanced slots
                + 1.0 × sla_risk(t*, s)                    // prefer early in window
            ]
            // Δ_balance estimates the increase in load variance if t* is placed in s
            // sla_risk = w(t*) × ((s - l_t*) / (u_t* - l_t*))²

12.     SET σ[t*] = s*
13.     UPDATE slot_load[s*][d] += r_d(t*) for all d
14.     UPDATE saturation counts for all unassigned neighbors of t*

15. END WHILE
16. Record initial_penalty = P(σ)

────────────────────────────────────────────────────────────────────────────────
PHASE 2: SIMULATED ANNEALING REFINEMENT
────────────────────────────────────────────────────────────────────────────────

17. SET T_init = initial_penalty × 0.3        // initial temperature proportional to penalty
18. SET T_min = 0.001
19. SET cooling_rate = 0.995
20. SET max_iterations = 50 × n               // scale with problem size
21. SET best_σ = σ, best_penalty = P(σ)
22. SET T = T_init

23. WHILE T > T_min AND iterations < max_iterations:
24.     SELECT move type randomly:
            - SWAP (60%): Pick two tasks i,j in different slots; swap their assignments
            - SHIFT (40%): Pick one task i; move to a different feasible slot

25.     IF move type = SWAP:
26.         Pick random task i, pick random task j where σ[i] ≠ σ[j]
27.         Check feasibility of σ' where σ'[i]=σ[j], σ'[j]=σ[i]:
                - F1: i has no neighbor in slot σ[j] (other than j); j has no neighbor in slot σ[i] (other than i)
                - F2: resource constraints still hold after swap
                - F3: σ[j] ∈ [l_i, u_i] AND σ[i] ∈ [l_j, u_j]

28.     IF move type = SHIFT:
29.         Pick random task i
30.         Pick random slot s ≠ σ[i] where s ∈ [l_i, u_i]
31.         Check feasibility:
                - F1: no neighbor of i is in slot s
                - F2: slot_load[s] + r(i) ≤ C(s) (after removing i from current slot)

32.     IF move is feasible:
33.         Compute ΔP = P(σ') - P(σ)          // incremental penalty change
34.         IF ΔP < 0:                          // improvement — always accept
35.             ACCEPT move, update σ
36.         ELSE:
37.             Accept with probability exp(-ΔP / T)   // Metropolis criterion
38.             // Justification: allows escaping local minima; probability decreases
39.             // as temperature drops, converging to greedy improvement

40.     IF P(σ) < best_penalty:
41.         best_σ = σ, best_penalty = P(σ)

42.     T = T × cooling_rate                   // geometric cooling
43.     iterations += 1

44. END WHILE
45. RETURN (best_σ, best_penalty, FEASIBLE)
```

---

## Line-Level Justification of Key Decisions

| Line | Decision | Justification |
|------|----------|---------------|
| 7 | Saturation-first ordering | Tasks with most colored neighbors have fewest remaining options — assigning them first avoids dead-ends (DSATUR principle) |
| 7 | Window tightness as tiebreaker | Tasks with narrow windows (e.g., [2,3]) must be placed before flexible tasks (e.g., [1,10]) to avoid infeasibility |
| 11 | Multi-objective slot selection | Greedy on delay alone ignores balance; greedy on balance alone ignores priority. Combined score produces better initial solutions. |
| 17 | Temperature proportional to penalty | Scales annealing acceptance to problem magnitude — avoids too-hot (random walk) or too-cold (stuck in local minimum) |
| 24 | 60/40 swap/shift ratio | Swaps explore more of the solution space (two tasks change) but are harder to make feasible. Shifts are more likely feasible but less exploratory. 60/40 balances exploration vs. acceptance rate. |
| 37 | Metropolis criterion | Standard SA acceptance — mathematically proven to converge to global optimum given sufficient cooling time. In practice with finite iterations, provides good local optima escape. |
| 42 | Geometric cooling (0.995) | Slow cooling preserves exploration. With 50n iterations and n=200, gives ~10000 iterations before T drops below T_min. |

---

## Complexity Analysis

- **Phase 1:** O(n² × K) — for each of n tasks, compute saturation (O(degree)), check K slots for feasibility (O(degree + d))
- **Phase 2:** O(max_iterations × (n + d)) = O(n² × d) — each iteration picks a move and checks feasibility in O(degree + d)
- **Total:** O(n² × K + n² × d) = **O(n² × max(K, d))** — polynomial ✓

---

## Rejected Alternatives

### Alternative 1: Pure LP Relaxation + Randomized Rounding
**Approach:** Formulate MPSP as an ILP, solve LP relaxation, round fractional assignments.

**Why rejected:**
- LP relaxation of graph coloring has an integrality gap of Ω(n) — rounding produces infeasible solutions frequently
- Resource constraints create additional fractional solutions that don't correspond to valid integer assignments
- Rounding requires expensive repair heuristics that negate the LP's optimality guarantee
- Implementation complexity is high (need LP solver infrastructure) for uncertain benefit

### Alternative 2: Genetic Algorithm with Crossover
**Approach:** Population of assignments, crossover by exchanging slot assignments for subsets of tasks, mutation by random shifts.

**Why rejected:**
- Crossover between two feasible parents almost always produces infeasible offspring (conflicts reintroduced at crossover boundaries)
- Repair operators dominate runtime — effectively degenerates to random restart
- Population maintenance (100+ individuals) is memory-intensive for n=200
- SA achieves similar exploration with single-solution trajectory and simpler implementation
- GA convergence theory is weaker than SA's (no Boltzmann convergence guarantee)

---

## Why CARBA is Suited to This Problem

1. **Conflict structure:** DSATUR-based construction respects graph coloring theory — saturation ordering minimizes backtracking
2. **Resource awareness:** Slot selection in Phase 1 considers capacity, preventing greedy coloring from creating resource-infeasible assignments
3. **SLA windows:** Window constraints are checked at every step — infeasibility is detected early (line 9-10) rather than after full construction
4. **Penalty optimization:** SA in Phase 2 can improve any feasible solution toward optimality without risking infeasibility (all moves are feasibility-checked)
5. **Scalability:** O(n²) complexity handles n=200 in under 1 second on modern hardware
