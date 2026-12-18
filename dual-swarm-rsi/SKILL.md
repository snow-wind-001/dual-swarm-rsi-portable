---
name: dual-swarm-rsi
description: >-
  Orchestrates automated Recursive Self-Improvement (RSI) and Dual-Swarm Ratchet
  optimization with Objective Alignment & Sensitivity Gate, Stochastic Bootstrap
  vs Deterministic Per-Case Gate, Falsified Mechanism Memory, Prediction
  Calibration Ledger, DGM anti-collapse lineage, and optional multi-lane 16-slice
  Red-Team Swarm. Use whenever the user asks for 双蜂群调优, 自动RSI寻优, 棘轮式提分/提速,
  双漏斗验证, 防坍缩演化, multi-agent benchmark or leaderboard optimization,
  solver/kernel/game-AI/agent tuning, or zero-regression evolution.
user-invocable: true
disable-model-invocation: false
metadata:
  short-description: Objective-Aligned & Statistical Dual-Swarm RSI Ratchet (v1.4)
  version: "1.4.0"
  build: "1.4.0+20261218.r3"
---

# Dual-Swarm & Automated RSI Optimization Skill (v1.4)

Run empirically grounded, anti-collapse, zero-regression optimization on algorithms, solvers, game AIs, ML pipelines, systems kernels, or LLM agents across **Antigravity**, **DeepSeek Harness (DSH)**, **OpenAI Codex**, and **Claude Code**.

## Six Hard Invariants (Distilled from Real Competition Post-Mortems)

1. **Objective Alignment First (`align-objective` & `probe-transfer`)**:
   - **Never optimize a local metric before quantifying what it is worth in the true evaluation formula.** Run `align-objective` at Phase 0 to compute each axis's `leverage_share` and flag `LOW_LEVERAGE_TRAP` (<5% of extractable points — e.g., saturated quality where 99% of remaining score is relative speed).
   - When an `online_only` / `relative_rank` axis holds $\ge 25\%$ leverage, schedule early external A/B probes and log results via `probe-transfer`; if `local_delta > 0` yields `external_delta <= 0`, stop local hill-climbing (`REALIGN_OBJECTIVE`).
2. **Match Gate Statistics to Evaluation Noise (`--eval-mode deterministic|stochastic|auto`)**:
   - Use `--eval-mode deterministic` (`tol=1e-6` per case) **only** for deterministic metrics.
   - For noisy, multi-seed, or discrete `{0, 0.5, 1}` game/agent outcomes, use `--eval-mode stochastic` with equal-length multi-seed lists or `case@seed` keys (**Stratified Paired Bootstrap CI** + **Exact Paired Sign-Flip Permutation `p`-value** `<= 0.25` + minimum non-tie pairs `>= 3` + `>=2`-seed family collapse block + holdout reuse budget with exact Šidák $\alpha_{\text{eff}} = 1 - (1 - \alpha_0)^{1/k}$ tightening) while keeping unchanged code paths locked via `--anchor-cases`.
3. **Persist & Programmatically Block Falsified Mechanisms (`distill-lesson`)**:
   - Positive lessons (`--kind positive`) strictly require `holdout_gain > 0` and link back to `--ledger-seq`.
   - Every disproven hypothesis MUST be persisted via `distill-lesson --kind falsified --axes <tags>`: `ledger-record` and `evolve_map_elites.py` programmatically block re-proposing falsified mechanism axes!
4. **Guarded Governance Adjudication (`--status ADJUDICATED_PASS`)**:
   - Requires `--adjudicator` and substantive `--adjudication-evidence` (`>=16` chars), and still blocks on deterministic `--anchor-cases` regressions or quality collapse outside leeway unless explicitly overridden.
5. **Immutable Prediction Calibration Ledger (`predict-external` & `reconcile-external`)**:
   - Scale-adaptive minimum interval width (`5%` of true metric magnitude $\max(|\text{low}|, |\text{high}|)$, compatible across $10^{-4}$ losses, `[0, 1]` win rates, and `0..100+` leaderboard scores); reconciled entries are **append-only / immutable** and protected by `integrity_sha256`; bare `--point` estimates remain forbidden whenever unobservable factors exist, `<2` anchors are reconciled, or empirical interval coverage is `<50%`.
6. **Cryptographic Baseline/Code Binding, Rejected-Code Preservation & Forensic Audit (`hash-tree`, `watchdog` & `verify-ledger`)**:
   - Compute `SHA=$(python3 .../bootstrap_dual_swarm.py hash-tree --path <cand_dir>)` at evaluation time and pass `--expected-code-sha256 "$SHA"` to `ledger-record`; every ledger entry cryptographically binds `code_sha256`, `per_case_sha256`, and `overrides_used` (requiring `--derived-quality-formula` or `--fresh-seed-evidence` for overrides); `lite` mode archives rejected code under `archive/_rejected/` before rolling back the lane; `verify-ledger` audits the hash chain, live archive snapshots, HEAD `per_case_raw`/`quality` parity, and `prediction_ledger.json` integrity.

## Progressive Complexity: Lite Default Path vs Full Swarm Path

Do **not** pay multi-agent ceremony when a single lane suffices:

- **`Lite Path` (Default for 1-lane / 1–3h focused mechanism tuning — `init --lane "main=src/**"` sets `profile="lite"`)**:
  Run only **5 core commands**:
  `init` → `align-objective` → edit lane + `watchdog` → `gate-replay` + `ledger-record` *(auto-snapshots on PASS, auto-rolls back dirty edits on REJECT, without needing `fuse`!)* → `distill-lesson` (`positive` & `falsified`) + `verify-ledger`.
- **`Full Swarm Path` (Activated when $\ge 2$ disjoint modules, tunable parameter spaces, or container release gates exist)**:
  Add parallel Exploration Subagents + `fuse` + [evolve_map_elites.py](./scripts/evolve_map_elites.py) + [swarm16_harness_template.py](./scripts/swarm16_harness_template.py) (`--mode promote --tier cascade --workers 16`) + `S15/S16` container H2H.

## Host-Agnostic Subagent Delegation (Full Swarm Path)

Select the delegation primitive matching your active host ([references/harness-adapters.md](./references/harness-adapters.md)):

| Host Runtime | Launch Exploration / Verification Workers | Follow-up / Wait | Key Platform Rule |
|---|---|---|---|
| **DeepSeek Harness (`DSH`)** | `subagent` (`cwd="<work_root>/lanes/<lane>/code"` for explorers) | Completion notice; `send_message` on local `spawn` | `maxDepth=1`: Coordinator spawns all workers directly; verifiers run 16 slices via OS `--workers 16` |
| **OpenAI Codex (`codex`)** | `spawn_agent` (`agent_type="worker"` / `"explorer"`) | `wait` / `send_input` | Shared sandbox: always run `bootstrap_dual_swarm.py watchdog` before `fuse` |
| **Claude Code (`claude`)** | Parallel `Task` calls (`dual-swarm-explorer` / `dual-swarm-verifier`) | Automatic `Task` return | `dual-swarm-verifier` omits `Edit`/`Write` tools |
| **Antigravity (`AGY`)** | `define_subagent` + parallel `invoke_subagent` | Reactive wakeup + `send_message` | Use `Workspace="inherit"` with `lanes/<lane>/code` allowlists |

## Execution Workflow

1. **Phase 0 — Objective Alignment & Init**:
   - Check `<project>/.agents/dual-swarm-lessons.md` (especially **Section B: Falsified Mechanisms**).
   - If target system is an online Agent/LLM solver **and** `align-objective` confirms latency/reflection is a positive lever, consult [references/inner-loop-fast-slow-recipes.md](./references/inner-loop-fast-slow-recipes.md) (never put blocking LLM calls on a speed-ranked critical path!).
   - Run `bootstrap_dual_swarm.py init` (`--eval-mode deterministic|stochastic`, `--anchor-cases`) followed immediately by **`bootstrap_dual_swarm.py align-objective`**.
2. **Phase 1 — Baseline & Noise-Floor Audit**:
   - Establish baseline dev/holdout per-case vectors (with multi-seed replicates if stochastic).
3. **Phase 2 — Hypothesis / Swarm Exploration**:
   - `Lite`: iterate focused, falsifiable single-mechanism hypotheses in `lanes/<lane>/code`.
   - `Full`: dispatch 3–4 disjoint `explorer_worker` subagents ([references/subagent-prompts.md](./references/subagent-prompts.md)) or run [evolve_map_elites.py](./scripts/evolve_map_elites.py).
4. **Phase 3 — Gate, Ledger, Falsified Memory & DGM Branching**:
   - Verify `watchdog` and `verify-ledger` (plus `fuse` + `swarm16 --mode promote --tier cascade` in `Full` mode), and capture `SHA=$(python3 .../bootstrap_dual_swarm.py hash-tree --path <cand_dir>)` before running evaluation.
   - Run `gate-replay` and `ledger-record --require-alignment --expected-code-sha256 "$SHA" --per-case-json ...`.
   - Persist **both** verified wins (`distill-lesson --kind positive`, `holdout_gain > 0`) and disproven mechanisms (`distill-lesson --kind falsified`) to `<project>/.agents/dual-swarm-lessons.md`.
   - Follow `recommended_phase` (`BRS_BROAD` → `DRS_DEEP` → `CIRCUIT_BREAK_STOP` or `REALIGN_OBJECTIVE`); use `select-parent` / `checkout-parent` on local plateaus, or `ADJUDICATED_PASS` when multi-seed evidence justifies re-anchoring.
5. **Phase 4 — External Probe & Calibrated Delivery**:
   - Log any external score estimate via `predict-external` (honest intervals only!) and reconcile real external feedback via `reconcile-external` + `probe-transfer`.

## Reference Files & Helpers

- **Core Governance, Alignment, Stochastic Gate, DGM, Falsified Memory & Prediction CLI**: [scripts/bootstrap_dual_swarm.py](./scripts/bootstrap_dual_swarm.py)
- **Declarative 16-Slice Parallel Red-Team Verifier (`Full` mode)**: [scripts/swarm16_harness_template.py](./scripts/swarm16_harness_template.py)
- **Universal Multi-Core 2D MAP-Elites Optimizer (`Full` mode)**: [scripts/evolve_map_elites.py](./scripts/evolve_map_elites.py)
- **Cross-Harness Adapters (DSH / Codex / Claude Code / AGY)**: [references/harness-adapters.md](./references/harness-adapters.md)
- **Subagent Prompts**: [references/subagent-prompts.md](./references/subagent-prompts.md)
- **Outer-Loop RSI & Statistical Gate Architecture**: [references/rsi-evolution-architecture.md](./references/rsi-evolution-architecture.md)
- **Optional Target-System Inner-Loop Fast/Slow Recipes**: [references/inner-loop-fast-slow-recipes.md](./references/inner-loop-fast-slow-recipes.md)
- **Domain Adaptation Matrix**: [references/domain-adaptation-matrix.md](./references/domain-adaptation-matrix.md)
