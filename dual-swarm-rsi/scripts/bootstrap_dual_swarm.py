#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Dual-Swarm Bootstrap, Watchdog, Disjoint-Lane Fuser & RSI Ledger CLI.

Zero third-party dependencies (Python 3.10+ stdlib only).

Subcommands:
  init           Validate disjoint file allowlists, pin SHA-256 digests of baseline
                 & locked benchmarks, clone isolated lanes, and init ledger/crowns.
  watchdog       Verify immutable SHA-256 locks, per-lane allowlist compliance,
                 symlink safety, and zero secret leaks (exit 2 on any violation).
  fuse           Deterministically merge allowlisted edits from exploration lanes
                 into the fused candidate lane after passing watchdog checks.
  ledger-record  Append a SHA-256 hash-chained evaluation record, update failure-streak
                 quarantine axes (Negative Memory), and update Pareto Dual-Crowns.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

SKIP_DIR_NAMES = frozenset({".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})
SKIP_SUFFIXES = frozenset({".pyc", ".pyo"})
TEXT_SUFFIXES = frozenset({
    ".py", ".sh", ".json", ".jsonl", ".md", ".txt", ".yaml", ".yml",
    ".toml", ".cpp", ".cc", ".c", ".hpp", ".h", ".rs", ".cu", ".js", ".ts", ".env",
})

# High-confidence secret patterns constructed without literal trigger tokens.
SECRET_PATTERNS = (
    re.compile(r"\b" + "sk" + r"-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\b" + "AKIA" + r"[0-9A-Z]{16}\b"),
    re.compile(r"\b" + "ghp" + r"_[A-Za-z0-9]{30,}\b"),
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def iter_clean_files(root: Path) -> list[Path]:
    root = root.resolve()
    if root.is_file():
        return [root]
    out: list[Path] = []
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIR_NAMES for part in p.parts):
            continue
        if p.suffix.lower() in SKIP_SUFFIXES:
            continue
        if p.is_file() and not p.is_symlink():
            out.append(p)
    return out


def compute_path_sha256(target: Path) -> tuple[int, str]:
    """Deterministic SHA-256 over a single file or a directory tree."""
    target = target.resolve()
    h = hashlib.sha256()
    if target.is_file():
        h.update(target.read_bytes())
        return 1, h.hexdigest()
    files = iter_clean_files(target)
    for f in files:
        rel = f.relative_to(target).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(f.read_bytes())
        h.update(b"\0")
    return len(files), h.hexdigest()


def copy_clean_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)

    def _ignore(_dir: str, names: list[str]) -> set[str]:
        ignored = set()
        for n in names:
            if n in SKIP_DIR_NAMES or Path(n).suffix.lower() in SKIP_SUFFIXES:
                ignored.add(n)
        return ignored

    shutil.copytree(src, dst, symlinks=False, ignore=_ignore)


def parse_lane_spec(spec: str) -> tuple[str, list[str]]:
    if "=" not in spec:
        raise ValueError(f"Invalid --lane '{spec}': expected '<lane_name>=file1,file2'")
    name, raw_files = spec.split("=", 1)
    name = name.strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", name) or name == "fused":
        raise ValueError(f"Invalid lane name '{name}' (use alphanumeric/-/_ and not 'fused')")
    files = [Path(f.strip()).as_posix().lstrip("./") for f in raw_files.split(",") if f.strip()]
    if not files:
        raise ValueError(f"Lane '{name}' must declare at least one allowlisted relative file")
    return name, sorted(set(files))


def sha256_json_line(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cmd_init(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    base_dir = Path(args.base_dir).resolve()
    if not base_dir.is_dir():
        print(f"[ERROR] --base-dir does not exist or is not a directory: {base_dir}", file=sys.stderr)
        return 2

    lanes_spec: dict[str, list[str]] = {}
    owner_by_file: dict[str, str] = {}
    overlaps: list[str] = []
    for raw in args.lane:
        lname, lfiles = parse_lane_spec(raw)
        if lname in lanes_spec:
            print(f"[ERROR] Duplicate lane name: {lname}", file=sys.stderr)
            return 2
        for rf in lfiles:
            if rf in owner_by_file:
                overlaps.append(f"{rf} claimed by both '{owner_by_file[rf]}' and '{lname}'")
            else:
                owner_by_file[rf] = lname
        lanes_spec[lname] = lfiles

    if overlaps:
        print("[ERROR] Disjoint allowlist violation! Overlapping files across lanes:", file=sys.stderr)
        for item in overlaps:
            print(f"  - {item}", file=sys.stderr)
        return 2

    locked_assets: dict[str, dict[str, Any]] = {}
    for raw_lock in args.lock or []:
        lp = Path(raw_lock).resolve()
        if not lp.exists():
            print(f"[ERROR] Locked asset path not found: {lp}", file=sys.stderr)
            return 2
        cnt, digest = compute_path_sha256(lp)
        locked_assets[str(lp)] = {
            "kind": "dir" if lp.is_dir() else "file",
            "file_count": cnt,
            "sha256": digest,
        }

    base_cnt, base_sha = compute_path_sha256(base_dir)
    base_file_digests = {
        f.relative_to(base_dir).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in iter_clean_files(base_dir)
    }

    work_root.mkdir(parents=True, exist_ok=True)
    (work_root / "verdicts").mkdir(parents=True, exist_ok=True)
    lanes_dir = work_root / "lanes"

    lane_entries: dict[str, dict[str, Any]] = {}
    for lname, lfiles in lanes_spec.items():
        dst = lanes_dir / lname / "code"
        copy_clean_tree(base_dir, dst)
        lane_entries[lname] = {
            "code_dir": str(dst),
            "allowlist": lfiles,
        }

    fused_dst = lanes_dir / "fused" / "code"
    copy_clean_tree(base_dir, fused_dst)

    manifest = {
        "schema_version": "dual-swarm-manifest-v1",
        "created_utc": utc_now(),
        "base_tag": args.base_tag,
        "base_source": str(base_dir),
        "base_file_count": base_cnt,
        "base_fingerprint_sha256": base_sha,
        "base_file_digests": base_file_digests,
        "fused_code_dir": str(fused_dst),
        "lanes": lane_entries,
        "locked_assets": locked_assets,
        "policy": (
            "Exploration workers edit ONLY allowlisted files inside their own lane; "
            "base_source and locked_assets are read-only."
        ),
    }
    manifest_path = work_root / "MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    ledger_path = work_root / "rsi_ledger.jsonl"
    if not ledger_path.exists():
        genesis = {
            "seq": 0,
            "timestamp_utc": utc_now(),
            "candidate": args.base_tag,
            "status": "GENESIS",
            "quality": None,
            "speed_s": None,
            "axes": [],
            "reason": "Initialized Dual-Swarm Ratchet workspace",
            "prev_hash": "0" * 64,
        }
        genesis["entry_hash"] = sha256_json_line(genesis)
        ledger_path.write_text(json.dumps(genesis, ensure_ascii=False) + "\n", encoding="utf-8")

    crowns_path = work_root / "pareto_crowns.json"
    if not crowns_path.exists():
        crowns = {
            "updated_utc": utc_now(),
            "quarantine_streak_threshold": 3,
            "max_quality_crown": None,
            "max_speed_crown": None,
            "axis_failure_streaks": {},
            "quarantined_axes": [],
            "negative_memory": [],
        }
        crowns_path.write_text(json.dumps(crowns, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"=== DUAL-SWARM INIT [OK] manifest={manifest_path} "
        f"lanes={list(lane_entries.keys())} locked={len(locked_assets)} ==="
    )
    return 0


def run_watchdog_check(manifest_path: Path, allow_promoted: bool = False) -> tuple[bool, dict[str, Any]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    violations: list[str] = []

    # 1. Baseline directory check
    base_dir = Path(manifest["base_source"])
    if not base_dir.is_dir():
        violations.append(f"base_source missing: {base_dir}")
    else:
        _, actual_base_sha = compute_path_sha256(base_dir)
        if not allow_promoted and actual_base_sha != manifest["base_fingerprint_sha256"]:
            violations.append(
                f"base_source modified without --allow-promoted: "
                f"{actual_base_sha[:16]} != {manifest['base_fingerprint_sha256'][:16]}"
            )

    # 2. Locked assets check
    for raw_path, spec in manifest.get("locked_assets", {}).items():
        lp = Path(raw_path)
        if not lp.exists():
            violations.append(f"locked asset missing: {lp}")
            continue
        cnt, digest = compute_path_sha256(lp)
        if cnt != spec["file_count"] or digest != spec["sha256"]:
            violations.append(f"locked asset modified (SHA-256 mismatch): {lp}")

    # 3. Lane allowlist & symlink hygiene
    base_digests: dict[str, str] = manifest.get("base_file_digests", {})
    lane_reports: dict[str, Any] = {}
    for lname, lspec in manifest.get("lanes", {}).items():
        ldir = Path(lspec["code_dir"])
        allow = set(lspec["allowlist"])
        if not ldir.is_dir():
            violations.append(f"lane directory missing: {ldir}")
            continue
        ldir_res = ldir.resolve()
        for p in ldir.rglob("*"):
            if p.is_symlink():
                target = p.resolve()
                if not str(target).startswith(str(ldir_res)):
                    violations.append(f"lane '{lname}' contains escaping symlink: {p} -> {target}")

        cur_digests = {
            f.relative_to(ldir_res).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in iter_clean_files(ldir_res)
        }
        unauthorized_edits: list[str] = []
        modified_allowed: list[str] = []
        all_paths = sorted(set(base_digests.keys()) | set(cur_digests.keys()))
        for rel in all_paths:
            if base_digests.get(rel) != cur_digests.get(rel):
                if rel in allow:
                    modified_allowed.append(rel)
                else:
                    unauthorized_edits.append(rel)
        if unauthorized_edits:
            violations.append(
                f"lane '{lname}' modified/added/deleted non-allowlisted files: {unauthorized_edits}"
            )
        lane_reports[lname] = {
            "modified_allowlisted": modified_allowed,
            "unauthorized": unauthorized_edits,
        }

    # 4. Secret scan across work_root and base_source
    scanned_files = 0
    secret_hits: list[str] = []
    scan_roots = [manifest_path.parent, base_dir]
    for sr in scan_roots:
        if not sr.exists():
            continue
        for f in iter_clean_files(sr):
            if f.suffix.lower() in TEXT_SUFFIXES or f.name == "Dockerfile":
                scanned_files += 1
                txt = f.read_text(encoding="utf-8", errors="ignore")
                for pat in SECRET_PATTERNS:
                    if pat.search(txt):
                        secret_hits.append(str(f))
                        break
    if secret_hits:
        violations.append(f"potential hardcoded secret token detected in: {secret_hits}")

    report = {
        "passed": len(violations) == 0,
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
            f"=== WATCHDOG [PASS] lanes={len(report['lanes'])} "
            f"scanned={report['scanned_files']} violations=0 ==="
        )
        return 0
    print("=== WATCHDOG [FAIL] ===", file=sys.stderr)
    for v in report["violations"]:
        print(f"  - {v}", file=sys.stderr)
    return 2


def cmd_fuse(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    ok, report = run_watchdog_check(manifest_path, allow_promoted=args.allow_promoted)
    if not ok:
        print("[ERROR] Watchdog failed before fusion; aborting fuse:", file=sys.stderr)
        for v in report["violations"]:
            print(f"  - {v}", file=sys.stderr)
        return 2

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_dir = Path(manifest["base_source"])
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

    out_dir = manifest_path.parent / "lanes" / args.out_lane / "code"
    copy_clean_tree(base_dir, out_dir)

    fused_files: list[str] = []
    for lname in selected:
        src_lane_dir = Path(lanes_cfg[lname]["code_dir"])
        for rel in lanes_cfg[lname]["allowlist"]:
            src_f = src_lane_dir / rel
            dst_f = out_dir / rel
            if src_f.exists():
                dst_f.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_f, dst_f)
                if report["lanes"][lname]["modified_allowlisted"] and rel in report["lanes"][lname]["modified_allowlisted"]:
                    fused_files.append(f"{lname}:{rel}")
            elif dst_f.exists():
                dst_f.unlink()
                fused_files.append(f"{lname}:DELETED:{rel}")

    print(
        f"=== FUSE [OK] out={out_dir} lanes={selected} "
        f"changed_files={len(fused_files)} ({fused_files}) ==="
    )
    return 0


def cmd_ledger_record(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    ledger_path = work_root / "rsi_ledger.jsonl"
    crowns_path = work_root / "pareto_crowns.json"
    if not ledger_path.is_file() or not crowns_path.is_file():
        print(f"[ERROR] Ledger or crowns missing in {work_root}; run 'init' first.", file=sys.stderr)
        return 2

    lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    prev_hash = "0" * 64
    for idx, ln in enumerate(lines):
        obj = json.loads(ln)
        if obj.get("prev_hash") != prev_hash:
            print(f"[ERROR] Ledger hash-chain broken at seq={idx}!", file=sys.stderr)
            return 2
        saved_hash = obj.pop("entry_hash", "")
        calc_hash = sha256_json_line(obj)
        if saved_hash != calc_hash:
            print(f"[ERROR] Ledger tamper detected at seq={idx}!", file=sys.stderr)
            return 2
        prev_hash = saved_hash

    axes = [a.strip() for a in (args.axes or "").split(",") if a.strip()]
    entry: dict[str, Any] = {
        "seq": len(lines),
        "timestamp_utc": utc_now(),
        "candidate": args.candidate,
        "status": args.status,
        "quality": args.quality,
        "speed_s": args.speed_s,
        "axes": axes,
        "reason": args.reason,
        "prev_hash": prev_hash,
    }
    entry["entry_hash"] = sha256_json_line(entry)
    with ledger_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    crowns = json.loads(crowns_path.read_text(encoding="utf-8"))
    streaks: dict[str, int] = crowns.get("axis_failure_streaks", {})
    thresh = int(crowns.get("quarantine_streak_threshold", 3))

    if args.status == "PASS":
        for ax in axes:
            streaks[ax] = 0
        rec = {
            "candidate": args.candidate,
            "quality": args.quality,
            "speed_s": args.speed_s,
            "timestamp_utc": entry["timestamp_utc"],
        }
        mq = crowns.get("max_quality_crown")
        if mq is None or (
            args.quality > mq["quality"]
            or (args.quality == mq["quality"] and args.speed_s < mq["speed_s"])
        ):
            crowns["max_quality_crown"] = rec

        meets_floor = args.quality_floor is None or args.quality >= args.quality_floor
        ms = crowns.get("max_speed_crown")
        if meets_floor and (
            ms is None
            or args.speed_s < ms["speed_s"]
            or (args.speed_s == ms["speed_s"] and args.quality > ms["quality"])
        ):
            crowns["max_speed_crown"] = rec
    else:
        for ax in axes:
            streaks[ax] = streaks.get(ax, 0) + 1
        neg = crowns.get("negative_memory", [])
        msg = f"[{args.candidate}] axes={axes}: {args.reason}"
        if msg not in neg:
            neg.append(msg)
        crowns["negative_memory"] = neg[-25:]

    crowns["axis_failure_streaks"] = streaks
    crowns["quarantined_axes"] = sorted(ax for ax, st in streaks.items() if st >= thresh)
    crowns["updated_utc"] = utc_now()
    crowns_path.write_text(json.dumps(crowns, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"=== LEDGER [OK] seq={entry['seq']} status={args.status} "
        f"quarantined={crowns['quarantined_axes']} ==="
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Dual-Swarm RSI workspace & ratchet manager")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize disjoint lanes, watchdog locks & ledger")
    p_init.add_argument("--work-root", required=True, help="Dual-swarm working root (e.g. ./dual_swarm)")
    p_init.add_argument("--base-dir", required=True, help="Protected baseline source directory")
    p_init.add_argument("--base-tag", default="baseline", help="Baseline version label")
    p_init.add_argument(
        "--lane",
        action="append",
        required=True,
        help="Disjoint lane spec: '<lane_name>=rel/file1.py,rel/file2.cpp' (repeatable)",
    )
    p_init.add_argument(
        "--lock",
        action="append",
        default=[],
        help="Immutable benchmark/blind/archive file or dir to SHA-256 lock (repeatable)",
    )
    p_init.set_defaults(func=cmd_init)

    p_wd = sub.add_parser("watchdog", help="Verify immutable locks, allowlists & secret hygiene")
    p_wd.add_argument("--manifest", required=True, help="Path to MANIFEST.json")
    p_wd.add_argument("--allow-promoted", action="store_true", help="Allow base_source promotion diff")
    p_wd.set_defaults(func=cmd_watchdog)

    p_fuse = sub.add_parser("fuse", help="Deterministically fuse disjoint lanes into fused candidate")
    p_fuse.add_argument("--manifest", required=True, help="Path to MANIFEST.json")
    p_fuse.add_argument("--lanes", default="", help="Comma-separated subset of lanes (default: all)")
    p_fuse.add_argument("--out-lane", default="fused", help="Output lane directory name (default: fused)")
    p_fuse.add_argument("--allow-promoted", action="store_true")
    p_fuse.set_defaults(func=cmd_fuse)

    p_lr = sub.add_parser("ledger-record", help="Record hash-chained verdict & update Pareto crowns")
    p_lr.add_argument("--work-root", required=True)
    p_lr.add_argument("--candidate", required=True)
    p_lr.add_argument("--status", choices=("PASS", "REJECT"), required=True)
    p_lr.add_argument("--quality", type=float, required=True)
    p_lr.add_argument("--speed-s", type=float, required=True)
    p_lr.add_argument("--quality-floor", type=float, default=None)
    p_lr.add_argument("--axes", default="", help="Comma-separated mutation axes touched")
    p_lr.add_argument("--reason", required=True, help="Verdict summary or failure mechanism")
    p_lr.set_defaults(func=cmd_ledger_record)

    return ap


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
