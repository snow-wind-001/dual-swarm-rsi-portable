---
description: Run Dual-Swarm RSI v1.4 (Objective Alignment Gate + Deterministic/Stochastic Bootstrap Gate + Falsified Mechanism Memory + DGM Anti-Collapse + Lite/Full Adaptive Path).
---

Load and follow the `dual-swarm-rsi` v1.4 skill workflow for: $ARGUMENTS

1. Read `.agents/dual-swarm-lessons.md` (especially **Section B: Falsified Mechanisms**). Run `bootstrap_dual_swarm.py init` (`--eval-mode deterministic|stochastic`, `--anchor-cases`) followed immediately by **`bootstrap_dual_swarm.py align-objective`** to quantify true scoring leverage and flag `LOW_LEVERAGE_TRAP` / `UNOBSERVABLE_DOMINANT_AXIS`.
2. For single-module tasks (`profile=lite`), iterate focused falsifiable hypotheses directly in the lane (`watchdog -> hash-tree -> gate-replay -> ledger-record --require-alignment --expected-code-sha256 ... -> distill-lesson -> verify-ledger`); for multi-module or multi-parameter tasks (`profile=full`), launch parallel `dual-swarm-explorer` lanes + `evolve_map_elites.py` + `fuse` + `dual-swarm-verifier` (`--mode promote --tier cascade`).
3. Persist both positive (`holdout_gain > 0`) and falsified mechanisms via `distill-lesson`, log any external score forecast strictly as an interval via `predict-external`, and reconcile real external feedback via `reconcile-external` + `probe-transfer`.
