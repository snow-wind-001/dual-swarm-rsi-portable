---
name: dual-swarm-rsi
description: >-
  Orchestrates automated Recursive Self-Improvement (RSI) and Dual-Swarm Ratchet
  optimization (orthogonal Exploration Swarm + read-only 16-slice Verification &
  Guidance Red-Team Swarm + two-funnel 3-tier Pareto ratchet). Use whenever the
  user asks for 双蜂群调优, 自动RSI寻优, 棘轮式提分/提速, 双漏斗验证, multi-agent benchmark
  or leaderboard optimization, solver/kernel/agent performance tuning, or
  zero-regression iterative algorithm evolution.
user-invocable: true
disable-model-invocation: false
metadata:
  short-description: Dual-Swarm & Automated RSI Ratchet Optimizer
  version: "1.1.0"
---

# Dual-Swarm & Automated RSI Optimization Skill

Run high-reliability, zero-regression iterative optimization on algorithms, solvers, ML pipelines, systems kernels, or LLM agents without overfitting public fixtures or hallucinating projected scores. Works natively across **Antigravity**, **DeepSeek Harness (DSH)**, **OpenAI Codex**, and **Claude Code**.

## Non-Negotiable Invariants

1. **Physical Separation of Powers**:
   - **Exploration Swarm (`explorer_worker`)**: Edits **only** its isolated lane (`<work_root>/lanes/<lane>/code`) and a **disjoint file-ownership allowlist** ($\text{Allowlist}_i \cap \text{Allowlist}_j = \emptyset$). Never touches test fixtures, blind sets, verification scripts, or the protected baseline directory.
   - **Verification & Guidance Swarm (`verifier_coach`)**: **Strictly read-only** on all candidate code (`PYTHONDONTWRITEBYTECODE=1`). Executes **16 parallel isolated test slices** (`--workers 16`, or sharded across multiple verifier subagents via `--slices`) and outputs root-cause coaching directives.
2. **Immutable Watchdog First**: Before launching any subagent, lock SHA-256 digests of all benchmarks, holdout/blind sets, archived releases, and the protected baseline directory via [bootstrap_dual_swarm.py](./scripts/bootstrap_dual_swarm.py).
3. **Zero-Leakage RSI**: Outer-loop parameter/code evolution must search on synthetic prime-seeded multi-regime distributions ("Dream Replay"), never directly fitting public fixtures or blind sets. Log rejected mutations to the hash-chained ledger so consecutive failing axes are quarantined ("Negative Memory").
4. **Monotonic Pareto Ratchet & Honest Calibration**: A candidate promotes only if it passes compliance/offline container checks, shows **0 single-case regressions** across standard/holdout/stress/blind suites, proves module causality via $2\times 2$ ablation, and achieves strict net gain in production-quota (`--cpus` / `--memory`) head-to-head runs. Never report uncalibrated or inflated leaderboard projections.

## Host-Agnostic Subagent Delegation

Select the subagent delegation primitive matching your active runtime (full recipes and platform caveats in [references/harness-adapters.md](./references/harness-adapters.md)):

| Host Runtime | Launch Exploration / Verification Workers | Follow-up / Wait | Key Platform Rule |
|---|---|---|---|
| **DeepSeek Harness (`DSH`)** | `subagent` tool (pass `cwd="<work_root>/lanes/<lane>/code"` for explorers!) | Reactive completion notice; `send_message` on local `spawn` | Default `maxDepth=1`: Coordinator spawns all workers directly; workers run 16 slices via OS `--workers 16`, not nested subagents |
| **OpenAI Codex (`codex`)** | `spawn_agent` (`agent_type="worker"` for explorers, `"explorer"` for read-only verifiers) | `wait` / `send_input` | Workspace sandbox is shared; always enforce lane isolation via `bootstrap_dual_swarm.py watchdog` before `fuse` |
| **Claude Code (`claude`)** | Parallel `Task` calls in a single turn (`subagent_type="dual-swarm-explorer"` / `"dual-swarm-verifier"` if installed, else `"general-purpose"`) | Automatic `Task` completion return | Subagents cannot spawn sub-subagents; batch 3–4 explorers + 1–4 sharded verifiers directly from main agent |
| **Antigravity (`AGY`)** | `define_subagent` (`explorer_worker`, `verifier_coach`) + parallel `invoke_subagent` | Reactive wakeup + `send_message` | Use `Workspace="inherit"` with `lanes/<lane>/code` allowlists |

*(Fallback: if subagent delegation is disabled in the host config, execute the disjoint lanes sequentially and still enforce `watchdog` -> `fuse` -> `16-slice verifier` -> `ledger-record`.)*

## 5-Phase Execution Workflow

### Phase 0: Initialize Governance, Watchdog & Disjoint Lanes
1. Inspect the target codebase, entrypoints, objective/scoring formula, and runtime constraints (CPU/RAM/GPU quota, dependency/ABI ceiling, network/offline rules).
2. Partition optimization targets into **3–4 orthogonal lanes** with strictly non-overlapping file allowlists (see [references/domain-adaptation-matrix.md](./references/domain-adaptation-matrix.md)).
3. Run `python3 <skill_dir>/scripts/bootstrap_dual_swarm.py init` to lock immutable assets, verify allowlist disjointness, clone isolated lanes, and initialize `MANIFEST.json`, `rsi_ledger.jsonl`, and `pareto_crowns.json`.

### Phase 1: Parallel R0 Baseline Audit & Verifier Setup
1. Copy and adapt [scripts/swarm16_harness_template.py](./scripts/swarm16_harness_template.py) into `<project>/tools/swarm16_verifier.py`, wiring the 16 test slices (`S01` compliance .. `S16` production container H2H).
2. Read [references/subagent-prompts.md](./references/subagent-prompts.md) and dispatch `verifier_coach` on the **untouched baseline** (`R0`) to record `baseline_swarm16.json` and expose hidden baseline defects early.

### Phase 2: Orthogonal Exploration Swarm + Automated RSI
1. Dispatch 3–4 `explorer_worker` subagents in parallel across their isolated lanes.
2. When structural hyperparameter or operator spaces exist, apply the outer/inner RSI patterns in [references/rsi-evolution-architecture.md](./references/rsi-evolution-architecture.md) (2D Quality×Speed MAP-Elites, zero-leakage synthetic dream replay, failure-streak quarantine, and runtime `Propose -> Clamp -> Deterministically Gate` trust separation).
3. Require every `explorer_worker` to run `bootstrap_dual_swarm.py watchdog` + local compliance + baseline comparison before returning.

### Phase 3: Deterministic Fusion & 16-Slice Red-Team Coaching Loop (R1 → R3)
1. Run `bootstrap_dual_swarm.py fuse` to merge passing lanes into `lanes/fused/code` (zero merge conflicts guaranteed by disjoint allowlists) and verify `watchdog` passes.
2. Dispatch `verifier_coach` (either 1 lead running `--workers 16`, or 4–16 sharded verifiers using `--slices`) on `lanes/fused/code` to catch cross-lane coupling bugs (container CPU contention, state/seed collisions, fallback truncation, mega-scale overhead, shadowed dynamic memory).
3. Record PASS/REJECT and failure mechanisms via `bootstrap_dual_swarm.py ledger-record`.
4. Feed `verifier_coach`'s ranked P0/P1 directives back into targeted Round 2 / Round 3 fixes until all gates pass with zero regressions.
5. When code review, expert scoring, or long-horizon OOD generalization matters, dispatch the **Anti-Shortcut Authenticity Audit** in [references/subagent-prompts.md](./references/subagent-prompts.md).

### Phase 4: Production Container H2H, Ratchet Promotion & Single-Source Docs
1. Pack the release archive and run `S15` (`--network=none` offline container build + dual-entrypoint bit-exact check) and `S16` (production `--cpus`/`--memory` multi-version head-to-head against anchored historical releases).
2. Run `bootstrap_dual_swarm.py watchdog` to confirm zero immutable asset modifications and zero secret leaks.
3. Regenerate all reports, READMEs, declarations, and slides directly from the authoritative verdict JSON files (`Single Source of Truth`).

## Reference Files & Helpers

- **Cross-Harness Adapters (DSH / Codex / Claude Code / AGY)**: [references/harness-adapters.md](./references/harness-adapters.md)
- **Subagent Prompts & Kickoff Templates**: [references/subagent-prompts.md](./references/subagent-prompts.md)
- **Two-Scale RSI & Two-Funnel Architecture**: [references/rsi-evolution-architecture.md](./references/rsi-evolution-architecture.md)
- **Domain Adaptation Matrix (OR/Algo, ML/DL, Systems, Agents)**: [references/domain-adaptation-matrix.md](./references/domain-adaptation-matrix.md)
- **Workspace Bootstrap, Watchdog, Fuser & Hash-Chained Ledger CLI**: [scripts/bootstrap_dual_swarm.py](./scripts/bootstrap_dual_swarm.py)
- **16-Slice Parallel Red-Team Verifier Skeleton**: [scripts/swarm16_harness_template.py](./scripts/swarm16_harness_template.py)
