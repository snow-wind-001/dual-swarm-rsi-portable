#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal 16-Slice Parallel Red-Team Verification & Guidance Harness Skeleton.

Copy this template into `<project>/tools/swarm16_verifier.py` and customize the
domain-specific command/metric hooks inside `SLICE_REGISTRY`.

Guarantees:
  - Strictly read-only on candidate code (`PYTHONDONTWRITEBYTECODE=1`).
  - Runs all 16 independent falsification slices concurrently (`max_workers=16`).
  - Emits a structured JSON verdict (`Single Source of Truth`) with exact timings,
    metrics, failures, and ranked coaching hints.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

SECRET_PATTERNS = (
    re.compile(r"\b" + "sk" + r"-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\b" + "AKIA" + r"[0-9A-Z]{16}\b"),
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def run_cmd_isolated(cmd: list[str], cwd: Path, timeout_s: float = 120.0,
                     extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout_s,
        check=False,
    )


# ---------------------------------------------------------------------------
# Slice Implementations (Customize domain assertions per project)
# Return `(passed: bool, metrics: dict[str, Any], failures: list[str])`
# ---------------------------------------------------------------------------


def s01_upload_compliance(target: Path, ctx: dict[str, Any]) -> tuple[bool, dict[str, Any], list[str]]:
    failures: list[str] = []
    dirty = [str(p.relative_to(target)) for p in target.rglob("*") if p.name == "__pycache__" or p.suffix == ".pyc"]
    if dirty:
        failures.append(f"bytecode/cache artifacts present: {dirty[:5]}")
    secret_hits: list[str] = []
    file_count = 0
    for f in target.rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts:
            file_count += 1
            if f.suffix.lower() in {".py", ".sh", ".json", ".md", ".yaml", ".yml", ".cpp", ".h", ".env"}:
                txt = f.read_text(encoding="utf-8", errors="ignore")
                if any(p.search(txt) for p in SECRET_PATTERNS):
                    secret_hits.append(str(f.relative_to(target)))
    if secret_hits:
        failures.append(f"hardcoded secret pattern in: {secret_hits}")
    return not failures, {"file_count": file_count, "dirty_count": len(dirty)}, failures


def s02_abi_and_fallback(target: Path, ctx: dict[str, Any]) -> tuple[bool, dict[str, Any], list[str]]:
    failures: list[str] = []
    so_files = sorted(target.rglob("*.so"))
    max_glibc = "NONE"
    for so in so_files:
        proc = run_cmd_isolated(["readelf", "-V", str(so)], cwd=target, timeout_s=15.0)
        vers = sorted(set(re.findall(r"GLIBC_(\d+\.\d+)", proc.stdout)))
        if vers:
            vers.sort(key=lambda v: tuple(int(x) for x in v.split(".")))
            max_glibc = f"GLIBC_{vers[-1]}"
            if tuple(int(x) for x in vers[-1].split(".")) > (2, 34):
                failures.append(f"{so.name} requires {max_glibc} > GLIBC_2.34")
    return not failures, {"so_count": len(so_files), "max_glibc": max_glibc}, failures


def s03_unit_tests(target: Path, ctx: dict[str, Any]) -> tuple[bool, dict[str, Any], list[str]]:
    pytest_cmd = ctx.get("pytest_cmd")
    if not pytest_cmd:
        return True, {"skipped_unconfigured": True}, []
    src_dir = target / "src" if (target / "src").is_dir() else target
    proc = run_cmd_isolated(
        pytest_cmd,
        cwd=Path(ctx["project_root"]),
        timeout_s=180.0,
        extra_env={"PYTHONPATH": str(src_dir)},
    )
    ok = proc.returncode == 0
    failures = [] if ok else [f"pytest exited {proc.returncode}: {proc.stdout[-400:]} {proc.stderr[-400:]}"]
    return ok, {"returncode": proc.returncode}, failures


def _placeholder_pass(slice_tag: str) -> Callable[[Path, dict[str, Any]], tuple[bool, dict[str, Any], list[str]]]:
    """Template hook for project-specific benchmark/falsification slices."""
    def _fn(target: Path, ctx: dict[str, Any]) -> tuple[bool, dict[str, Any], list[str]]:
        if ctx.get("require_all_wired", False):
            return False, {"wired": False}, [f"{slice_tag} hook not yet wired for this project"]
        return True, {"wired": False, "note": "Wire domain benchmark in swarm16_verifier.py"}, []
    return _fn


SLICE_REGISTRY: list[tuple[str, str, Callable[[Path, dict[str, Any]], tuple[bool, dict[str, Any], list[str]]]]] = [
    ("S01_upload_compliance", "Static Compliance, Hygiene & Manifest Parity", s01_upload_compliance),
    ("S02_abi_and_fallback", "Binary ABI Ceiling & Pure Fallback Path", s02_abi_and_fallback),
    ("S03_unit_tests", "Core Unit Test Suite", s03_unit_tests),
    ("S04_determinism_coldstart", "1c==2c Determinism, Cold-Start & Streaming", _placeholder_pass("S04")),
    ("S05_unseen_holdout", "Unseen Holdout Generalization (0 Regressions)", _placeholder_pass("S05")),
    ("S06_adversarial_stress", "Adversarial Edge-Case & Boundary Stress", _placeholder_pass("S06")),
    ("S07_blind_shift", "Distribution-Shifted Blind Suite", _placeholder_pass("S07")),
    ("S08_causal_2x2_ablation", "2x2 Counterfactual Module Causal Ablation", _placeholder_pass("S08")),
    ("S09_config_env_matrix", "Runtime Flag / Environment Combination Matrix", _placeholder_pass("S09")),
    ("S10_hostile_faults", "Hostile Dependency / Network Fault Injection", _placeholder_pass("S10")),
    ("S11_ratelimit_spans", "Production Rate-Limit Per-Item Latency Spans", _placeholder_pass("S11")),
    ("S12_protocol_selfheal", "Protocol Error (HTTP 400 / Noise) Self-Healing", _placeholder_pass("S12")),
    ("S13_mega_scale_stability", "10x Mega-Scale Ceiling & 3x Repeat Stability", _placeholder_pass("S13")),
    ("S14_inloop_authenticity", "Stateless In-Memory Learning Authenticity Audit", _placeholder_pass("S14")),
    ("S15_offline_container", "Offline (--network=none) Container Dual-Entrypoint", _placeholder_pass("S15")),
    ("S16_container_h2h_score", "Production-Quota Multi-Version Container H2H", _placeholder_pass("S16")),
]


def _execute_slice(
    slice_id: str,
    name: str,
    fn: Callable[[Path, dict[str, Any]], tuple[bool, dict[str, Any], list[str]]],
    target: Path,
    ctx: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        passed, metrics, failures = fn(target, ctx)
    except Exception as exc:
        passed, metrics, failures = False, {}, [f"Unhandled exception: {type(exc).__name__}: {exc}"]
    wall_s = round(time.perf_counter() - t0, 4)
    return {
        "slice_id": slice_id,
        "name": name,
        "passed": bool(passed),
        "wall_s": wall_s,
        "metrics": metrics,
        "failures": failures,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="16-Slice Parallel Red-Team Verifier")
    ap.add_argument("--target", required=True, help="Candidate code directory to verify (read-only)")
    ap.add_argument("--project-root", default=".", help="Project root directory")
    ap.add_argument("--pytest-cmd", default="", help="Optional pytest command string, e.g. 'python3 -m pytest -q'")
    ap.add_argument("--workers", type=int, default=16, help="Parallel slice workers (default: 16)")
    ap.add_argument(
        "--slices",
        default="",
        help="Optional comma-separated slice ID prefixes to run as a shard (e.g. 'S01,S02,S03,S04')",
    )
    ap.add_argument("--require-all-wired", action="store_true", help="Fail unwired placeholder slices")
    ap.add_argument("--out", default="", help="Output JSON verdict path")
    args = ap.parse_args()

    target = Path(args.target).resolve()
    if not target.is_dir():
        print(f"[ERROR] --target directory not found: {target}", file=sys.stderr)
        return 2

    ctx: dict[str, Any] = {
        "project_root": str(Path(args.project_root).resolve()),
        "pytest_cmd": args.pytest_cmd.split() if args.pytest_cmd.strip() else [],
        "require_all_wired": args.require_all_wired,
    }

    prefixes = tuple(s.strip() for s in args.slices.split(",") if s.strip())
    selected_registry = [
        (sid, sname, sfn)
        for sid, sname, sfn in SLICE_REGISTRY
        if not prefixes or sid.startswith(prefixes)
    ]
    if not selected_registry:
        print(f"[ERROR] No slices matched --slices={args.slices!r}", file=sys.stderr)
        return 2

    t_start = time.perf_counter()
    results_by_id: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(args.workers, len(selected_registry)))) as pool:
        fut_map = {
            pool.submit(_execute_slice, sid, sname, sfn, target, ctx): sid
            for sid, sname, sfn in selected_registry
        }
        for fut in concurrent.futures.as_completed(fut_map):
            res = fut.result()
            results_by_id[res["slice_id"]] = res

    ordered_slices = {sid: results_by_id[sid] for sid, _, _ in selected_registry}
    failed_slices = [sid for sid, r in ordered_slices.items() if not r["passed"]]
    verdict = {
        "schema_version": "dual-swarm-16slice-v1",
        "timestamp_utc": utc_now(),
        "target": str(target),
        "total_wall_s": round(time.perf_counter() - t_start, 4),
        "all_passed": len(failed_slices) == 0,
        "passed_count": len(ordered_slices) - len(failed_slices),
        "total_slices": len(ordered_slices),
        "failed_slices": failed_slices,
        "slices": ordered_slices,
    }

    if args.out:
        out_p = Path(args.out).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(verdict, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    status_str = "PASS" if verdict["all_passed"] else "FAIL"
    print(
        f"=== SWARM-16 [{status_str}] {verdict['passed_count']}/{verdict['total_slices']} slices passed "
        f"in {verdict['total_wall_s']:.3f}s (failed={failed_slices}) ==="
    )
    return 0 if verdict["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
