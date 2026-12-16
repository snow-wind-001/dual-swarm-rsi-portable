#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Dual-Swarm & RSI v1.3 CLI: Watchdog, DGM Lineage, Per-Case Gate, Circuit Breaker & EvoSkill.

Zero third-party dependencies (Python 3.10+ stdlib only).

v1.3 Upgrades over v1.2:
  1. Speedup-aware marginal utility & stagnation reset (pure latency sprints at ceiling
     quality never falsely trip CIRCUIT_BREAK_STOP).
  2. Strict PASS vs HEAD/PARETO_PASS/STEPPING_STONE/REJECT state machine (blocks sub-HEAD
     candidates outside noise_leeway even if passed --status PASS; demotes old HEAD to
     FORMER_HEAD; maintains full non-dominated `pareto_front` list).
  3. Concurrency safety (`flock` + atomic `os.replace`) & heavy-dir/weight exclusions
     (`.venv`, `node_modules`, `target`, `build`, `.dual_swarm_ignore`) + immutable hardlink
     archive snapshots (prevents multi-GB disk explosion on industrial repos).
  4. Directory/glob allowlists (`src/solver/**`, `src/core/*.hpp`) & `reconfigure-lanes`
     subcommand for cross-round lane repartitioning and new helper file creation.
  5. Cross-generation staleness decay (`0.85 ** gen_age`) on EvoSkill lessons & automatic
     active-lesson injection in `select-parent`.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import datetime as dt
import fnmatch
import hashlib
import json
import math
import os
import random
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Iterator

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

SKIP_DIR_NAMES = frozenset({
    ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".venv", "venv", "env", ".env_venv", "node_modules", "target", "build",
    "dist", ".next", ".nuxt", ".tox", ".nox", ".eggs", "wheels", "Pods",
    ".gradle", ".cargo", "CMakeFiles",
})
SKIP_SUFFIXES = frozenset({".pyc", ".pyo"})
HEAVY_WEIGHT_SUFFIXES = frozenset({
    ".safetensors", ".gguf", ".ckpt", ".pt", ".pth", ".onnx", ".h5", ".bin",
})
TEXT_SUFFIXES = frozenset({
    ".py", ".sh", ".json", ".jsonl", ".md", ".txt", ".yaml", ".yml",
    ".toml", ".cpp", ".cc", ".c", ".hpp", ".h", ".rs", ".cu", ".js", ".ts", ".env",
})

SECRET_PATTERNS = (
    re.compile(r"\b" + "sk" + r"-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\b" + "AKIA" + r"[0-9A-Z]{16}\b"),
    re.compile(r"\b" + "ghp" + r"_[A-Za-z0-9]{30,}\b"),
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def workspace_lock(work_root: Path) -> Iterator[None]:
    """Exclusive cross-process lock protecting ledger, crowns, DGM archive & manifest."""
    work_root.mkdir(parents=True, exist_ok=True)
    lock_file = work_root / ".dual_swarm.lock"
    fh = lock_file.open("a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt  # type: ignore
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt  # type: ignore
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def load_ignore_patterns(root: Path) -> list[str]:
    ign = root / ".dual_swarm_ignore"
    if not ign.is_file():
        return []
    out = []
    for ln in ign.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = ln.strip()
        if s and not s.startswith("#"):
            out.append(s.lstrip("./"))
    return out


def _matches_any_glob(rel_posix: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if pat.endswith("/**"):
            prefix = pat[:-3].rstrip("/")
            if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
                return True
        elif pat.endswith("/"):
            prefix = pat.rstrip("/")
            if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
                return True
        elif fnmatch.fnmatchcase(rel_posix, pat):
            return True
    return False


def iter_clean_files(root: Path, *, include_weights: bool = False) -> list[Path]:
    root = root.resolve()
    if root.is_file():
        return [root]
    extra_ignores = load_ignore_patterns(root)
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIR_NAMES and not Path(dirpath, d).is_symlink()
        )
        for fn in sorted(filenames):
            p = Path(dirpath, fn)
            if p.is_symlink() or not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf in SKIP_SUFFIXES:
                continue
            if not include_weights and suf in HEAVY_WEIGHT_SUFFIXES:
                continue
            rel = p.relative_to(root).as_posix()
            if extra_ignores and _matches_any_glob(rel, extra_ignores):
                continue
            out.append(p)
    return out


def compute_path_sha256(target: Path, *, include_weights: bool = False) -> tuple[int, str]:
    target = target.resolve()
    h = hashlib.sha256()
    if target.is_file():
        h.update(target.read_bytes())
        return 1, h.hexdigest()
    files = iter_clean_files(target, include_weights=include_weights)
    for f in files:
        rel = f.relative_to(target).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(f.read_bytes())
        h.update(b"\0")
    return len(files), h.hexdigest()


def compute_file_digests(root: Path, *, include_weights: bool = False) -> dict[str, str]:
    root = root.resolve()
    return {
        f.relative_to(root).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in iter_clean_files(root, include_weights=include_weights)
    }


def copy_clean_tree(
    src: Path,
    dst: Path,
    *,
    include_weights: bool = False,
    hardlink_immutable: bool = False,
) -> None:
    """Copy clean tree. Use hardlink_immutable=True ONLY between read-only archive snapshots."""
    src = src.resolve()
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for f in iter_clean_files(src, include_weights=include_weights):
        rel = f.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if hardlink_immutable:
            try:
                os.link(f, target)
                continue
            except OSError:
                pass
        shutil.copy2(f, target)


# ---------------------------------------------------------------------------
# Disjoint Allowlist Pattern Engine (Exact File + Directory Prefix + Glob)
# ---------------------------------------------------------------------------


def normalize_allow_pattern(raw: str) -> str:
    s = raw.strip().replace("\\", "/").lstrip("./")
    if s.endswith("/"):
        s = s + "**"
    return s


def is_path_allowed(rel_posix: str, allow_patterns: list[str] | set[str]) -> bool:
    for pat in allow_patterns:
        if pat.endswith("/**"):
            prefix = pat[:-3].rstrip("/")
            if not prefix or rel_posix == prefix or rel_posix.startswith(prefix + "/"):
                return True
        elif "*" in pat or "?" in pat or "[" in pat:
            if fnmatch.fnmatchcase(rel_posix, pat):
                return True
        else:
            if rel_posix == pat:
                return True
    return False


def _extract_static_prefix(pat: str) -> str:
    if pat.endswith("/**"):
        return pat[:-3].rstrip("/")
    for i, ch in enumerate(pat):
        if ch in "*?[":
            slash = pat.rfind("/", 0, i)
            return pat[:slash] if slash >= 0 else ""
    return pat


def validate_disjoint_lanes(
    lanes_spec: dict[str, list[str]],
    existing_rel_files: list[str],
) -> list[str]:
    """Verify two lanes cannot claim overlapping files or nested directory prefixes."""
    overlaps: list[str] = []
    lane_names = list(lanes_spec.keys())

    # 1. Check concrete existing files in base_dir
    for rf in existing_rel_files:
        owners = [ln for ln in lane_names if is_path_allowed(rf, lanes_spec[ln])]
        if len(owners) > 1:
            overlaps.append(f"existing file '{rf}' matched by multiple lanes: {owners}")

    # 2. Check pattern-vs-pattern structural overlap (even for future new files!)
    for i in range(len(lane_names)):
        for j in range(i + 1, len(lane_names)):
            l1, l2 = lane_names[i], lane_names[j]
            for p1 in lanes_spec[l1]:
                for p2 in lanes_spec[l2]:
                    if p1 == p2:
                        overlaps.append(f"pattern '{p1}' claimed by both '{l1}' and '{l2}'")
                        continue
                    is_wild1 = p1.endswith("/**") or any(c in p1 for c in "*?[")
                    is_wild2 = p2.endswith("/**") or any(c in p2 for c in "*?[")
                    if not is_wild1 and is_path_allowed(p1, [p2]):
                        overlaps.append(f"'{l1}:{p1}' falls inside '{l2}:{p2}'")
                    elif not is_wild2 and is_path_allowed(p2, [p1]):
                        overlaps.append(f"'{l2}:{p2}' falls inside '{l1}:{p1}'")
                    elif p1.endswith("/**") and p2.endswith("/**"):
                        pref1 = _extract_static_prefix(p1)
                        pref2 = _extract_static_prefix(p2)
                        if not pref1 or not pref2 or pref1 == pref2 or pref1.startswith(pref2 + "/") or pref2.startswith(pref1 + "/"):
                            overlaps.append(f"overlapping directory trees '{l1}:{p1}' and '{l2}:{p2}'")
                    elif is_wild1 and is_wild2:
                        pref1 = _extract_static_prefix(p1)
                        pref2 = _extract_static_prefix(p2)
                        base1 = p1.rsplit("/", 1)[-1]
                        base2 = p2.rsplit("/", 1)[-1]
                        if (not pref1 or not pref2 or pref1 == pref2) and (
                            fnmatch.fnmatchcase(base1, base2) or fnmatch.fnmatchcase(base2, base1) or base1 == "*" or base2 == "*"
                        ):
                            overlaps.append(f"potentially overlapping globs '{l1}:{p1}' and '{l2}:{p2}'")
    return overlaps


def parse_lane_spec(spec: str) -> tuple[str, list[str]]:
    if "=" not in spec:
        raise ValueError(f"Invalid --lane '{spec}': expected '<lane_name>=file_or_glob1,file_or_glob2'")
    name, raw_files = spec.split("=", 1)
    name = name.strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", name) or name == "fused":
        raise ValueError(f"Invalid lane name '{name}' (use alphanumeric/-/_ and not 'fused')")
    patterns = [normalize_allow_pattern(f) for f in raw_files.split(",") if f.strip()]
    if not patterns:
        raise ValueError(f"Lane '{name}' must declare at least one allowlisted file or glob")
    return name, sorted(set(patterns))


def sha256_json_line(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Objective & Pareto Math Helpers
# ---------------------------------------------------------------------------


def load_per_case_map(path_str: str | None) -> dict[str, float] | None:
    if not path_str:
        return None
    raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "per_case" in raw and isinstance(raw["per_case"], dict):
        raw = raw["per_case"]
    if not isinstance(raw, dict):
        raise ValueError(f"Per-case file must be a JSON object mapping case_id -> float: {path_str}")
    return {str(k): float(v) for k, v in raw.items()}


def compare_per_case_vectors(
    baseline: dict[str, float],
    candidate: dict[str, float],
    *,
    direction: str = "maximize",
    tol: float = 1e-6,
) -> dict[str, Any]:
    missing = sorted(set(baseline.keys()) - set(candidate.keys()))
    regressed: list[dict[str, Any]] = []
    improved: list[dict[str, Any]] = []
    deltas: list[tuple[str, float, float]] = []

    for cid in sorted(set(baseline.keys()) & set(candidate.keys())):
        b_val = baseline[cid]
        c_val = candidate[cid]
        signed_gain = (c_val - b_val) if direction == "maximize" else (b_val - c_val)
        # Worst absolute score first on tie: low c_val for maximize, high c_val for minimize
        worst_tie_key = c_val if direction == "maximize" else -c_val
        deltas.append((cid, signed_gain, worst_tie_key))
        if signed_gain < -abs(tol):
            regressed.append({"case_id": cid, "baseline": b_val, "candidate": c_val, "gain": round(signed_gain, 8)})
        elif signed_gain > abs(tol):
            improved.append({"case_id": cid, "baseline": b_val, "candidate": c_val, "gain": round(signed_gain, 8)})

    sorted_by_gain = sorted(deltas, key=lambda x: (x[1], x[2]))
    fragile = [cid for cid, _, _ in sorted_by_gain[: max(1, min(5, len(sorted_by_gain)))]]

    return {
        "passed": len(missing) == 0 and len(regressed) == 0,
        "shared_cases": len(deltas),
        "missing_cases": missing,
        "improved_count": len(improved),
        "regressed_count": len(regressed),
        "regressed_cases": regressed,
        "improved_cases": improved[:10],
        "fragile_cases_for_drs": fragile,
    }


def _is_better_quality(cand_q: float, ref_q: float, direction: str) -> bool:
    return cand_q > ref_q if direction == "maximize" else cand_q < ref_q


def _signed_quality_gain(cand_q: float, ref_q: float, direction: str) -> float:
    return (cand_q - ref_q) if direction == "maximize" else (ref_q - cand_q)


def _within_dgm_leeway(cand_q: float, head_q: float, leeway: float, direction: str) -> bool:
    span = max(abs(head_q), 1.0) * abs(leeway)
    if direction == "maximize":
        return cand_q >= head_q - span
    return cand_q <= head_q + span


def _dominates(a: dict[str, Any], b: dict[str, Any], direction: str) -> bool:
    """True iff point `a` Pareto-dominates `b` on (quality, speed_s)."""
    qa, qb = float(a["quality"]), float(b["quality"])
    sa, sb = float(a["speed_s"]), float(b["speed_s"])
    q_ge = (qa >= qb) if direction == "maximize" else (qa <= qb)
    q_gt = (qa > qb) if direction == "maximize" else (qa < qb)
    s_le = sa <= sb
    s_lt = sa < sb
    return q_ge and s_le and (q_gt or s_lt)


def update_pareto_front(
    front: list[dict[str, Any]],
    candidate_pt: dict[str, Any],
    direction: str,
    max_points: int = 32,
) -> tuple[list[dict[str, Any]], bool]:
    """Insert candidate_pt if non-dominated; prune dominated points; cap size."""
    filtered = [p for p in front if p.get("candidate") != candidate_pt["candidate"]]
    if any(_dominates(p, candidate_pt, direction) for p in filtered):
        return front, False
    survivors = [p for p in filtered if not _dominates(candidate_pt, p, direction)]
    survivors.append(candidate_pt)
    survivors.sort(
        key=lambda p: (-float(p["quality"]) if direction == "maximize" else float(p["quality"]), float(p["speed_s"]))
    )
    return survivors[:max_points], True


def compute_active_lessons(work_root: Path, current_gen: int, decay_base: float = 0.85) -> list[dict[str, Any]]:
    lessons_path = work_root / "evoskill_lessons.json"
    if not lessons_path.is_file():
        return []
    data = json.loads(lessons_path.read_text(encoding="utf-8"))
    out = []
    for item in data.get("lessons", []):
        v_gen = int(item.get("verified_at_gen", 0))
        age = max(0, current_gen - v_gen)
        eff = round(float(item["holdout_gain"]) * (decay_base ** age), 6)
        enriched = dict(item)
        enriched["gen_age"] = age
        enriched["effective_gain"] = eff
        out.append(enriched)
    out.sort(key=lambda x: (x["effective_gain"], x["updated_utc"]), reverse=True)
    return out


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------


def cmd_init(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    base_dir = Path(args.base_dir).resolve()
    if not base_dir.is_dir():
        print(f"[ERROR] --base-dir does not exist or is not a directory: {base_dir}", file=sys.stderr)
        return 2

    inc_w = bool(args.include_weights)
    base_file_digests = compute_file_digests(base_dir, include_weights=inc_w)

    lanes_spec: dict[str, list[str]] = {}
    for raw in args.lane:
        lname, lfiles = parse_lane_spec(raw)
        if lname in lanes_spec:
            print(f"[ERROR] Duplicate lane name: {lname}", file=sys.stderr)
            return 2
        lanes_spec[lname] = lfiles

    overlaps = validate_disjoint_lanes(lanes_spec, sorted(base_file_digests.keys()))
    if overlaps:
        print("[ERROR] Disjoint allowlist violation! Overlapping lanes:", file=sys.stderr)
        for item in overlaps:
            print(f"  - {item}", file=sys.stderr)
        return 2

    locked_assets: dict[str, dict[str, Any]] = {}
    for raw_lock in args.lock or []:
        lp = Path(raw_lock).resolve()
        if not lp.exists():
            print(f"[ERROR] Locked asset path not found: {lp}", file=sys.stderr)
            return 2
        cnt, digest = compute_path_sha256(lp, include_weights=True)
        locked_assets[str(lp)] = {
            "kind": "dir" if lp.is_dir() else "file",
            "file_count": cnt,
            "sha256": digest,
        }

    base_cnt, base_sha = compute_path_sha256(base_dir, include_weights=inc_w)
    base_per_case = load_per_case_map(args.baseline_per_case_json)

    with workspace_lock(work_root):
        (work_root / "verdicts").mkdir(parents=True, exist_ok=True)
        lanes_dir = work_root / "lanes"
        archive_dir = work_root / "archive"

        # Immutable root archive snapshot
        base_snap = archive_dir / args.base_tag / "code"
        copy_clean_tree(base_dir, base_snap, include_weights=inc_w, hardlink_immutable=False)

        # Writable exploration & fused lanes (never hardlinked to archive!)
        lane_entries: dict[str, dict[str, Any]] = {}
        for lname, lfiles in lanes_spec.items():
            dst = lanes_dir / lname / "code"
            copy_clean_tree(base_snap, dst, include_weights=inc_w, hardlink_immutable=False)
            lane_entries[lname] = {
                "code_dir": str(dst),
                "allowlist": lfiles,
            }

        fused_dst = lanes_dir / "fused" / "code"
        copy_clean_tree(base_snap, fused_dst, include_weights=inc_w, hardlink_immutable=False)

        manifest = {
            "schema_version": "dual-swarm-manifest-v1.3",
            "created_utc": utc_now(),
            "direction": args.direction,
            "include_weights": inc_w,
            "base_tag": args.base_tag,
            "base_source": str(base_dir),
            "base_file_count": base_cnt,
            "base_fingerprint_sha256": base_sha,
            "base_file_digests": base_file_digests,
            "active_parent_node": args.base_tag,
            "active_parent_dir": str(base_snap),
            "active_parent_file_digests": base_file_digests,
            "fused_code_dir": str(fused_dst),
            "lanes": lane_entries,
            "locked_assets": locked_assets,
            "policy": (
                "Exploration workers edit ONLY allowlisted files/globs inside their own lane "
                "relative to active_parent_node; base_source and locked_assets are read-only."
            ),
        }
        manifest_path = work_root / "MANIFEST.json"
        atomic_write_json(manifest_path, manifest)

        ledger_path = work_root / "rsi_ledger.jsonl"
        if not ledger_path.exists():
            genesis = {
                "seq": 0,
                "timestamp_utc": utc_now(),
                "candidate": args.base_tag,
                "parent_node": None,
                "status": "GENESIS",
                "quality": args.base_quality,
                "speed_s": args.base_speed_s,
                "axes": [],
                "reason": "Initialized Dual-Swarm Ratchet v1.3 workspace",
                "prev_hash": "0" * 64,
            }
            genesis["entry_hash"] = sha256_json_line(genesis)
            atomic_write_text(ledger_path, json.dumps(genesis, ensure_ascii=False) + "\n")

        crowns_path = work_root / "pareto_crowns.json"
        if not crowns_path.exists():
            init_crown = (
                {
                    "candidate": args.base_tag,
                    "quality": args.base_quality,
                    "speed_s": args.base_speed_s,
                    "timestamp_utc": utc_now(),
                }
                if args.base_quality is not None and args.base_speed_s is not None
                else None
            )
            crowns = {
                "schema_version": "dual-swarm-crowns-v1.3",
                "updated_utc": utc_now(),
                "direction": args.direction,
                "quarantine_streak_threshold": 3,
                "utility_decay": 0.90,
                "min_utility_threshold": 1e-5,
                "max_stagnant_rounds": 4,
                "evaluated_rounds": 0,
                "infra_skip_count": 0,
                "stagnant_rounds": 0,
                "ema_marginal_utility": None,
                "recommended_phase": "BRS_BROAD",
                "fragile_cases_for_drs": [],
                "max_quality_crown": init_crown,
                "max_speed_crown": init_crown,
                "pareto_front": [init_crown] if init_crown else [],
                "axis_failure_streaks": {},
                "quarantined_axes": [],
                "negative_memory": [],
            }
            atomic_write_json(crowns_path, crowns)

        dgm_path = work_root / "dgm_archive.json"
        if not dgm_path.exists():
            dgm = {
                "schema_version": "dgm-lineage-v1.3",
                "updated_utc": utc_now(),
                "direction": args.direction,
                "noise_leeway": args.noise_leeway,
                "head_id": args.base_tag,
                "head_generation": 0,
                "nodes": {
                    args.base_tag: {
                        "node_id": args.base_tag,
                        "parent_id": None,
                        "role": "HEAD",
                        "generation": 0,
                        "quality": args.base_quality,
                        "speed_s": args.base_speed_s,
                        "children_count": 0,
                        "snapshot_dir": str(base_snap),
                        "per_case": base_per_case,
                        "created_utc": utc_now(),
                    }
                },
            }
            atomic_write_json(dgm_path, dgm)

        lessons_path = work_root / "evoskill_lessons.json"
        if not lessons_path.exists():
            atomic_write_json(lessons_path, {"max_lessons": 15, "staleness_decay": 0.85, "lessons": []})

    print(
        f"=== DUAL-SWARM v1.3 INIT [OK] manifest={manifest_path} "
        f"lanes={list(lane_entries.keys())} base_files={base_cnt} locked={len(locked_assets)} ==="
    )
    return 0


def run_watchdog_check(manifest_path: Path, allow_promoted: bool = False) -> tuple[bool, dict[str, Any]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inc_w = bool(manifest.get("include_weights", False))
    violations: list[str] = []

    base_dir = Path(manifest["base_source"])
    if not base_dir.is_dir():
        violations.append(f"base_source missing: {base_dir}")
    else:
        _, actual_base_sha = compute_path_sha256(base_dir, include_weights=inc_w)
        if not allow_promoted and actual_base_sha != manifest["base_fingerprint_sha256"]:
            violations.append(
                f"base_source modified without --allow-promoted: "
                f"{actual_base_sha[:16]} != {manifest['base_fingerprint_sha256'][:16]}"
            )

    for raw_path, spec in manifest.get("locked_assets", {}).items():
        lp = Path(raw_path)
        if not lp.exists():
            violations.append(f"locked asset missing: {lp}")
            continue
        cnt, digest = compute_path_sha256(lp, include_weights=True)
        if cnt != spec["file_count"] or digest != spec["sha256"]:
            violations.append(f"locked asset modified (SHA-256 mismatch): {lp}")

    ref_digests: dict[str, str] = manifest.get(
        "active_parent_file_digests", manifest.get("base_file_digests", {})
    )
    lane_reports: dict[str, Any] = {}
    for lname, lspec in manifest.get("lanes", {}).items():
        ldir = Path(lspec["code_dir"])
        allow_patterns = list(lspec["allowlist"])
        if not ldir.is_dir():
            violations.append(f"lane directory missing: {ldir}")
            continue
        ldir_res = ldir.resolve()
        for p in ldir.rglob("*"):
            if p.is_symlink():
                target = p.resolve()
                if not str(target).startswith(str(ldir_res)):
                    violations.append(f"lane '{lname}' contains escaping symlink: {p} -> {target}")

        cur_digests = compute_file_digests(ldir_res, include_weights=inc_w)
        unauthorized_edits: list[str] = []
        modified_allowed: list[str] = []
        deleted_allowed: list[str] = []
        for rel in sorted(set(ref_digests.keys()) | set(cur_digests.keys())):
            if ref_digests.get(rel) != cur_digests.get(rel):
                if is_path_allowed(rel, allow_patterns):
                    if rel in cur_digests:
                        modified_allowed.append(rel)
                    else:
                        deleted_allowed.append(rel)
                else:
                    unauthorized_edits.append(rel)
        if unauthorized_edits:
            violations.append(
                f"lane '{lname}' modified/added/deleted non-allowlisted files: {unauthorized_edits}"
            )
        lane_reports[lname] = {
            "modified_allowlisted": modified_allowed,
            "deleted_allowlisted": deleted_allowed,
            "unauthorized": unauthorized_edits,
        }

    scanned_files = 0
    secret_hits: list[str] = []
    for sr in (manifest_path.parent, base_dir):
        if not sr.exists():
            continue
        for f in iter_clean_files(sr, include_weights=False):
            if f.suffix.lower() in TEXT_SUFFIXES or f.name == "Dockerfile":
                scanned_files += 1
                txt = f.read_text(encoding="utf-8", errors="ignore")
                if any(pat.search(txt) for pat in SECRET_PATTERNS):
                    secret_hits.append(str(f))
    if secret_hits:
        violations.append(f"potential hardcoded secret token detected in: {secret_hits}")

    report = {
        "passed": len(violations) == 0,
        "active_parent_node": manifest.get("active_parent_node", manifest.get("base_tag")),
        "scanned_files": scanned_files,
        "lanes": lane_reports,
        "violations": violations,
    }
    return report["passed"], report


def cmd_watchdog(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    ok, report = run_watchdog_check(manifest_path, allow_promoted=args.allow_promoted)
    if ok:
        print(
            f"=== WATCHDOG [PASS] parent={report['active_parent_node']} "
            f"lanes={len(report['lanes'])} scanned={report['scanned_files']} violations=0 ==="
        )
        return 0
    print("=== WATCHDOG [FAIL] ===", file=sys.stderr)
    for v in report["violations"]:
        print(f"  - {v}", file=sys.stderr)
    return 2


def cmd_fuse(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    work_root = manifest_path.parent
    with workspace_lock(work_root):
        ok, report = run_watchdog_check(manifest_path, allow_promoted=args.allow_promoted)
        if not ok:
            print("[ERROR] Watchdog failed before fusion; aborting fuse:", file=sys.stderr)
            for v in report["violations"]:
                print(f"  - {v}", file=sys.stderr)
            return 2

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        inc_w = bool(manifest.get("include_weights", False))
        parent_dir = Path(manifest.get("active_parent_dir", manifest["base_source"]))
        lanes_cfg: dict[str, Any] = manifest["lanes"]
        selected = (
            [x.strip() for x in args.lanes.split(",") if x.strip()]
            if args.lanes
            else list(lanes_cfg.keys())
        )
        for lname in selected:
            if lname not in lanes_cfg:
                print(f"[ERROR] Unknown lane '{lname}' (known: {list(lanes_cfg.keys())})", file=sys.stderr)
                return 2

        out_dir = work_root / "lanes" / args.out_lane / "code"
        copy_clean_tree(parent_dir, out_dir, include_weights=inc_w, hardlink_immutable=False)

        fused_files: list[str] = []
        for lname in selected:
            src_lane_dir = Path(lanes_cfg[lname]["code_dir"])
            for rel in report["lanes"][lname]["modified_allowlisted"]:
                src_f = src_lane_dir / rel
                dst_f = out_dir / rel
                dst_f.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_f, dst_f)
                fused_files.append(f"{lname}:{rel}")
            for rel in report["lanes"][lname]["deleted_allowlisted"]:
                dst_f = out_dir / rel
                if dst_f.exists():
                    dst_f.unlink()
                fused_files.append(f"{lname}:DELETED:{rel}")

    print(
        f"=== FUSE v1.3 [OK] parent={manifest.get('active_parent_node')} out={out_dir} "
        f"lanes={selected} changed_files={len(fused_files)} ({fused_files}) ==="
    )
    return 0


def cmd_reconfigure_lanes(args: argparse.Namespace) -> int:
    """Repartition lane allowlists between rounds without losing DGM/ledger history."""
    manifest_path = Path(args.manifest).resolve()
    work_root = manifest_path.parent
    with workspace_lock(work_root):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        inc_w = bool(manifest.get("include_weights", False))
        parent_dir = Path(manifest.get("active_parent_dir", manifest["base_source"]))
        parent_digests = compute_file_digests(parent_dir, include_weights=inc_w)

        lanes_spec: dict[str, list[str]] = {}
        for raw in args.lane:
            lname, lfiles = parse_lane_spec(raw)
            if lname in lanes_spec:
                print(f"[ERROR] Duplicate lane name: {lname}", file=sys.stderr)
                return 2
            lanes_spec[lname] = lfiles

        overlaps = validate_disjoint_lanes(lanes_spec, sorted(parent_digests.keys()))
        if overlaps:
            print("[ERROR] Disjoint allowlist violation in reconfigure-lanes:", file=sys.stderr)
            for item in overlaps:
                print(f"  - {item}", file=sys.stderr)
            return 2

        lanes_dir = work_root / "lanes"
        for old_name, old_spec in manifest.get("lanes", {}).items():
            if old_name not in lanes_spec:
                old_root = Path(old_spec["code_dir"]).parent
                if old_root.is_dir():
                    shutil.rmtree(old_root)

        new_entries: dict[str, dict[str, Any]] = {}
        for lname, lfiles in lanes_spec.items():
            dst = lanes_dir / lname / "code"
            copy_clean_tree(parent_dir, dst, include_weights=inc_w, hardlink_immutable=False)
            new_entries[lname] = {"code_dir": str(dst), "allowlist": lfiles}

        copy_clean_tree(parent_dir, Path(manifest["fused_code_dir"]), include_weights=inc_w, hardlink_immutable=False)
        manifest["lanes"] = new_entries
        manifest["active_parent_file_digests"] = parent_digests
        atomic_write_json(manifest_path, manifest)

    print(f"=== RECONFIGURE-LANES [OK] parent={manifest['active_parent_node']} lanes={list(lanes_spec.keys())} ===")
    return 0


def cmd_gate_replay(args: argparse.Namespace) -> int:
    base_map = load_per_case_map(args.baseline_per_case_json)
    cand_map = load_per_case_map(args.per_case_json)
    assert base_map is not None and cand_map is not None
    verdict = compare_per_case_vectors(base_map, cand_map, direction=args.direction, tol=args.case_tol)
    if args.out:
        atomic_write_json(Path(args.out), verdict)
    tag = "PASS" if verdict["passed"] else "FAIL"
    print(
        f"=== GATE-REPLAY [{tag}] shared={verdict['shared_cases']} "
        f"improved={verdict['improved_count']} regressed={verdict['regressed_count']} "
        f"fragile_drs={verdict['fragile_cases_for_drs']} ==="
    )
    return 0 if verdict["passed"] else 1


def _verify_and_read_ledger(ledger_path: Path) -> tuple[int, str]:
    lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    prev_hash = "0" * 64
    for idx, ln in enumerate(lines):
        obj = json.loads(ln)
        if obj.get("prev_hash") != prev_hash:
            raise RuntimeError(f"Ledger hash-chain broken at seq={idx}!")
        saved_hash = obj.pop("entry_hash", "")
        calc_hash = sha256_json_line(obj)
        if saved_hash != calc_hash:
            raise RuntimeError(f"Ledger tamper detected at seq={idx}!")
        prev_hash = saved_hash
    return len(lines), prev_hash


def cmd_ledger_record(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    ledger_path = work_root / "rsi_ledger.jsonl"
    crowns_path = work_root / "pareto_crowns.json"
    dgm_path = work_root / "dgm_archive.json"
    manifest_path = work_root / "MANIFEST.json"

    with workspace_lock(work_root):
        for req in (ledger_path, crowns_path, dgm_path, manifest_path):
            if not req.is_file():
                print(f"[ERROR] Required state file missing: {req} (run 'init' first)", file=sys.stderr)
                return 2

        try:
            seq, prev_hash = _verify_and_read_ledger(ledger_path)
        except RuntimeError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        inc_w = bool(manifest.get("include_weights", False))
        crowns = json.loads(crowns_path.read_text(encoding="utf-8"))
        dgm = json.loads(dgm_path.read_text(encoding="utf-8"))
        direction = crowns.get("direction", "maximize")
        parent_id = args.parent_node or manifest.get("active_parent_node", dgm["head_id"])
        old_head_id = dgm["head_id"]
        head_node = dgm["nodes"][old_head_id]
        head_q = head_node.get("quality")
        head_s = head_node.get("speed_s")
        leeway = float(dgm.get("noise_leeway", 0.005))

        axes = [a.strip() for a in (args.axes or "").split(",") if a.strip()]
        requested_status = args.status
        effective_status = requested_status
        reason_notes = [args.reason]
        per_case_verdict: dict[str, Any] | None = None
        cand_per_case = load_per_case_map(args.per_case_json)
        ref_per_case = load_per_case_map(args.baseline_per_case_json) or head_node.get("per_case")

        beats_head = False
        is_pareto_gain = False

        # 1. RSIAgent INFRA_SKIP (`evaluated=False`): audit-only, zero streak penalty!
        if requested_status == "INFRA_SKIP":
            crowns["infra_skip_count"] = int(crowns.get("infra_skip_count", 0)) + 1
        else:
            if parent_id in dgm["nodes"]:
                dgm["nodes"][parent_id]["children_count"] = int(dgm["nodes"][parent_id].get("children_count", 0)) + 1

            # 2. Open-Dream-RSI Per-Case Non-Regression Vector Gate
            per_case_ok = True
            if cand_per_case is not None and ref_per_case is not None:
                per_case_verdict = compare_per_case_vectors(
                    ref_per_case, cand_per_case, direction=direction, tol=args.case_tol
                )
                crowns["fragile_cases_for_drs"] = per_case_verdict["fragile_cases_for_drs"]
                per_case_ok = per_case_verdict["passed"]
                if not per_case_ok and effective_status == "PASS":
                    reg_ids = [r["case_id"] for r in per_case_verdict["regressed_cases"][:5]]
                    if (
                        args.allow_stepping_stone
                        and head_q is not None
                        and _within_dgm_leeway(args.quality, float(head_q), leeway, direction)
                    ):
                        effective_status = "STEPPING_STONE"
                        reason_notes.append(
                            f"Downgraded PASS->STEPPING_STONE due to per-case regression on {reg_ids} within leeway"
                        )
                    else:
                        effective_status = "REJECT"
                        reason_notes.append(f"Auto-REJECT by Open-Dream-RSI per-case gate: regressed {reg_ids}")

            # 3. Strict PASS / PARETO_PASS / STEPPING_STONE / REJECT classification (Fixes Bug #2!)
            if effective_status == "PASS":
                beats_head = (
                    per_case_ok
                    and (
                        head_q is None
                        or _is_better_quality(args.quality, float(head_q), direction)
                        or (
                            abs(args.quality - float(head_q)) <= 1e-12
                            and (head_s is None or args.speed_s < float(head_s))
                        )
                    )
                )
                if not beats_head:
                    # Check if it qualifies as a genuine faster non-dominated Pareto point within floor/leeway
                    meets_floor = (
                        args.quality_floor is not None
                        and (
                            args.quality >= args.quality_floor
                            if direction == "maximize"
                            else args.quality <= args.quality_floor
                        )
                    ) or (head_q is not None and _within_dgm_leeway(args.quality, float(head_q), leeway, direction))
                    faster_than_head = head_s is not None and args.speed_s < float(head_s)
                    if per_case_ok and meets_floor and faster_than_head:
                        effective_status = "PARETO_PASS"
                        is_pareto_gain = True
                        reason_notes.append("Classified as PARETO_PASS (faster speed trade-off within quality floor/leeway)")
                    elif (
                        args.allow_stepping_stone
                        and head_q is not None
                        and _within_dgm_leeway(args.quality, float(head_q), leeway, direction)
                    ):
                        effective_status = "STEPPING_STONE"
                        reason_notes.append("Downgraded PASS->STEPPING_STONE (did not beat HEAD; within DGM noise_leeway)")
                    else:
                        effective_status = "REJECT"
                        reason_notes.append(
                            f"Auto-REJECT: quality={args.quality}, speed={args.speed_s}s did not beat HEAD "
                            f"(quality={head_q}, speed={head_s}s) and outside stepping-stone policy"
                        )

            elif effective_status == "STEPPING_STONE" and head_q is not None:
                if not _within_dgm_leeway(args.quality, float(head_q), leeway, direction):
                    effective_status = "REJECT"
                    reason_notes.append(
                        f"STEPPING_STONE rejected: quality={args.quality} outside DGM leeway ({leeway}) of head={head_q}"
                    )

        final_reason = " | ".join(reason_notes)
        entry: dict[str, Any] = {
            "seq": seq,
            "timestamp_utc": utc_now(),
            "candidate": args.candidate,
            "parent_node": parent_id,
            "requested_status": requested_status,
            "status": effective_status,
            "quality": args.quality,
            "speed_s": args.speed_s,
            "axes": axes,
            "per_case_regressed": per_case_verdict["regressed_count"] if per_case_verdict else 0,
            "reason": final_reason,
            "prev_hash": prev_hash,
        }
        entry["entry_hash"] = sha256_json_line(entry)
        with ledger_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

        # 4. Update DGM Lineage Archive (using space-saving hardlinks among immutable archive snapshots!)
        streaks: dict[str, int] = crowns.get("axis_failure_streaks", {})
        thresh = int(crowns.get("quarantine_streak_threshold", 3))
        advanced_head = False

        if effective_status in ("PASS", "PARETO_PASS", "STEPPING_STONE"):
            snap_src = Path(args.snapshot_dir).resolve() if args.snapshot_dir else Path(manifest["fused_code_dir"])
            snap_dst = work_root / "archive" / args.candidate / "code"
            if snap_src.is_dir():
                # Hardlink unchanged files from immutable parent archive snapshot to save 99% disk!
                parent_snap = Path(dgm["nodes"].get(parent_id, {}).get("snapshot_dir", ""))
                copy_clean_tree(snap_src, snap_dst, include_weights=inc_w, hardlink_immutable=False)
                if parent_snap.is_dir():
                    for f in iter_clean_files(snap_dst, include_weights=inc_w):
                        rel = f.relative_to(snap_dst)
                        pf = parent_snap / rel
                        if pf.is_file() and f.stat().st_size == pf.stat().st_size:
                            if hashlib.sha256(f.read_bytes()).digest() == hashlib.sha256(pf.read_bytes()).digest():
                                tmp_lnk = f.with_name(f".{f.name}.lnk.{os.getpid()}")
                                try:
                                    os.link(pf, tmp_lnk)
                                    os.replace(tmp_lnk, f)
                                except OSError:
                                    if tmp_lnk.exists():
                                        tmp_lnk.unlink()

            if beats_head:
                if old_head_id in dgm["nodes"] and old_head_id != args.candidate:
                    dgm["nodes"][old_head_id]["role"] = "FORMER_HEAD"
                dgm["head_generation"] = int(dgm.get("head_generation", 0)) + 1
                node_role = "HEAD"
                dgm["head_id"] = args.candidate
                advanced_head = True
            elif effective_status == "PARETO_PASS":
                node_role = "PARETO_FRONT"
            else:
                node_role = "STEPPING_STONE"

            dgm["nodes"][args.candidate] = {
                "node_id": args.candidate,
                "parent_id": parent_id,
                "role": node_role,
                "generation": int(dgm.get("head_generation", 0)),
                "quality": args.quality,
                "speed_s": args.speed_s,
                "children_count": 0,
                "snapshot_dir": str(snap_dst),
                "per_case": cand_per_case if cand_per_case is not None else ref_per_case,
                "created_utc": entry["timestamp_utc"],
            }

        # 5. Update Streaks, Dual-Crowns & Full Non-Dominated Pareto Front
        if effective_status in ("PASS", "PARETO_PASS"):
            for ax in axes:
                streaks[ax] = 0
            rec = {
                "candidate": args.candidate,
                "quality": args.quality,
                "speed_s": args.speed_s,
                "timestamp_utc": entry["timestamp_utc"],
            }
            front, inserted_pf = update_pareto_front(crowns.get("pareto_front", []), rec, direction)
            crowns["pareto_front"] = front
            is_pareto_gain = is_pareto_gain or inserted_pf

            if effective_status == "PASS":
                mq = crowns.get("max_quality_crown")
                if mq is None or _is_better_quality(args.quality, mq["quality"], direction) or (
                    abs(args.quality - float(mq["quality"])) <= 1e-12 and args.speed_s < mq["speed_s"]
                ):
                    crowns["max_quality_crown"] = rec

            meets_floor = (
                args.quality_floor is None
                or (args.quality >= args.quality_floor if direction == "maximize" else args.quality <= args.quality_floor)
            )
            ms = crowns.get("max_speed_crown")
            if meets_floor and (
                ms is None
                or args.speed_s < ms["speed_s"]
                or (abs(args.speed_s - float(ms["speed_s"])) <= 1e-12 and _is_better_quality(args.quality, ms["quality"], direction))
            ):
                crowns["max_speed_crown"] = rec

        elif effective_status == "REJECT":
            for ax in axes:
                streaks[ax] = streaks.get(ax, 0) + 1
            neg = crowns.get("negative_memory", [])
            msg = f"[{args.candidate}] axes={axes}: {final_reason}"
            if msg not in neg:
                neg.append(msg)
            crowns["negative_memory"] = neg[-25:]

        # 6. Speedup-Aware Marginal Utility & Phase Circuit Breaker (Fixes Bug #1!)
        if effective_status != "INFRA_SKIP":
            crowns["evaluated_rounds"] = int(crowns.get("evaluated_rounds", 0)) + 1
            raw_q_gain = (
                max(0.0, _signed_quality_gain(args.quality, float(head_q), direction))
                if head_q is not None and effective_status == "PASS"
                else 0.0
            )
            rel_q_gain = raw_q_gain / max(abs(float(head_q)), 1.0) if head_q is not None else (1.0 if advanced_head else 0.0)
            rel_s_gain = (
                max(0.0, (float(head_s) - args.speed_s) / max(float(head_s), 1e-6))
                if head_s is not None and effective_status in ("PASS", "PARETO_PASS")
                else 0.0
            )
            progress_signal = raw_q_gain if raw_q_gain > 1e-9 else (rel_q_gain + 0.5 * rel_s_gain)
            cost = max(float(args.cost if args.cost is not None else max(args.speed_s, 0.1)), 1e-3)
            inst_util = progress_signal / cost
            decay = float(crowns.get("utility_decay", 0.90))
            prev_ema = crowns.get("ema_marginal_utility")
            crowns["ema_marginal_utility"] = round(
                inst_util if prev_ema is None else (decay * float(prev_ema) + (1.0 - decay) * inst_util),
                8,
            )

            made_real_progress = (advanced_head and (raw_q_gain > 1e-9 or rel_s_gain > 1e-6 or head_q is None)) or (
                effective_status == "PARETO_PASS" and rel_s_gain > 1e-4
            )
            if made_real_progress:
                crowns["stagnant_rounds"] = 0
            else:
                crowns["stagnant_rounds"] = int(crowns.get("stagnant_rounds", 0)) + 1

            max_stag = int(crowns.get("max_stagnant_rounds", 4))
            min_util = float(crowns.get("min_utility_threshold", 1e-5))
            if crowns["stagnant_rounds"] >= max_stag or (
                crowns["evaluated_rounds"] >= 3
                and crowns["ema_marginal_utility"] is not None
                and crowns["ema_marginal_utility"] < min_util
                and crowns["stagnant_rounds"] >= 2
            ):
                crowns["recommended_phase"] = "CIRCUIT_BREAK_STOP"
            elif crowns["evaluated_rounds"] >= 1 and crowns.get("fragile_cases_for_drs"):
                crowns["recommended_phase"] = "DRS_DEEP"
            else:
                crowns["recommended_phase"] = "BRS_BROAD"

        crowns["axis_failure_streaks"] = streaks
        crowns["quarantined_axes"] = sorted(ax for ax, st in streaks.items() if st >= thresh)
        crowns["updated_utc"] = utc_now()
        atomic_write_json(crowns_path, crowns)

        dgm["updated_utc"] = utc_now()
        atomic_write_json(dgm_path, dgm)

    print(
        f"=== LEDGER v1.3 [OK] seq={entry['seq']} status={effective_status} head={dgm['head_id']} "
        f"(gen={dgm['head_generation']}) phase={crowns['recommended_phase']} "
        f"stagnant={crowns['stagnant_rounds']} quarantined={crowns['quarantined_axes']} ==="
    )
    return 0


def cmd_select_parent(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    dgm = json.loads((work_root / "dgm_archive.json").read_text(encoding="utf-8"))
    crowns_p = work_root / "pareto_crowns.json"
    crowns = json.loads(crowns_p.read_text(encoding="utf-8")) if crowns_p.is_file() else {}
    direction = dgm.get("direction", "maximize")
    cur_gen = int(dgm.get("head_generation", 0))
    nodes = list(dgm["nodes"].values())
    if not nodes:
        print("[ERROR] dgm_archive.json contains no nodes", file=sys.stderr)
        return 2

    scored_vals = [float(n["quality"]) for n in nodes if n.get("quality") is not None]
    if scored_vals:
        q_min, q_max = min(scored_vals), max(scored_vals)
        q_mid = 0.5 * (q_min + q_max)
        q_span = max(q_max - q_min, 1e-6)
    else:
        q_mid, q_span = 0.0, 1.0

    weights: list[float] = []
    for n in nodes:
        if args.method == "best":
            q = float(n["quality"]) if n.get("quality") is not None else 0.0
            norm = (q - q_mid) / q_span if direction == "maximize" else (q_mid - q) / q_span
            w = math.exp(5.0 * max(-5.0, min(5.0, norm)))
        else:
            if n.get("quality") is None:
                s_term = 0.5
            else:
                q = float(n["quality"])
                norm = (q - q_mid) / q_span if direction == "maximize" else (q_mid - q) / q_span
                s_term = 1.0 / (1.0 + math.exp(-10.0 * max(-5.0, min(5.0, norm))))
            c_term = 1.0 / (1.0 + int(n.get("children_count", 0)))
            w = s_term * c_term
        weights.append(w)

    total_w = sum(weights) or 1.0
    probs = [w / total_w for w in weights]
    rng = random.Random(args.seed)
    chosen = rng.choices([n["node_id"] for n in nodes], weights=probs, k=args.k)

    table = [
        {
            "node_id": n["node_id"],
            "role": n["role"],
            "quality": n["quality"],
            "speed_s": n.get("speed_s"),
            "children_count": n.get("children_count", 0),
            "prob": round(p, 4),
        }
        for n, p in zip(nodes, probs)
    ]
    active_lessons = compute_active_lessons(work_root, cur_gen)[:5]
    out = {
        "head_id": dgm["head_id"],
        "head_generation": cur_gen,
        "recommended_phase": crowns.get("recommended_phase", "BRS_BROAD"),
        "quarantined_axes": crowns.get("quarantined_axes", []),
        "selected_parents": chosen,
        "candidates": table,
        "top_active_evoskill_lessons": [
            {"id": x["id"], "effective_gain": x["effective_gain"], "rule": x["rule"]}
            for x in active_lessons
        ],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_checkout_parent(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    work_root = manifest_path.parent
    with workspace_lock(work_root):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        inc_w = bool(manifest.get("include_weights", False))
        dgm = json.loads((work_root / "dgm_archive.json").read_text(encoding="utf-8"))

        if args.node not in dgm["nodes"]:
            print(f"[ERROR] Node '{args.node}' not in dgm_archive.json (known: {list(dgm['nodes'].keys())})", file=sys.stderr)
            return 2

        snap_dir = Path(dgm["nodes"][args.node]["snapshot_dir"])
        if not snap_dir.is_dir():
            print(f"[ERROR] Snapshot directory missing for node '{args.node}': {snap_dir}", file=sys.stderr)
            return 2

        # Always copy with hardlink_immutable=False into writable lanes so edits never mutate archive!
        for lspec in manifest["lanes"].values():
            copy_clean_tree(snap_dir, Path(lspec["code_dir"]), include_weights=inc_w, hardlink_immutable=False)
        copy_clean_tree(snap_dir, Path(manifest["fused_code_dir"]), include_weights=inc_w, hardlink_immutable=False)

        manifest["active_parent_node"] = args.node
        manifest["active_parent_dir"] = str(snap_dir)
        manifest["active_parent_file_digests"] = compute_file_digests(snap_dir, include_weights=inc_w)
        atomic_write_json(manifest_path, manifest)

    print(f"=== CHECKOUT-PARENT [OK] active_parent_node={args.node} synced to all lanes ===")
    return 0


def cmd_distill_lesson(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    lessons_path = work_root / "evoskill_lessons.json"
    dgm_path = work_root / "dgm_archive.json"

    if args.holdout_gain < 0.0:
        print(
            f"[REJECT] EvoSkill holdout gate rejected lesson '{args.id}' "
            f"(holdout_gain={args.holdout_gain} < 0.0)",
            file=sys.stderr,
        )
        return 1

    with workspace_lock(work_root):
        cur_gen = 0
        if dgm_path.is_file():
            cur_gen = int(json.loads(dgm_path.read_text(encoding="utf-8")).get("head_generation", 0))
        data = (
            json.loads(lessons_path.read_text(encoding="utf-8"))
            if lessons_path.is_file()
            else {"max_lessons": args.max_lessons, "staleness_decay": 0.85, "lessons": []}
        )
        decay_base = float(data.get("staleness_decay", 0.85))
        max_cap = int(args.max_lessons or data.get("max_lessons", 15))
        raw_lessons: list[dict[str, Any]] = [x for x in data.get("lessons", []) if x.get("id") != args.id]
        raw_lessons.append(
            {
                "id": args.id,
                "when": args.when,
                "contrast": args.contrast,
                "rule": args.rule,
                "holdout_gain": args.holdout_gain,
                "verified_at_gen": cur_gen,
                "updated_utc": utc_now(),
            }
        )

        # Rank & evict by staleness-decayed effective gain (`holdout_gain * 0.85 ** gen_age`)
        def _eff_key(item: dict[str, Any]) -> tuple[float, str]:
            age = max(0, cur_gen - int(item.get("verified_at_gen", 0)))
            return (float(item["holdout_gain"]) * (decay_base ** age), item["updated_utc"])

        raw_lessons.sort(key=_eff_key, reverse=True)
        raw_lessons = raw_lessons[:max_cap]

        data["max_lessons"] = max_cap
        data["staleness_decay"] = decay_base
        data["lessons"] = raw_lessons
        atomic_write_json(lessons_path, data)

        if args.export_md:
            md_p = Path(args.export_md).resolve()
            ranked = compute_active_lessons(work_root, cur_gen, decay_base)
            lines: list[str] = []
            if args.always_on_rule_header:
                lines.extend(["---", "trigger: always_on", "---", ""])
            lines.extend(
                [
                    "# Dual-Swarm EvoSkill Distilled Domain Lessons",
                    "",
                    f"> Auto-generated bounded memory ({len(ranked)}/{max_cap} holdout-verified rules, "
                    f"current_gen={cur_gen}, staleness_decay={decay_base}).",
                    "",
                ]
            )
            for idx, item in enumerate(ranked, 1):
                lines.extend(
                    [
                        f"## {idx}. `{item['id']}` (Effective Gain: `+{item['effective_gain']}`, "
                        f"Raw: `+{item['holdout_gain']}`, Gen Age: `{item['gen_age']}`)",
                        f"- **When / Regime**: {item['when']}",
                        f"- **Contrastive Trajectory Diff**: {item['contrast']}",
                        f"- **Actionable Invariant**: {item['rule']}",
                        "",
                    ]
                )
            atomic_write_text(md_p, "\n".join(lines))

    print(f"=== EVOSKILL DISTILL v1.3 [OK] stored={len(raw_lessons)}/{max_cap} id={args.id} gen={cur_gen} ===")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Dual-Swarm & RSI v1.3 workspace, DGM & ratchet manager")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize disjoint lanes (supports globs), locks, DGM & ledger")
    p_init.add_argument("--work-root", required=True)
    p_init.add_argument("--base-dir", required=True)
    p_init.add_argument("--base-tag", default="baseline")
    p_init.add_argument("--direction", choices=("maximize", "minimize"), default="maximize")
    p_init.add_argument("--base-quality", type=float, default=None)
    p_init.add_argument("--base-speed-s", type=float, default=None)
    p_init.add_argument("--baseline-per-case-json", default="")
    p_init.add_argument("--noise-leeway", type=float, default=0.005)
    p_init.add_argument("--include-weights", action="store_true", help="Do not skip large checkpoint files")
    p_init.add_argument("--lane", action="append", required=True, help="'<name>=file1.py,src/sub/**' (repeatable)")
    p_init.add_argument("--lock", action="append", default=[])
    p_init.set_defaults(func=cmd_init)

    p_wd = sub.add_parser("watchdog", help="Verify immutable locks, allowlists & secret hygiene")
    p_wd.add_argument("--manifest", required=True)
    p_wd.add_argument("--allow-promoted", action="store_true")
    p_wd.set_defaults(func=cmd_watchdog)

    p_fuse = sub.add_parser("fuse", help="Deterministically fuse disjoint lanes onto active DGM parent")
    p_fuse.add_argument("--manifest", required=True)
    p_fuse.add_argument("--lanes", default="")
    p_fuse.add_argument("--out-lane", default="fused")
    p_fuse.add_argument("--allow-promoted", action="store_true")
    p_fuse.set_defaults(func=cmd_fuse)

    p_rl = sub.add_parser("reconfigure-lanes", help="Repartition disjoint lane allowlists between rounds")
    p_rl.add_argument("--manifest", required=True)
    p_rl.add_argument("--lane", action="append", required=True)
    p_rl.set_defaults(func=cmd_reconfigure_lanes)

    p_gr = sub.add_parser("gate-replay", help="Open-Dream-RSI standalone per-case non-regression gate")
    p_gr.add_argument("--baseline-per-case-json", required=True)
    p_gr.add_argument("--per-case-json", required=True)
    p_gr.add_argument("--direction", choices=("maximize", "minimize"), default="maximize")
    p_gr.add_argument("--case-tol", type=float, default=1e-6)
    p_gr.add_argument("--out", default="")
    p_gr.set_defaults(func=cmd_gate_replay)

    p_lr = sub.add_parser("ledger-record", help="Record hash-chained verdict, DGM node & utility circuit breaker")
    p_lr.add_argument("--work-root", required=True)
    p_lr.add_argument("--candidate", required=True)
    p_lr.add_argument("--parent-node", default="")
    p_lr.add_argument("--status", choices=("PASS", "STEPPING_STONE", "REJECT", "INFRA_SKIP"), required=True)
    p_lr.add_argument("--quality", type=float, required=True)
    p_lr.add_argument("--speed-s", type=float, required=True)
    p_lr.add_argument("--cost", type=float, default=None)
    p_lr.add_argument("--quality-floor", type=float, default=None)
    p_lr.add_argument("--per-case-json", default="")
    p_lr.add_argument("--baseline-per-case-json", default="")
    p_lr.add_argument("--case-tol", type=float, default=1e-6)
    p_lr.add_argument("--allow-stepping-stone", action="store_true")
    p_lr.add_argument("--snapshot-dir", default="")
    p_lr.add_argument("--axes", default="")
    p_lr.add_argument("--reason", required=True)
    p_lr.set_defaults(func=cmd_ledger_record)

    p_sp = sub.add_parser("select-parent", help="DGM anti-collapse 1/(1+children) parent sampler")
    p_sp.add_argument("--work-root", required=True)
    p_sp.add_argument("--k", type=int, default=1)
    p_sp.add_argument("--seed", type=int, default=42)
    p_sp.add_argument("--method", choices=("score_child_prop", "best"), default="score_child_prop")
    p_sp.set_defaults(func=cmd_select_parent)

    p_cp = sub.add_parser("checkout-parent", help="Seed exploration lanes from an archived DGM node")
    p_cp.add_argument("--manifest", required=True)
    p_cp.add_argument("--node", required=True)
    p_cp.set_defaults(func=cmd_checkout_parent)

    p_dl = sub.add_parser("distill-lesson", help="EvoSkill contrastive trajectory -> bounded lesson card")
    p_dl.add_argument("--work-root", required=True)
    p_dl.add_argument("--id", required=True)
    p_dl.add_argument("--when", required=True)
    p_dl.add_argument("--contrast", required=True)
    p_dl.add_argument("--rule", required=True)
    p_dl.add_argument("--holdout-gain", type=float, required=True)
    p_dl.add_argument("--max-lessons", type=int, default=15)
    p_dl.add_argument("--export-md", default="")
    p_dl.add_argument("--always-on-rule-header", action="store_true", help="Prepend always_on rule frontmatter")
    p_dl.set_defaults(func=cmd_distill_lesson)

    return ap


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
