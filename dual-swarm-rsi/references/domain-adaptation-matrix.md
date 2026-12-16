# Cross-Domain Adaptation Matrix for Dual-Swarm RSI

Use this mapping table in **Phase 0** to instantiate the 3–4 disjoint exploration lanes and the 16 verification slices for any target project in under 5 minutes.

## 1. Disjoint Exploration Lane Partitioning Recipes

| Project Domain | Lane 1 (`core-kernel`) | Lane 2 (`pipeline-io-runtime`) | Lane 3 (`strategy-memory-model`) |
|---|---|---|---|
| **Combinatorial / OR / Algorithm Solvers** | Native C++/Rust/SIMD kernels, exact subproblem solvers (LAP/MILP/flow), neighborhood moves | Entrypoint cold-start, zero-copy parsing, streaming writes, multi-core thread scheduling | Regime diagnosis, meta-heuristic schedules, cross-instance operator memory & dual-bound early stopping |
| **ML / DL Training & Inference** | Custom CUDA/Triton/C++ ops, quantization/compilation, data loader vectorization | Checkpoint/IO pipeline, batching/bucketing scheduler, container memory & startup footprint | Feature engineering, architecture/loss schedules, ensemble calibration & OOD post-processing |
| **High-Performance Backend / Systems** | Hot-path data structures, lock-free/SIMD algorithms, memory allocator layout | Async event loop, connection pooling, backpressure, tail-latency circuit breakers | Adaptive caching/eviction policies, workload classifier, dynamic admission control |
| **LLM Agent & RAG Workflows** | Deterministic parsers, sandboxed tool executors, structured schema validators | Single-wave async LLM pool, HTTP 400/429/timeout self-healing, speculative precomputation | Diagnostic prompts, in-memory causal graph/episodic memory, monotonic verifier gate |

> **Rule**: Verify with `bootstrap_dual_swarm.py init` that the file lists assigned to Lane 1, Lane 2, and Lane 3 have **zero intersection**. Shared interface headers/schemas stay frozen during a round and are updated only by the Coordinator between rounds.

---

## 2. Adapting the 16 Verification Slices (`S01`–`S16`)

Keep the 16-slice harness structure fixed (`max_workers=16`); adapt domain-specific assertions as follows:

- **`S01` Compliance & Manifest**: AST import allowlist, secret/URL regex scan, archive file tree & permissions.
- **`S02` Portability & Fallback**: Shared-library ABI (`ldd`, `readelf -V` `GLIBC` ceiling) + forced pure-Python/CPU fallback run.
- **`S03` Core Unit Tests**: Existing `pytest` / `cargo test` / `ctest` suite against candidate path.
- **`S04` Determinism & Cold-Start**: `taskset -c 0` vs `taskset -c 0,1` bit-identical output hash + first-item latency.
- **`S05` Unseen Holdout**: Clean validation split untouched by exploration workers (`0` per-item regression).
- **`S06` Adversarial Stress**: Zero/one/NaN/Inf boundary values, empty rows, skewed aspect ratios, malformed decoy files.
- **`S07` Distribution-Shifted Blind Set**: Out-of-distribution scenario families tracking per-family gain breakdown.
- **`S08` 2×2 Counterfactual Ablation**: `(Component_A={off,on}) × (Component_B={off,on})` proving each major module adds real net value without faked logs.
- **`S09` Config / Env Matrix**: All supported runtime flag combinations (`2x2` or `2x3`) tested concurrently.
- **`S10` Hostile External Faults**: Mock server injecting latency spikes, hangs, `HTTP 429`, `307/308 POST` redirects, and `502` garbage payloads.
- **`S11` Rate-Limit & Per-Item Spans**: Realistic RPM/QPS throttler measuring **every individual item's** completion timestamp.
- **`S12` Protocol Self-Healing**: Strict mock rejecting optional fields (`HTTP 400`) or emitting `<think>`/markdown noise; assert `0` truncation.
- **`S13` Mega-Scale & 3× Stability**: `10x` scale input checking wall-clock & peak RSS + `3x` repeated bit-exact runs.
- **`S14` In-Loop State Authenticity**: Ephemeral mode (`work_dir=None` / stateless container) telemetry proving live in-memory adaptation works without disk persistence.
- **`S15` Offline Container Dual-Entry**: `docker build --network=none --no-cache` from unpacked archive + entrypoint parity.
- **`S16` Production-Quota Multi-Version H2H**: `--cpus=<prod> --memory=<prod>` container head-to-head (`Anchor_Old` vs `Prev_Best` vs `Candidate`) + honest calibrated score band.
