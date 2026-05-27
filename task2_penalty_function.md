# Task 2: Penalty Function Design — Extended P(σ)

## Base Penalty (Given)
```
P_base(σ) = Σᵢ w(tᵢ) × σ(tᵢ)
```
This captures weighted delay cost: high-priority tasks assigned to later slots incur more penalty.

## Extended Penalty Function

```
P(σ) = P_base(σ) + λ₁ × P_balance(σ) + λ₂ × P_sla_risk(σ)
```

Where λ₁ = 0.5, λ₂ = 1.0 are tunable hyperparameters.

---

## Term 1: Load Imbalance Penalty — P_balance(σ)

### Definition
```
P_balance(σ) = Σ_{d=1}^{4} Σ_{s=1}^{K} ( L_d(s) - L̄_d )²
```

Where:
- L_d(s) = Σ_{tᵢ: σ(tᵢ)=s} r_d(tᵢ) / C_d(s)  — utilization of dimension d in slot s
- L̄_d = (1/K) × Σ_{s=1}^{K} L_d(s)  — mean utilization of dimension d across all slots

### Motivation (ScoreMe Context)
In ScoreMe's production NiFi pipeline cluster, load imbalance causes:
- **Hot-spot failures:** A slot at 95% CPU while others idle at 10% risks OOM kills and cascading timeouts on bureau API calls
- **Wasted capacity:** Idle GPU cycles on expensive A100 accelerators cost ₹2400/hour — spreading load maximizes throughput per rupee
- **Tail latency:** Overloaded slots create queuing delays that violate lender SLA commitments

### Properties
- **Polynomial-time computable:** O(n × d) to compute all utilizations, O(K × d) for variance — total O(n × d)
- **Monotonically meaningful:** Minimizing P_balance drives toward uniform resource utilization across slots. A value of 0 means perfect balance.
- **Non-trivial:** For any non-uniform resource distribution, P_balance > 0 unless tasks are perfectly distributed.

---

## Term 2: SLA Breach Risk Penalty — P_sla_risk(σ)

### Definition
```
P_sla_risk(σ) = Σᵢ w(tᵢ) × ( (σ(tᵢ) - lᵢ) / (uᵢ - lᵢ) )²
```

Where:
- lᵢ, uᵢ are the SLA window bounds for task tᵢ
- (σ(tᵢ) - lᵢ) / (uᵢ - lᵢ) ∈ [0, 1] is the normalized position within the window

### Motivation (ScoreMe Context)
In credit pipeline operations:
- A bureau pull assigned to its **last possible slot** has zero buffer for retry on API timeout
- Tasks near window boundaries face **compounding risk**: if the slot is delayed by even one cycle (common during peak load at month-end), the task breaches SLA
- **Quadratic growth** penalizes boundary assignments disproportionately: a task at 90% of its window is penalized 9× more than one at 30%
- This models ScoreMe's real operational pattern where lender SLA breaches trigger contractual penalties (₹500-5000 per breach depending on lender tier)

### Properties
- **Polynomial-time computable:** O(n) — one division and squaring per task
- **Monotonically meaningful:** Minimizing P_sla_risk pushes tasks toward the start of their SLA windows, maximizing retry buffer. Value of 0 means all tasks at their earliest possible slot.
- **Non-trivial:** Unless all tasks are assigned to their lower bound lᵢ, this term is strictly positive.

### Edge Case
When uᵢ = lᵢ (window of size 1), the task has no choice — define the term as 0 for such tasks (no risk since assignment is forced).

---

## Complete Penalty Function

```
P(σ) = Σᵢ w(tᵢ)×σ(tᵢ)  +  0.5 × Σ_d Σ_s (L_d(s) - L̄_d)²  +  1.0 × Σᵢ w(tᵢ)×((σ(tᵢ)-lᵢ)/(uᵢ-lᵢ))²
         \_____________/       \________________________________/       \________________________________________/
          Delay cost              Load balance penalty                    SLA breach risk penalty
```

## Why This Extension is Superior to P_base Alone

| Scenario | P_base | P (extended) |
|----------|--------|--------------|
| All tasks crammed into slot 1 | Minimal (low delay) | High (extreme imbalance) |
| Tasks at window boundary | Same as interior | Higher (risk penalty) |
| Balanced spread across slots | Higher delay | Lower balance penalty compensates |

The extended function captures the **operational reality** that minimum delay is not the sole objective — system stability and risk management matter equally in production credit pipelines.
