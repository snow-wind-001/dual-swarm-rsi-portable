# Optional Target-System Inner-Loop RSI Recipes (JevRSI + Open-Dream-RSI)

> **Scope Rule (Read Only When Relevant)**:
> Load and apply these architectural patterns **ONLY** when the target project itself is an **online AI Agent, LLM-in-the-loop pipeline, or real-time decision/optimization solver** operating under latency/cost constraints. Do **not** force these runtime components into purely static kernels, offline ML training scripts, or batch compilers.

---

## Recipe 1: JevRSI Fast/Slow Asynchronous Collaboration (`System-1` ∥ `System-2`)

Eliminates LLM network serial stalls while preserving genuine System-2 reasoning adoption:

1. **Zero-Import `System-1` Cold-Start Fast Path**:
   - Before importing heavy runtime frameworks (e.g., `numpy`, `torch`, ORM layers), execute the first request's lightweight parsing and native baseline (`System-1`) immediately so time-to-first-output drops by $3\times$–$5\times$.
2. **`t=0` Single-Wave Speculative `System-2` Pool**:
   - At `t=0`, run a fast read-only structural/bottleneck diagnosis over incoming tasks and fire all System-2 LLM proposals concurrently in a **single non-blocking wave** (bounded by gateway RPM/concurrency limits, zero premature output writes).
   - Overlap CPU-bound Stage-2 deterministic refinement on Core-1 (and read-only speculative pre-refinement on Core-2 only when multi-vCPU headroom exists and task complexity exceeds threshold, preventing 2-vCPU thread thrashing!).
3. **Adaptive Timeout & Utility Circuit Breaker**:
   - Probe live gateway latency dynamically: widen join budget slightly when high headroom (`dual_gap`) exists and gateway responds cleanly; trip a fast circuit breaker (`hostile_hang` fallback) after consecutive timeouts or `HTTP 429` bursts so worst-case tail latency stays bounded.

---

## Recipe 2: Exponential-Decay Regime Memory & `evaluated=False` Guard

Prevents both **stale rule lock-in** and **false blacklisting under slow gateways**:

1. **4-Axis Structural Regime Isolation**:
   - Bucket learned operator/strategy outcomes by scale-invariant structural features (e.g., resource ratio, sparsity, value skew, residual concentration) so small-regime shortcuts never pollute large-regime plans.
2. **Exponential Utility Decay & Quarantine**:
   - Update operator utility via $U_t = \gamma U_{t-1} + (1-\gamma)\,\Delta Q_{\text{rel}}$ ($\gamma \in [0.90, 0.95]$).
   - Quarantine an operator within a regime after `block_after = 3` consecutive **genuinely evaluated** zero-gain runs.
   - **Critical Invariant (`evaluated=False`)**: When a deferred/timed-out LLM proposal was harvested late or skipped due to saturation, record it for audit provenance with `evaluated=False` so it **never** increments the zero-gain quarantine counter.
3. **Unshadowing Dynamic Learned Priors**:
   - Never write `if static_templates: ... elif dynamic_memory:`! After evaluating cold-start static templates, if the instance has not saturated its theoretical bound, **overlay** top-utility learned dynamic operators (`kb_dynamic`) so cross-instance learning genuinely compounds.

---

## Recipe 3: Open-Dream-RSI Trust Separation, World-Model Calibration & Martingale Stopper

1. **Trust Separation (`Propose -> Clamp -> Deterministically Gate`)**:
   - System-2 never edits the final solution directly; it proposes structured operator/hyperparameter plans `{mode, rounds, seed, predicted_gain_bucket}`.
   - Framework guardrails deterministically clamp parameters (`clamp_plan`) and enforce strict monotonicity ($P_2 \ge P_1$), guaranteeing zero negative optimization.
2. **World-Model Gain Prediction Calibration**:
   - Require System-2 diagnostic prompts to predict expected gain bucket (`high | med | low`) from numerical bottleneck features (dual gap, gradient sensitivity, causal graph hints), and verify post-hoc prediction accuracy in telemetry (`0` 1-bit lookup degeneracy).
3. **Martingale / Diminishing-Returns Early Stopper (`EvolutionStopper`)**:
   - Terminate inner-loop local search early whenever realized step gain falls below $\epsilon_{\text{stall}}$ for $K$ consecutive sweeps **or** current quality reaches $(1 - \epsilon_{\text{dual}}) \cdot \text{DualUB}$.

---

## Recipe 4: Stateless Container (`work_dir=None`) `:memory:` Knowledge Loop & Protocol Self-Healing

1. **Zero-Disk In-Memory Causal Graph (`:memory:`)**:
   - Production evaluators frequently invoke entrypoints without a persistent `work_dir`. Immediately after flushing each case's output (zero I/O latency penalty), execute a sub-millisecond `:memory:` cycle:
     `Append Hash-Chained Ledger -> Extract Causal Assertions -> Evolve Dynamic Ontology -> Supersede Conflicting Rules -> Query Causal Graph Priors for Next Case` (using `O(1)` incremental caches).
2. **Hostile Gateway Self-Healing**:
   - Automatically strip unsupported extended JSON fields and retry with sufficient `max_tokens` upon `HTTP 400`, strip `<think>...</think>` reasoning drafts before JSON extraction, and preserve `POST` bodies across `307/308` redirects while stripping `Authorization` headers on cross-host downgrades.
