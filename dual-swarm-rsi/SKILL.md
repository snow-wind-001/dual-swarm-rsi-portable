---
name: dual-swarm-rsi
description: >-
  Orchestrates automated Recursive Self-Improvement (RSI) and Dual-Swarm Ratchet
  optimization (OpenEvolve cascade + DGM anti-collapse stepping-stone tree +
  Open-Dream-RSI per-case non-regression gate + RSIAgent BRS->DRS & utility
  circuit breaker + EvoSkill contrastive lesson distillation + 16-slice read-only
  Red-Team Swarm). Use whenever the user asks for 双蜂群调优, 自动RSI寻优, 棘轮式提分/提速,
  双漏斗验证, 防坍缩演化, multi-agent benchmark or leaderboard optimization,
  solver/kernel/agent performance tuning, or zero-regression evolution.
user-invocable: true
disable-model-invocation: false
metadata:
  short-description: Dual-Swarm & DGM/Dream-RSI Ratchet Optimizer (v1.2)
  version: "1.2.0"
---

# Dual-Swarm & Automated RSI Optimization Skill (v1.2)

Run high-reliability, anti-collapse, zero-regression iterative optimization on algorithms, solvers, ML pipelines, systems kernels, or LLM agents across **Antigravity**, **DeepSeek Harness (DSH)**, **OpenAI Codex**, and **Claude Code**.

## Non-Negotiable Invariants

1. **Physical Separation of Powers**:
   - **Exploration Swarm (`explorer_worker`)**: Edits **only** its isolated lane (`<work_root>/lanes/<lane>/code`) and a **disjoint file-ownership allowlist** ($\text{Allowlist}_i \cap \text{Allowlist}_j = \emptyset$). Never touches test fixtures, blind sets, verification scripts, or the protected baseline directory.
   - **Verification & Guidance Swarm (`verifier_coach`)**: **Strictly read-only** on all candidate code (`PYTHONDONTWRITEBYTECODE=1`). Runs the **OpenEvolve two-tier cascade & 16 parallel falsification slices** (`--tier cascade --workers 16`) and emits contrastive coaching artifacts.
2. **Immutable Watchdog & Per-Case Non-Regression (Open-Dream-RSI)**:
   - Lock SHA-256 digests of all benchmarks, holdouts, blind sets, and baseline directories via [bootstrap_dual_swarm.py](./scripts/bootstrap_dual_swarm.py) before launching any worker.
   - Never promote on aggregate score alone: pass `--per-case-json` to `ledger-record` (or `gate-replay`) so any single-case drop automatically blocks `HEAD` promotion.
3. **DGM Anti-Collapse Lineage & `INFRA_SKIP` Utility Circuit Breaker (RSIAgent / JevRSI)**:
   - Separate strict monotonic `HEAD` promotion from noise-tolerant `STEPPING_STONE` archival (`quality >= head * (1 - noise_leeway)`), and sample next-round parent nodes via `select-parent` ($\sigma(q)/(1+\text{children})$) so exploration never collapses onto one local optimum.
   - Record transient environment/gateway faults as `--status INFRA_SKIP` (`evaluated=False`) so good mutation axes are never falsely quarantined; stop or switch `BRS_BROAD -> DRS_DEEP` when `pareto_crowns.json` signals `DRS_DEEP` or `CIRCUIT_BREAK_STOP`.
4. **EvoSkill Bounded Lesson Distillation & Honest Container Calibration**:
   - Distill verified contrastive trajectory insights into holdout-gated, bounded project cards (`distill-lesson`, $\le 15$ rules).
   - Anchor all external score projections strictly to verified historical anchors under identical `--cpus` / `--memory` container quotas (`0` fake denominators).

## Host-Agnostic Subagent Delegation

Select the delegation primitive matching your active host (full details in [references/harness-adapters.md](./references/harness-adapters.md)):

| Host Runtime | Launch Exploration / Verification Workers | Follow-up / Wait | Key Platform Rule |
|---|---|---|---|
| **DeepSeek Harness (`DSH`)** | `subagent` tool (`cwd="<work_root>/lanes/<lane>/code"` for explorers) | Reactive completion notice; `send_message` on local `spawn` | `maxDepth=1`: Coordinator spawns all workers directly; verifiers run 16 slices via OS `--workers 16` |
| **OpenAI Codex (`codex`)** | `spawn_agent` (`agent_type="worker"` for explorers, `"explorer"` for verifiers) | `wait` / `send_input` | Shared workspace sandbox: always run `bootstrap_dual_swarm.py watchdog` before `fuse` |
| **Claude Code (`claude`)** | Parallel `Task` calls in one turn (`dual-swarm-explorer` / `dual-swarm-verifier`) | Automatic `Task` return | `dual-swarm-verifier` omits `Edit`/`Write` tools; batch parallel `Task` calls from Coordinator |
| **Antigravity (`AGY`)** | `define_subagent` + parallel `invoke_subagent` | Reactive wakeup + `send_message` | Use `Workspace="inherit"` with `lanes/<lane>/code` allowlists |

## 5-Phase Execution Workflow

### Phase 0: Governance, Watchdog & Optional Inner-Loop Recipe Check
1. Inspect target entrypoints, objective formula, and resource/ABI constraints; load existing `<project>/.agents/dual-swarm-lessons.md` if present.
2. **Target-type routing**: If (and only if) the target system itself is an **online Agent, LLM pipeline, or real-time solver**, read [references/inner-loop-fast-slow-recipes.md](./references/inner-loop-fast-slow-recipes.md) for JevRSI fast/slow async & `:memory:` graph patterns. Skip it for static kernels or offline training.
3. Partition into **3–4 disjoint file-allowlist lanes** ([references/domain-adaptation-matrix.md](./references/domain-adaptation-matrix.md)) and run `bootstrap_dual_swarm.py init` (passing `--base-quality`, `--base-speed-s`, `--baseline-per-case-json`, `--noise-leeway`).

### Phase 1: R0 Baseline 16-Slice Audit
1. Adapt [scripts/swarm16_harness_template.py](./scripts/swarm16_harness_template.py) into `<project>/tools/swarm16_verifier.py`.
2. Dispatch `verifier_coach` ([references/subagent-prompts.md](./references/subagent-prompts.md)) on the untouched baseline (`--tier full --workers 16`) to establish `baseline_swarm16.json` and baseline per-case vectors.

### Phase 2: Broad Wave (`BRS_BROAD`) Disjoint Exploration + Zero-Leakage RSI
1. Dispatch 3–4 `explorer_worker` subagents in parallel from the shared frozen parent snapshot (RSIAgent Wave Memory Barrier).
2. Workers use `--tier smoke` for rapid inner checks, search structural knobs on zero-leakage synthetic distributions ([references/rsi-evolution-architecture.md](./references/rsi-evolution-architecture.md)), avoid `quarantined_axes` in `pareto_crowns.json`, and run `watchdog` before returning.

### Phase 3: Fusion, Cascade Red-Team, DGM Branching & Deep Wave (`DRS_DEEP`)
1. Run `bootstrap_dual_swarm.py fuse` -> run `verifier_coach` with `--tier cascade --workers 16`.
2. Commit outcome via `bootstrap_dual_swarm.py ledger-record --per-case-json ... --allow-stepping-stone`:
   - `PASS` (0 per-case regressions + beats `HEAD`) advances `HEAD` and Pareto Dual-Crowns;
   - Near-head structural refactors archive as DGM `STEPPING_STONE` nodes;
   - Transient environment timeouts use `--status INFRA_SKIP`.
3. Follow `pareto_crowns.json["recommended_phase"]`:
   - **`DRS_DEEP`**: Switch to deep targeted fixes on `fragile_cases_for_drs` and cross-lane coupling bottlenecks; if stuck on a plateau, run `select-parent` + `checkout-parent` to branch from an under-explored DGM stepping stone!
   - **`CIRCUIT_BREAK_STOP`**: Stop exploration immediately when marginal utility saturates.
4. Distill confirmed contrastive root causes via `bootstrap_dual_swarm.py distill-lesson --export-md <project>/.agents/dual-swarm-lessons.md`, and run the **Anti-Shortcut Authenticity Audit** when code review / OOD generalization matters.

### Phase 4: Production Container H2H, Promotion & Single-Source Docs
1. Run `S15` (`--network=none` offline container dual-entrypoint check) and `S16` (production `--cpus`/`--memory` multi-version H2H against historical anchors).
2. Verify `bootstrap_dual_swarm.py watchdog` passes (`0` violations) and regenerate all documentation/reports directly from the authoritative JSON verdicts.

## Reference Files & Helpers

- **Workspace, Watchdog, DGM Lineage, Per-Case Gate, Circuit Breaker & EvoSkill CLI**: [scripts/bootstrap_dual_swarm.py](./scripts/bootstrap_dual_swarm.py)
- **OpenEvolve Cascade & 16-Slice Parallel Red-Team Verifier**: [scripts/swarm16_harness_template.py](./scripts/swarm16_harness_template.py)
- **Cross-Harness Adapters (DSH / Codex / Claude Code / AGY)**: [references/harness-adapters.md](./references/harness-adapters.md)
- **Subagent Prompts (BRS/DRS + Contrastive Feedback)**: [references/subagent-prompts.md](./references/subagent-prompts.md)
- **Outer-Loop RSI (OpenEvolve + DGM + Dream-RSI + RSIAgent + EvoSkill)**: [references/rsi-evolution-architecture.md](./references/rsi-evolution-architecture.md)
- **Optional Target-System Inner-Loop Fast/Slow Recipes (JevRSI / Dream-RSI)**: [references/inner-loop-fast-slow-recipes.md](./references/inner-loop-fast-slow-recipes.md)
- **Domain Adaptation Matrix**: [references/domain-adaptation-matrix.md](./references/domain-adaptation-matrix.md)
