---
description: Run Dual-Swarm RSI v1.2 (OpenEvolve cascade + DGM anti-collapse stepping-stone tree + Open-Dream-RSI per-case gate + RSIAgent BRS->DRS & utility circuit breaker + 16-slice Red-Team Swarm).
---

Load and follow the `dual-swarm-rsi` v1.2 skill workflow for: $ARGUMENTS

1. Run `bootstrap_dual_swarm.py init` (with `--baseline-per-case-json` and `--noise-leeway`) to SHA-256 lock benchmarks/archives, initialize the DGM lineage archive, and create 3–4 disjoint file-allowlist lanes.
2. Run `dual-swarm-verifier` (`--tier full --workers 16`) on the untouched baseline (`R0`) and parallel `dual-swarm-explorer` subagents across disjoint lanes (`BRS_BROAD`).
3. Verify `watchdog`, `fuse` passing lanes, run `dual-swarm-verifier` (`--tier cascade --workers 16`), and commit via `ledger-record --per-case-json ... --allow-stepping-stone` (using `select-parent` / `checkout-parent` on plateaus, `DRS_DEEP` on fragile cases, and `distill-lesson` for verified contrastive rules) until zero-regression Pareto gains are confirmed in production-quota container H2H.
