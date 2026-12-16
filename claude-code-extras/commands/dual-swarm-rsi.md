---
description: Run Dual-Swarm (orthogonal Exploration Swarm + 16-slice read-only Red-Team Verification Swarm) & Automated RSI zero-regression ratchet optimization.
---

Load and follow the `dual-swarm-rsi` skill workflow for the user's optimization target: $ARGUMENTS

1. Run `bootstrap_dual_swarm.py init` to SHA-256 lock benchmarks/archives and create 3–4 disjoint file-allowlist exploration lanes.
2. Launch `dual-swarm-verifier` on the untouched baseline (`R0`) and parallel `dual-swarm-explorer` subagents across disjoint lanes (`R1`).
3. Verify `bootstrap_dual_swarm.py watchdog`, deterministically `fuse` passing lanes, and run the 16-slice `dual-swarm-verifier` + `ledger-record` across 2–3 ratchet rounds until zero regressions and strict Pareto gains are verified in production-quota container H2H.
