#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Dual-Swarm & RSI v1.4 CLI: Objective Alignment, Stochastic Gate, DGM, Falsified Memory & Calibration.

Zero third-party dependencies (Python 3.10+ stdlib only).

v1.4 Upgrades (Distilled from B05 & RA-Arena Empirical Post-Mortems):
  1. Objective Alignment & Transfer Gate (`align-objective`, `probe-transfer`):
     Quantifies true scoring leverage per axis, flags `LOW_LEVERAGE_TRAP` (<5% share) and
     `UNOBSERVABLE_DOMINANT_AXIS` (requiring early external A/B probes), warns when candidates
     trade high-leverage speed/rank for negligible quality crumbs, and triggers
     `REALIGN_OBJECTIVE` circuit-break when local gains fail to transfer externally.
  2. Statistical Gate Mode (`--eval-mode deterministic|stochastic|auto`):
     Supports multi-seed arrays (`{"case": [1, 1, 0]}`) and `@seed` keys (`"H1@s1": 0.5`),
     running paired block-bootstrap confidence intervals + exact paired sign-test p-values
     while still enforcing strict `1e-6` parity on `--anchor-cases`.
  3. First-Class Falsified Mechanism Memory & Strict `holdout_gain > 0` Positive Gate:
     `distill-lesson --kind positive` requires `holdout_gain > 0` (rejects 0-gain tautologies);
     `distill-lesson --kind falsified` persists proven dead-end mechanisms across sessions.
  4. First-Class Governance Adjudication (`--status ADJUDICATED_PASS`):
     Requires `--adjudicator` and `--adjudication-evidence`, preserves audit distinction from
     automated `PASS`, promotes `HEAD`, and archives + re-anchors baseline per-case vectors.
  5. Prediction Calibration Ledger (`predict-external`, `reconcile-external`):
     Blocks bare point predictions when unobservable external factors exist or <2 calibrated
     anchors exist, tracks empirical interval coverage & optimism bias alerts.
  6. Lite Single-Lane Default Path (`--profile auto|lite|full`):
     1-lane tasks auto-select `lite` mode (`ledger-record` snapshots the single lane directly
     without redundant `fuse`, keeping ceremony minimal until multi-lane/MAP-Elites is needed).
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
SKILL_BUILD_VERSION = "1.4.0+20261218.r3"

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


def _rmtree_force(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or path.is_file():
        try:
            path.chmod(0o600)
        except OSError:
            pass
        path.unlink()
        return
    for dp, dns, fns in os.walk(path, topdown=False):
        for fn in fns:
            fp = Path(dp) / fn
            if not fp.is_symlink():
                try:
                    fp.chmod(0o600)
                except OSError:
                    pass
        try:
            Path(dp).chmod(0o700)
        except OSError:
            pass
    shutil.rmtree(path)


def seal_archive_readonly(root: Path, *, include_weights: bool = False) -> None:
    """Seal archived snapshot files read-only (0o444/0o555) so hardlinks cannot be mutated in place."""
    if not root.is_dir():
        return
    for f in iter_clean_files(root, include_weights=include_weights):
        try:
            f.chmod(f.stat().st_mode & ~0o222)
        except OSError:
            pass


def copy_clean_tree(
    src: Path,
    dst: Path,
    *,
    include_weights: bool = False,
    hardlink_immutable: bool = False,
    make_writable: bool = True,
) -> None:
    src = src.resolve()
    if dst.exists():
        _rmtree_force(dst)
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
        if make_writable:
            try:
                target.chmod(target.stat().st_mode | 0o200)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Disjoint Allowlist Pattern Engine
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
    overlaps: list[str] = []
    lane_names = list(lanes_spec.keys())

    for rf in existing_rel_files:
        owners = [ln for ln in lane_names if is_path_allowed(rf, lanes_spec[ln])]
        if len(owners) > 1:
            overlaps.append(f"existing file '{rf}' matched by multiple lanes: {owners}")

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


SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,127}$")
RESERVED_IDS = frozenset({".", "..", "_rejected"})


def validate_safe_identifier(value: str, field_name: str) -> str:
    """Reject path separators, traversal ('..'), or empty/reserved identifiers."""
    s = (value or "").strip()
    if (
        not s
        or s in RESERVED_IDS
        or ".." in s
        or "/" in s
        or "\\" in s
        or not SAFE_ID_RE.fullmatch(s)
    ):
        raise ValueError(
            f"Invalid {field_name} '{value}': must match ^[A-Za-z0-9][A-Za-z0-9._-]{{0,127}}$ "
            f"with no path separators, '..' traversal, or reserved names."
        )
    return s


def _assert_within_dir(child: Path, parent: Path) -> Path:
    parent_res = parent.resolve()
    child_res = child.resolve()
    try:
        child_res.relative_to(parent_res)
    except ValueError as exc:
        raise ValueError(f"Path escape blocked: '{child_res}' escapes '{parent_res}'") from exc
    return child_res


def sha256_json_line(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_per_case_sha256(pc_raw: dict[str, list[float]] | None) -> str | None:
    if pc_raw is None:
        return None
    return sha256_json_line({"per_case_raw": pc_raw})


def compute_prediction_integrity_sha(pdata: dict[str, Any]) -> str:
    return sha256_json_line(
        {
            "predictions": pdata.get("predictions", []),
            "revision_history": pdata.get("revision_history", []),
        }
    )


# ---------------------------------------------------------------------------
# Deterministic & Stochastic Per-Case Statistical Gate (v1.4 Upgrade #2)
# ---------------------------------------------------------------------------


def load_per_case_raw(path_str: str | None) -> dict[str, list[float]] | None:
    """Load per-case map normalizing scalars, replicate lists, and `case@seed` keys."""
    if not path_str:
        return None
    raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "per_case" in raw and isinstance(raw["per_case"], dict):
        raw = raw["per_case"]
    if not isinstance(raw, dict):
        raise ValueError(f"Per-case file must be a JSON object: {path_str}")

    # Preserve exact `case@seed` pairing when both files use `@seed`, while also supporting lists.
    out: dict[str, list[float]] = {}
    for k, v in raw.items():
        ks = str(k)
        if isinstance(v, (list, tuple)):
            out[ks] = [float(x) for x in v]
        else:
            out[ks] = [float(v)]
    return out


def flatten_per_case_means(pc: dict[str, list[float]] | None) -> dict[str, float] | None:
    if pc is None:
        return None
    return {k: (sum(vals) / len(vals) if vals else 0.0) for k, vals in pc.items()}


def _exact_two_sided_sign_pvalue(n_pos: int, n_neg: int) -> float:
    """Exact two-sided binomial sign-test p-value (p=0.5) for paired wins vs losses."""
    n = n_pos + n_neg
    if n == 0:
        return 1.0
    k = min(n_pos, n_neg)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2.0 ** n)
    return min(1.0, 2.0 * tail)


def _paired_sign_flip_pvalue(non_tie_gains: list[float], seed: int = 202614, mc_samples: int = 4000) -> float:
    """One-sided paired sign-flip permutation p-value P(sum_perm >= sum_obs | H0: symmetric +/-)."""
    k = len(non_tie_gains)
    if k == 0:
        return 1.0
    obs_sum = sum(non_tie_gains)
    if obs_sum <= 0.0:
        return 1.0
    mags = [abs(x) for x in non_tie_gains]
    if k <= 15:
        total = 1 << k
        ge = 0
        for mask in range(total):
            s = 0.0
            for bit in range(k):
                s += mags[bit] if ((mask >> bit) & 1) else -mags[bit]
            if s >= obs_sum - 1e-12:
                ge += 1
        return ge / total
    rng = random.Random(seed)
    ge = 1  # include observed configuration (+1 / (M+1) exact Monte Carlo p-value)
    for _ in range(mc_samples):
        s = sum(m if rng.getrandbits(1) else -m for m in mags)
        if s >= obs_sum - 1e-12:
            ge += 1
    return ge / (mc_samples + 1)


def validate_quality_vs_per_case(
    quality: float,
    cand_pc_raw: dict[str, list[float]],
    rel_tol: float = 0.05,
) -> tuple[bool, dict[str, float]]:
    """Verify self-reported quality matches sum or mean of per_case (means or raw trials)."""
    means_map = flatten_per_case_means(cand_pc_raw) or {}
    means = list(means_map.values())
    flat_all = [x for vals in cand_pc_raw.values() for x in vals]
    if not means or not flat_all:
        return True, {}
    candidates = {
        "sum_case_means": sum(means),
        "mean_case_means": sum(means) / len(means),
        "sum_all_trials": sum(flat_all),
        "mean_all_trials": sum(flat_all) / len(flat_all),
    }
    for val in candidates.values():
        denom = max(abs(val), 1.0)
        if abs(quality - val) <= max(1e-4, abs(rel_tol) * denom):
            return True, candidates
    return False, candidates


def evaluate_per_case_gate(
    baseline_raw: dict[str, list[float]],
    candidate_raw: dict[str, list[float]],
    *,
    direction: str = "maximize",
    eval_mode: str = "auto",
    tol: float = 1e-6,
    anchor_cases: list[str] | None = None,
    ci_level: float = 0.90,
    bootstrap_samples: int = 2000,
    min_detectable_effect: float = 0.0,
    noise_leeway: float = 0.0,
    strict_ci: bool = False,
    min_effective_pairs: int = 3,
    max_perm_pvalue: float = 0.25,
    allow_unpaired_means: bool = False,
    seed: int = 202614,
) -> dict[str, Any]:
    """Deterministic (`1e-6` per-case) OR Stochastic (Stratified Paired Bootstrap + Sign-Flip Permutation) gate."""
    anchors = set(anchor_cases or [])
    missing = sorted(set(baseline_raw.keys()) - set(candidate_raw.keys()))
    shared_keys = sorted(set(baseline_raw.keys()) & set(candidate_raw.keys()))

    has_replicates = any(len(baseline_raw[k]) > 1 or len(candidate_raw[k]) > 1 for k in shared_keys)
    has_seed_suffix = any("@" in k for k in shared_keys)
    all_vals = [x for k in shared_keys for x in (baseline_raw[k] + candidate_raw[k])]
    looks_discrete_ternary = bool(all_vals) and all(
        any(abs(x - t) <= 1e-6 for t in (0.0, 0.5, 1.0)) for x in all_vals
    )

    resolved_mode = eval_mode
    warnings: list[str] = []
    if eval_mode == "auto":
        if has_replicates or has_seed_suffix:
            resolved_mode = "stochastic"
        else:
            resolved_mode = "deterministic"
            if looks_discrete_ternary and len(shared_keys) <= 12:
                warnings.append(
                    "UNDERPOWERED_SINGLE_SEED_WARNING: discrete {0, 0.5, 1} outcomes on <=12 single-seed cases "
                    "are vulnerable to lucky draws! Provide multi-seed lists or `case@seed` pairs and use --eval-mode stochastic."
                )

    # Always check declared deterministic anchor cases strictly at `tol`
    anchor_failures: list[dict[str, Any]] = []
    for ak in sorted(anchors):
        matched_ak = [k for k in shared_keys if k == ak or k.split("@", 1)[0] == ak]
        if not matched_ak:
            anchor_failures.append({"case_id": ak, "error": "missing_anchor_case"})
            continue
        for k in matched_ak:
            b_mean = sum(baseline_raw[k]) / len(baseline_raw[k])
            c_mean = sum(candidate_raw[k]) / len(candidate_raw[k])
            gain = (c_mean - b_mean) if direction == "maximize" else (b_mean - c_mean)
            if gain < -abs(tol):
                anchor_failures.append({"case_id": k, "baseline": b_mean, "candidate": c_mean, "gain": round(gain, 8)})

    # Group paired observations by base case family (`H1@s1`, `H1@s2` -> family `H1`)
    family_deltas: dict[str, list[float]] = {}
    regressed_cases: list[dict[str, Any]] = []
    improved_cases: list[dict[str, Any]] = []
    unequal_replicate_cases: list[dict[str, Any]] = []
    case_ranking: list[tuple[str, float, float]] = []
    n_pos_pairs = 0
    n_neg_pairs = 0

    for k in shared_keys:
        b_list = baseline_raw[k]
        c_list = candidate_raw[k]
        if len(b_list) == len(c_list):
            pair_gains = [
                ((c - b) if direction == "maximize" else (b - c))
                for b, c in zip(b_list, c_list)
            ]
        else:
            unequal_replicate_cases.append(
                {"case_id": k, "baseline_replicates": len(b_list), "candidate_replicates": len(c_list)}
            )
            warnings.append(
                f"UNEQUAL_REPLICATE_COUNT on '{k}': baseline has {len(b_list)} seeds vs candidate {len(c_list)} "
                f"(pairing broken; pass equal-length seed lists or --allow-unpaired-means)."
            )
            b_m = sum(b_list) / len(b_list)
            c_m = sum(c_list) / len(c_list)
            pair_gains = [(c_m - b_m) if direction == "maximize" else (b_m - c_m)]

        for g in pair_gains:
            if g > abs(tol):
                n_pos_pairs += 1
            elif g < -abs(tol):
                n_neg_pairs += 1

        fam = k.split("@", 1)[0]
        family_deltas.setdefault(fam, []).extend(pair_gains)

        b_mean = sum(b_list) / len(b_list)
        c_mean = sum(c_list) / len(c_list)
        mean_gain = sum(pair_gains) / len(pair_gains)
        worst_tie = c_mean if direction == "maximize" else -c_mean
        case_ranking.append((k, mean_gain, worst_tie))

        if mean_gain < -abs(tol):
            regressed_cases.append({"case_id": k, "baseline": round(b_mean, 6), "candidate": round(c_mean, 6), "gain": round(mean_gain, 8)})
        elif mean_gain > abs(tol):
            improved_cases.append({"case_id": k, "baseline": round(b_mean, 6), "candidate": round(c_mean, 6), "gain": round(mean_gain, 8)})

    sorted_fragile = sorted(case_ranking, key=lambda x: (x[1], x[2]))
    fragile = [cid for cid, _, _ in sorted_fragile[: max(1, min(5, len(sorted_fragile)))]]

    if resolved_mode == "deterministic":
        passed = (
            len(missing) == 0
            and len(anchor_failures) == 0
            and len(regressed_cases) == 0
            and (allow_unpaired_means or len(unequal_replicate_cases) == 0)
        )
        return {
            "eval_mode": "deterministic",
            "passed": passed,
            "shared_cases": len(shared_keys),
            "missing_cases": missing,
            "unequal_replicate_cases": unequal_replicate_cases,
            "anchor_failures": anchor_failures,
            "improved_count": len(improved_cases),
            "regressed_count": len(regressed_cases),
            "regressed_cases": regressed_cases,
            "improved_cases": improved_cases[:10],
            "fragile_cases_for_drs": fragile,
            "warnings": warnings,
        }

    # Stochastic mode: Stratified Paired Bootstrap + exact paired sign-flip permutation test.
    multi_seed_strata: list[list[float]] = []
    single_seed_pool: list[float] = []
    fixed_anchor_deltas: list[float] = []
    for fam, glist in family_deltas.items():
        if fam in anchors:
            fixed_anchor_deltas.extend(glist)
        elif len(glist) >= 2:
            multi_seed_strata.append(glist)
        else:
            single_seed_pool.extend(glist)

    all_pair_gains = [g for g_list in family_deltas.values() for g in g_list]
    non_tie_gains = [g for g in all_pair_gains if abs(g) > abs(tol)]
    effective_non_tie = len(non_tie_gains)
    mean_gain = sum(all_pair_gains) / max(1, len(all_pair_gains))
    variance = (
        sum((g - mean_gain) ** 2 for g in all_pair_gains) / max(1, len(all_pair_gains) - 1)
        if len(all_pair_gains) > 1
        else 0.0
    )
    stderr = math.sqrt(variance / max(1, len(all_pair_gains)))

    rng = random.Random(seed)
    boot_means: list[float] = []
    if all_pair_gains:
        for _ in range(max(200, bootstrap_samples)):
            sampled: list[float] = list(fixed_anchor_deltas)
            for stratum in multi_seed_strata:
                k_len = len(stratum)
                sampled.extend(stratum[rng.randrange(k_len)] for _ in range(k_len))
            if single_seed_pool:
                m_len = len(single_seed_pool)
                sampled.extend(single_seed_pool[rng.randrange(m_len)] for _ in range(m_len))
            boot_means.append(sum(sampled) / max(1, len(sampled)))
        boot_means.sort()
        alpha = max(0.01, min(0.40, 1.0 - ci_level))
        lo_idx = max(0, min(len(boot_means) - 1, int(math.floor(0.5 * alpha * len(boot_means)))))
        hi_idx = max(0, min(len(boot_means) - 1, int(math.ceil((1.0 - 0.5 * alpha) * len(boot_means)) - 1)))
        ci_low, ci_high = boot_means[lo_idx], boot_means[hi_idx]
    else:
        ci_low, ci_high = 0.0, 0.0

    sign_p = _exact_two_sided_sign_pvalue(n_pos_pairs, n_neg_pairs)
    perm_p = _paired_sign_flip_pvalue(non_tie_gains, seed=seed)

    # Catch systematic collapse on ANY multi-seed family (K_f >= 2 and ALL seeds lost!)
    collapsed_families = [
        fam for fam, glist in family_deltas.items()
        if len(glist) >= 2 and all(g < -abs(tol) for g in glist)
    ]

    if effective_non_tie < min_effective_pairs:
        warnings.append(
            f"UNDERPOWERED_NON_TIE_PAIRS: only {effective_non_tie} non-tie paired observations "
            f"(minimum required: {min_effective_pairs}). Run more seeds before promoting!"
        )

    ci_floor = 0.0 if strict_ci else -abs(noise_leeway)
    ci_ok = (ci_low > 0.0) if strict_ci else (ci_low >= ci_floor - 1e-12)
    passed = (
        len(missing) == 0
        and (allow_unpaired_means or len(unequal_replicate_cases) == 0)
        and len(anchor_failures) == 0
        and len(collapsed_families) == 0
        and effective_non_tie >= min_effective_pairs
        and perm_p <= max_perm_pvalue + 1e-12
        and mean_gain > min_detectable_effect + 1e-12
        and ci_ok
    )
    return {
        "eval_mode": "stochastic",
        "passed": passed,
        "shared_cases": len(shared_keys),
        "total_paired_samples": len(all_pair_gains),
        "effective_non_tie_pairs": effective_non_tie,
        "min_effective_pairs": min_effective_pairs,
        "missing_cases": missing,
        "unequal_replicate_cases": unequal_replicate_cases,
        "anchor_failures": anchor_failures,
        "collapsed_families": collapsed_families,
        "mean_paired_gain": round(mean_gain, 6),
        "stderr": round(stderr, 6),
        "ci_level": ci_level,
        "ci_low": round(ci_low, 6),
        "ci_high": round(ci_high, 6),
        "paired_wins": n_pos_pairs,
        "paired_losses": n_neg_pairs,
        "sign_test_pvalue": round(sign_p, 6),
        "paired_perm_pvalue": round(perm_p, 6),
        "max_perm_pvalue": max_perm_pvalue,
        "improved_count": len(improved_cases),
        "regressed_count": len(regressed_cases),
        "regressed_cases": regressed_cases,
        "fragile_cases_for_drs": fragile,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Objective & Pareto Math Helpers
# ---------------------------------------------------------------------------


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
    qa, qb = float(a["quality"]), float(b["quality"])
    sa, sb = float(a["speed_s"]), float(b["speed_s"])
    q_ge = (qa >= qb) if direction == "maximize" else (qa <= qb)
    q_gt = (qa > qb) if direction == "maximize" else (qa < qb)
    return q_ge and sa <= sb and (q_gt or sa < sb)


def update_pareto_front(
    front: list[dict[str, Any]],
    candidate_pt: dict[str, Any],
    direction: str,
    max_points: int = 32,
) -> tuple[list[dict[str, Any]], bool]:
    filtered = [p for p in front if p.get("candidate") != candidate_pt["candidate"]]
    if any(_dominates(p, candidate_pt, direction) for p in filtered):
        return front, False
    survivors = [p for p in filtered if not _dominates(candidate_pt, p, direction)]
    survivors.append(candidate_pt)
    survivors.sort(
        key=lambda p: (-float(p["quality"]) if direction == "maximize" else float(p["quality"]), float(p["speed_s"]))
    )
    return survivors[:max_points], True


def compute_active_lessons(
    work_root: Path,
    current_gen: int,
    decay_base: float = 0.85,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    lessons_path = work_root / "evoskill_lessons.json"
    if not lessons_path.is_file():
        return [], []
    data = json.loads(lessons_path.read_text(encoding="utf-8"))
    pos_out = []
    for item in data.get("lessons", []):
        v_gen = int(item.get("verified_at_gen", 0))
        age = max(0, current_gen - v_gen)
        eff = round(float(item["holdout_gain"]) * (decay_base ** age), 6)
        enriched = dict(item)
        enriched["gen_age"] = age
        enriched["effective_gain"] = eff
        pos_out.append(enriched)
    pos_out.sort(key=lambda x: (x["effective_gain"], x["updated_utc"]), reverse=True)
    falsified = list(data.get("falsified_mechanisms", []))
    return pos_out, falsified


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------


def cmd_init(args: argparse.Namespace) -> int:
    try:
        validate_safe_identifier(args.base_tag, "--base-tag")
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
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

    profile = args.profile
    if profile == "auto":
        profile = "lite" if len(lanes_spec) == 1 else "full"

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
    base_pc_raw = load_per_case_raw(args.baseline_per_case_json)
    base_pc_sha = compute_per_case_sha256(base_pc_raw)
    anchors = [a.strip() for a in (args.anchor_cases or "").split(",") if a.strip()]

    with workspace_lock(work_root):
        (work_root / "verdicts").mkdir(parents=True, exist_ok=True)
        lanes_dir = work_root / "lanes"
        archive_dir = work_root / "archive"

        base_snap = archive_dir / args.base_tag / "code"
        copy_clean_tree(base_dir, base_snap, include_weights=inc_w, hardlink_immutable=False, make_writable=True)

        lane_entries: dict[str, dict[str, Any]] = {}
        for lname, lfiles in lanes_spec.items():
            dst = lanes_dir / lname / "code"
            copy_clean_tree(base_snap, dst, include_weights=inc_w, hardlink_immutable=False, make_writable=True)
            lane_entries[lname] = {"code_dir": str(dst), "allowlist": lfiles}

        fused_dst = lanes_dir / "fused" / "code"
        copy_clean_tree(base_snap, fused_dst, include_weights=inc_w, hardlink_immutable=False, make_writable=True)
        seal_archive_readonly(base_snap, include_weights=inc_w)

        manifest = {
            "schema_version": "dual-swarm-manifest-v1.4",
            "created_utc": utc_now(),
            "profile": profile,
            "eval_mode": args.eval_mode,
            "anchor_cases": anchors,
            "direction": args.direction,
            "include_weights": inc_w,
            "objective_aligned": False,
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
                "code_file_count": base_cnt,
                "code_sha256": base_sha,
                "per_case_sha256": base_pc_sha,
                "holdout_evals_after": 0,
                "overrides_used": [],
                "axes": [],
                "reason": f"Initialized Dual-Swarm Ratchet v1.4 workspace (profile={profile}, eval_mode={args.eval_mode})",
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
                "schema_version": "dual-swarm-crowns-v1.4",
                "updated_utc": utc_now(),
                "profile": profile,
                "eval_mode": args.eval_mode,
                "direction": args.direction,
                "quarantine_streak_threshold": 3,
                "utility_decay": 0.90,
                "min_utility_threshold": 1e-5,
                "max_stagnant_rounds": 4,
                "max_holdout_evals": args.max_holdout_evals,
                "holdout_evals_since_reanchor": 0,
                "evaluated_rounds": 0,
                "infra_skip_count": 0,
                "stagnant_rounds": 0,
                "ema_marginal_utility": None,
                "objective_mismatch_alert": False,
                "recommended_phase": "ALIGN_OBJECTIVE_FIRST",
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
                "schema_version": "dgm-lineage-v1.4",
                "updated_utc": utc_now(),
                "direction": args.direction,
                "noise_leeway": args.noise_leeway,
                "head_id": args.base_tag,
                "head_generation": 0,
                "baseline_reanchor_history": [],
                "nodes": {
                    args.base_tag: {
                        "node_id": args.base_tag,
                        "parent_id": None,
                        "role": "HEAD",
                        "generation": 0,
                        "quality": args.base_quality,
                        "speed_s": args.base_speed_s,
                        "code_file_count": base_cnt,
                        "code_sha256": base_sha,
                        "per_case_sha256": base_pc_sha,
                        "children_count": 0,
                        "snapshot_dir": str(base_snap),
                        "per_case_raw": base_pc_raw,
                        "per_case": flatten_per_case_means(base_pc_raw),
                        "created_utc": utc_now(),
                    }
                },
            }
            atomic_write_json(dgm_path, dgm)

        lessons_path = work_root / "evoskill_lessons.json"
        if not lessons_path.exists():
            atomic_write_json(
                lessons_path,
                {
                    "schema_version": "evoskill-v1.4",
                    "max_lessons": 15,
                    "max_falsified": 20,
                    "staleness_decay": 0.85,
                    "lessons": [],
                    "falsified_mechanisms": [],
                },
            )

        pred_path = work_root / "prediction_ledger.json"
        if not pred_path.exists():
            init_pred: dict[str, Any] = {
                "schema_version": "prediction-calibration-v1.4",
                "reconciled_count": 0,
                "coverage_rate": None,
                "mean_signed_error": None,
                "optimism_bias_alert": False,
                "calibration_poor_alert": False,
                "predictions": [],
                "revision_history": [],
            }
            init_pred["integrity_sha256"] = compute_prediction_integrity_sha(init_pred)
            atomic_write_json(pred_path, init_pred)

    print(
        f"=== DUAL-SWARM v1.4 INIT [OK] profile={profile} eval_mode={args.eval_mode} "
        f"lanes={list(lane_entries.keys())} base_files={base_cnt} (Next: run 'align-objective') ==="
    )
    return 0


# ---------------------------------------------------------------------------
# v1.4 Upgrade #1: Objective Alignment & External Transfer Probe Gate
# ---------------------------------------------------------------------------


def _parse_component_spec(raw: str) -> dict[str, Any]:
    """Parse 'name:weight=0.69,headroom=25,role=speed,observable=online_only' (or current=...,ceiling=...)."""
    if ":" not in raw:
        raise ValueError(f"Invalid --component '{raw}': expected 'name:weight=...,headroom=...'")
    name, kv_str = raw.split(":", 1)
    comp: dict[str, Any] = {
        "name": name.strip(),
        "role": "quality",          # quality | speed | other
        "observable": "local",      # local | online_only
        "kind": "absolute",         # absolute | relative_rank
    }
    for tok in kv_str.split(","):
        if "=" not in tok:
            continue
        k, v = tok.split("=", 1)
        k, v = k.strip(), v.strip()
        if k in ("weight", "headroom", "current", "ceiling"):
            comp[k] = float(v)
        else:
            comp[k] = v
    if "headroom" not in comp and "current" in comp and "ceiling" in comp:
        comp["headroom"] = abs(float(comp["ceiling"]) - float(comp["current"]))
    if "weight" not in comp or "headroom" not in comp:
        raise ValueError(
            f"Component '{name}' must specify weight=<float> and either headroom=<float> or current=...,ceiling=..."
        )
    return comp


def cmd_align_objective(args: argparse.Namespace) -> int:
    """Register true scoring formula sensitivity & detect low-leverage optimization traps."""
    work_root = Path(args.work_root).resolve()
    manifest_path = work_root / "MANIFEST.json"
    crowns_path = work_root / "pareto_crowns.json"
    align_path = work_root / "objective_alignment.json"

    comps: list[dict[str, Any]] = []
    if args.spec_json:
        loaded = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
        comps.extend(loaded["components"] if isinstance(loaded, dict) else loaded)
    for raw in args.component or []:
        comps.append(_parse_component_spec(raw))
    if not comps:
        print("[ERROR] Provide at least one --component or --spec-json", file=sys.stderr)
        return 2

    total_extractable = 0.0
    for c in comps:
        max_pts = abs(float(c["weight"])) * max(0.0, float(c["headroom"]))
        c["max_extractable_pts"] = round(max_pts, 6)
        total_extractable += max_pts

    low_leverage_traps: list[str] = []
    unobservable_dominant: list[str] = []
    speed_share = 0.0
    quality_share = 0.0

    for c in comps:
        share = (c["max_extractable_pts"] / total_extractable) if total_extractable > 1e-12 else 0.0
        c["leverage_share"] = round(share, 4)
        role = str(c.get("role", "quality"))
        if role == "speed":
            speed_share += share
        elif role == "quality":
            quality_share += share

        if share < 0.05:
            c["classification"] = "LOW_LEVERAGE_TRAP"
            low_leverage_traps.append(c["name"])
        elif share >= 0.40:
            c["classification"] = "DOMINANT_LEVER"
        else:
            c["classification"] = "SECONDARY_LEVER"

        if (c.get("observable") == "online_only" or c.get("kind") == "relative_rank") and share >= 0.25:
            unobservable_dominant.append(c["name"])

    comps.sort(key=lambda x: x["max_extractable_pts"], reverse=True)
    dominant = comps[0]["name"]

    directives: list[str] = [f"Primary optimization lever: '{dominant}' ({comps[0]['leverage_share']*100:.1f}% of remaining points)."]
    if low_leverage_traps:
        directives.append(
            f"LOW_LEVERAGE_TRAP on {low_leverage_traps} (<5% share): DO NOT add latency, complexity, or risk chasing these axes!"
        )
    if unobservable_dominant:
        directives.append(
            f"UNOBSERVABLE_DOMINANT_AXIS on {unobservable_dominant}: local benchmarks CANNOT predict external rank/gateway behavior. "
            f"Reserve >=2 early external submissions as A/B probes and run `probe-transfer`!"
        )

    with workspace_lock(work_root):
        prev_probes = []
        if align_path.is_file():
            prev_probes = json.loads(align_path.read_text(encoding="utf-8")).get("external_probes", [])
        payload = {
            "schema_version": "objective-alignment-v1.4",
            "updated_utc": utc_now(),
            "formula_summary": args.formula,
            "total_extractable_pts": round(total_extractable, 4),
            "quality_leverage_share": round(quality_share, 4),
            "speed_leverage_share": round(speed_share, 4),
            "dominant_lever": dominant,
            "low_leverage_traps": low_leverage_traps,
            "unobservable_dominant_axes": unobservable_dominant,
            "requires_external_ab_probe": len(unobservable_dominant) > 0,
            "strict_tradeoff": bool(args.strict_tradeoff),
            "objective_mismatch_alert": False,
            "directives": directives,
            "components": comps,
            "external_probes": prev_probes,
        }
        atomic_write_json(align_path, payload)

        if manifest_path.is_file():
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            m["objective_aligned"] = True
            atomic_write_json(manifest_path, m)
        if crowns_path.is_file():
            c = json.loads(crowns_path.read_text(encoding="utf-8"))
            c["objective_mismatch_alert"] = False
            if c.get("recommended_phase") in ("ALIGN_OBJECTIVE_FIRST", "REALIGN_OBJECTIVE"):
                c["recommended_phase"] = "BRS_BROAD"
            atomic_write_json(crowns_path, c)

    print(
        f"=== ALIGN-OBJECTIVE v1.4 [OK] dominant={dominant} ({comps[0]['leverage_share']*100:.1f}%) "
        f"traps={low_leverage_traps} external_probe_required={len(unobservable_dominant) > 0} ==="
    )
    for d in directives:
        print(f"  * {d}")
    return 0


def cmd_probe_transfer(args: argparse.Namespace) -> int:
    """Record local-delta -> external-delta conversion and halt on objective mismatch."""
    try:
        validate_safe_identifier(args.candidate, "--candidate")
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    work_root = Path(args.work_root).resolve()
    align_path = work_root / "objective_alignment.json"
    crowns_path = work_root / "pareto_crowns.json"

    with workspace_lock(work_root):
        data = (
            json.loads(align_path.read_text(encoding="utf-8"))
            if align_path.is_file()
            else {"schema_version": "objective-alignment-v1.4", "external_probes": []}
        )
        probes: list[dict[str, Any]] = data.get("external_probes", [])
        ratio = (
            round(args.external_delta / args.local_delta, 4)
            if abs(args.local_delta) > 1e-9
            else None
        )
        mismatch = args.local_delta > 0 and args.external_delta <= 0.0
        rec = {
            "timestamp_utc": utc_now(),
            "candidate": args.candidate,
            "reference": args.reference,
            "local_delta": args.local_delta,
            "external_delta": args.external_delta,
            "external_score": args.external_score,
            "transfer_ratio": ratio,
            "mismatch_detected": mismatch,
            "notes": args.notes,
        }
        probes.append(rec)
        data["external_probes"] = probes
        data["latest_transfer_ratio"] = ratio
        data["objective_mismatch_alert"] = mismatch
        atomic_write_json(align_path, data)

        if crowns_path.is_file():
            c = json.loads(crowns_path.read_text(encoding="utf-8"))
            c["objective_mismatch_alert"] = mismatch
            if mismatch:
                c["recommended_phase"] = "REALIGN_OBJECTIVE"
            atomic_write_json(crowns_path, c)

    status = "MISMATCH_ALERT" if mismatch else "OK"
    print(
        f"=== PROBE-TRANSFER [{status}] candidate={args.candidate} local_delta={args.local_delta} "
        f"external_delta={args.external_delta} transfer_ratio={ratio} ==="
    )
    return 1 if (mismatch and args.fail_on_mismatch) else 0


# ---------------------------------------------------------------------------
# v1.4 Upgrade #5: Prediction Calibration Ledger (Anti-Hype Guardrail)
# ---------------------------------------------------------------------------


def _recompute_prediction_stats(pdata: dict[str, Any], direction: str = "maximize") -> None:
    done = [p for p in pdata.get("predictions", []) if p.get("actual") is not None]
    pdata["reconciled_count"] = len(done)
    if not done:
        pdata["coverage_rate"] = None
        pdata["mean_signed_error"] = None
        pdata["optimism_bias_alert"] = False
        pdata["calibration_poor_alert"] = False
        return
    cov = sum(1 for p in done if p.get("in_interval")) / len(done)
    mse = sum(float(p["signed_error"]) for p in done) / len(done)
    pdata["coverage_rate"] = round(cov, 4)
    pdata["mean_signed_error"] = round(mse, 4)

    def _is_opt_miss(p: dict[str, Any]) -> bool:
        return bool(p["actual"] < p["low"]) if direction == "maximize" else bool(p["actual"] > p["high"])

    recent_opt = _is_opt_miss(done[-1]) or (cov < 0.50 and any(_is_opt_miss(p) for p in done[-2:]))
    pdata["optimism_bias_alert"] = bool(recent_opt)
    pdata["calibration_poor_alert"] = bool(len(done) >= 2 and cov < 0.50)


def cmd_predict_external(args: argparse.Namespace) -> int:
    try:
        validate_safe_identifier(args.candidate, "--candidate")
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    work_root = Path(args.work_root).resolve()
    pred_path = work_root / "prediction_ledger.json"
    align_path = work_root / "objective_alignment.json"
    crowns_path = work_root / "pareto_crowns.json"

    if args.high < args.low:
        print(f"[ERROR] --high ({args.high}) must be >= --low ({args.low})", file=sys.stderr)
        return 2

    with workspace_lock(work_root):
        direction = "maximize"
        if crowns_path.is_file():
            direction = json.loads(crowns_path.read_text(encoding="utf-8")).get("direction", "maximize")
        pdata = (
            json.loads(pred_path.read_text(encoding="utf-8"))
            if pred_path.is_file()
            else {"reconciled_count": 0, "optimism_bias_alert": False, "predictions": [], "revision_history": []}
        )
        if "integrity_sha256" in pdata and pdata["integrity_sha256"] != compute_prediction_integrity_sha(pdata):
            print("[ERROR] prediction_ledger.json integrity_sha256 mismatch (out-of-band tamper detected)!", file=sys.stderr)
            return 2
        _recompute_prediction_stats(pdata, direction=direction)

        # Immutable reconciled entries: NEVER allow overwriting an already-reconciled prediction!
        existing = next((p for p in pdata.get("predictions", []) if p.get("candidate") == args.candidate), None)
        if existing is not None and existing.get("actual") is not None:
            print(
                f"[REJECT] Prediction for candidate '{args.candidate}' is already reconciled "
                f"(actual={existing['actual']}, band=[{existing['low']}, {existing['high']}]) and IMMUTABLE! "
                f"Post-hoc rewriting of reconciled predictions is forbidden.",
                file=sys.stderr,
            )
            return 2

        unobs = [u.strip() for u in (args.unobservable_factors or "").split(",") if u.strip()]
        if align_path.is_file():
            adata = json.loads(align_path.read_text(encoding="utf-8"))
            for ax in adata.get("unobservable_dominant_axes", []):
                if ax not in unobs:
                    unobs.append(ax)

        reconciled_n = int(pdata.get("reconciled_count", 0))
        cov_rate = pdata.get("coverage_rate")
        has_unobs = len(unobs) > 0
        poor_calib = bool(pdata.get("optimism_bias_alert") or pdata.get("calibration_poor_alert") or (cov_rate is not None and cov_rate < 0.50))
        if args.point is not None and (has_unobs or reconciled_n < 2 or poor_calib):
            print(
                f"[REJECT] Point estimate ({args.point}) FORBIDDEN when unobservable external factors exist ({unobs}), "
                f"<2 reconciled anchors exist (have {reconciled_n}), or interval coverage is <50% / biased "
                f"(coverage={cov_rate}, optimism_alert={pdata.get('optimism_bias_alert')}). Report [low, high] interval only!",
                file=sys.stderr,
            )
            return 2

        width = args.high - args.low
        mag = max(abs(args.low), abs(args.high))
        scale_ref = mag if mag > 1e-12 else 1.0
        if has_unobs:
            if args.min_unobservable_width is not None:
                min_width = float(args.min_unobservable_width)
            else:
                min_width = float(args.min_rel_unobservable_width) * scale_ref
            if pdata.get("optimism_bias_alert") or pdata.get("calibration_poor_alert"):
                min_width *= 1.5
            if width < min_width - 1e-9 * scale_ref:
                print(
                    f"[REJECT] Interval [{args.low}, {args.high}] (width={width:.6g}) is overconfidently narrow "
                    f"given unobservable factors {unobs} (scale={scale_ref:.6g}); minimum required width is {min_width:.6g}.",
                    file=sys.stderr,
                )
                return 2

        if existing is not None:
            pdata.setdefault("revision_history", []).append(dict(existing))

        rec = {
            "candidate": args.candidate,
            "predicted_utc": utc_now(),
            "low": args.low,
            "high": args.high,
            "point": args.point,
            "basis": args.basis,
            "unobservable_factors": unobs,
            "actual": None,
            "in_interval": None,
            "signed_error": None,
        }
        preds = [p for p in pdata.get("predictions", []) if p.get("candidate") != args.candidate]
        preds.append(rec)
        pdata["predictions"] = preds
        _recompute_prediction_stats(pdata, direction=direction)
        pdata["integrity_sha256"] = compute_prediction_integrity_sha(pdata)
        atomic_write_json(pred_path, pdata)

    print(
        f"=== PREDICT-EXTERNAL [OK] candidate={args.candidate} interval=[{args.low}, {args.high}] "
        f"unobservable={unobs} ==="
    )
    return 0


def cmd_reconcile_external(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    pred_path = work_root / "prediction_ledger.json"
    crowns_path = work_root / "pareto_crowns.json"
    with workspace_lock(work_root):
        if not pred_path.is_file():
            print(f"[ERROR] {pred_path} not found", file=sys.stderr)
            return 2
        direction = "maximize"
        if crowns_path.is_file():
            direction = json.loads(crowns_path.read_text(encoding="utf-8")).get("direction", "maximize")
        pdata = json.loads(pred_path.read_text(encoding="utf-8"))
        if "integrity_sha256" in pdata and pdata["integrity_sha256"] != compute_prediction_integrity_sha(pdata):
            print("[ERROR] prediction_ledger.json integrity_sha256 mismatch (out-of-band tamper detected)!", file=sys.stderr)
            return 2
        matched = None
        for p in pdata.get("predictions", []):
            if p.get("candidate") == args.candidate:
                matched = p
                break
        if matched is None:
            print(f"[ERROR] No recorded prediction for candidate '{args.candidate}'", file=sys.stderr)
            return 2
        if matched.get("actual") is not None and not args.allow_reconcile_update:
            print(
                f"[REJECT] Candidate '{args.candidate}' was already reconciled (actual={matched['actual']}). "
                f"Pass --allow-reconcile-update only if correcting a typo in the official final leaderboard score.",
                file=sys.stderr,
            )
            return 2
        if matched.get("actual") is not None and args.allow_reconcile_update:
            superseded = dict(matched)
            superseded["superseded_utc"] = utc_now()
            superseded["superseded_reason"] = "allow_reconcile_update"
            pdata.setdefault("revision_history", []).append(superseded)

        mid = matched["point"] if matched.get("point") is not None else 0.5 * (matched["low"] + matched["high"])
        matched["actual"] = args.actual
        matched["reconciled_utc"] = utc_now()
        matched["in_interval"] = bool(matched["low"] <= args.actual <= matched["high"])
        matched["signed_error"] = round(args.actual - mid, 4)
        matched["notes"] = args.notes

        _recompute_prediction_stats(pdata, direction=direction)
        pdata["integrity_sha256"] = compute_prediction_integrity_sha(pdata)
        atomic_write_json(pred_path, pdata)

    opt_miss = (args.actual < matched["low"]) if direction == "maximize" else (args.actual > matched["high"])
    tag = "IN_BAND" if matched["in_interval"] else ("OPTIMISM_MISS" if opt_miss else "MISS_CONSERVATIVE")
    print(
        f"=== RECONCILE-EXTERNAL [{tag}] candidate={args.candidate} actual={args.actual} "
        f"band=[{matched['low']}, {matched['high']}] err={matched['signed_error']} "
        f"coverage={pdata['coverage_rate']} optimism_alert={pdata['optimism_bias_alert']} ==="
    )
    return 0


# ---------------------------------------------------------------------------
# Watchdog, Fuse, Reconfigure & Gate-Replay
# ---------------------------------------------------------------------------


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
    try:
        validate_safe_identifier(args.out_lane, "--out-lane")
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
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
        f"=== FUSE v1.4 [OK] parent={manifest.get('active_parent_node')} out={out_dir} "
        f"lanes={selected} changed_files={len(fused_files)} ({fused_files}) ==="
    )
    return 0


def cmd_reconfigure_lanes(args: argparse.Namespace) -> int:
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
        manifest["profile"] = "lite" if len(lanes_spec) == 1 else "full"
        manifest["active_parent_file_digests"] = parent_digests
        atomic_write_json(manifest_path, manifest)

    print(f"=== RECONFIGURE-LANES [OK] parent={manifest['active_parent_node']} lanes={list(lanes_spec.keys())} ===")
    return 0


def cmd_gate_replay(args: argparse.Namespace) -> int:
    base_raw = load_per_case_raw(args.baseline_per_case_json)
    cand_raw = load_per_case_raw(args.per_case_json)
    assert base_raw is not None and cand_raw is not None
    anchors = [a.strip() for a in (args.anchor_cases or "").split(",") if a.strip()]
    verdict = evaluate_per_case_gate(
        base_raw,
        cand_raw,
        direction=args.direction,
        eval_mode=args.eval_mode,
        tol=args.case_tol,
        anchor_cases=anchors,
        ci_level=args.ci_level,
        bootstrap_samples=args.bootstrap_samples,
        min_detectable_effect=args.min_detectable_effect,
        noise_leeway=args.noise_leeway,
        strict_ci=args.strict_ci,
        min_effective_pairs=args.min_effective_pairs,
        max_perm_pvalue=args.max_perm_pvalue,
        allow_unpaired_means=args.allow_unpaired_means,
    )
    if args.out:
        atomic_write_json(Path(args.out), verdict)
    tag = "PASS" if verdict["passed"] else "FAIL"
    extra = (
        f"mean_gain={verdict['mean_paired_gain']} CI=[{verdict['ci_low']}, {verdict['ci_high']}] "
        f"eff_pairs={verdict['effective_non_tie_pairs']} p_perm={verdict['paired_perm_pvalue']}"
        if verdict["eval_mode"] == "stochastic"
        else f"improved={verdict['improved_count']} regressed={verdict['regressed_count']}"
    )
    print(
        f"=== GATE-REPLAY v1.4 [{tag}] mode={verdict['eval_mode']} shared={verdict['shared_cases']} "
        f"{extra} fragile_drs={verdict['fragile_cases_for_drs']} ==="
    )
    for w in verdict.get("warnings", []):
        print(f"  [WARN] {w}", file=sys.stderr)
    return 0 if verdict["passed"] else 1


def _normalize_axis_token(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")


def _verify_and_read_ledger(ledger_path: Path) -> tuple[int, str, list[dict[str, Any]]]:
    lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    prev_hash = "0" * 64
    entries: list[dict[str, Any]] = []
    for idx, ln in enumerate(lines):
        obj = json.loads(ln)
        if obj.get("seq") != idx:
            raise RuntimeError(f"Ledger sequence discontinuity at line {idx}: got seq={obj.get('seq')}!")
        if obj.get("prev_hash") != prev_hash:
            raise RuntimeError(f"Ledger hash-chain broken at seq={idx}!")
        saved_hash = obj.pop("entry_hash", "")
        calc_hash = sha256_json_line(obj)
        if saved_hash != calc_hash:
            raise RuntimeError(f"Ledger tamper detected at seq={idx}!")
        obj["entry_hash"] = saved_hash
        entries.append(obj)
        prev_hash = saved_hash
    return len(lines), prev_hash, entries


def cmd_hash_tree(args: argparse.Namespace) -> int:
    """Compute canonical tree SHA-256 for evaluation-time --expected-code-sha256 binding."""
    target = Path(args.path).resolve()
    if not target.exists():
        print(f"[ERROR] --path not found: {target}", file=sys.stderr)
        return 2
    cnt, sha = compute_path_sha256(target, include_weights=bool(args.include_weights))
    if args.json:
        print(json.dumps({"path": str(target), "file_count": cnt, "code_sha256": sha}, ensure_ascii=False))
    else:
        print(sha)
    return 0


def _audit_state_against_ledger(
    work_root: Path,
    manifest: dict[str, Any],
    dgm: dict[str, Any],
    crowns: dict[str, Any],
    entries: list[dict[str, Any]],
) -> list[str]:
    inc_w = bool(manifest.get("include_weights", False))
    violations: list[str] = []
    expected_head = entries[0]["candidate"]
    latest_node_ledger: dict[str, dict[str, Any]] = {}
    valid_promoted_candidates: set[str] = set()
    replayed_streaks: dict[str, int] = {}

    for e in entries:
        st = e.get("status")
        cand = e.get("candidate")
        e_axes = e.get("axes") or []
        if st in ("GENESIS", "PASS", "ADJUDICATED_PASS", "PARETO_PASS", "STEPPING_STONE"):
            valid_promoted_candidates.add(cand)
            latest_node_ledger[cand] = e
        if st in ("PASS", "ADJUDICATED_PASS", "PARETO_PASS"):
            for ax in e_axes:
                replayed_streaks[str(ax)] = 0
        elif st == "REJECT":
            for ax in e_axes:
                replayed_streaks[str(ax)] = replayed_streaks.get(str(ax), 0) + 1

        if st == "GENESIS":
            expected_head = cand
        elif st in ("PASS", "ADJUDICATED_PASS") and e.get("advanced_head", True):
            expected_head = cand
        elif st == "REJECT" and e.get("rejected_snapshot_dir"):
            rdir = Path(e["rejected_snapshot_dir"])
            if not rdir.is_dir():
                violations.append(f"rejected archive snapshot missing for seq={e['seq']} ('{cand}'): {rdir}")
            elif e.get("code_sha256"):
                _, rsha = compute_path_sha256(rdir, include_weights=inc_w)
                if rsha != e["code_sha256"]:
                    violations.append(
                        f"rejected archive snapshot tampered for seq={e['seq']} ('{cand}'): live={rsha[:16]} != ledger={e['code_sha256'][:16]}"
                    )

    if dgm.get("head_id") != expected_head:
        violations.append(
            f"dgm_archive.json head_id='{dgm.get('head_id')}' != ledger-derived head='{expected_head}' (out-of-band tamper!)"
        )

    for nid, nspec in dgm.get("nodes", {}).items():
        if nid not in valid_promoted_candidates:
            violations.append(f"dgm_archive.json node '{nid}' has no valid promotion entry in rsi_ledger.jsonl")
            continue
        le = latest_node_ledger[nid]
        if nspec.get("quality") != le.get("quality"):
            violations.append(
                f"dgm_archive.json quality tampered for '{nid}': dgm={nspec.get('quality')} != ledger={le.get('quality')}"
            )
        if nspec.get("speed_s") != le.get("speed_s"):
            violations.append(
                f"dgm_archive.json speed_s tampered for '{nid}': dgm={nspec.get('speed_s')} != ledger={le.get('speed_s')}"
            )
        if "per_case_sha256" in le:
            live_pc_sha = compute_per_case_sha256(nspec.get("per_case_raw"))
            if live_pc_sha != le.get("per_case_sha256"):
                violations.append(
                    f"dgm_archive.json per_case_raw tampered for '{nid}': live={str(live_pc_sha)[:16]} != ledger={str(le.get('per_case_sha256'))[:16]}"
                )
            expected_means = flatten_per_case_means(nspec.get("per_case_raw"))
            if expected_means != nspec.get("per_case"):
                violations.append(f"dgm_archive.json per_case summary mismatch vs per_case_raw for '{nid}'")

        sdir = Path(nspec.get("snapshot_dir", ""))
        if not sdir.is_dir():
            violations.append(f"archive snapshot missing for node '{nid}': {sdir}")
            continue
        live_cnt, live_sha = compute_path_sha256(sdir, include_weights=inc_w)
        rec_sha = nspec.get("code_sha256")
        led_sha = le.get("code_sha256")
        if rec_sha and live_sha != rec_sha:
            violations.append(f"archive snapshot tampered for '{nid}': live={live_sha[:16]} != dgm={rec_sha[:16]}")
        if led_sha and live_sha != led_sha:
            violations.append(f"archive snapshot mismatch vs ledger for '{nid}': live={live_sha[:16]} != ledger={led_sha[:16]}")
        if nspec.get("code_file_count") is not None and live_cnt != int(nspec["code_file_count"]):
            violations.append(f"archive file count changed for '{nid}': live={live_cnt} != recorded={nspec['code_file_count']}")

    for crown_key in ("max_quality_crown", "max_speed_crown"):
        ck = crowns.get(crown_key)
        if ck and ck.get("candidate") not in valid_promoted_candidates:
            violations.append(f"pareto_crowns.json {crown_key} references unverified candidate '{ck.get('candidate')}'")

    # Verify pareto_crowns.json quarantine streaks & holdout reuse counter against ledger replay (P1-5)
    thresh = int(crowns.get("quarantine_streak_threshold", 3))
    exp_quarantined = sorted(ax for ax, cnt in replayed_streaks.items() if cnt >= thresh)
    actual_quarantined = sorted(str(ax) for ax in (crowns.get("quarantined_axes") or []))
    if actual_quarantined != exp_quarantined:
        violations.append(
            f"pareto_crowns.json quarantined_axes={actual_quarantined} != ledger-derived {exp_quarantined} (out-of-band tamper!)"
        )
    actual_streaks = crowns.get("axis_failure_streaks") or {}
    for ax, exp_cnt in replayed_streaks.items():
        if int(actual_streaks.get(ax, -1)) != exp_cnt:
            violations.append(
                f"pareto_crowns.json axis_failure_streaks['{ax}']={actual_streaks.get(ax)} != ledger-derived {exp_cnt}"
            )
    if entries and "holdout_evals_after" in entries[-1]:
        exp_holdout = int(entries[-1]["holdout_evals_after"])
        act_holdout = crowns.get("holdout_evals_since_reanchor")
        if act_holdout is None or int(act_holdout) != exp_holdout:
            violations.append(
                f"pareto_crowns.json holdout_evals_since_reanchor={act_holdout} != ledger-derived {exp_holdout} (out-of-band tamper!)"
            )

    pred_path = work_root / "prediction_ledger.json"
    if pred_path.is_file():
        pdata = json.loads(pred_path.read_text(encoding="utf-8"))
        if "integrity_sha256" in pdata and pdata["integrity_sha256"] != compute_prediction_integrity_sha(pdata):
            violations.append("prediction_ledger.json integrity_sha256 mismatch (out-of-band tamper!)")

    return violations


def cmd_verify_ledger(args: argparse.Namespace) -> int:
    """Forensically verify hash-chain, archived code SHA-256 digests, baseline vectors, and DGM/prediction parity."""
    work_root = Path(args.work_root).resolve()
    ledger_path = work_root / "rsi_ledger.jsonl"
    dgm_path = work_root / "dgm_archive.json"
    crowns_path = work_root / "pareto_crowns.json"
    manifest_path = work_root / "MANIFEST.json"

    for req in (ledger_path, dgm_path, crowns_path, manifest_path):
        if not req.is_file():
            print(f"[ERROR] Missing state file: {req}", file=sys.stderr)
            return 2

    try:
        count, tip_hash, entries = _verify_and_read_ledger(ledger_path)
    except RuntimeError as exc:
        print(f"=== VERIFY-LEDGER [FAIL] {exc} ===", file=sys.stderr)
        return 2

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dgm = json.loads(dgm_path.read_text(encoding="utf-8"))
    crowns = json.loads(crowns_path.read_text(encoding="utf-8"))

    violations = _audit_state_against_ledger(work_root, manifest, dgm, crowns, entries)
    if violations:
        print("=== VERIFY-LEDGER [FAIL] ===", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 2

    override_entries = sum(1 for e in entries if e.get("overrides_used"))
    print(
        f"=== VERIFY-LEDGER v1.4 [PASS] entries={count} head={dgm.get('head_id')} "
        f"verified_snapshots={len(dgm.get('nodes', {}))} overrides_audited={override_entries} tip={tip_hash[:16]} ==="
    )
    return 0


def cmd_ledger_record(args: argparse.Namespace) -> int:
    try:
        validate_safe_identifier(args.candidate, "--candidate")
        if args.parent_node:
            validate_safe_identifier(args.parent_node, "--parent-node")
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    work_root = Path(args.work_root).resolve()
    ledger_path = work_root / "rsi_ledger.jsonl"
    crowns_path = work_root / "pareto_crowns.json"
    dgm_path = work_root / "dgm_archive.json"
    manifest_path = work_root / "MANIFEST.json"
    align_path = work_root / "objective_alignment.json"
    lessons_path = work_root / "evoskill_lessons.json"

    if args.status == "ADJUDICATED_PASS":
        if not args.adjudicator.strip() or len(args.adjudication_evidence.strip()) < 16:
            print(
                "[ERROR] --status ADJUDICATED_PASS requires --adjudicator and substantive "
                "--adjudication-evidence (>=16 chars citing multi-seed/domain proof)!",
                file=sys.stderr,
            )
            return 2

    if args.allow_derived_quality and len(args.derived_quality_formula.strip()) < 4:
        print(
            "[ERROR] --allow-derived-quality requires --derived-quality-formula (>=4 chars) documenting how quality is computed!",
            file=sys.stderr,
        )
        return 2

    if args.fresh_seed_confirmed and len(args.fresh_seed_evidence.strip()) < 12 and not args.fresh_per_case_json.strip():
        print(
            "[ERROR] --fresh-seed-confirmed requires --fresh-seed-evidence (>=12 chars) or --fresh-per-case-json!",
            file=sys.stderr,
        )
        return 2

    with workspace_lock(work_root):
        for req in (ledger_path, crowns_path, dgm_path, manifest_path):
            if not req.is_file():
                print(f"[ERROR] Required state file missing: {req} (run 'init' first)", file=sys.stderr)
                return 2

        try:
            seq, prev_hash, prev_entries = _verify_and_read_ledger(ledger_path)
        except RuntimeError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        inc_w = bool(manifest.get("include_weights", False))
        crowns = json.loads(crowns_path.read_text(encoding="utf-8"))
        dgm = json.loads(dgm_path.read_text(encoding="utf-8"))
        align_data = json.loads(align_path.read_text(encoding="utf-8")) if align_path.is_file() else None

        pre_tamper = _audit_state_against_ledger(work_root, manifest, dgm, crowns, prev_entries)
        if pre_tamper:
            print("[REJECT] DGM_STATE_TAMPER_DETECTED before ledger-record:", file=sys.stderr)
            for v in pre_tamper:
                print(f"  - {v}", file=sys.stderr)
            return 2

        if args.require_alignment and not manifest.get("objective_aligned"):
            print("[ERROR] Objective alignment required before ledger-record! Run 'align-objective' first.", file=sys.stderr)
            return 2
        if not manifest.get("objective_aligned"):
            print("  [WARN] objective_alignment.json missing; run 'align-objective' to avoid optimizing low-leverage traps!", file=sys.stderr)

        # Resolve candidate source directory BEFORE ledger hashing so code_sha256 is cryptographically bound!
        if args.snapshot_dir:
            snap_src = Path(args.snapshot_dir).resolve()
        elif len(manifest.get("lanes", {})) == 1 and manifest.get("profile") == "lite":
            only_lane = next(iter(manifest["lanes"].values()))
            snap_src = Path(only_lane["code_dir"])
        else:
            snap_src = Path(manifest["fused_code_dir"])

        cand_file_cnt, cand_code_sha = (
            compute_path_sha256(snap_src, include_weights=inc_w) if snap_src.is_dir() else (0, None)
        )
        if args.expected_code_sha256:
            exp_sha = args.expected_code_sha256.strip().lower()
            if (cand_code_sha or "").lower() != exp_sha:
                print(
                    f"[REJECT] Code digest mismatch (TOCTOU detected): candidate dir sha256={cand_code_sha} "
                    f"!= --expected-code-sha256={exp_sha}!",
                    file=sys.stderr,
                )
                return 2

        direction = crowns.get("direction", "maximize")
        eval_mode = args.eval_mode if args.eval_mode != "auto" else manifest.get("eval_mode", "auto")
        anchors = (
            [a.strip() for a in args.anchor_cases.split(",") if a.strip()]
            if args.anchor_cases
            else manifest.get("anchor_cases", [])
        )
        parent_id = args.parent_node or manifest.get("active_parent_node", dgm["head_id"])
        old_head_id = dgm["head_id"]
        head_node = dgm["nodes"][old_head_id]
        head_q = head_node.get("quality")
        head_s = head_node.get("speed_s")
        leeway = float(dgm.get("noise_leeway", 0.005))

        axes = [a.strip() for a in (args.axes or "").split(",") if a.strip()]

        # Programmatic Falsified-Mechanism Collision Guard (P2 #14)
        if axes and lessons_path.is_file() and args.status not in ("REJECT", "INFRA_SKIP") and not args.override_falsified:
            ldata = json.loads(lessons_path.read_text(encoding="utf-8"))
            fals_map: dict[str, str] = {}
            for fm in ldata.get("falsified_mechanisms", []):
                fid = str(fm.get("id", ""))
                if fid:
                    fals_map[_normalize_axis_token(fid)] = fid
                for fax in fm.get("axes", []):
                    nt = _normalize_axis_token(str(fax))
                    if nt:
                        fals_map[nt] = fid or str(fax)
            collisions = [
                f"{ax} -> {fals_map[_normalize_axis_token(ax)]}"
                for ax in axes
                if _normalize_axis_token(ax) in fals_map
            ]
            if collisions:
                print(
                    f"[REJECT] FALSIFIED_MECHANISM_COLLISION: candidate axes collide with proven dead-ends "
                    f"{collisions}! Pass --override-falsified ONLY with a fundamentally new mechanism.",
                    file=sys.stderr,
                )
                return 2

        cand_pc_raw = load_per_case_raw(args.per_case_json)
        if cand_pc_raw is not None and args.status != "INFRA_SKIP" and not args.allow_derived_quality:
            q_ok, agg_candidates = validate_quality_vs_per_case(
                args.quality, cand_pc_raw, rel_tol=args.score_consistency_tol
            )
            if not q_ok:
                print(
                    f"[REJECT] QUALITY_PER_CASE_MISMATCH: self-reported --quality ({args.quality}) contradicts "
                    f"--per-case-json aggregates {agg_candidates} (tol={args.score_consistency_tol}). "
                    f"Pass --allow-derived-quality ONLY if quality is an external non-linear composite.",
                    file=sys.stderr,
                )
                return 2

        # Check Objective Alignment trade-off warning / enforcement (P1 #12)
        alignment_warnings: list[str] = []
        if align_data and head_q is not None and head_s is not None:
            q_share = float(align_data.get("quality_leverage_share", 0.5))
            s_share = float(align_data.get("speed_leverage_share", 0.5))
            q_gain = _signed_quality_gain(args.quality, float(head_q), direction)
            s_slowdown = args.speed_s - float(head_s)
            if q_share < 0.05 and s_share >= 0.40 and q_gain > 0 and s_slowdown > 0.02 * max(float(head_s), 0.1):
                alignment_warnings.append(
                    f"LOW_LEVERAGE_TRADE_WARNING: quality share is only {q_share*100:.1f}% vs speed {s_share*100:.1f}%, "
                    f"yet candidate slowed down by +{s_slowdown:.4f}s!"
                )
            elif s_share < 0.05 and q_share >= 0.40 and s_slowdown < 0 and q_gain < 0:
                alignment_warnings.append(
                    f"LOW_LEVERAGE_TRADE_WARNING: speed share is only {s_share*100:.1f}% vs quality {q_share*100:.1f}%, "
                    f"yet candidate sacrificed quality ({q_gain:.4f}) for low-leverage speed!"
                )
            for w in alignment_warnings:
                print(f"  [WARN] {w}", file=sys.stderr)
            if alignment_warnings and (args.enforce_alignment_tradeoff or align_data.get("strict_tradeoff")):
                if args.status in ("PASS", "ADJUDICATED_PASS"):
                    print(f"[REJECT] Blocked by strict objective-alignment trade-off policy: {alignment_warnings[0]}", file=sys.stderr)
                    return 2

        requested_status = args.status
        effective_status = requested_status
        reason_notes = [args.reason] + alignment_warnings
        per_case_verdict: dict[str, Any] | None = None

        head_pc_raw = (
            head_node.get("per_case_raw")
            or ({k: [float(v)] for k, v in head_node["per_case"].items()} if head_node.get("per_case") else None)
        )
        # P0-1: When HEAD carries a canonical per-case baseline, omitting --per-case-json on promotion is FORBIDDEN!
        if head_pc_raw is not None and cand_pc_raw is None and requested_status in ("PASS", "ADJUDICATED_PASS", "STEPPING_STONE"):
            print(
                f"[REJECT] MISSING_PER_CASE_JSON: HEAD node '{old_head_id}' carries a canonical per-case baseline, "
                f"so --per-case-json is mandatory for status={requested_status}!",
                file=sys.stderr,
            )
            return 2

        # P0-2: Disallow silently overriding HEAD's canonical baseline via --baseline-per-case-json!
        supplied_base_pc = load_per_case_raw(args.baseline_per_case_json) if args.baseline_per_case_json.strip() else None
        overrode_baseline_pc = False
        if supplied_base_pc is not None and head_pc_raw is not None:
            if compute_per_case_sha256(supplied_base_pc) != compute_per_case_sha256(head_pc_raw):
                if not (requested_status == "ADJUDICATED_PASS" and args.allow_quality_reanchor):
                    print(
                        f"[REJECT] BASELINE_PER_CASE_OVERRIDE_FORBIDDEN: supplied --baseline-per-case-json differs "
                        f"from HEAD '{old_head_id}' canonical baseline! Omit --baseline-per-case-json to use HEAD's "
                        f"bound baseline, or use ADJUDICATED_PASS --allow-quality-reanchor when changing benchmark suite.",
                        file=sys.stderr,
                    )
                    return 2
                overrode_baseline_pc = True
        ref_pc_raw = supplied_base_pc if (overrode_baseline_pc or head_pc_raw is None) else head_pc_raw

        # P0-3: When --fresh-per-case-json is provided, ACTUALLY evaluate fresh-seed gate (never accept losing/unpaired files!)
        fresh_pc_raw = load_per_case_raw(args.fresh_per_case_json) if args.fresh_per_case_json.strip() else None
        fresh_base_raw = (
            load_per_case_raw(args.fresh_baseline_per_case_json)
            if args.fresh_baseline_per_case_json.strip()
            else None
        )
        fresh_pc_sha = compute_per_case_sha256(fresh_pc_raw)
        fresh_base_sha = compute_per_case_sha256(fresh_base_raw)
        if fresh_pc_raw is not None:
            if not fresh_pc_raw:
                print("[REJECT] FRESH_SEED_GATE_FAILED: --fresh-per-case-json is empty!", file=sys.stderr)
                return 2
            if fresh_base_raw is None:
                shared_with_head = bool(head_pc_raw) and bool(set(fresh_pc_raw.keys()) & set((head_pc_raw or {}).keys()))
                if not shared_with_head:
                    print(
                        "[REJECT] FRESH_SEED_GATE_FAILED: disjoint --fresh-per-case-json requires paired "
                        "--fresh-baseline-per-case-json so fresh-seed improvement can be verified!",
                        file=sys.stderr,
                    )
                    return 2
                fresh_cmp_base = head_pc_raw
            else:
                fresh_cmp_base = fresh_base_raw
            assert fresh_cmp_base is not None
            fresh_anchors = [a for a in anchors if any(k == a or k.split("@", 1)[0] == a for k in fresh_cmp_base)]
            fresh_verdict = evaluate_per_case_gate(
                fresh_cmp_base,
                fresh_pc_raw,
                direction=direction,
                eval_mode=eval_mode,
                tol=args.case_tol,
                anchor_cases=fresh_anchors,
                noise_leeway=leeway,
                min_effective_pairs=min(args.min_effective_pairs, max(1, len(fresh_pc_raw))),
                max_perm_pvalue=min(0.99, max(1e-4, float(args.max_perm_pvalue))),
            )
            if not fresh_verdict["passed"]:
                print(
                    f"[REJECT] FRESH_SEED_GATE_FAILED: candidate failed fresh-seed confirmation gate "
                    f"(mode={fresh_verdict['eval_mode']}, anchors_failed={fresh_verdict.get('anchor_failures')}, "
                    f"collapsed={fresh_verdict.get('collapsed_families')}, mean_gain={fresh_verdict.get('mean_paired_gain')})!",
                    file=sys.stderr,
                )
                return 2

        # Collect every active override flag so all governance overrides are cryptographically audited in rsi_ledger.jsonl
        overrides_used: list[str] = []
        for flag_name, flag_val in (
            ("allow_derived_quality", args.allow_derived_quality),
            ("allow_quality_reanchor", args.allow_quality_reanchor),
            ("allow_stepping_stone", args.allow_stepping_stone),
            ("enforce_alignment_tradeoff", args.enforce_alignment_tradeoff),
            ("fresh_seed_confirmed", args.fresh_seed_confirmed),
            ("keep_dirty_on_reject", args.keep_dirty_on_reject),
            ("override_anchors", args.override_anchors),
            ("override_baseline_per_case", overrode_baseline_pc),
            ("override_falsified", args.override_falsified),
        ):
            if flag_val:
                overrides_used.append(flag_name)

        # Holdout reuse budget & exact Šidák family-wise error control: alpha_eff = 1 - (1 - alpha_0)^(1 / k)
        holdout_evals = int(crowns.get("holdout_evals_since_reanchor", 0))
        max_holdout_evals = int(args.max_holdout_evals or crowns.get("max_holdout_evals", 10))
        if args.fresh_seed_confirmed:
            holdout_evals = 0
        elif cand_pc_raw is not None and requested_status != "INFRA_SKIP":
            holdout_evals += 1
        alpha0 = min(0.99, max(1e-4, float(args.max_perm_pvalue)))
        eff_max_perm_p = max(1e-4, 1.0 - ((1.0 - alpha0) ** (1.0 / max(1, holdout_evals))))

        beats_head = False

        if requested_status == "INFRA_SKIP":
            crowns["infra_skip_count"] = int(crowns.get("infra_skip_count", 0)) + 1
        elif requested_status == "ADJUDICATED_PASS":
            if cand_pc_raw is not None and ref_pc_raw is not None:
                per_case_verdict = evaluate_per_case_gate(
                    ref_pc_raw, cand_pc_raw, direction=direction, eval_mode=eval_mode,
                    tol=args.case_tol, anchor_cases=anchors, noise_leeway=leeway,
                    min_effective_pairs=args.min_effective_pairs, max_perm_pvalue=eff_max_perm_p,
                )
                crowns["fragile_cases_for_drs"] = per_case_verdict["fragile_cases_for_drs"]
                if per_case_verdict.get("anchor_failures") and not args.override_anchors:
                    print(
                        f"[REJECT] ADJUDICATED_PASS blocked: deterministic anchor cases regressed "
                        f"{per_case_verdict['anchor_failures']}! Pass --override-anchors ONLY when retiring an anchor.",
                        file=sys.stderr,
                    )
                    return 2
            if (
                head_q is not None
                and not _is_better_quality(args.quality, float(head_q), direction)
                and not _within_dgm_leeway(args.quality, float(head_q), leeway, direction)
                and not args.allow_quality_reanchor
            ):
                print(
                    f"[REJECT] ADJUDICATED_PASS blocked: quality ({args.quality}) dropped below HEAD ({head_q}) "
                    f"outside noise_leeway ({leeway})! Pass --allow-quality-reanchor ONLY when changing benchmark suite.",
                    file=sys.stderr,
                )
                return 2
            if parent_id in dgm["nodes"]:
                dgm["nodes"][parent_id]["children_count"] = int(dgm["nodes"][parent_id].get("children_count", 0)) + 1
            beats_head = True
            holdout_evals = 0
            reason_notes.append(f"ADJUDICATED by {args.adjudicator}: {args.adjudication_evidence}")
        else:
            if parent_id in dgm["nodes"]:
                dgm["nodes"][parent_id]["children_count"] = int(dgm["nodes"][parent_id].get("children_count", 0)) + 1

            gate_passed = True
            budget_exceeded = False
            if cand_pc_raw is not None and ref_pc_raw is not None:
                per_case_verdict = evaluate_per_case_gate(
                    ref_pc_raw, cand_pc_raw, direction=direction, eval_mode=eval_mode,
                    tol=args.case_tol, anchor_cases=anchors, noise_leeway=leeway,
                    min_effective_pairs=args.min_effective_pairs, max_perm_pvalue=eff_max_perm_p,
                )
                for w in per_case_verdict.get("warnings", []):
                    print(f"  [WARN] {w}", file=sys.stderr)
                crowns["fragile_cases_for_drs"] = per_case_verdict["fragile_cases_for_drs"]
                gate_passed = bool(per_case_verdict["passed"])
                if not gate_passed and effective_status == "PASS":
                    reg_ids = [r["case_id"] for r in per_case_verdict["regressed_cases"][:5]]
                    if (
                        args.allow_stepping_stone
                        and not per_case_verdict.get("anchor_failures")
                        and head_q is not None
                        and _within_dgm_leeway(args.quality, float(head_q), leeway, direction)
                    ):
                        effective_status = "STEPPING_STONE"
                        reason_notes.append(
                            f"Downgraded PASS->STEPPING_STONE ({per_case_verdict['eval_mode']} gate failed on {reg_ids} within leeway)"
                        )
                    else:
                        effective_status = "REJECT"
                        reason_notes.append(
                            f"Auto-REJECT by {per_case_verdict['eval_mode']} per-case gate: regressed {reg_ids}"
                        )
                elif (
                    gate_passed
                    and per_case_verdict["eval_mode"] == "stochastic"
                    and holdout_evals > max_holdout_evals
                    and not args.fresh_seed_confirmed
                ):
                    budget_exceeded = True
                    w_msg = (
                        f"HOLDOUT_REUSE_BUDGET_EXCEEDED ({holdout_evals} > {max_holdout_evals}): "
                        f"gate passed, downgraded PASS->STEPPING_STONE pending --fresh-seed-confirmed with fresh evidence."
                    )
                    print(f"  [WARN] {w_msg}", file=sys.stderr)
                    reason_notes.append(w_msg)
                    if effective_status == "PASS":
                        effective_status = "STEPPING_STONE"

            if effective_status == "PASS":
                beats_head = (
                    gate_passed
                    and not budget_exceeded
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
                    meets_floor = (
                        args.quality_floor is not None
                        and (
                            args.quality >= args.quality_floor
                            if direction == "maximize"
                            else args.quality <= args.quality_floor
                        )
                    ) or (head_q is not None and _within_dgm_leeway(args.quality, float(head_q), leeway, direction))
                    faster_than_head = head_s is not None and args.speed_s < float(head_s)
                    if gate_passed and meets_floor and faster_than_head:
                        effective_status = "PARETO_PASS"
                        reason_notes.append("Classified as PARETO_PASS (faster trade-off within floor/leeway)")
                    elif (
                        args.allow_stepping_stone
                        and head_q is not None
                        and _within_dgm_leeway(args.quality, float(head_q), leeway, direction)
                    ):
                        effective_status = "STEPPING_STONE"
                        reason_notes.append("Downgraded PASS->STEPPING_STONE (within DGM noise_leeway)")
                    else:
                        effective_status = "REJECT"
                        reason_notes.append(
                            f"Auto-REJECT: quality={args.quality}, speed={args.speed_s}s did not beat HEAD ({head_q}, {head_s}s)"
                        )

            elif effective_status == "STEPPING_STONE" and head_q is not None:
                if not _within_dgm_leeway(args.quality, float(head_q), leeway, direction):
                    effective_status = "REJECT"
                    reason_notes.append(
                        f"STEPPING_STONE rejected: quality={args.quality} outside DGM leeway ({leeway}) of head={head_q}"
                    )

        crowns["holdout_evals_since_reanchor"] = holdout_evals
        crowns["max_holdout_evals"] = max_holdout_evals

        stored_pc_raw = (
            (cand_pc_raw if cand_pc_raw is not None else ref_pc_raw)
            if effective_status in ("PASS", "ADJUDICATED_PASS", "PARETO_PASS", "STEPPING_STONE")
            else cand_pc_raw
        )
        entry_pc_sha = compute_per_case_sha256(stored_pc_raw)

        # Preserve rejected candidate snapshot BEFORE lite rollback so falsified experiments remain reproducible!
        rejected_snap_str: str | None = None
        if effective_status == "REJECT" and snap_src.is_dir():
            rej_dst = _assert_within_dir(
                work_root / "archive" / "_rejected" / f"seq{seq:04d}_{args.candidate}" / "code",
                work_root / "archive",
            )
            parent_snap = Path(manifest.get("active_parent_dir", manifest["base_source"]))
            copy_clean_tree(snap_src, rej_dst, include_weights=inc_w, hardlink_immutable=False, make_writable=True)
            if parent_snap.is_dir():
                for f in iter_clean_files(rej_dst, include_weights=inc_w):
                    rel = f.relative_to(rej_dst)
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
            seal_archive_readonly(rej_dst, include_weights=inc_w)
            rejected_snap_str = str(rej_dst)

        final_reason = " | ".join(reason_notes)
        entry: dict[str, Any] = {
            "seq": seq,
            "timestamp_utc": utc_now(),
            "candidate": args.candidate,
            "parent_node": parent_id,
            "requested_status": requested_status,
            "status": effective_status,
            "advanced_head": bool(beats_head),
            "overrides_used": overrides_used,
            "derived_quality_formula": args.derived_quality_formula.strip() or None,
            "fresh_seed_evidence": args.fresh_seed_evidence.strip() or None,
            "fresh_per_case_sha256": fresh_pc_sha,
            "fresh_baseline_per_case_sha256": fresh_base_sha,
            "holdout_evals_after": holdout_evals,
            "adjudicator": args.adjudicator if effective_status == "ADJUDICATED_PASS" else None,
            "adjudication_evidence": args.adjudication_evidence if effective_status == "ADJUDICATED_PASS" else None,
            "quality": args.quality,
            "speed_s": args.speed_s,
            "code_file_count": cand_file_cnt,
            "code_sha256": cand_code_sha,
            "per_case_sha256": entry_pc_sha,
            "rejected_snapshot_dir": rejected_snap_str,
            "axes": axes,
            "eval_mode": per_case_verdict["eval_mode"] if per_case_verdict else eval_mode,
            "per_case_regressed": per_case_verdict["regressed_count"] if per_case_verdict else 0,
            "reason": final_reason,
            "prev_hash": prev_hash,
        }
        entry["entry_hash"] = sha256_json_line(entry)
        with ledger_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

        streaks: dict[str, int] = crowns.get("axis_failure_streaks", {})
        thresh = int(crowns.get("quarantine_streak_threshold", 3))
        advanced_head = False

        if effective_status in ("PASS", "ADJUDICATED_PASS", "PARETO_PASS", "STEPPING_STONE"):
            snap_dst = _assert_within_dir(
                work_root / "archive" / args.candidate / "code",
                work_root / "archive",
            )
            if snap_src.is_dir():
                parent_snap = Path(dgm["nodes"].get(parent_id, {}).get("snapshot_dir", ""))
                copy_clean_tree(snap_src, snap_dst, include_weights=inc_w, hardlink_immutable=False, make_writable=True)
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
                seal_archive_readonly(snap_dst, include_weights=inc_w)

            if beats_head:
                if old_head_id in dgm["nodes"] and old_head_id != args.candidate:
                    dgm["nodes"][old_head_id]["role"] = "FORMER_HEAD"
                if effective_status == "ADJUDICATED_PASS":
                    dgm.setdefault("baseline_reanchor_history", []).append(
                        {
                            "timestamp_utc": entry["timestamp_utc"],
                            "from_head": old_head_id,
                            "to_head": args.candidate,
                            "adjudicator": args.adjudicator,
                            "evidence": args.adjudication_evidence,
                            "overrode_anchors": bool(args.override_anchors),
                            "quality_reanchored": bool(args.allow_quality_reanchor),
                        }
                    )
                dgm["head_generation"] = int(dgm.get("head_generation", 0)) + 1
                node_role = "HEAD"
                dgm["head_id"] = args.candidate
                advanced_head = True
                if (
                    snap_dst.is_dir()
                    and len(manifest.get("lanes", {})) == 1
                    and manifest.get("profile") == "lite"
                ):
                    only_lane_dir = Path(next(iter(manifest["lanes"].values()))["code_dir"]).resolve()
                    if snap_src.resolve() == only_lane_dir:
                        manifest["active_parent_node"] = args.candidate
                        manifest["active_parent_dir"] = str(snap_dst)
                        manifest["active_parent_file_digests"] = compute_file_digests(snap_dst, include_weights=inc_w)
                        atomic_write_json(manifest_path, manifest)
            elif effective_status == "PARETO_PASS":
                node_role = "PARETO_FRONT"
            else:
                node_role = "STEPPING_STONE"

            dgm["nodes"][args.candidate] = {
                "node_id": args.candidate,
                "parent_id": parent_id,
                "role": node_role,
                "adjudicated": effective_status == "ADJUDICATED_PASS",
                "generation": int(dgm.get("head_generation", 0)),
                "quality": args.quality,
                "speed_s": args.speed_s,
                "code_file_count": cand_file_cnt,
                "code_sha256": cand_code_sha,
                "per_case_sha256": entry_pc_sha,
                "children_count": 0,
                "snapshot_dir": str(snap_dst),
                "per_case_raw": stored_pc_raw,
                "per_case": flatten_per_case_means(stored_pc_raw),
                "created_utc": entry["timestamp_utc"],
            }

        if effective_status in ("PASS", "ADJUDICATED_PASS", "PARETO_PASS"):
            for ax in axes:
                streaks[ax] = 0
            rec = {
                "candidate": args.candidate,
                "quality": args.quality,
                "speed_s": args.speed_s,
                "adjudicated": effective_status == "ADJUDICATED_PASS",
                "timestamp_utc": entry["timestamp_utc"],
            }
            front, _ = update_pareto_front(crowns.get("pareto_front", []), rec, direction)
            crowns["pareto_front"] = front

            if effective_status in ("PASS", "ADJUDICATED_PASS"):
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

            # Auto-rollback dirty lane edits on REJECT in lite mode (or when --reset-on-reject is set) (P0 #2)
            if not args.keep_dirty_on_reject and (manifest.get("profile") == "lite" or args.reset_on_reject):
                active_pdir = Path(manifest.get("active_parent_dir", manifest["base_source"]))
                if active_pdir.is_dir():
                    for lspec in manifest.get("lanes", {}).values():
                        copy_clean_tree(active_pdir, Path(lspec["code_dir"]), include_weights=inc_w, hardlink_immutable=False, make_writable=True)
                    fused_p = Path(manifest["fused_code_dir"])
                    if fused_p.is_dir():
                        copy_clean_tree(active_pdir, fused_p, include_weights=inc_w, hardlink_immutable=False, make_writable=True)

        if effective_status != "INFRA_SKIP":
            crowns["evaluated_rounds"] = int(crowns.get("evaluated_rounds", 0)) + 1
            raw_q_gain = (
                max(0.0, _signed_quality_gain(args.quality, float(head_q), direction))
                if head_q is not None and effective_status in ("PASS", "ADJUDICATED_PASS")
                else 0.0
            )
            # Scale-invariant dimensionless relative quality & speed gains (Fixes P12!)
            if head_q is not None and abs(float(head_q)) > 1e-9:
                rel_q_gain = raw_q_gain / abs(float(head_q))
            elif head_q is not None:
                rel_q_gain = raw_q_gain
            else:
                rel_q_gain = 1.0 if advanced_head else 0.0

            rel_s_gain = (
                max(0.0, (float(head_s) - args.speed_s) / max(float(head_s), 1e-6))
                if head_s is not None and effective_status in ("PASS", "ADJUDICATED_PASS", "PARETO_PASS")
                else 0.0
            )
            progress_signal = rel_q_gain + 0.5 * rel_s_gain
            if args.cost is not None:
                norm_cost = max(float(args.cost), 1e-3)
            elif head_s is not None and float(head_s) > 1e-6:
                norm_cost = max(args.speed_s / float(head_s), 1e-3)
            else:
                norm_cost = 1.0
            inst_util = progress_signal / norm_cost
            decay = float(crowns.get("utility_decay", 0.90))
            prev_ema = crowns.get("ema_marginal_utility")
            crowns["ema_marginal_utility"] = round(
                inst_util if prev_ema is None else (decay * float(prev_ema) + (1.0 - decay) * inst_util),
                8,
            )

            made_real_progress = (
                effective_status == "ADJUDICATED_PASS"
                or (advanced_head and (rel_q_gain > 1e-9 or rel_s_gain > 1e-6 or head_q is None))
                or (effective_status == "PARETO_PASS" and rel_s_gain > 1e-4)
            )
            if made_real_progress:
                crowns["stagnant_rounds"] = 0
            else:
                crowns["stagnant_rounds"] = int(crowns.get("stagnant_rounds", 0)) + 1

            max_stag = int(crowns.get("max_stagnant_rounds", 4))
            min_util = float(crowns.get("min_utility_threshold", 1e-5))
            if crowns.get("objective_mismatch_alert"):
                crowns["recommended_phase"] = "REALIGN_OBJECTIVE"
            elif crowns["stagnant_rounds"] >= max_stag or (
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
        f"=== LEDGER v1.4 [OK] seq={entry['seq']} status={effective_status} head={dgm['head_id']} "
        f"(gen={dgm['head_generation']}) code_sha={str(cand_code_sha)[:12]} phase={crowns['recommended_phase']} "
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
    active_lessons, falsified_mechs = compute_active_lessons(work_root, cur_gen)
    out = {
        "head_id": dgm["head_id"],
        "head_generation": cur_gen,
        "recommended_phase": crowns.get("recommended_phase", "BRS_BROAD"),
        "quarantined_axes": crowns.get("quarantined_axes", []),
        "selected_parents": chosen,
        "candidates": table,
        "top_active_evoskill_lessons": [
            {
                "id": x["id"],
                "effective_gain": x["effective_gain"],
                "axes": x.get("axes", []),
                "ledger_seq": x.get("ledger_seq"),
                "rule": x["rule"],
            }
            for x in active_lessons[:5]
        ],
        "falsified_mechanisms_do_not_retry": [
            {
                "id": f["id"],
                "axes": f.get("axes", []),
                "ledger_seq": f.get("ledger_seq"),
                "rule": f["rule"],
                "holdout_delta": f["holdout_gain"],
            }
            for f in falsified_mechs[:8]
        ],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_checkout_parent(args: argparse.Namespace) -> int:
    try:
        validate_safe_identifier(args.node, "--node")
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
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

        for lspec in manifest["lanes"].values():
            copy_clean_tree(snap_dir, Path(lspec["code_dir"]), include_weights=inc_w, hardlink_immutable=False)
        copy_clean_tree(snap_dir, Path(manifest["fused_code_dir"]), include_weights=inc_w, hardlink_immutable=False)

        manifest["active_parent_node"] = args.node
        manifest["active_parent_dir"] = str(snap_dir)
        manifest["active_parent_file_digests"] = compute_file_digests(snap_dir, include_weights=inc_w)
        atomic_write_json(manifest_path, manifest)

    print(f"=== CHECKOUT-PARENT [OK] active_parent_node={args.node} synced to all lanes ===")
    return 0


# ---------------------------------------------------------------------------
# v1.4 Upgrade #3: Strict `> 0` Positive Lessons + Persistent Falsified Memory
# ---------------------------------------------------------------------------


def cmd_distill_lesson(args: argparse.Namespace) -> int:
    work_root = Path(args.work_root).resolve()
    lessons_path = work_root / "evoskill_lessons.json"
    dgm_path = work_root / "dgm_archive.json"
    ledger_path = work_root / "rsi_ledger.jsonl"

    if args.kind == "positive" and args.holdout_gain <= 0.0:
        print(
            f"[REJECT] EvoSkill v1.4 positive gate strictly requires holdout_gain > 0.0 "
            f"(got {args.holdout_gain} for '{args.id}'). If this mechanism was disproven, "
            f"persist it via `--kind falsified` so future sessions never re-try it!",
            file=sys.stderr,
        )
        return 1

    axes = [a.strip() for a in (args.axes or "").split(",") if a.strip()]

    with workspace_lock(work_root):
        resolved_seq: int | None = args.ledger_seq
        if ledger_path.is_file():
            try:
                cnt, _, entries = _verify_and_read_ledger(ledger_path)
            except RuntimeError as exc:
                print(f"[ERROR] {exc}", file=sys.stderr)
                return 2
            valid_statuses = (
                ("PASS", "ADJUDICATED_PASS", "PARETO_PASS", "GENESIS")
                if args.kind == "positive"
                else ("REJECT",)
            )
            if resolved_seq is not None:
                if resolved_seq < 0 or resolved_seq >= cnt:
                    print(f"[ERROR] --ledger-seq {resolved_seq} out of range [0, {cnt - 1}]", file=sys.stderr)
                    return 2
                # Only inherit axes when caller EXPLICITLY specified --ledger-seq AND status matches kind!
                if not axes and entries[resolved_seq].get("status") in valid_statuses:
                    axes = list(entries[resolved_seq].get("axes") or [])
            else:
                for rev_e in reversed(entries):
                    if rev_e.get("status") in valid_statuses:
                        resolved_seq = int(rev_e["seq"])
                        break

        cur_gen = 0
        if dgm_path.is_file():
            cur_gen = int(json.loads(dgm_path.read_text(encoding="utf-8")).get("head_generation", 0))
        data = (
            json.loads(lessons_path.read_text(encoding="utf-8"))
            if lessons_path.is_file()
            else {
                "schema_version": "evoskill-v1.4",
                "max_lessons": args.max_lessons,
                "max_falsified": 20,
                "staleness_decay": 0.85,
                "lessons": [],
                "falsified_mechanisms": [],
            }
        )
        decay_base = float(data.get("staleness_decay", 0.85))
        max_cap = int(args.max_lessons or data.get("max_lessons", 15))
        max_fals = int(data.get("max_falsified", 20))

        if args.kind == "positive":
            raw_lessons = [x for x in data.get("lessons", []) if x.get("id") != args.id]
            raw_lessons.append(
                {
                    "id": args.id,
                    "kind": "positive",
                    "axes": axes,
                    "ledger_seq": resolved_seq,
                    "when": args.when,
                    "contrast": args.contrast,
                    "rule": args.rule,
                    "holdout_gain": args.holdout_gain,
                    "verified_at_gen": cur_gen,
                    "updated_utc": utc_now(),
                }
            )
            raw_lessons.sort(
                key=lambda item: (
                    float(item["holdout_gain"]) * (decay_base ** max(0, cur_gen - int(item.get("verified_at_gen", 0)))),
                    item["updated_utc"],
                ),
                reverse=True,
            )
            data["lessons"] = raw_lessons[:max_cap]
        else:
            fals_list = [x for x in data.get("falsified_mechanisms", []) if x.get("id") != args.id]
            fals_list.insert(
                0,
                {
                    "id": args.id,
                    "kind": "falsified",
                    "axes": axes,
                    "ledger_seq": resolved_seq,
                    "when": args.when,
                    "contrast": args.contrast,
                    "rule": args.rule,
                    "holdout_gain": args.holdout_gain,
                    "verified_at_gen": cur_gen,
                    "updated_utc": utc_now(),
                },
            )
            data["falsified_mechanisms"] = fals_list[:max_fals]

        data["max_lessons"] = max_cap
        data["staleness_decay"] = decay_base
        atomic_write_json(lessons_path, data)

        if args.export_md:
            md_p = Path(args.export_md).resolve()
            ranked_pos, falsified_all = compute_active_lessons(work_root, cur_gen, decay_base)
            lines: list[str] = []
            if args.always_on_rule_header:
                lines.extend(["---", "trigger: always_on", "---", ""])
            lines.extend(
                [
                    "# Dual-Swarm EvoSkill Domain Memory (v1.4)",
                    "",
                    f"> Positive invariants: `{len(ranked_pos)}/{max_cap}` (`holdout_gain > 0`, decay `{decay_base}^gen`) · "
                    f"Falsified dead-ends: `{len(falsified_all)}/{max_fals}` (`current_gen={cur_gen}`).",
                    "",
                    "## A. Verified Positive Invariants (`holdout_gain > 0`)",
                    "",
                ]
            )
            if not ranked_pos:
                lines.append("_No positive holdout-verified rules recorded yet._\n")
            for idx, item in enumerate(ranked_pos, 1):
                lines.extend(
                    [
                        f"### A{idx}. `{item['id']}` (Effective Gain: `+{item['effective_gain']}`, "
                        f"Raw: `+{item['holdout_gain']}`, Gen Age: `{item['gen_age']}`)",
                        f"- **When / Regime**: {item['when']}",
                        f"- **Contrastive Evidence**: {item['contrast']}",
                        f"- **Actionable Rule**: {item['rule']}",
                        "",
                    ]
                )

            lines.extend(["## B. Falsified Mechanisms — DO NOT RE-TRY (Empirical Dead Ends)", ""])
            if not falsified_all:
                lines.append("_No falsified mechanisms recorded yet._\n")
            for idx, item in enumerate(falsified_all, 1):
                lines.extend(
                    [
                        f"### B{idx}. [DEAD END] `{item['id']}` (Observed Delta: `{item['holdout_gain']}`, Gen: `{item['verified_at_gen']}`)",
                        f"- **Context**: {item['when']}",
                        f"- **Falsification Proof**: {item['contrast']}",
                        f"- **Guardrail (What NOT To Do)**: {item['rule']}",
                        "",
                    ]
                )
            atomic_write_text(md_p, "\n".join(lines))

    print(
        f"=== EVOSKILL DISTILL v1.4 [OK] kind={args.kind} id={args.id} "
        f"pos={len(data.get('lessons', []))}/{max_cap} falsified={len(data.get('falsified_mechanisms', []))} ==="
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Dual-Swarm & RSI v1.4 governance, objective-alignment & statistical ratchet CLI")
    ap.add_argument("--version", action="version", version=f"%(prog)s {SKILL_BUILD_VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ht = sub.add_parser("hash-tree", help="Compute canonical directory/file SHA-256 for --expected-code-sha256")
    p_ht.add_argument("--path", required=True)
    p_ht.add_argument("--include-weights", action="store_true")
    p_ht.add_argument("--json", action="store_true")
    p_ht.set_defaults(func=cmd_hash_tree)

    p_init = sub.add_parser("init", help="Initialize workspace (defaults to lite path on 1 lane)")
    p_init.add_argument("--work-root", required=True)
    p_init.add_argument("--base-dir", required=True)
    p_init.add_argument("--base-tag", default="baseline")
    p_init.add_argument("--profile", choices=("auto", "lite", "full"), default="auto")
    p_init.add_argument("--eval-mode", choices=("auto", "deterministic", "stochastic"), default="auto")
    p_init.add_argument("--anchor-cases", default="", help="Comma-separated deterministic anchor case IDs")
    p_init.add_argument("--direction", choices=("maximize", "minimize"), default="maximize")
    p_init.add_argument("--base-quality", type=float, default=None)
    p_init.add_argument("--base-speed-s", type=float, default=None)
    p_init.add_argument("--baseline-per-case-json", default="")
    p_init.add_argument("--noise-leeway", type=float, default=0.005)
    p_init.add_argument("--max-holdout-evals", type=int, default=10)
    p_init.add_argument("--include-weights", action="store_true")
    p_init.add_argument("--lane", action="append", required=True)
    p_init.add_argument("--lock", action="append", default=[])
    p_init.set_defaults(func=cmd_init)

    p_ao = sub.add_parser("align-objective", help="Declare true scoring sensitivity & flag low-leverage traps")
    p_ao.add_argument("--work-root", required=True)
    p_ao.add_argument("--formula", required=True, help="Human-readable true scoring formula")
    p_ao.add_argument(
        "--component",
        action="append",
        default=[],
        help="'name:weight=<pts_per_unit>,headroom=<units> (or current=...,ceiling=...),role=<quality|speed|other>,observable=<local|online_only>,kind=<absolute|relative_rank>'",
    )
    p_ao.add_argument("--spec-json", default="")
    p_ao.add_argument("--strict-tradeoff", action="store_true", help="Block candidates trading dominant lever for <5% trap")
    p_ao.set_defaults(func=cmd_align_objective)

    p_pt = sub.add_parser("probe-transfer", help="Record local -> external score transfer & trip mismatch alert")
    p_pt.add_argument("--work-root", required=True)
    p_pt.add_argument("--candidate", required=True)
    p_pt.add_argument("--reference", default="baseline")
    p_pt.add_argument("--local-delta", type=float, required=True)
    p_pt.add_argument("--external-delta", type=float, required=True)
    p_pt.add_argument("--external-score", type=float, default=None)
    p_pt.add_argument("--notes", default="")
    p_pt.add_argument("--fail-on-mismatch", action="store_true")
    p_pt.set_defaults(func=cmd_probe_transfer)

    p_pe = sub.add_parser("predict-external", help="Log honest interval prediction (append-only, scale-adaptive)")
    p_pe.add_argument("--work-root", required=True)
    p_pe.add_argument("--candidate", required=True)
    p_pe.add_argument("--low", type=float, required=True)
    p_pe.add_argument("--high", type=float, required=True)
    p_pe.add_argument("--point", type=float, default=None)
    p_pe.add_argument("--basis", required=True)
    p_pe.add_argument("--unobservable-factors", default="")
    p_pe.add_argument("--min-unobservable-width", type=float, default=None, help="Optional explicit absolute min width")
    p_pe.add_argument("--min-rel-unobservable-width", type=float, default=0.05, help="Scale-relative min width (default 5%)")
    p_pe.set_defaults(func=cmd_predict_external)

    p_re = sub.add_parser("reconcile-external", help="Reconcile external actual score against prediction band")
    p_re.add_argument("--work-root", required=True)
    p_re.add_argument("--candidate", required=True)
    p_re.add_argument("--actual", type=float, required=True)
    p_re.add_argument("--notes", default="")
    p_re.add_argument("--allow-reconcile-update", action="store_true")
    p_re.set_defaults(func=cmd_reconcile_external)

    p_wd = sub.add_parser("watchdog", help="Verify immutable locks, allowlists & secret hygiene")
    p_wd.add_argument("--manifest", required=True)
    p_wd.add_argument("--allow-promoted", action="store_true")
    p_wd.set_defaults(func=cmd_watchdog)

    p_vl = sub.add_parser("verify-ledger", help="Forensically verify hash chain, archive code digests & DGM state")
    p_vl.add_argument("--work-root", required=True)
    p_vl.set_defaults(func=cmd_verify_ledger)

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

    p_gr = sub.add_parser("gate-replay", help="Deterministic (1e-6) OR Stochastic (paired bootstrap + permutation) gate")
    p_gr.add_argument("--baseline-per-case-json", required=True)
    p_gr.add_argument("--per-case-json", required=True)
    p_gr.add_argument("--eval-mode", choices=("auto", "deterministic", "stochastic"), default="auto")
    p_gr.add_argument("--anchor-cases", default="")
    p_gr.add_argument("--direction", choices=("maximize", "minimize"), default="maximize")
    p_gr.add_argument("--case-tol", type=float, default=1e-6)
    p_gr.add_argument("--ci-level", type=float, default=0.90)
    p_gr.add_argument("--bootstrap-samples", type=int, default=2000)
    p_gr.add_argument("--min-detectable-effect", type=float, default=0.0)
    p_gr.add_argument("--noise-leeway", type=float, default=0.005)
    p_gr.add_argument("--strict-ci", action="store_true")
    p_gr.add_argument("--min-effective-pairs", type=int, default=3)
    p_gr.add_argument("--max-perm-pvalue", type=float, default=0.25)
    p_gr.add_argument("--allow-unpaired-means", action="store_true")
    p_gr.add_argument("--out", default="")
    p_gr.set_defaults(func=cmd_gate_replay)

    p_lr = sub.add_parser("ledger-record", help="Record hash-chained verdict with code digest & integrity checks")
    p_lr.add_argument("--work-root", required=True)
    p_lr.add_argument("--candidate", required=True)
    p_lr.add_argument("--parent-node", default="")
    p_lr.add_argument(
        "--status",
        choices=("PASS", "ADJUDICATED_PASS", "STEPPING_STONE", "REJECT", "INFRA_SKIP"),
        required=True,
    )
    p_lr.add_argument("--adjudicator", default="", help="Required for ADJUDICATED_PASS")
    p_lr.add_argument("--adjudication-evidence", default="", help="Required (>=16 chars) proof for ADJUDICATED_PASS")
    p_lr.add_argument("--override-anchors", action="store_true", help="Allow ADJUDICATED_PASS despite anchor drop")
    p_lr.add_argument("--allow-quality-reanchor", action="store_true", help="Allow ADJUDICATED_PASS on benchmark re-anchor")
    p_lr.add_argument("--eval-mode", choices=("auto", "deterministic", "stochastic"), default="auto")
    p_lr.add_argument("--anchor-cases", default="")
    p_lr.add_argument("--min-effective-pairs", type=int, default=3)
    p_lr.add_argument("--max-perm-pvalue", type=float, default=0.25)
    p_lr.add_argument("--max-holdout-evals", type=int, default=0, help="Override holdout reuse cap before fresh-seed confirm")
    p_lr.add_argument("--fresh-seed-confirmed", action="store_true", help="Reset holdout reuse counter (requires --fresh-seed-evidence or --fresh-per-case-json)")
    p_lr.add_argument("--fresh-seed-evidence", default="", help="Required (>=12 chars) fresh-seed validation evidence")
    p_lr.add_argument("--fresh-per-case-json", default="", help="Optional fresh-seed candidate per-case JSON artifact")
    p_lr.add_argument("--fresh-baseline-per-case-json", default="", help="Paired HEAD per-case JSON on the same fresh seeds")
    p_lr.add_argument("--require-alignment", action="store_true")
    p_lr.add_argument("--enforce-alignment-tradeoff", action="store_true")
    p_lr.add_argument("--expected-code-sha256", default="", help="Optional evaluation-time directory SHA-256 to prevent TOCTOU")
    p_lr.add_argument("--score-consistency-tol", type=float, default=0.05)
    p_lr.add_argument("--allow-derived-quality", action="store_true")
    p_lr.add_argument("--derived-quality-formula", default="", help="Required formula description when --allow-derived-quality is set")
    p_lr.add_argument("--override-falsified", action="store_true")
    p_lr.add_argument("--reset-on-reject", action="store_true")
    p_lr.add_argument("--keep-dirty-on-reject", action="store_true")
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

    p_sp = sub.add_parser("select-parent", help="DGM anti-collapse sampler + active positive & falsified memory")
    p_sp.add_argument("--work-root", required=True)
    p_sp.add_argument("--k", type=int, default=1)
    p_sp.add_argument("--seed", type=int, default=42)
    p_sp.add_argument("--method", choices=("score_child_prop", "best"), default="score_child_prop")
    p_sp.set_defaults(func=cmd_select_parent)

    p_cp = sub.add_parser("checkout-parent", help="Seed exploration lanes from an archived DGM node")
    p_cp.add_argument("--manifest", required=True)
    p_cp.add_argument("--node", required=True)
    p_cp.set_defaults(func=cmd_checkout_parent)

    p_dl = sub.add_parser("distill-lesson", help="Persist verified positive (>0 gain) OR falsified dead-end lessons")
    p_dl.add_argument("--work-root", required=True)
    p_dl.add_argument("--kind", choices=("positive", "falsified"), default="positive")
    p_dl.add_argument("--id", required=True)
    p_dl.add_argument("--axes", default="", help="Comma-separated mechanism axis tags (enforced against retries)")
    p_dl.add_argument("--ledger-seq", type=int, default=None, help="Optional ledger seq provenance link")
    p_dl.add_argument("--when", required=True)
    p_dl.add_argument("--contrast", required=True)
    p_dl.add_argument("--rule", required=True)
    p_dl.add_argument("--holdout-gain", type=float, required=True)
    p_dl.add_argument("--max-lessons", type=int, default=15)
    p_dl.add_argument("--export-md", default="")
    p_dl.add_argument("--always-on-rule-header", action="store_true")
    p_dl.set_defaults(func=cmd_distill_lesson)

    return ap


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
