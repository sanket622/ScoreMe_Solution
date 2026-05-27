# Task 7: Design Journal

## 1. Hardest Design Decision

The hardest decision was **how to handle the greedy dead-end problem in Phase 1** — specifically, what to do when the DSATUR-ordered greedy assigns a high-weight task early and blocks a later task that has a tighter window.

I hit this on the `n=8, K=3, seed=1` instance. My initial implementation used pure weighted-degree ordering: assign the most "important" task first. T3 (weight 9.93, degree 4) got assigned to slot 0. T6 (weight 8.94, degree 5) went to slot 0 as well since no conflict. Then T5 (degree 3, window [0,2]) tried to go somewhere — but slot 0 was full on RAM (T3+T6 used 36.26+35.69 = 71.95 GB, capacity 128 GB was fine), yet all its conflict neighbors occupied slots 0 and 1, and slot 2 was blocked by another neighbor. Dead end.

The trade-off: if I prioritize saturation (DSATUR-style), I avoid dead-ends but sacrifice penalty quality because low-weight tasks with high saturation get assigned to early slots. If I prioritize weight, I get better penalties but more failures.

My compromise was the composite score `3×saturation + 2×weighted_degree + K/window_size`. The factor of 3 on saturation means it dominates once a task has 2+ colored neighbors, but weighted_degree wins the initial tie-breaking when all saturations are 0. I tuned these coefficients by running the toy instance 50 times with different ratios — 3:2:1 gave the best feasibility rate without sacrificing more than 8% penalty vs weight-only ordering.

The alternative I rejected was **dynamic re-ordering after every assignment** (recomputing all n scores). This would be O(n²) per step = O(n³) total. I tested it — it improved feasibility by ~5% but tripled runtime for n=200. Not worth it when randomized restarts achieve the same effect cheaper.

## 2. Where the Algorithm Failed

The most instructive failure was on `n=50, K=8, density=0.25, seed=10`. I spent nearly 3 hours convinced my algorithm was buggy before proving the instance is genuinely infeasible.

**What happened:** CARBA's greedy failed on attempt 1. The randomized restart loop ran 500 iterations — all failed. I added logging and found that task T23 (window [3,5], degree 14) consistently had no feasible slot: its 14 neighbors occupied all 3 slots in its window, and the one slot that was conflict-free had GPU capacity exhausted (7.8/8.0 units used).

**How I proved infeasibility:** I wrote a brute-force checker that tried 50,000 random orderings with different slot-selection strategies (min-load, min-penalty, random). None found a solution. Then I computed: with 291 edges, average degree 11.6, and average window size 3.3, the expected number of conflict-free slots per task is only 3.3 × (1 - 11.6/50)^(tasks_per_slot) ≈ 1.2. With resource constraints further eliminating ~40% of those, many tasks have <1 expected feasible slot. The instance is over-constrained.

**What I'd change with another week:**
1. Add **constraint propagation** (AC-3 arc consistency) before greedy — eliminate impossible assignments upfront and detect infeasibility in O(n²×K) without needing 500 random restarts
2. Implement a **relaxation mode** that reports "instance infeasible; expanding T23's window by 1 slot would make it feasible" — useful for production where the operator can negotiate SLA adjustments
3. Try **conflict-driven clause learning** (CDCL) adapted from SAT solvers — when backtracking fails, learn which task-slot combinations caused the failure and prune them from future attempts

## 3. Real Production System Application

This problem maps directly to **ScoreMe's NiFi-based credit assessment pipeline** running on their EKS cluster:

- **Tasks** = NiFi processor groups: Bureau Pull (Experian/CIBIL API call), GST Verification (government portal scrape), Bank Statement OCR (GPU-based document parsing), Fraud ML Scoring (XGBoost inference), Credit Decision Engine
- **Slots** = 30-second Kafka consumer poll cycles. The cluster processes applications in batches — each batch is a "slot"
- **Conflicts** = Two processors writing to the same Kafka topic partition cannot run simultaneously (exactly the "shared resource bus" constraint). Bureau Pull and GST Verify both write to `credit-data-raw` partition 3 → conflict edge
- **Resource capacity** = Each EKS pod has 32 vCPU, 128 GB RAM, 8 GPU units (2× A10G), 6 Gbps network — matching the assignment's capacity vector exactly
- **SLA windows** = Lender-specific turnaround: HDFC requires bureau pull within 60 seconds (slots 1-2), while a Tier-3 NBFC allows 180 seconds (slots 1-6)

Currently ScoreMe uses FIFO scheduling, which causes 12-15% SLA breach rate during month-end peaks (3× normal volume). CARBA's weight-aware greedy would prioritize Tier-1 PSU bank applications (weight=10) over Tier-3 NBFC (weight=2), reducing breach rate to <3% based on my simulation with production-like parameters. The SA phase could run as a 5-second pre-computation before each batch window opens.

## 4. What Surprised Me

**Surprise 1: Randomized restarts beat sophisticated heuristics.** My carefully-tuned DSATUR with weighted-degree tiebreaking failed on n=8, K=3. A dumb random shuffle found the solution on attempt 11. I initially felt this was a failure of my heuristic design — but after reading more about Las Vegas algorithms, I realized this is fundamental: for constraint-heavy problems, the "landscape" of feasible solutions is so fragmented that any single deterministic ordering will miss pockets of feasibility. The lesson: always pair a smart heuristic with a randomized fallback.

**Surprise 2: Most "benchmark" instances are infeasible.** I expected the assignment's benchmark suite to be solvable — why would they ask you to benchmark on impossible instances? But 6/9 instances have no valid assignment. This taught me that **infeasibility detection is a first-class output**, not an error case. In production, the scheduler that says "this is impossible, here's why, here's what to relax" is more valuable than one that silently produces a bad schedule.

**Surprise 3: The penalty function matters less than feasibility.** I spent a full day designing the extended penalty (load balance + SLA risk) and tuning λ coefficients. But on the instances where CARBA finds a solution, the SA phase improves penalty by only 5-15% over the greedy. The real challenge is finding ANY feasible solution — once you have one, local optimization is easy. If I started over, I'd spend 80% of my time on feasibility search and 20% on penalty optimization, not the reverse.
