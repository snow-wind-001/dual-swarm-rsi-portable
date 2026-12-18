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
2. **Stochastic Mode (Stratified Paired Bootstrap + Exact Paired Sign-Flip Permutation Test)**:
   - Used for stochastic games, RL/RTS bots, and multi-seed agent benchmarks where single-seed `{0, 0.5, 1}` outcomes contain lucky draws.
   - Accepts equal-length multi-seed arrays `{"hail_iron": [1.0, 1.0, 0.0]}` or seed-keyed pairs `{"H1@s1": 0.5, "H1@s2": 0.0}` (resampled within each multi-seed family stratum, $B=2000$), while **still enforcing strict `1e-6` parity on unchanged deterministic `--anchor-cases`**.
   - Promotes when `anchor_failures == 0`, `unequal_replicate_cases == 0`, no multi-seed family ($K_f \ge 2$) loses all seeds, `effective_non_tie_pairs >= 3`, one-sided paired sign-flip permutation `p_perm <= alpha_eff` (with exact Šidák multiple-testing control $\alpha_{\text{eff}}(k) = 1 - (1 - \alpha_0)^{1/k}$ across $k$ holdout reuses), `mean_paired_gain > min_detectable_effect`, and bootstrap `ci_low >= -noise_leeway`. When `holdout_evals_since_reanchor > max_holdout_evals` without fresh-seed evidence, gate-passing candidates are capped at `STEPPING_STONE` (while gate-failing candidates remain `REJECT`).
3. **Guarded Governance Adjudication & Audited Overrides (`ADJUDICATED_PASS` & `overrides_used`)**:
   - Records human/multi-seed overrides with `--adjudicator` and `>=16`-char `--adjudication-evidence` (still blocking anchor regressions or quality collapse unless explicitly overridden), and records every active override flag (`allow_derived_quality` with `--derived-quality-formula`, `fresh_seed_confirmed` with `--fresh-seed-evidence`, etc.) inside `entry["overrides_used"]`.
4. **Cryptographic Baseline & Archive Forensic Parity (`hash-tree` & `verify-ledger`)**:
   - `rsi_ledger.jsonl` hashes `code_sha256`, `per_case_sha256`, `overrides_used`, and `rejected_snapshot_dir` into every entry; `lite` mode archives rejected code to `archive/_rejected/` before rolling back the lane; `verify-ledger` validates the ledger hash chain, live archive snapshots, `dgm_archive.json` `HEAD` `quality`/`speed_s`/`per_case_raw` parity, and `prediction_ledger.json` `integrity_sha256`.

---

## 3. Two-Sided EvoSkill Memory: Strict Positive Invariants + Falsified Dead Ends

1. **Positive Invariants (`--kind positive`, strictly `holdout_gain > 0`)**:
   - Rejects zero-gain observations (`holdout_gain <= 0`), caps at 15 rules, and applies cross-generation staleness decay ($0.85^{\Delta \text{gen}}$).
2. **Falsified Mechanisms (`--kind falsified`, persistent across sessions)**:
   - Stores disproven mechanisms with contrastive failure proofs in Section B of `.agents/dual-swarm-lessons.md` and surfaces them in `select-parent` (`falsified_mechanisms_do_not_retry`) so future sessions never repeat proven dead ends.

---

## 4. Prediction Calibration Ledger (`predict-external` & `reconcile-external`)

- Blocks point estimates (`--point`) whenever unobservable external factors exist, fewer than 2 external anchors have been reconciled, or empirical interval coverage is $<50\%$; reconciled predictions are append-only / immutable and sealed with `integrity_sha256`.
- Enforces scale-adaptive minimum interval widths (`5%` of true metric magnitude $\max(|\text{low}|, |\text{high}|)$, valid across $10^{-4}$ losses, `[0, 1]` win rates, and `0..100+` scores), computes empirical interval coverage and signed bias on `reconcile-external`, and raises `optimism_bias_alert` (widening future intervals by $1.5\times$) on optimistic misses.

---

## 5. DGM Anti-Collapse Tree, Multi-Core 2D MAP-Elites & Progressive Complexity

- **`Lite` Default Path (1 lane)**: Minimal 5-command loop (`init -> align-objective -> watchdog -> gate-replay/ledger-record -> distill-lesson`); `ledger-record` snapshots the single lane directly without `fuse`.
- **`Full` Swarm Path ($\ge 2$ lanes / parameter spaces)**: Adds disjoint-glob parallel subagents, `fuse`, [evolve_map_elites.py](../scripts/evolve_map_elites.py) (with deterministic or paired-bootstrap non-regression mini-gate vs seed), [swarm16_harness_template.py](../scripts/swarm16_harness_template.py) (`--mode promote --tier cascade`, emitting `target_code_sha256`), DGM `STEPPING_STONE` branching (`select-parent` / `checkout-parent`), and scale-invariant dimensionless marginal utility circuit breaking.
- **Architectural Boundary**: This suite is an execution-agnostic governance, statistical-gating, and forensic-ledger layer — benchmarks are invoked by your project's test commands or `swarm16` `--slices-config`, while `hash-tree`, `--expected-code-sha256`, `per_case_sha256`, and `verify-ledger` verify code-to-verdict cryptographic consistency.
