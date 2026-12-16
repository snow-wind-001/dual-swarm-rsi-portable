---
description: Run Dual-Swarm RSI v1.3 (OpenEvolve cascade & 2D MAP-Elites + DGM anti-collapse tree + Open-Dream-RSI per-case gate + speedup-aware RSIAgent circuit breaker + 16-slice Red-Team Swarm).
---

Load and follow the `dual-swarm-rsi` v1.3 skill workflow for: $ARGUMENTS

1. Run `bootstrap_dual_swarm.py init` (supports directory globs like `core=src/solver/**`, `--direction maximize|minimize`, `--baseline-per-case-json`, `--noise-leeway`).
2. Wire slices via `--slices-config` and run `dual-swarm-verifier` (`--mode promote --tier full --workers 16`) on the untouched baseline (`R0`), while parallel `dual-swarm-explorer` subagents optimize disjoint lanes (`BRS_BROAD`) and run `evolve_map_elites.py` on zero-leakage synthetic parameter spaces.
3. Verify `watchdog`, `fuse` passing lanes, run `dual-swarm-verifier` (`--mode promote --tier cascade --workers 16`), and commit via `ledger-record --per-case-json ... --allow-stepping-stone` (using `reconfigure-lanes` if boundaries shift, `select-parent`/`checkout-parent` on plateaus, and `distill-lesson` for verified contrastive rules) until zero-regression Pareto gains are confirmed in production-quota container H2H.
