---
name: dual-swarm-rsi
description: >-
  Orchestrates automated Recursive Self-Improvement (RSI) and Dual-Swarm Ratchet
  optimization (OpenEvolve cascade & multi-core 2D MAP-Elites + DGM anti-collapse
  stepping-stone tree + Open-Dream-RSI per-case non-regression gate + RSIAgent
  BRS->DRS & speedup-aware utility circuit breaker + EvoSkill staleness-decayed
  lesson distillation + 16-slice read-only Red-Team Swarm). Use whenever the user
  asks for 双蜂群调优, 自动RSI寻优, 棘轮式提分/提速, 双漏斗验证, 防坍缩演化, multi-agent
  benchmark or leaderboard optimization, solver/kernel/agent performance tuning,
  or zero-regression evolution.
user-invocable: true
disable-model-invocation: false
metadata:
  short-description: Dual-Swarm & DGM/MAP-Elites Ratchet Optimizer (v1.3)
  version: "1.3.0"
---

# Dual-Swarm & Automated RSI Optimization Skill (v1.3)

Run industrial-grade, anti-collapse, zero-regression iterative optimization on algorithms, solvers, ML pipelines, systems kernels, or LLM agents across **Antigravity**, **DeepSeek Harness (DSH)**, **OpenAI Codex**, and **Claude Code**.

## Non-Negotiable Invariants

1. **Physical Separation of Powers & Glob Allowlists**:
   - **Exploration Swarm (`explorer_worker`)**: Edits **only** its isolated lane (`<work_root>/lanes/<lane>/code`) within its **disjoint file/directory/glob allowlist** (e.g., `src/solver/**`, `src/pipe/*.py`; $\text{Allowlist}_i \cap \text{Allowlist}_j = \emptyset$). Repartition between rounds via `reconfigure-lanes`.
   - **Verification & Guidance Swarm (`verifier_coach`)**: **Strictly read-only** on candidate code (`PYTHONDONTWRITEBYTECODE=1`). Runs [swarm16_harness_template.py](./scripts/swarm16_harness_template.py) (`--tier cascade --workers 16`, using `--mode promote` before `HEAD` promotion so unwired slices can never fake `16/16 PASS`).
2. **flock-Safe Watchdog, Zero-Bloat Snapshots & Per-Case Gate (Open-Dream-RSI)**:
   - Lock SHA-256 digests of benchmarks, holdouts, blind sets, and baseline code via [bootstrap_dual_swarm.py](./scripts/bootstrap_dual_swarm.py) (`init` automatically excludes `.venv`, `node_modules`, `target`, `build`, model weights, and `.dual_swarm_ignore`, and hardlinks unchanged archive files).
   - Never promote on aggregate score alone: pass `--per-case-json` to `ledger-record` (`gate-replay`) so any single-case drop blocks `HEAD` promotion.
3. **DGM Anti-Collapse Tree, Non-Dominated Pareto Front & Speedup-Aware Circuit Breaker**:
   - `ledger-record` classifies outcomes strictly into `PASS` (advances `HEAD`, demoting prior head to `FORMER_HEAD`), `PARETO_PASS` (faster trade-off on the non-dominated `pareto_front`), `STEPPING_STONE` (within `noise_leeway`), `REJECT`, or `INFRA_SKIP` (`evaluated=False` for transient infra timeouts).
   - Both quality gains and pure latency speedups reset `stagnant_rounds`; sample branching parents via `select-parent` ($\sigma(q)/(1+\text{children})$) when `HEAD` plateaus.
4. **Executable 2D MAP-Elites Search & Staleness-Decayed EvoSkill Lessons**:
   - For numeric/discrete/categorical parameter spaces, run [evolve_map_elites.py](./scripts/evolve_map_elites.py) across multi-core workers (automatically honoring `quarantined_axes`).
   - Distill contrastive trajectory rules via `distill-lesson` (holdout-gated, capped at 15, decayed by $0.85^{\Delta \text{gen}}$ across `HEAD` generations).

## Host-Agnostic Subagent Delegation

Select the delegation primitive matching your active host ([references/harness-adapters.md](./references/harness-adapters.md)):

| Host Runtime | Launch Exploration / Verification Workers | Follow-up / Wait | Key Platform Rule |
|---|---|---|---|
| **DeepSeek Harness (`DSH`)** | `subagent` tool (`cwd="<work_root>/lanes/<lane>/code"` for explorers) | Completion notice; `send_message` on local `spawn` | `maxDepth=1`: Coordinator spawns all workers directly; verifiers run 16 slices via OS `--workers 16` |
| **OpenAI Codex (`codex`)** | `spawn_agent` (`agent_type="worker"` / `"explorer"`) | `wait` / `send_input` | Shared sandbox: always run `bootstrap_dual_swarm.py watchdog` before `fuse` |
| **Claude Code (`claude`)** | Parallel `Task` calls (`dual-swarm-explorer` / `dual-swarm-verifier`) | Automatic `Task` return | `dual-swarm-verifier` omits `Edit`/`Write` tools; emit parallel `Task` calls in one turn |
| **Antigravity (`AGY`)** | `define_subagent` + parallel `invoke_subagent` | Reactive wakeup + `send_message` | Use `Workspace="inherit"` with `lanes/<lane>/code` allowlists |

## 5-Phase Execution Workflow

### Phase 0: Governance, Watchdog & Target-Type Routing
1. Inspect entrypoints, objective (`maximize` vs `minimize`), and resource/ABI constraints.
2. **Optional Inner-Loop Recipe**: Only if the target system itself is an **online Agent, LLM pipeline, or real-time solver**, read [references/inner-loop-fast-slow-recipes.md](./references/inner-loop-fast-slow-recipes.md). Skip for static kernels or offline training.
3. Partition into **3–4 disjoint file/glob lanes** ([references/domain-adaptation-matrix.md](./references/domain-adaptation-matrix.md)) and run `bootstrap_dual_swarm.py init` (`--direction`, `--base-quality`, `--base-speed-s`, `--baseline-per-case-json`).

### Phase 1: Declarative R0 Baseline 16-Slice Wiring
1. Wire project slices via `--slices-config slices.json` (or Python hooks in [scripts/swarm16_harness_template.py](./scripts/swarm16_harness_template.py)).
2. Run `verifier_coach` ([references/subagent-prompts.md](./references/subagent-prompts.md)) on the untouched baseline (`--mode promote --tier full --direction <dir>`) to establish `baseline_swarm16.json` and baseline per-case vectors.

### Phase 2: Broad Wave (`BRS_BROAD`) Exploration + Multi-Core 2D MAP-Elites
1. Dispatch 3–4 `explorer_worker` subagents in parallel from the frozen parent snapshot.
2. Use [scripts/evolve_map_elites.py](./scripts/evolve_map_elites.py) (`--crowns-json pareto_crowns.json --strict-per-case`) on zero-leakage synthetic distributions for tunable parameter spaces, run `--tier smoke`, and verify `watchdog` before returning.

### Phase 3: Fusion, Cascade Red-Team, DGM Branching & Deep Wave (`DRS_DEEP`)
1. Run `bootstrap_dual_swarm.py fuse` -> run `verifier_coach` (`--mode promote --tier cascade --workers 16`).
2. Commit via `bootstrap_dual_swarm.py ledger-record --per-case-json ... --allow-stepping-stone`.
3. Follow `pareto_crowns.json["recommended_phase"]`:
   - **`DRS_DEEP`**: Target `fragile_cases_for_drs` and cross-lane contention; use `reconfigure-lanes` if ownership boundaries shift, or `select-parent` + `checkout-parent` to branch from an under-explored DGM stepping stone.
   - **`CIRCUIT_BREAK_STOP`**: Stop immediately when both quality and speedup marginal utility saturate.
4. Distill verified contrastive root causes via `distill-lesson --export-md <project>/.agents/dual-swarm-lessons.md`, and run the **Anti-Shortcut Authenticity Audit** before release freeze.

### Phase 4: Production Container H2H, Promotion & Single-Source Docs
1. Run `S15` (`--network=none` offline container dual-entrypoint check) and `S16` (production `--cpus`/`--memory` multi-version H2H against anchored historical releases).
2. Verify `watchdog` passes and regenerate all documentation directly from the JSON verdicts.

## Reference Files & Helpers

- **Watchdog, Glob Lanes, flock DGM Archive, Per-Case Gate, Circuit Breaker & EvoSkill CLI**: [scripts/bootstrap_dual_swarm.py](./scripts/bootstrap_dual_swarm.py)
- **Declarative 16-Slice Parallel Red-Team Verifier (`dev`/`promote` + `cascade`)**: [scripts/swarm16_harness_template.py](./scripts/swarm16_harness_template.py)
- **Universal Multi-Core 2D MAP-Elites & Pareto Search Engine**: [scripts/evolve_map_elites.py](./scripts/evolve_map_elites.py)
- **Cross-Harness Adapters (DSH / Codex / Claude Code / AGY)**: [references/harness-adapters.md](./references/harness-adapters.md)
- **Subagent Prompts (BRS/DRS + Contrastive Feedback)**: [references/subagent-prompts.md](./references/subagent-prompts.md)
- **Outer-Loop RSI Architecture**: [references/rsi-evolution-architecture.md](./references/rsi-evolution-architecture.md)
- **Optional Target-System Inner-Loop Fast/Slow Recipes**: [references/inner-loop-fast-slow-recipes.md](./references/inner-loop-fast-slow-recipes.md)
- **Domain Adaptation Matrix**: [references/domain-adaptation-matrix.md](./references/domain-adaptation-matrix.md)
