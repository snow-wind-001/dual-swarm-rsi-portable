# Outer-Loop Automated RSI, Objective Alignment & Statistical Gate Architecture (v1.4)

`dual-swarm-rsi` v1.4 unites **Objective Leverage Alignment**, **Deterministic vs Paired Stochastic Hypothesis Testing**, **OpenEvolve**, **Darwin Gödel Machine (DGM)**, **Open-Dream-RSI**, **RSIAgent / JevRSI**, and **Two-Sided EvoSkill Memory**.

---

## 1. Objective Alignment & Transfer Conversion Gate (`align-objective` & `probe-transfer`)

The deadliest failure mode in automated optimization is **rigorously optimizing an irrelevant local metric** (e.g., spending seconds of wall-clock latency to squeeze `+0.13` points of saturated quality while losing `-10` points on relative speed ranking).

1. **Preflight Sensitivity Decomposition (`align-objective`)**:
   - Decompose the true external objective into components $(w_k, \text{headroom}_k, \text{role}_k, \text{observable}_k)$ and compute $\text{MaxPts}_k = |w_k| \cdot \text{headroom}_k$ and $\text{Share}_k = \text{MaxPts}_k / \sum_j \text{MaxPts}_j$.
   - **`LOW_LEVERAGE_TRAP` ($\text{Share}_k < 5\%$)**: Automatically forbids trading away dominant axes (such as latency) for negligible gains on saturated axes.
   - **`UNOBSERVABLE_DOMINANT_AXIS` ($\text{Share}_k \ge 25\%$ and `online_only` / `relative_rank`)**: Requires reserving early external submissions for A/B probes (e.g., zero-LLM ultra-fast probe vs full probe) to measure the true external environment.
2. **Transfer Conversion Circuit Breaker (`probe-transfer`)**:
   - Tracks $\eta = \Delta S_{\text{external}} / \Delta S_{\text{local}}$. Whenever $\Delta S_{\text{local}} > 0$ produces $\Delta S_{\text{external}} \le 0$, sets `recommended_phase = "REALIGN_OBJECTIVE"` to halt blind local hill-climbing.

---

## 2. Deterministic vs Stochastic Paired Gate (`--eval-mode deterministic|stochastic|auto`)

1. **Deterministic Mode (`tol = 1e-6`)**:
   - Used for exact numerical solvers and deterministic compilers: every single case must satisfy $\text{gain}_i \ge -10^{-6}$.
2. **Stochastic Mode (Paired Block-Bootstrap + Exact Binomial Sign Test)**:
   - Used for stochastic games, RL/RTS bots, and multi-seed agent benchmarks where single-seed `{0, 0.5, 1}` outcomes contain lucky draws.
   - Accepts multi-seed arrays `{"hail_iron": [1.0, 1.0, 0.0]}` or seed-keyed pairs `{"H1@s1": 0.5, "H1@s2": 0.0}` (grouped by base family `H1` for block bootstrap, $B=2000$), while **still enforcing strict `1e-6` bit/score parity on unchanged deterministic `--anchor-cases`**.
   - Promotes when `anchor_failures == 0`, no family suffers $\ge 3/3$ systematic collapse, `mean_paired_gain > min_detectable_effect`, and bootstrap `ci_low >= -noise_leeway`.
3. **First-Class Governance Adjudication (`ADJUDICATED_PASS`)**:
   - Records human/committee overrides transparently with `--adjudicator` and `--adjudication-evidence`, keeping prior automated `STEPPING_STONE`/`REJECT` entries immutable while re-anchoring `HEAD` per-case baselines.

---

## 3. Two-Sided EvoSkill Memory: Strict Positive Invariants + Falsified Dead Ends

1. **Positive Invariants (`--kind positive`, strictly `holdout_gain > 0`)**:
   - Rejects zero-gain observations (`holdout_gain <= 0`), caps at 15 rules, and applies cross-generation staleness decay ($0.85^{\Delta \text{gen}}$).
2. **Falsified Mechanisms (`--kind falsified`, persistent across sessions)**:
   - Stores disproven mechanisms with contrastive failure proofs in Section B of `.agents/dual-swarm-lessons.md` and surfaces them in `select-parent` (`falsified_mechanisms_do_not_retry`) so future sessions never repeat proven dead ends.

---

## 4. Prediction Calibration Ledger (`predict-external` & `reconcile-external`)

- Blocks point estimates (`--point`) whenever unobservable external factors exist or fewer than 2 external anchors have been reconciled.
- Enforces realistic interval widths (`--min-unobservable-width`), computes empirical interval coverage and signed bias on `reconcile-external`, and raises `optimism_bias_alert` (widening future intervals by $1.5\times$) whenever an actual score falls below a predicted lower bound.

---

## 5. DGM Anti-Collapse Tree, Multi-Core 2D MAP-Elites & Progressive Complexity

- **`Lite` Default Path (1 lane)**: Minimal 5-command loop (`init -> align-objective -> watchdog -> gate-replay/ledger-record -> distill-lesson`); `ledger-record` snapshots the single lane directly without `fuse`.
- **`Full` Swarm Path ($\ge 2$ lanes / parameter spaces)**: Adds disjoint-glob parallel subagents, `fuse`, [evolve_map_elites.py](../scripts/evolve_map_elites.py), [swarm16_harness_template.py](../scripts/swarm16_harness_template.py) (`--mode promote --tier cascade`), DGM `STEPPING_STONE` branching (`select-parent` / `checkout-parent`), and speedup-aware marginal utility circuit breaking.
