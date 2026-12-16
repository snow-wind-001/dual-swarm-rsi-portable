# Outer-Loop Automated RSI & Two-Funnel Ratchet Architecture (v1.3)

This document specifies the **project-agnostic outer-loop evolution engine** powering `dual-swarm-rsi` v1.3, uniting **OpenEvolve**, **Darwin Gödel Machine (DGM)**, **Open-Dream-RSI**, **RSIAgent / JevRSI**, and **EvoSkill**. *(For injecting fast/slow async RSI inside an online Agent/solver target system itself, see [inner-loop-fast-slow-recipes.md](./inner-loop-fast-slow-recipes.md).)*

---

## 1. OpenEvolve: Executable Multi-Core 2D MAP-Elites, Pareto Front & Cascade Eval

1. **Executable 2D MAP-Elites Search (`scripts/evolve_map_elites.py`)**:
   - Evolves `float`, `int`, and `choice` parameter genomes across multi-island `(Quality Bin × Speed Bin)` grids in parallel subprocesses (`--workers N`), automatically freezing `quarantined_axes` from `pareto_crowns.json` and extracting the exact non-dominated `pareto_front` plus Dual-Crowns (`max_quality_crown`, `max_speed_crown`).
   - `pareto_crowns.json` also tracks up to 32 non-dominated `(quality, speed_s)` points across rounds (`PARETO_PASS`), preserving balanced trade-offs between quality and speed extremes.
2. **Two-Tier Cascade Evaluation & Anti-Fake-Green (`--mode promote --tier cascade`)**:
   - Tier-A (`smoke`: `S01`..`S04`) short-circuits broken candidates in seconds before launching heavy `S05`..`S16` slices.
   - Unwired template slices report `status = "UNWIRED"` (`wired = False`); `--mode promote` fails any non-exempt unwired slice, eliminating false `16/16 PASS` claims, and `--slices-config` wires slices declaratively via JSON.

---

## 2. Darwin Gödel Machine (DGM): Anti-Collapse Lineage Tree & Space-Saving Snapshots

1. **Strict 4-State Lineage Machine (`HEAD` / `FORMER_HEAD` / `PARETO_FRONT` / `STEPPING_STONE`)**:
   - **`HEAD` (`PASS`)**: Strictly beats prior `HEAD` (better quality, or equal quality + faster speed) with `0` per-case regressions; prior `HEAD` is cleanly demoted to `FORMER_HEAD` and `head_generation` increments.
   - **`PARETO_FRONT` (`PARETO_PASS`)**: Faster trade-off within `quality_floor`/`noise_leeway` and `0` per-case regressions.
   - **`STEPPING_STONE`**: Compliant structural refactor within `noise_leeway` of `HEAD`; archived without resetting failure streaks or stealing crowns. Sub-leeway candidates are **always** downgraded to `REJECT` even if passed `--status PASS`.
   - **Immutable Hardlinked Snapshots**: Unchanged files in `<work_root>/archive/<node>/code` hardlink to the parent archive snapshot (saving ~99% disk) while `.venv`, `node_modules`, `target`, `build`, model weights, and `.dual_swarm_ignore` are excluded automatically.
2. **Anti-Monopoly Parent Sampling (`select-parent` + `checkout-parent`)**:
   - Samples branching parents via $P(\text{node}_i) \propto \sigma(10 \cdot \tilde{q}_i) / (1 + c_i)$ and surfaces `top_active_evoskill_lessons`.

---

## 3. Open-Dream-RSI: Zero-Leakage Dream Replay & Direction-Aware Per-Case Gate

- Search parameters only on prime-seeded synthetic distributions (`73001..73020`).
- `gate-replay` / `--per-case-json` blocks any single-case drop (`tol = 1e-6`) and extracts `fragile_cases_for_drs` with full `--direction maximize|minimize` awareness (picking highest-loss/latency cases when minimizing).

---

## 4. RSIAgent & JevRSI: `flock` Concurrency, `INFRA_SKIP` & Speedup-Aware Circuit Breaker

- All state mutations (`ledger-record`, `distill-lesson`, `fuse`, `checkout-parent`, `reconfigure-lanes`) acquire an exclusive `fcntl.flock` lock and write via atomic `os.replace`.
- `INFRA_SKIP` (`evaluated=False`) logs transient container/gateway timeouts without incrementing `axis_failure_streaks`.
- Marginal utility combines normalized quality gain and relative latency speedup ($\Delta \tilde{q} + 0.5\,\Delta \tilde{s}$), so pure speed optimization sprints at ceiling quality reset `stagnant_rounds` and never falsely trip `CIRCUIT_BREAK_STOP`.

---

## 5. EvoSkill: Cross-Generation Staleness Decay ($0.85^{\Delta \text{gen}}$)

- `distill-lesson` enforces `holdout_gain >= 0`, caps memory at `<= 15` cards, and decays un-reverified lessons from older `HEAD` generations by $0.85^{\text{current\_gen} - \text{verified\_at\_gen}}$ so obsolete pre-refactor heuristics naturally yield rank to fresh invariants.
