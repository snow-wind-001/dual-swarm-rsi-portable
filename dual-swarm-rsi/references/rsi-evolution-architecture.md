# Outer-Loop Automated RSI & Two-Funnel Ratchet Architecture (v1.2)

This document specifies the **project-agnostic outer-loop evolution engine** powering `dual-swarm-rsi` v1.2, uniting **OpenEvolve**, **Darwin Gödel Machine (DGM)**, **Open-Dream-RSI**, **RSIAgent / JevRSI**, and **EvoSkill**. *(For injecting fast/slow async RSI inside an online Agent/solver target system itself, see [inner-loop-fast-slow-recipes.md](./inner-loop-fast-slow-recipes.md).)*

---

## 1. OpenEvolve: 2D MAP-Elites, Dual-Crowns & Two-Tier Cascade Evaluation

1. **2D Behavioral Grid + Pareto Dual-Crowns**:
   - Prevent scalar-reward collapse by maintaining `(Quality Bucket × Latency/Cost Bucket)` diversity alongside two explicit crowns in `pareto_crowns.json`:
     - `max_quality_crown`: highest verified quality within the hard latency ceiling;
     - `max_speed_crown`: fastest verified runtime **gated by `quality >= quality_floor`** (blocks empty/no-op fast paths).
2. **Two-Tier Cascade Evaluation (`--tier cascade`)**:
   - Tier-A (`smoke`: `S01`..`S04`) runs static compliance, ABI, fast unit tests, and determinism smoke in seconds. If any gatekeeper fails, `swarm16_harness_template.py` short-circuits immediately (`short_circuited: true`), saving >70% compute/Docker/LLM cost.
   - Tier-B (`S05`..`S16`) executes full parallel falsification (`--workers 16`) only for candidates surviving Tier-A, emitting structured `coaching_artifacts` (failure briefs, slowest slices, worst/fragile cases).

---

## 2. Darwin Gödel Machine (DGM): Anti-Collapse Stepping-Stone Lineage Tree

Greedy `best-only` ratchets prematurely collapse onto local optima whenever a structural refactor temporarily ties or dips by `0.1%` before unlocking a larger breakthrough. `bootstrap_dual_swarm.py` prevents diversity collapse via `dgm_archive.json`:

1. **Separation of `HEAD` Promotion vs `STEPPING_STONE` Admission**:
   - **`HEAD`**: Strictly monotonic (`0` per-case regressions + strict gain over prior `HEAD`).
   - **`STEPPING_STONE`**: Any compliant candidate within `noise_leeway` of `HEAD` (`quality >= head * (1 - noise_leeway)` for maximization) is snapshotted into `<work_root>/archive/<node_id>/code` rather than discarded.
2. **Anti-Monopoly Parent Sampling (`select-parent` + `checkout-parent`)**:
   - Each evaluated child attempt increments its parent's `children_count` ($c_i$).
   - When `HEAD` stalls, `select-parent` samples the next branching parent via DGM's `score_child_prop` law:
     $$P(\text{node}_i) \propto \sigma\!\left(10 \cdot \tilde{q}_i\right) \cdot \frac{1}{1 + c_i}$$
     automatically down-weighting over-exploited local optima and reviving high-potential stepping stones.

---

## 3. Open-Dream-RSI: Zero-Leakage Dream Replay & Per-Case Preservation Gate

1. **Zero-Leakage Synthetic Dream Replay**:
   - Never tune hyperparameters or heuristics directly on public fixtures, Holdout sets, or Blind sets. Search over prime-seeded parametric synthetic distributions (`73001..73020`) spanning all structural regimes.
2. **Strict Per-Case Non-Regression Vector Gate (`gate-replay` / `--per-case-json`)**:
   - Aggregate improvements frequently mask regressions on previously solved cases (e.g., total score rises while 2 edge cases break).
   - `ledger-record --per-case-json` compares every individual case against `HEAD`'s `per_case` vector (`tol = 1e-6`). Any single-case drop automatically blocks `HEAD` promotion (downgrading `PASS` to `STEPPING_STONE` or `REJECT`) and extracts `fragile_cases_for_drs`.

---

## 4. RSIAgent & JevRSI: `BRS -> DRS` Wave Barrier, `INFRA_SKIP` & Utility Circuit Breaker

1. **Wave Memory Barrier & `Broad-then-Deep` Curriculum (`recommended_phase`)**:
   - **`BRS_BROAD` (Phase 1)**: All parallel exploration lanes branch from the **exact same frozen parent snapshot**; none mutate shared state until `watchdog -> fuse -> verifier` completes.
   - **`DRS_DEEP` (Phase 2)**: Once Round 1 broad exploration settles, `pareto_crowns.json` transitions to `DRS_DEEP`, focusing subsequent rounds specifically on `fragile_cases_for_drs`, boundary failures, and cross-lane contention.
   - **Frozen Final Evaluation (Phase 3)**: Final `S15`/`S16` container H2H runs with all learned assets frozen and zero feedback from sealed test outputs.
2. **`INFRA_SKIP` (`evaluated=False`) Isolation**:
   - Transient Docker/network/gateway timeouts are logged with `--status INFRA_SKIP`: they preserve hash-chain auditability without incrementing `axis_failure_streaks` or `stagnant_rounds`.
3. **Exponential-Decay Marginal Utility Circuit Breaker**:
   - Tracks $U_t = 0.90\,U_{t-1} + 0.10\,(\max(0, \Delta Q_t) / \text{Cost}_t)$ and `quarantined_axes` (`streak >= 3`). When `stagnant_rounds >= max_stagnant_rounds` or marginal utility falls below `min_utility_threshold`, `recommended_phase` switches to `CIRCUIT_BREAK_STOP` to halt unproductive token/compute burn.

---

## 5. EvoSkill: Contrastive Trajectory Attribution & Bounded Lesson Cards

- Rather than storing vague prose notes that evaporate across sessions, `bootstrap_dual_swarm.py distill-lesson` requires:
  1. **Contrastive Trajectory Diff (`--contrast`)**: concrete execution difference between winning and losing branches on the target failure slice;
  2. **Holdout Net-Gain Gate (`--holdout-gain >= 0`)**: blocks unverified superstitions from entering memory;
  3. **Bounded Context Cap (`--max-lessons 15`)**: sorts by verified holdout gain and evicts low-value entries when exporting `<project>/.agents/dual-swarm-lessons.md`.
