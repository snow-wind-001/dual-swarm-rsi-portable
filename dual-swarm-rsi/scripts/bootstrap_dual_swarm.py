#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Dual-Swarm & RSI v1.2 CLI: Watchdog, DGM Archive, Per-Case Gate, Circuit Breaker & EvoSkill.

Zero third-party dependencies (Python 3.10+ stdlib only).

Integrates:
  - Disjoint File-Ownership Allowlists & SHA-256 Immutable Watchdog (`init`, `watchdog`, `fuse`)
  - Open-Dream-RSI Per-Case Non-Regression Vector Gate (`--per-case-json`, `gate-replay`)
  - Darwin Gödel Machine (DGM) Anti-Collapse Lineage Tree (`STEPPING_STONE` noise-leeway
    admission vs strict `head` promotion, `select-parent` 1/(1+children) anti-monopoly
    sampling, and `checkout-parent`)
  - RSIAgent / JevRSI Governance (`INFRA_SKIP` evaluated=False non-penalization,
    exponential-decay marginal utility circuit breaker, and `BRS_BROAD -> DRS_DEEP` phase advisor)
  - EvoSkill Contrastive Lesson Distillation (`distill-lesson` with holdout net-gain gate
    and bounded context capacity)
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import random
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


def compute_file_digests(root: Path) -> dict[str, str]:
    root = root.resolve()
    return {
        f.relative_to(root).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in iter_clean_files(root)
    }


def copy_clean_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)

    def _ignore(_dir: str, names: list[str]) -> set[str]:
        return {
            n for n in names
            if n in SKIP_DIR_NAMES or Path(n).suffix.lower() in SKIP_SUFFIXES
        }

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
    """Open-Dream-RSI strict per-case preservation & fragile-case detector."""
    missing = sorted(set(baseline.keys()) - set(candidate.keys()))
    regressed: list[dict[str, Any]] = []
    improved: list[dict[str, Any]] = []
    deltas: list[tuple[str, float, float]] = []

    for cid in sorted(set(baseline.keys()) & set(candidate.keys())):
        b_val = baseline[cid]
        c_val = candidate[cid]
        signed_gain = (c_val - b_val) if direction == "maximize" else (b_val - c_val)
        deltas.append((cid, signed_gain, c_val))
        if signed_gain < -abs(tol):
            regressed.append({"case_id": cid, "baseline": b_val, "candidate": c_val, "gain": round(signed_gain, 8)})
        elif signed_gain > abs(tol):
            improved.append({"case_id": cid, "baseline": b_val, "candidate": c_val, "gain": round(signed_gain, 8)})

    # Fragile / hardest cases for RSIAgent DRS Phase-2 deep targeting:
    # lowest absolute score (for maximize) or highest (for minimize) + smallest margin cases.
    sorted_by_gain = sorted(deltas, key=lambda x: (x[1], x[2] if direction == "maximize" else -x[2]))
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


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------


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
    base_file_digests = compute_file_digests(base_dir)
    base_per_case = load_per_case_map(args.baseline_per_case_json)

    work_root.mkdir(parents=True, exist_ok=True)
    (work_root / "verdicts").mkdir(parents=True, exist_ok=True)
    lanes_dir = work_root / "lanes"
    archive_dir = work_root / "archive"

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

    # Snapshot root node into DGM archive
    base_snap = archive_dir / args.base_tag / "code"
    copy_clean_tree(base_dir, base_snap)

    manifest = {
        "schema_version": "dual-swarm-manifest-v1.2",
        "created_utc": utc_now(),
        "direction": args.direction,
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
            "Exploration workers edit ONLY allowlisted files inside their own lane relative to "
            "active_parent_node; base_source and locked_assets are strictly read-only."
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
            "parent_node": None,
            "status": "GENESIS",
            "quality": args.base_quality,
            "speed_s": args.base_speed_s,
            "axes": [],
            "reason": "Initialized Dual-Swarm Ratchet v1.2 workspace",
            "prev_hash": "0" * 64,
        }
        genesis["entry_hash"] = sha256_json_line(genesis)
        ledger_path.write_text(json.dumps(genesis, ensure_ascii=False) + "\n", encoding="utf-8")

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
            "schema_version": "dual-swarm-crowns-v1.2",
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
            "axis_failure_streaks": {},
            "quarantined_axes": [],
            "negative_memory": [],
        }
        crowns_path.write_text(json.dumps(crowns, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    dgm_path = work_root / "dgm_archive.json"
    if not dgm_path.exists():
        dgm = {
            "schema_version": "dgm-lineage-v1.2",
            "updated_utc": utc_now(),
            "direction": args.direction,
            "noise_leeway": args.noise_leeway,
            "head_id": args.base_tag,
            "nodes": {
                args.base_tag: {
                    "node_id": args.base_tag,
                    "parent_id": None,
                    "role": "HEAD",
                    "quality": args.base_quality,
                    "speed_s": args.base_speed_s,
                    "children_count": 0,
                    "snapshot_dir": str(base_snap),
                    "per_case": base_per_case,
                    "created_utc": utc_now(),
                }
            },
        }
        dgm_path.write_text(json.dumps(dgm, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lessons_path = work_root / "evoskill_lessons.json"
    if not lessons_path.exists():
        lessons_path.write_text(
            json.dumps({"max_lessons": 15, "lessons": []}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    print(
        f"=== DUAL-SWARM v1.2 INIT [OK] manifest={manifest_path} "
        f"lanes={list(lane_entries.keys())} locked={len(locked_assets)} head={args.base_tag} ==="
    )
    return 0


def run_watchdog_check(manifest_path: Path, allow_promoted: bool = False) -> tuple[bool, dict[str, Any]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    violations: list[str] = []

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

    for raw_path, spec in manifest.get("locked_assets", {}).items():
        lp = Path(raw_path)
        if not lp.exists():
            violations.append(f"locked asset missing: {lp}")
            continue
        cnt, digest = compute_path_sha256(lp)
        if cnt != spec["file_count"] or digest != spec["sha256"]:
            violations.append(f"locked asset modified (SHA-256 mismatch): {lp}")

    ref_digests: dict[str, str] = manifest.get(
        "active_parent_file_digests", manifest.get("base_file_digests", {})
    )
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

        cur_digests = compute_file_digests(ldir_res)
        unauthorized_edits: list[str] = []
        modified_allowed: list[str] = []
        for rel in sorted(set(ref_digests.keys()) | set(cur_digests.keys())):
            if ref_digests.get(rel) != cur_digests.get(rel):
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

    scanned_files = 0
    secret_hits: list[str] = []
    for sr in (manifest_path.parent, base_dir):
        if not sr.exists():
            continue
        for f in iter_clean_files(sr):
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
    ok, report = run_watchdog_check(manifest_path, allow_promoted=args.allow_promoted)
    if not ok:
        print("[ERROR] Watchdog failed before fusion; aborting fuse:", file=sys.stderr)
        for v in report["violations"]:
            print(f"  - {v}", file=sys.stderr)
        return 2

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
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

    out_dir = manifest_path.parent / "lanes" / args.out_lane / "code"
    copy_clean_tree(parent_dir, out_dir)

    fused_files: list[str] = []
    for lname in selected:
        src_lane_dir = Path(lanes_cfg[lname]["code_dir"])
        mod_set = set(report["lanes"][lname]["modified_allowlisted"])
        for rel in lanes_cfg[lname]["allowlist"]:
            src_f = src_lane_dir / rel
            dst_f = out_dir / rel
            if src_f.exists():
                dst_f.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_f, dst_f)
                if rel in mod_set:
                    fused_files.append(f"{lname}:{rel}")
            elif dst_f.exists():
                dst_f.unlink()
                fused_files.append(f"{lname}:DELETED:{rel}")

    print(
        f"=== FUSE [OK] parent={manifest.get('active_parent_node')} out={out_dir} "
        f"lanes={selected} changed_files={len(fused_files)} ({fused_files}) ==="
    )
    return 0


def cmd_gate_replay(args: argparse.Namespace) -> int:
    """Standalone Open-Dream-RSI per-case preservation gate."""
    base_map = load_per_case_map(args.baseline_per_case_json)
    cand_map = load_per_case_map(args.per_case_json)
    assert base_map is not None and cand_map is not None
    verdict = compare_per_case_vectors(base_map, cand_map, direction=args.direction, tol=args.case_tol)
    if args.out:
        Path(args.out).write_text(json.dumps(verdict, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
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
    crowns = json.loads(crowns_path.read_text(encoding="utf-8"))
    dgm = json.loads(dgm_path.read_text(encoding="utf-8"))
    direction = crowns.get("direction", "maximize")
    parent_id = args.parent_node or manifest.get("active_parent_node", dgm["head_id"])
    head_id = dgm["head_id"]
    head_node = dgm["nodes"][head_id]

    axes = [a.strip() for a in (args.axes or "").split(",") if a.strip()]
    requested_status = args.status
    effective_status = requested_status
    reason_notes = [args.reason]
    per_case_verdict: dict[str, Any] | None = None
    cand_per_case = load_per_case_map(args.per_case_json)
    ref_per_case = load_per_case_map(args.baseline_per_case_json) or head_node.get("per_case")

    # 1. RSIAgent INFRA_SKIP (`evaluated=False`) short-circuit: never penalize streaks!
    if requested_status == "INFRA_SKIP":
        crowns["infra_skip_count"] = int(crowns.get("infra_skip_count", 0)) + 1
    else:
        # Every genuinely evaluated attempt increments parent's DGM children_count so
        # over-sampled parents decay by 1 / (1 + children_count).
        if parent_id in dgm["nodes"]:
            dgm["nodes"][parent_id]["children_count"] = int(dgm["nodes"][parent_id].get("children_count", 0)) + 1

        # 2. Open-Dream-RSI Per-Case Non-Regression Vector Gate
        if cand_per_case is not None and ref_per_case is not None:
            per_case_verdict = compare_per_case_vectors(
                ref_per_case, cand_per_case, direction=direction, tol=args.case_tol
            )
            crowns["fragile_cases_for_drs"] = per_case_verdict["fragile_cases_for_drs"]
            if not per_case_verdict["passed"] and effective_status == "PASS":
                reg_ids = [r["case_id"] for r in per_case_verdict["regressed_cases"][:5]]
                leeway = float(dgm.get("noise_leeway", 0.005))
                head_q = head_node.get("quality")
                if (
                    args.allow_stepping_stone
                    and head_q is not None
                    and _within_dgm_leeway(args.quality, float(head_q), leeway, direction)
                ):
                    effective_status = "STEPPING_STONE"
                    reason_notes.append(
                        f"Downgraded PASS->STEPPING_STONE due to per-case regression on {reg_ids} within DGM noise_leeway"
                    )
                else:
                    effective_status = "REJECT"
                    reason_notes.append(f"Auto-REJECT by Open-Dream-RSI per-case gate: regressed {reg_ids}")

        # 3. DGM Noise-Leeway Stepping-Stone check when candidate didn't strictly beat head
        head_q = head_node.get("quality")
        head_s = head_node.get("speed_s")
        leeway = float(dgm.get("noise_leeway", 0.005))
        if effective_status == "STEPPING_STONE" and head_q is not None:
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

    # 4. Update Streaks, Crowns, DGM Archive & Utility Circuit Breaker
    streaks: dict[str, int] = crowns.get("axis_failure_streaks", {})
    thresh = int(crowns.get("quarantine_streak_threshold", 3))
    advanced_head = False

    if effective_status in ("PASS", "STEPPING_STONE"):
        snap_src = Path(args.snapshot_dir).resolve() if args.snapshot_dir else Path(manifest["fused_code_dir"])
        snap_dst = work_root / "archive" / args.candidate / "code"
        if snap_src.is_dir():
            copy_clean_tree(snap_src, snap_dst)

        head_q = head_node.get("quality")
        head_s = head_node.get("speed_s")
        beats_head = (
            effective_status == "PASS"
            and (
                head_q is None
                or _is_better_quality(args.quality, float(head_q), direction)
                or (args.quality == float(head_q) and (head_s is None or args.speed_s < float(head_s)))
            )
        )
        node_role = "HEAD" if beats_head else "STEPPING_STONE"
        dgm["nodes"][args.candidate] = {
            "node_id": args.candidate,
            "parent_id": parent_id,
            "role": node_role,
            "quality": args.quality,
            "speed_s": args.speed_s,
            "children_count": 0,
            "snapshot_dir": str(snap_dst),
            "per_case": cand_per_case if cand_per_case is not None else ref_per_case,
            "created_utc": entry["timestamp_utc"],
        }
        if beats_head:
            dgm["head_id"] = args.candidate
            advanced_head = True

    if effective_status == "PASS":
        for ax in axes:
            streaks[ax] = 0
        rec = {
            "candidate": args.candidate,
            "quality": args.quality,
            "speed_s": args.speed_s,
            "timestamp_utc": entry["timestamp_utc"],
        }
        mq = crowns.get("max_quality_crown")
        if mq is None or _is_better_quality(args.quality, mq["quality"], direction) or (
            args.quality == mq["quality"] and args.speed_s < mq["speed_s"]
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
            or (args.speed_s == ms["speed_s"] and _is_better_quality(args.quality, ms["quality"], direction))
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

    # Update exponential-decay marginal utility & phase advisor (skipping INFRA_SKIP)
    if effective_status != "INFRA_SKIP":
        crowns["evaluated_rounds"] = int(crowns.get("evaluated_rounds", 0)) + 1
        prev_head_q = head_node.get("quality")
        raw_gain = (
            max(0.0, _signed_quality_gain(args.quality, float(prev_head_q), direction))
            if prev_head_q is not None and effective_status == "PASS"
            else 0.0
        )
        cost = max(float(args.cost if args.cost is not None else max(args.speed_s, 0.1)), 1e-3)
        inst_util = raw_gain / cost
        decay = float(crowns.get("utility_decay", 0.90))
        prev_ema = crowns.get("ema_marginal_utility")
        crowns["ema_marginal_utility"] = round(
            inst_util if prev_ema is None else (decay * float(prev_ema) + (1.0 - decay) * inst_util),
            8,
        )
        if advanced_head and raw_gain > 1e-9:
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
    crowns_path.write_text(json.dumps(crowns, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    dgm["updated_utc"] = utc_now()
    dgm_path.write_text(json.dumps(dgm, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"=== LEDGER v1.2 [OK] seq={entry['seq']} status={effective_status} head={dgm['head_id']} "
        f"phase={crowns['recommended_phase']} quarantined={crowns['quarantined_axes']} ==="
    )
    return 0


def cmd_select_parent(args: argparse.Namespace) -> int:
    """DGM `score_child_prop` anti-collapse parent selector."""
    work_root = Path(args.work_root).resolve()
    dgm = json.loads((work_root / "dgm_archive.json").read_text(encoding="utf-8"))
    direction = dgm.get("direction", "maximize")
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
            # Exact DGM `score_child_prop`: sigmoid(10 * normalized_score) * 1 / (1 + children_count)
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
            "children_count": n.get("children_count", 0),
            "prob": round(p, 4),
        }
        for n, p in zip(nodes, probs)
    ]
    out = {"head_id": dgm["head_id"], "selected_parents": chosen, "candidates": table}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_checkout_parent(args: argparse.Namespace) -> int:
    """Seed all exploration lanes cleanly from a chosen DGM archive node."""
    manifest_path = Path(args.manifest).resolve()
    work_root = manifest_path.parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dgm = json.loads((work_root / "dgm_archive.json").read_text(encoding="utf-8"))

    if args.node not in dgm["nodes"]:
        print(f"[ERROR] Node '{args.node}' not in dgm_archive.json (known: {list(dgm['nodes'].keys())})", file=sys.stderr)
        return 2

    snap_dir = Path(dgm["nodes"][args.node]["snapshot_dir"])
    if not snap_dir.is_dir():
        print(f"[ERROR] Snapshot directory missing for node '{args.node}': {snap_dir}", file=sys.stderr)
        return 2

    for lspec in manifest["lanes"].values():
        copy_clean_tree(snap_dir, Path(lspec["code_dir"]))
    copy_clean_tree(snap_dir, Path(manifest["fused_code_dir"]))

    manifest["active_parent_node"] = args.node
    manifest["active_parent_dir"] = str(snap_dir)
    manifest["active_parent_file_digests"] = compute_file_digests(snap_dir)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"=== CHECKOUT-PARENT [OK] active_parent_node={args.node} synced to all lanes ===")
    return 0


def cmd_distill_lesson(args: argparse.Namespace) -> int:
    """EvoSkill contrastive trajectory -> holdout-gated bounded lesson card distiller."""
    work_root = Path(args.work_root).resolve()
    lessons_path = work_root / "evoskill_lessons.json"
    data = (
        json.loads(lessons_path.read_text(encoding="utf-8"))
        if lessons_path.is_file()
        else {"max_lessons": args.max_lessons, "lessons": []}
    )
    if args.holdout_gain < 0.0:
        print(
            f"[REJECT] EvoSkill holdout gate rejected lesson '{args.id}' "
            f"(holdout_gain={args.holdout_gain} < 0.0)",
            file=sys.stderr,
        )
        return 1

    max_cap = int(args.max_lessons or data.get("max_lessons", 15))
    lessons: list[dict[str, Any]] = [x for x in data.get("lessons", []) if x.get("id") != args.id]
    lessons.append(
        {
            "id": args.id,
            "when": args.when,
            "contrast": args.contrast,
            "rule": args.rule,
            "holdout_gain": args.holdout_gain,
            "updated_utc": utc_now(),
        }
    )
    # Sort descending by verified holdout gain, then recency; bound context size strictly.
    lessons.sort(key=lambda x: (float(x["holdout_gain"]), x["updated_utc"]), reverse=True)
    lessons = lessons[:max_cap]

    data["max_lessons"] = max_cap
    data["lessons"] = lessons
    lessons_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.export_md:
        md_p = Path(args.export_md).resolve()
        md_p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Dual-Swarm EvoSkill Distilled Domain Lessons",
            "",
            f"> Auto-generated bounded memory ({len(lessons)}/{max_cap} verified holdout-positive rules).",
            "",
        ]
        for idx, item in enumerate(lessons, 1):
            lines.extend(
                [
                    f"## {idx}. `{item['id']}` (Holdout Gain: `+{item['holdout_gain']}`)",
                    f"- **When / Regime**: {item['when']}",
                    f"- **Contrastive Trajectory Diff**: {item['contrast']}",
                    f"- **Actionable Invariant**: {item['rule']}",
                    "",
                ]
            )
        md_p.write_text("\n".join(lines), encoding="utf-8")

    print(f"=== EVOSKILL DISTILL [OK] stored={len(lessons)}/{max_cap} id={args.id} ===")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Dual-Swarm & RSI v1.2 workspace, DGM & ratchet manager")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize disjoint lanes, watchdog locks, DGM archive & ledger")
    p_init.add_argument("--work-root", required=True)
    p_init.add_argument("--base-dir", required=True)
    p_init.add_argument("--base-tag", default="baseline")
    p_init.add_argument("--direction", choices=("maximize", "minimize"), default="maximize")
    p_init.add_argument("--base-quality", type=float, default=None)
    p_init.add_argument("--base-speed-s", type=float, default=None)
    p_init.add_argument("--baseline-per-case-json", default="")
    p_init.add_argument("--noise-leeway", type=float, default=0.005, help="DGM relative leeway for stepping stones")
    p_init.add_argument("--lane", action="append", required=True)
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
    p_lr.add_argument("--cost", type=float, default=None, help="Optional eval/token/time cost for marginal utility")
    p_lr.add_argument("--quality-floor", type=float, default=None)
    p_lr.add_argument("--per-case-json", default="", help="Candidate per-case score JSON for strict non-regression")
    p_lr.add_argument("--baseline-per-case-json", default="")
    p_lr.add_argument("--case-tol", type=float, default=1e-6)
    p_lr.add_argument("--allow-stepping-stone", action="store_true", help="Archive near-head refactors in DGM tree")
    p_lr.add_argument("--snapshot-dir", default="", help="Candidate code dir to archive (default: lanes/fused/code)")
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
    p_dl.set_defaults(func=cmd_distill_lesson)

    return ap


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
