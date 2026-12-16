# Two-Scale Automated RSI & Two-Funnel Ratchet Architecture

## 1. Outer-Loop Automated RSI (Development-Time Evolution)

Combine three complementary mechanisms over the **real execution runtime** (never surrogate LLM guesswork):

### A. 2D Quality × Speed MAP-Elites + Pareto Dual-Crowns
- Collapse-to-scalar reward functions (`score = w1 * quality - w2 * time`) routinely degenerate into trivially fast, low-quality candidates taking over the population.
- Maintain a 2D behavioral grid (`Quality Bucket × Latency/Cost Bucket`) plus two explicit crowns in `pareto_crowns.json`:
  1. **`max_quality_crown`**: highest verified quality within the hard latency/budget ceiling.
  2. **`max_speed_crown`**: fastest verified runtime **subject to `quality >= certified_quality_floor`** (blocks trivial/no-op solvers from stealing the speed crown).
- Evaluate populations in parallel (`ProcessPoolExecutor`) directly on compiled/real binaries.

### B. Zero-Leakage Synthetic Dream Replay
- **Never** run outer-loop hyperparameter/code evolution directly on public fixtures, Holdout sets, or Blind sets.
- Build a parametric generator using independent prime seeds (e.g., `73001..73020`) spanning diverse structural regimes (scarce, balanced, abundant, high-skew, sparse, extreme boundary).
- Include a fast built-in **falsification mini-gate** inside each candidate evaluation (boundary `NaN` check, determinism check, mega-scale timeout guard) before promoting candidates to the full 16-slice verifier.

### C. Failure-Streak Quarantine & Negative-Memory Hash-Chained Ledger
- Record every evaluated mutation in `rsi_ledger.jsonl` (append-only SHA-256 hash chain: `prev_hash -> entry_hash`) with `{axes_mutated, quality_delta, speed_delta, status, failure_mechanism}`.
- **Quarantine rule**: if mutating axis $a_k$ produces $K$ consecutive rejections/regressions (default $K=3$), freeze $a_k$ for the rest of the round.
- **Negative-memory prompt injection**: inject the top deduplicated failure mechanisms into LLM mutation prompts so exploration workers do not re-propose dead-end transformations.

---

## 2. Inner-Loop Runtime RSI (Deployment-Time Self-Improvement)

For systems that reflect, adapt, or self-tune online across sequential tasks/cases:

1. **Trust Separation (`Propose -> Clamp -> Deterministically Gate`)**:
   - Heuristic/LLM meta-controllers may **only** output schema-validated operator/parameter proposals.
   - Framework guardrails deterministically clamp proposals into safe resource bounds (`clamp_plan`) and evaluate the exact objective function.
   - Enforce a strict monotonic gate ($P_{\text{new}} \ge P_{\text{base}}$ for maximization) so noisy proposals have **zero** downside risk.
2. **Multimodal / Trimodal Synergy & World-Model Self-Calibration**:
   - Combine: (i) numerical gradient / dual-gap sensitivity diagnostics, (ii) live in-memory causal knowledge graph & ontology (`:memory:` fallback when disk `work_dir` is unavailable), and (iii) bottleneck-diagnostic LLM proposals carrying a predicted gain bucket (`high / med / low`) verified post-hoc against realized delta.
3. **Exponential-Decay Regime-Isolated Memory**:
   - Index learned operator outcomes by structural regime signature; apply exponential decay (`decay ~ 0.90–0.95`), quarantine operators after repeated zero-gain evaluations (`evaluated=False` for skipped/timed-out runs so unrun proposals are never falsely blacklisted), and ensure static cold-start templates never shadow high-gain learned priors on unsaturated instances.

---

## 3. Two-Funnel × 3-Tier Monotonic Ratchet

| Funnel / Tier | Purpose | Pass Criteria |
|---|---|---|
| **Left Funnel — Gate 1 (Passability)** | Static AST compliance, dependency/ABI ceiling, archive manifest parity, unit tests, streaming/IO schema, `--network=none` offline container build & dual-entrypoint parity | `100% PASS`, `0` blocking violations |
| **Left Funnel — Gate 2 (Attribution & Generalization)** | Theoretical bound gap, per-case cold-start & latency, $2\times 2$ 4-arm counterfactual causal ablation (`A0 < A1 < A3` and `A0 < A2 < A3`), unseen Holdout | Positive net contribution per module, `0` provenance mismatches, `0` Holdout regressions |
| **Left Funnel — Gate 3 (Container H2H & Ratchet)** | Unpacked archive in `--cpus=<prod> --memory=<prod>` container vs anchored historical versions across realistic & hostile profiles | `0` single-case quality regression + strict Pareto improvement |
| **Right Funnel — 16-Slice Adversarial Falsification** | Stress edge cases (`NaN`/empty/malformed), distribution-shifted Blind set, 6 hostile network/service fault profiles (`400/429/502/307/hang`), `taskset` `1c == 2c` bit-exactness, mega-scale RSS/latency, in-loop `:memory:` authenticity | All critical falsification slices green; anomalies converted into P0/P1 next-round coaching directives |
