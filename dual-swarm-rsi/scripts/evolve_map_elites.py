#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Zero-Dependency Multi-Core 2D MAP-Elites & Pareto RSI Optimizer (v1.4).

Evolves numeric/discrete/categorical configuration & operator genomes over ANY
real execution command (`--eval-cmd`) in parallel subprocesses, combining:
  - OpenEvolve 2D Quality x Speed MAP-Elites grid + multi-island ring migration
  - JevRSI / pareto_crowns.json `quarantined_axes` negative-memory avoidance +
    online axis-failure-streak quarantine
  - Open-Dream-RSI optional strict per-case non-regression mini-gate against seed
  - Exact non-dominated Pareto front + Dual-Crowns extraction

Input `--space-json` schema:
  {
    "alpha":  {"type": "float",  "min": 0.0, "max": 1.0, "sigma": 0.1, "init": 0.5},
    "rounds": {"type": "int",    "min": 1,   "max": 16,  "step": 1,    "init": 4},
    "mode":   {"type": "choice", "values": ["fast", "deep"],           "init": "fast"}
  }

Evaluator `--eval-cmd` contract:
  Receives `{config_json}` placeholder path and prints a JSON object on its last
  non-empty stdout line:
    {"quality": 91.4, "speed_s": 0.42, "valid": true, "per_case": {"c1": 45.0, ...}}
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import math
import os
import random
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _is_better_q(a: float, b: float, direction: str) -> bool:
    return a > b if direction == "maximize" else a < b


def _dominates(a: dict[str, Any], b: dict[str, Any], direction: str) -> bool:
    qa, qb = float(a["quality"]), float(b["quality"])
    sa, sb = float(a["speed_s"]), float(b["speed_s"])
    q_ge = (qa >= qb) if direction == "maximize" else (qa <= qb)
    q_gt = (qa > qb) if direction == "maximize" else (qa < qb)
    return q_ge and sa <= sb and (q_gt or sa < sb)


def extract_pareto_front(records: list[dict[str, Any]], direction: str) -> list[dict[str, Any]]:
    front: list[dict[str, Any]] = []
    for cand in records:
        if any(_dominates(other, cand, direction) for other in records if other is not cand):
            continue
        if not any(
            abs(float(p["quality"]) - float(cand["quality"])) <= 1e-12
            and abs(float(p["speed_s"]) - float(cand["speed_s"])) <= 1e-12
            for p in front
        ):
            front.append(cand)
    front.sort(
        key=lambda p: (-float(p["quality"]) if direction == "maximize" else float(p["quality"]), float(p["speed_s"]))
    )
    return front


def seed_genome_from_space(space: dict[str, dict[str, Any]]) -> dict[str, Any]:
    g: dict[str, Any] = {}
    for k, spec in space.items():
        if "init" in spec:
            g[k] = spec["init"]
        elif spec["type"] == "choice":
            g[k] = spec["values"][0]
        elif spec["type"] == "int":
            g[k] = int(round(0.5 * (int(spec["min"]) + int(spec["max"]))))
        else:
            g[k] = 0.5 * (float(spec["min"]) + float(spec["max"]))
    return g


def clamp_param(val: Any, spec: dict[str, Any]) -> Any:
    ptype = spec["type"]
    if ptype == "choice":
        return val if val in spec["values"] else spec["values"][0]
    lo, hi = float(spec["min"]), float(spec["max"])
    v = max(lo, min(hi, float(val)))
    if ptype == "int":
        step = max(1, int(spec.get("step", 1)))
        snapped = int(lo) + int(round((v - lo) / step)) * step
        return max(int(lo), min(int(hi), snapped))
    return round(v, 8)


def mutate_genome(
    parent: dict[str, Any],
    space: dict[str, dict[str, Any]],
    active_keys: list[str],
    rng: random.Random,
    max_axes: int = 3,
) -> tuple[dict[str, Any], list[str]]:
    child = dict(parent)
    if not active_keys:
        return child, []
    k_mut = rng.randint(1, min(max_axes, len(active_keys)))
    chosen_keys = rng.sample(active_keys, k=k_mut)
    for k in chosen_keys:
        spec = space[k]
        ptype = spec["type"]
        if ptype == "choice":
            others = [v for v in spec["values"] if v != child[k]]
            if others:
                child[k] = rng.choice(others)
        elif ptype == "int":
            step = max(1, int(spec.get("step", 1)))
            span_steps = max(1, int((int(spec["max"]) - int(spec["min"])) // step))
            sigma_steps = max(1.0, float(spec.get("sigma", max(1.0, 0.15 * span_steps))))
            delta = int(round(rng.gauss(0.0, sigma_steps)))
            if delta == 0:
                delta = rng.choice([-1, 1])
            child[k] = clamp_param(int(child[k]) + delta * step, spec)
        else:
            span = float(spec["max"]) - float(spec["min"])
            sigma = float(spec.get("sigma", 0.12 * span if span > 0 else 0.05))
            child[k] = clamp_param(float(child[k]) + rng.gauss(0.0, sigma), spec)
    return child, chosen_keys


def crossover_genomes(
    g1: dict[str, Any],
    g2: dict[str, Any],
    active_keys: list[str],
    rng: random.Random,
) -> tuple[dict[str, Any], list[str]]:
    child = dict(g1)
    touched: list[str] = []
    for k in active_keys:
        if g1.get(k) != g2.get(k) and rng.random() < 0.5:
            child[k] = g2[k]
            touched.append(k)
    return child, touched


def evaluate_one(
    cand_id: str,
    genome: dict[str, Any],
    axes: list[str],
    eval_cmd_tpl: str,
    cwd: Path,
    timeout_s: float,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(genome, tf, ensure_ascii=False)
        cfg_path = Path(tf.name)
    try:
        cmd_str = eval_cmd_tpl.format(config_json=str(cfg_path))
        proc = subprocess.run(
            shlex.split(cmd_str),
            cwd=str(cwd),
            text=True,
            capture_output=True,
            timeout=timeout_s,
            check=False,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        wall_s = round(time.perf_counter() - t0, 4)
        if proc.returncode != 0:
            return {
                "id": cand_id,
                "valid": False,
                "infra_skip": False,
                "axes": axes,
                "genome": genome,
                "error": f"rc={proc.returncode}: {proc.stderr[-200:]}",
            }
        non_empty = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        if not non_empty:
            return {"id": cand_id, "valid": False, "infra_skip": False, "axes": axes, "genome": genome, "error": "empty stdout"}
        payload = json.loads(non_empty[-1])
        return {
            "id": cand_id,
            "valid": bool(payload.get("valid", True)),
            "infra_skip": bool(payload.get("infra_skip", False)),
            "quality": float(payload["quality"]),
            "speed_s": float(payload.get("speed_s", wall_s)),
            "per_case": payload.get("per_case"),
            "axes": axes,
            "genome": genome,
        }
    except subprocess.TimeoutExpired:
        return {"id": cand_id, "valid": False, "infra_skip": True, "axes": axes, "genome": genome, "error": "timeout"}
    except Exception as exc:
        return {"id": cand_id, "valid": False, "infra_skip": False, "axes": axes, "genome": genome, "error": str(exc)}
    finally:
        if cfg_path.exists():
            cfg_path.unlink()


sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap_dual_swarm import evaluate_per_case_gate  # noqa: E402


def _to_case_list(val: Any) -> list[float]:
    if isinstance(val, (list, tuple)):
        return [float(x) for x in val]
    return [float(val)]


def passes_per_case_minigate(
    seed_pc_raw: dict[str, list[float]] | None,
    cand_pc: dict[str, Any] | None,
    direction: str,
    tol: float,
    eval_mode: str = "auto",
    noise_leeway: float = 0.005,
) -> bool:
    """Non-regression mini-gate for 2D Quality x Speed MAP-Elites (allows equal-quality faster elites)."""
    if not seed_pc_raw or not isinstance(cand_pc, dict):
        return True
    cand_raw = {str(k): _to_case_list(v) for k, v in cand_pc.items()}
    verdict = evaluate_per_case_gate(
        seed_pc_raw,
        cand_raw,
        direction=direction,
        eval_mode=eval_mode,
        tol=tol,
        noise_leeway=noise_leeway,
        bootstrap_samples=400,
        min_effective_pairs=0,
        max_perm_pvalue=1.0,
    )
    if verdict["missing_cases"] or verdict.get("unequal_replicate_cases") or verdict["anchor_failures"]:
        return False
    if verdict["eval_mode"] == "deterministic":
        return verdict["regressed_count"] == 0
    return (
        not verdict["collapsed_families"]
        and float(verdict["mean_paired_gain"]) >= -abs(tol) - 1e-12
        and float(verdict["ci_low"]) >= -abs(noise_leeway) - abs(tol)
    )


def compute_grid_cell(
    quality: float,
    speed_s: float,
    q_ref: float,
    s_ref: float,
    direction: str,
    q_bins: int,
    s_bins: int,
) -> tuple[int, int]:
    q_scale = max(abs(q_ref) * 0.05, 1e-3)
    rel_q = ((quality - q_ref) if direction == "maximize" else (q_ref - quality)) / q_scale
    qb = max(0, min(q_bins - 1, int(math.floor((rel_q + 1.0) * 0.5 * q_bins))))

    s_ratio = math.log2(max(s_ref, 1e-4) / max(speed_s, 1e-4))
    sb = max(0, min(s_bins - 1, int(math.floor((s_ratio + 1.0) * 0.5 * s_bins))))
    return qb, sb


def main() -> int:
    ap = argparse.ArgumentParser(description="Universal Multi-Core 2D MAP-Elites & Pareto RSI Optimizer v1.4")
    ap.add_argument("--version", action="version", version="%(prog)s 1.4.0+20261218.r2")
    ap.add_argument("--space-json", required=True, help="JSON parameter space definition")
    ap.add_argument("--eval-cmd", required=True, help="Command template containing {config_json}")
    ap.add_argument("--cwd", default=".", help="Working directory for --eval-cmd")
    ap.add_argument("--crowns-json", default="", help="Optional pareto_crowns.json to inherit quarantined_axes")
    ap.add_argument("--direction", choices=("maximize", "minimize"), default="maximize")
    ap.add_argument("--generations", type=int, default=5)
    ap.add_argument("--pop-size", type=int, default=16)
    ap.add_argument("--islands", type=int, default=2)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--quality-bins", type=int, default=8)
    ap.add_argument("--speed-bins", type=int, default=8)
    ap.add_argument("--quality-floor", type=float, default=None)
    ap.add_argument("--strict-per-case", action="store_true", help="Enforce deterministic or stochastic per-case gate vs seed")
    ap.add_argument("--eval-mode", choices=("auto", "deterministic", "stochastic"), default="auto")
    ap.add_argument("--noise-leeway", type=float, default=0.005)
    ap.add_argument("--case-tol", type=float, default=1e-6)
    ap.add_argument("--quarantine-streak", type=int, default=5, help="Online failure streak before freezing knob")
    ap.add_argument("--timeout-s", type=float, default=60.0)
    ap.add_argument("--seed", type=int, default=73001)
    ap.add_argument("--out", required=True, help="Output JSON path for MAP-Elites & Pareto front")
    args = ap.parse_args()

    space: dict[str, dict[str, Any]] = json.loads(Path(args.space_json).read_text(encoding="utf-8"))
    cwd = Path(args.cwd).resolve()
    rng = random.Random(args.seed)

    quarantined: set[str] = set()
    if args.crowns_json and Path(args.crowns_json).is_file():
        cp = Path(args.crowns_json)
        cdata = json.loads(cp.read_text(encoding="utf-8"))
        quarantined.update(cdata.get("quarantined_axes", []))
        lp = cp.parent / "evoskill_lessons.json"
        if lp.is_file():
            ldata = json.loads(lp.read_text(encoding="utf-8"))
            for fm in ldata.get("falsified_mechanisms", []):
                for fax in fm.get("axes", []):
                    if fax in space:
                        quarantined.add(str(fax))

    seed_genome = seed_genome_from_space(space)
    seed_res = evaluate_one("gen0_seed", seed_genome, [], args.eval_cmd, cwd, args.timeout_s)
    if not seed_res.get("valid"):
        print(f"[ERROR] Seed genome failed evaluation: {seed_res}", file=sys.stderr)
        return 2

    q_ref = float(seed_res["quality"])
    s_ref = float(seed_res["speed_s"])
    seed_pc = {str(k): _to_case_list(v) for k, v in (seed_res.get("per_case") or {}).items()} or None

    n_islands = max(1, args.islands)
    islands: list[dict[tuple[int, int], dict[str, Any]]] = [{} for _ in range(n_islands)]
    init_cell = compute_grid_cell(q_ref, s_ref, q_ref, s_ref, args.direction, args.quality_bins, args.speed_bins)
    for isl in islands:
        isl[init_cell] = seed_res

    all_valid: list[dict[str, Any]] = [seed_res]
    axis_streaks: dict[str, int] = {k: 0 for k in space}
    total_evals = 1

    for gen in range(1, args.generations + 1):
        active_keys = [k for k in space if k not in quarantined]
        if not active_keys:
            break

        proposals: list[tuple[int, str, dict[str, Any], list[str]]] = []
        for idx in range(args.pop_size):
            isl_id = idx % n_islands
            elites = list(islands[isl_id].values()) or [seed_res]
            if len(elites) >= 2 and rng.random() < 0.35:
                p1, p2 = rng.sample(elites, 2)
                base_g, cx_axes = crossover_genomes(p1["genome"], p2["genome"], active_keys, rng)
                mut_g, mut_axes = mutate_genome(base_g, space, active_keys, rng, max_axes=2)
                axes = sorted(set(cx_axes + mut_axes))
            else:
                p1 = rng.choice(elites)
                mut_g, axes = mutate_genome(p1["genome"], space, active_keys, rng, max_axes=3)
            proposals.append((isl_id, f"g{gen}_i{isl_id}_c{idx}", mut_g, axes))

        batch_results: list[tuple[int, dict[str, Any]]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            fut_to_isl = {
                pool.submit(evaluate_one, cid, g, ax, args.eval_cmd, cwd, args.timeout_s): isl_id
                for isl_id, cid, g, ax in proposals
            }
            for fut in concurrent.futures.as_completed(fut_to_isl):
                batch_results.append((fut_to_isl[fut], fut.result()))

        total_evals += len(batch_results)
        for isl_id, res in batch_results:
            if res.get("infra_skip"):
                continue
            ok = bool(res.get("valid")) and (
                not args.strict_per_case
                or passes_per_case_minigate(
                    seed_pc, res.get("per_case"), args.direction, args.case_tol,
                    eval_mode=args.eval_mode, noise_leeway=args.noise_leeway,
                )
            )
            if not ok:
                for ax in res.get("axes", []):
                    axis_streaks[ax] = axis_streaks.get(ax, 0) + 1
                    if axis_streaks[ax] >= args.quarantine_streak:
                        quarantined.add(ax)
                continue

            q_val, s_val = float(res["quality"]), float(res["speed_s"])
            cell = compute_grid_cell(q_val, s_val, q_ref, s_ref, args.direction, args.quality_bins, args.speed_bins)
            incumbent = islands[isl_id].get(cell)
            accepted = incumbent is None or _is_better_q(q_val, float(incumbent["quality"]), args.direction) or (
                abs(q_val - float(incumbent["quality"])) <= 1e-12 and s_val < float(incumbent["speed_s"])
            )
            if accepted:
                islands[isl_id][cell] = res
                all_valid.append(res)
                for ax in res.get("axes", []):
                    axis_streaks[ax] = 0
            else:
                # Only count toward axis quarantine if candidate actually regressed vs seed_res
                # (failing to beat an already-strong cell champion is NOT an axis failure!).
                if not _dominates(seed_res, res, args.direction):
                    all_valid.append(res)
                else:
                    for ax in res.get("axes", []):
                        axis_streaks[ax] = axis_streaks.get(ax, 0) + 1
                        if axis_streaks[ax] >= args.quarantine_streak:
                            quarantined.add(ax)

        # Ring island migration every 2 generations
        if n_islands > 1 and gen % 2 == 0:
            for isl_id in range(n_islands):
                nxt = (isl_id + 1) % n_islands
                if islands[isl_id]:
                    best_local = sorted(
                        islands[isl_id].values(),
                        key=lambda r: (-float(r["quality"]) if args.direction == "maximize" else float(r["quality"]), float(r["speed_s"])),
                    )[0]
                    c_key = compute_grid_cell(
                        float(best_local["quality"]), float(best_local["speed_s"]),
                        q_ref, s_ref, args.direction, args.quality_bins, args.speed_bins,
                    )
                    inc = islands[nxt].get(c_key)
                    if inc is None or _dominates(best_local, inc, args.direction):
                        islands[nxt][c_key] = best_local

    merged_grid: dict[str, dict[str, Any]] = {}
    for isl in islands:
        for cell, rec in isl.items():
            ckey = f"q{cell[0]}_s{cell[1]}"
            inc = merged_grid.get(ckey)
            if inc is None or _is_better_q(float(rec["quality"]), float(inc["quality"]), args.direction) or (
                abs(float(rec["quality"]) - float(inc["quality"])) <= 1e-12 and float(rec["speed_s"]) < float(inc["speed_s"])
            ):
                merged_grid[ckey] = {k: v for k, v in rec.items() if k != "per_case"}

    clean_valid = [{k: v for k, v in r.items() if k != "per_case"} for r in all_valid]
    pareto_front = extract_pareto_front(clean_valid, args.direction)
    max_q_crown = pareto_front[0]

    q_floor = args.quality_floor if args.quality_floor is not None else q_ref
    eligible_speed = [
        r for r in clean_valid
        if (float(r["quality"]) >= q_floor if args.direction == "maximize" else float(r["quality"]) <= q_floor)
    ] or clean_valid
    max_s_crown = sorted(
        eligible_speed,
        key=lambda r: (float(r["speed_s"]), -float(r["quality"]) if args.direction == "maximize" else float(r["quality"])),
    )[0]

    report = {
        "schema_version": "dual-swarm-map-elites-v1.4",
        "timestamp_utc": utc_now(),
        "direction": args.direction,
        "total_evaluations": total_evals,
        "grid_elites_count": len(merged_grid),
        "quarantined_axes": sorted(quarantined),
        "seed_baseline": {k: v for k, v in seed_res.items() if k != "per_case"},
        "max_quality_crown": max_q_crown,
        "max_speed_crown": max_s_crown,
        "pareto_front": pareto_front,
        "map_elites_grid": merged_grid,
    }
    out_p = Path(args.out).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"=== MAP-ELITES v1.4 [OK] evals={total_evals} elites={len(merged_grid)} "
        f"pareto={len(pareto_front)} best_q={max_q_crown['quality']} fastest={max_s_crown['speed_s']}s ==="
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
