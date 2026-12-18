#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal 16-Slice Parallel Red-Team Verifier v1.4 (Declarative Wiring + Strict Promote Mode).

v1.3 Upgrades over v1.2:
  1. Eliminates silent placeholder false-positives: unwired slices report `wired=False`,
     `status="UNWIRED"`, and `--mode promote` fails unless every selected slice is either
     wired or explicitly exempted via `--allow-unwired`.
  2. Declarative `--slices-config <slices.json>`: wire `S03..S16` via shell command templates,
     timeouts, regex/JSON metric extractors, and thresholds without rewriting Python code.
  3. Direction-aware `worst_or_fragile_cases` (`--direction maximize|minimize`) so minimize
     tasks (loss/RMSE/latency) pick the HIGHEST-error cases for DRS targeting.
  4. Cross-OS `S02` ABI check (`readelf` on Linux, `otool -L` on macOS, graceful skip when
     binary inspection tools are absent).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
SKILL_BUILD_VERSION = "1.4.0+20261218.r2"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap_dual_swarm import compute_path_sha256  # noqa: E402

SECRET_PATTERNS = (
    re.compile(r"\b" + "sk" + r"-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\b" + "AKIA" + r"[0-9A-Z]{16}\b"),
)

SMOKE_SLICE_PREFIXES = ("S01_", "S02_", "S03_", "S04_")
SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "target", "build", "dist"})


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def run_cmd_isolated(
    cmd: list[str],
    cwd: Path,
    timeout_s: float = 120.0,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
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


def s01_upload_compliance(target: Path, ctx: dict[str, Any]) -> tuple[str, dict[str, Any], list[str]]:
    failures: list[str] = []
    dirty: list[str] = []
    secret_hits: list[str] = []
    file_count = 0

    for dirpath, dirnames, filenames in os.walk(target, followlinks=False):
        if Path(dirpath).name == "__pycache__":
            dirty.append(str(Path(dirpath).relative_to(target)))
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = Path(dirpath, fn)
            rel = str(p.relative_to(target))
            if p.suffix in {".pyc", ".pyo"}:
                dirty.append(rel)
                continue
            file_count += 1
            if p.suffix.lower() in {".py", ".sh", ".json", ".md", ".yaml", ".yml", ".cpp", ".h", ".env"}:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if any(pat.search(txt) for pat in SECRET_PATTERNS):
                    secret_hits.append(rel)

    if dirty:
        failures.append(f"bytecode/cache artifacts present: {dirty[:5]}")
    if secret_hits:
        failures.append(f"hardcoded secret pattern in: {secret_hits}")
    return ("PASS" if not failures else "FAIL"), {"wired": True, "file_count": file_count, "dirty_count": len(dirty)}, failures


def s02_abi_and_fallback(target: Path, ctx: dict[str, Any]) -> tuple[str, dict[str, Any], list[str]]:
    failures: list[str] = []
    so_files = [
        p for p in sorted(target.rglob("*"))
        if p.is_file() and (p.suffix in {".so", ".dylib"} or ".so." in p.name)
        and not any(part in SKIP_DIRS for part in p.parts)
    ]
    readelf_bin = shutil.which("readelf")
    otool_bin = shutil.which("otool")
    max_glibc = "NONE"
    abi_tool = "none"

    if so_files and readelf_bin:
        abi_tool = "readelf"
        max_ver_tuple = (0, 0)
        ceiling = tuple(int(x) for x in str(ctx.get("glibc_ceiling", "2.34")).split("."))
        for so in so_files:
            proc = run_cmd_isolated([readelf_bin, "-V", str(so)], cwd=target, timeout_s=15.0)
            vers = [tuple(int(x) for x in v.split(".")) for v in set(re.findall(r"GLIBC_(\d+\.\d+)", proc.stdout))]
            if vers:
                top = max(vers)
                if top > max_ver_tuple:
                    max_ver_tuple = top
                    max_glibc = f"GLIBC_{top[0]}.{top[1]}"
                if top > ceiling:
                    failures.append(f"{so.name} requires GLIBC_{top[0]}.{top[1]} > GLIBC_{ceiling[0]}.{ceiling[1]}")
    elif so_files and otool_bin:
        abi_tool = "otool"
        for so in so_files:
            proc = run_cmd_isolated([otool_bin, "-L", str(so)], cwd=target, timeout_s=15.0)
            if proc.returncode != 0:
                failures.append(f"otool -L failed on {so.name}: {proc.stderr[:200]}")

    return (
        ("PASS" if not failures else "FAIL"),
        {"wired": True, "so_count": len(so_files), "abi_tool": abi_tool, "max_glibc": max_glibc},
        failures,
    )


def s03_unit_tests(target: Path, ctx: dict[str, Any]) -> tuple[str, dict[str, Any], list[str]]:
    pytest_cmd = ctx.get("pytest_cmd")
    if not pytest_cmd:
        return "UNWIRED", {"wired": False, "note": "Pass --pytest-cmd or configure S03 in --slices-config"}, []
    src_dir = target / "src" if (target / "src").is_dir() else target
    proc = run_cmd_isolated(
        pytest_cmd,
        cwd=Path(ctx["project_root"]),
        timeout_s=float(ctx.get("pytest_timeout_s", 180.0)),
        extra_env={"PYTHONPATH": str(src_dir)},
    )
    ok = proc.returncode == 0
    failures = [] if ok else [f"unit tests exited {proc.returncode}: {proc.stdout[-350:]} {proc.stderr[-350:]}"]
    return ("PASS" if ok else "FAIL"), {"wired": True, "returncode": proc.returncode}, failures


def make_declarative_slice(
    slice_id: str,
    spec: dict[str, Any] | None,
) -> Callable[[Path, dict[str, Any]], tuple[str, dict[str, Any], list[str]]]:
    """Build either an explicit UNWIRED marker or a command-driven verification slice."""
    if not spec or not spec.get("cmd"):
        def _unwired(_target: Path, _ctx: dict[str, Any]) -> tuple[str, dict[str, Any], list[str]]:
            return "UNWIRED", {"wired": False, "note": f"Configure '{slice_id}' in --slices-config or SLICE_REGISTRY"}, []
        return _unwired

    def _wired(target: Path, ctx: dict[str, Any]) -> tuple[str, dict[str, Any], list[str]]:
        src_dir = target / "src" if (target / "src").is_dir() else target
        cmd_str = str(spec["cmd"]).format(
            target=str(target),
            src=str(src_dir),
            project_root=str(ctx["project_root"]),
        )
        cmd_list = shlex.split(cmd_str)
        timeout_s = float(spec.get("timeout_s", 180.0))
        cwd = Path(str(spec.get("cwd", ctx["project_root"])).format(
            target=str(target), project_root=str(ctx["project_root"])
        ))
        proc = run_cmd_isolated(cmd_list, cwd=cwd, timeout_s=timeout_s, extra_env={"PYTHONPATH": str(src_dir)})
        failures: list[str] = []
        metrics: dict[str, Any] = {"wired": True, "returncode": proc.returncode}

        expect_rc = int(spec.get("expect_returncode", 0))
        if proc.returncode != expect_rc:
            failures.append(
                f"cmd exited {proc.returncode} (expected {expect_rc}): "
                f"{proc.stdout[-250:]} {proc.stderr[-250:]}"
            )

        combined_out = proc.stdout + "\n" + proc.stderr
        if spec.get("metric_regex"):
            m = re.search(str(spec["metric_regex"]), combined_out)
            if not m:
                failures.append(f"metric_regex {spec['metric_regex']!r} not found in output")
            else:
                val = float(m.group(1))
                metrics["score"] = val
                if "min_score" in spec and val < float(spec["min_score"]):
                    failures.append(f"score {val} < min_score {spec['min_score']}")
                if "max_score" in spec and val > float(spec["max_score"]):
                    failures.append(f"score {val} > max_score {spec['max_score']}")

        if spec.get("json_stdout"):
            try:
                parsed = json.loads(proc.stdout.strip().splitlines()[-1])
                if isinstance(parsed, dict):
                    metrics.update(parsed)
            except Exception as exc:
                failures.append(f"failed to parse json_stdout: {exc}")

        if spec.get("per_case_json_file"):
            pc_path = Path(str(spec["per_case_json_file"]).format(
                target=str(target), project_root=str(ctx["project_root"])
            ))
            if pc_path.is_file():
                metrics["per_case"] = json.loads(pc_path.read_text(encoding="utf-8"))

        return ("PASS" if not failures else "FAIL"), metrics, failures

    return _wired


DEFAULT_SLICE_SPECS: list[tuple[str, str]] = [
    ("S01_upload_compliance", "Static Compliance, Hygiene & Manifest Parity"),
    ("S02_abi_and_fallback", "Binary ABI Ceiling & Pure Fallback Path"),
    ("S03_unit_tests", "Core Unit Test Suite"),
    ("S04_determinism_coldstart", "1c==2c Determinism, Cold-Start & Streaming"),
    ("S05_unseen_holdout", "Unseen Holdout Generalization (0 Regressions)"),
    ("S06_adversarial_stress", "Adversarial Edge-Case & Boundary Stress"),
    ("S07_blind_shift", "Distribution-Shifted Blind Suite"),
    ("S08_causal_2x2_ablation", "2x2 Counterfactual Module Causal Ablation"),
    ("S09_config_env_matrix", "Runtime Flag / Environment Combination Matrix"),
    ("S10_hostile_faults", "Hostile Dependency / Network Fault Injection"),
    ("S11_ratelimit_spans", "Production Rate-Limit Per-Item Latency Spans"),
    ("S12_protocol_selfheal", "Protocol Error (HTTP 400 / Noise) Self-Healing"),
    ("S13_mega_scale_stability", "10x Mega-Scale Ceiling & 3x Repeat Stability"),
    ("S14_inloop_authenticity", "Stateless In-Memory Learning Authenticity Audit"),
    ("S15_offline_container", "Offline (--network=none) Container Dual-Entrypoint"),
    ("S16_container_h2h_score", "Production-Quota Multi-Version Container H2H"),
]


def build_registry(
    slices_cfg: dict[str, dict[str, Any]],
) -> list[tuple[str, str, Callable[[Path, dict[str, Any]], tuple[str, dict[str, Any], list[str]]]]]:
    reg = []
    for sid, sname in DEFAULT_SLICE_SPECS:
        custom = slices_cfg.get(sid) or next(
            (v for k, v in slices_cfg.items() if sid.startswith(k)), None
        )
        if custom and custom.get("cmd"):
            fn = make_declarative_slice(sid, custom)
        elif sid == "S01_upload_compliance":
            fn = s01_upload_compliance
        elif sid == "S02_abi_and_fallback":
            fn = s02_abi_and_fallback
        elif sid == "S03_unit_tests":
            fn = s03_unit_tests
        else:
            fn = make_declarative_slice(sid, None)
        reg.append((sid, sname, fn))
    return reg


def _execute_slice(
    slice_id: str,
    name: str,
    fn: Callable[[Path, dict[str, Any]], tuple[str, dict[str, Any], list[str]]],
    target: Path,
    ctx: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        status, metrics, failures = fn(target, ctx)
    except subprocess.TimeoutExpired as exc:
        status, metrics, failures = (
            "FAIL",
            {"wired": True, "infra_timeout": True},
            [f"INFRA_TIMEOUT after {exc.timeout}s: {exc.cmd}"],
        )
    except Exception as exc:
        status, metrics, failures = "FAIL", {"wired": True}, [f"Unhandled exception: {type(exc).__name__}: {exc}"]

    allow_unwired: set[str] = ctx["allow_unwired_prefixes"]
    mode = ctx["mode"]
    is_exempt = any(slice_id.startswith(pref) for pref in allow_unwired)

    if status == "UNWIRED":
        if mode == "promote" and not is_exempt:
            passed = False
            failures = list(failures) + [
                f"{slice_id} is UNWIRED in --mode=promote (wire via --slices-config or exempt via --allow-unwired)"
            ]
        else:
            passed = True
    else:
        passed = status == "PASS"

    return {
        "slice_id": slice_id,
        "name": name,
        "status": status,
        "wired": bool(metrics.get("wired", status != "UNWIRED")),
        "passed": passed,
        "wall_s": round(time.perf_counter() - t0, 4),
        "metrics": metrics,
        "failures": failures,
    }


def _run_batch(
    batch: list[tuple[str, str, Callable[[Path, dict[str, Any]], tuple[str, dict[str, Any], list[str]]]]],
    target: Path,
    ctx: dict[str, Any],
    workers: int,
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not batch:
        return out
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(workers, len(batch)))) as pool:
        futs = {pool.submit(_execute_slice, sid, sname, sfn, target, ctx): sid for sid, sname, sfn in batch}
        for fut in concurrent.futures.as_completed(futs):
            res = fut.result()
            out[res["slice_id"]] = res
    return out


def extract_coaching_artifacts(
    ordered_slices: dict[str, dict[str, Any]],
    *,
    short_circuited: bool,
    direction: str,
) -> dict[str, Any]:
    failed_briefs = []
    unwired_ids = []
    infra_suspects = []
    slowest_slices = sorted(((r["wall_s"], sid) for sid, r in ordered_slices.items()), reverse=True)[:5]
    per_case_merged: dict[str, float] = {}
    per_case_raw_merged: dict[str, list[float]] = {}

    for sid, r in ordered_slices.items():
        if r["status"] == "UNWIRED":
            unwired_ids.append(sid)
        if not r["passed"]:
            failed_briefs.append({"slice_id": sid, "status": r["status"], "failures": r["failures"][:3]})
            if r["metrics"].get("infra_timeout"):
                infra_suspects.append(sid)
        pc = r["metrics"].get("per_case")
        if isinstance(pc, dict) and "per_case" in pc and isinstance(pc["per_case"], dict):
            pc = pc["per_case"]
        if isinstance(pc, dict):
            for k, v in pc.items():
                ks = str(k)
                try:
                    if isinstance(v, (list, tuple)):
                        vals = [float(x) for x in v]
                        if vals:
                            per_case_raw_merged[ks] = vals
                            per_case_merged[ks] = sum(vals) / len(vals)
                    else:
                        fv = float(v)
                        per_case_raw_merged[ks] = [fv]
                        per_case_merged[ks] = fv
                except (TypeError, ValueError):
                    pass

    # Direction-aware worst-case sorting (supports both scalar and multi-seed list per_case!)
    worst_cases = sorted(
        per_case_merged.items(),
        key=lambda kv: kv[1],
        reverse=(direction == "minimize"),
    )[:5]

    return {
        "short_circuited": short_circuited,
        "direction": direction,
        "unwired_slices": unwired_ids,
        "infra_fault_slices": infra_suspects,
        "recommended_ledger_status": (
            "INFRA_SKIP"
            if infra_suspects and len(infra_suspects) == len(failed_briefs)
            else ("PASS" if not failed_briefs else "REJECT")
        ),
        "failed_slice_briefs": failed_briefs,
        "slowest_slices": [{"slice_id": sid, "wall_s": w} for w, sid in slowest_slices],
        "worst_or_fragile_cases": [{"case_id": k, "score": round(v, 6)} for k, v in worst_cases],
        "merged_per_case_raw": per_case_raw_merged,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="16-Slice Parallel Red-Team Verifier v1.4")
    ap.add_argument("--version", action="version", version=f"%(prog)s {SKILL_BUILD_VERSION}")
    ap.add_argument("--target", required=True, help="Candidate code directory to verify (read-only)")
    ap.add_argument("--project-root", default=".", help="Project root directory")
    ap.add_argument("--slices-config", default="", help="Declarative JSON mapping slice_id -> command/thresholds")
    ap.add_argument("--pytest-cmd", default="", help="Optional unit test command string")
    ap.add_argument("--direction", choices=("maximize", "minimize"), default="maximize")
    ap.add_argument("--glibc-ceiling", default="2.34")
    ap.add_argument(
        "--mode",
        choices=("dev", "promote"),
        default="dev",
        help="dev allows UNWIRED slices while scaffolding; promote fails any non-exempt UNWIRED slice",
    )
    ap.add_argument("--allow-unwired", default="", help="Comma-separated slice prefixes exempted in --mode=promote")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--tier", choices=("full", "smoke", "cascade"), default="full")
    ap.add_argument("--slices", default="", help="Optional comma-separated slice ID prefixes")
    ap.add_argument("--out", default="", help="Output JSON verdict path")
    args = ap.parse_args()

    target = Path(args.target).resolve()
    if not target.is_dir():
        print(f"[ERROR] --target directory not found: {target}", file=sys.stderr)
        return 2
    target_file_count, target_code_sha256 = compute_path_sha256(target, include_weights=False)

    slices_cfg: dict[str, dict[str, Any]] = {}
    if args.slices_config:
        slices_cfg = json.loads(Path(args.slices_config).read_text(encoding="utf-8"))

    registry = build_registry(slices_cfg)
    ctx: dict[str, Any] = {
        "project_root": str(Path(args.project_root).resolve()),
        "pytest_cmd": shlex.split(args.pytest_cmd) if args.pytest_cmd.strip() else [],
        "glibc_ceiling": args.glibc_ceiling,
        "mode": args.mode,
        "allow_unwired_prefixes": {s.strip() for s in args.allow_unwired.split(",") if s.strip()},
    }

    prefixes = tuple(s.strip() for s in args.slices.split(",") if s.strip())
    selected = [
        (sid, sname, sfn)
        for sid, sname, sfn in registry
        if not prefixes or sid.startswith(prefixes)
    ]
    if args.tier == "smoke":
        selected = [x for x in selected if x[0].startswith(SMOKE_SLICE_PREFIXES)]
    if not selected:
        print("[ERROR] No slices matched selection filters", file=sys.stderr)
        return 2

    t_start = time.perf_counter()
    short_circuited = False
    results_by_id: dict[str, dict[str, Any]] = {}

    if args.tier == "cascade":
        smoke_batch = [x for x in selected if x[0].startswith(SMOKE_SLICE_PREFIXES)]
        heavy_batch = [x for x in selected if not x[0].startswith(SMOKE_SLICE_PREFIXES)]
        results_by_id.update(_run_batch(smoke_batch, target, ctx, args.workers))
        if any(not r["passed"] for r in results_by_id.values()):
            short_circuited = True
        else:
            results_by_id.update(_run_batch(heavy_batch, target, ctx, args.workers))
    else:
        results_by_id.update(_run_batch(selected, target, ctx, args.workers))

    ordered_slices = {sid: results_by_id[sid] for sid, _, _ in selected if sid in results_by_id}
    failed_slices = [sid for sid, r in ordered_slices.items() if not r["passed"]]
    wired_passed = sum(1 for r in ordered_slices.values() if r["passed"] and r["wired"])
    unwired_count = sum(1 for r in ordered_slices.values() if r["status"] == "UNWIRED")
    coaching = extract_coaching_artifacts(
        ordered_slices, short_circuited=short_circuited, direction=args.direction
    )

    verdict = {
        "schema_version": "dual-swarm-16slice-v1.4",
        "build_version": SKILL_BUILD_VERSION,
        "timestamp_utc": utc_now(),
        "target": str(target),
        "target_file_count": target_file_count,
        "target_code_sha256": target_code_sha256,
        "mode": args.mode,
        "tier": args.tier,
        "direction": args.direction,
        "short_circuited": short_circuited,
        "total_wall_s": round(time.perf_counter() - t_start, 4),
        "all_passed": len(failed_slices) == 0,
        "wired_passed_count": wired_passed,
        "unwired_count": unwired_count,
        "failed_count": len(failed_slices),
        "total_slices": len(ordered_slices),
        "failed_slices": failed_slices,
        "coaching_artifacts": coaching,
        "slices": ordered_slices,
    }

    if args.out:
        out_p = Path(args.out).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(verdict, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    status_str = "PASS" if verdict["all_passed"] else "FAIL"
    print(
        f"=== SWARM-16 v1.4 [{status_str}] mode={args.mode} tier={args.tier} "
        f"wired_pass={wired_passed} unwired={unwired_count} failed={len(failed_slices)} "
        f"in {verdict['total_wall_s']:.3f}s (ledger_hint={coaching['recommended_ledger_status']}) ==="
    )
    return 0 if verdict["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
