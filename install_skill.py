#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Cross-Harness Installer, Uninstaller & Validator for `dual-swarm-rsi` (v1.4).

Supports installing/uninstalling globally or per-project across:
  - `agy`    : Google Antigravity (`~/.gemini/config/skills/dual-swarm-rsi`)
  - `dsh`    : DeepSeek Harness (`~/.dsh/skills/dual-swarm-rsi` or `<proj>/.dsh/skills/...`)
  - `codex`  : OpenAI Codex CLI (`~/.codex/skills/dual-swarm-rsi`)
  - `claude` : Claude Code (`~/.claude/skills/dual-swarm-rsi` + `agents/*.md` + `commands/*.md`)
  - `agents` : Universal `.agents` standard (`~/.agents/skills/dual-swarm-rsi` or `<proj>/.agents/skills/...`)

Zero third-party dependencies (Python 3.10+ stdlib only).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BUNDLE_ROOT = Path(__file__).resolve().parent
SKILL_NAME = "dual-swarm-rsi"
SKILL_SRC = BUNDLE_ROOT / SKILL_NAME
CLAUDE_EXTRAS = BUNDLE_ROOT / "claude-code-extras"
ALL_TARGETS = ("agy", "dsh", "codex", "claude", "agents")


def parse_frontmatter_blocks(md_text: str) -> dict[str, str]:
    """Parse top-level YAML frontmatter keys including multi-line `>-` and `|` scalars."""
    lines = md_text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Missing opening YAML frontmatter '---'")
    end_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx < 0:
        raise ValueError("Unclosed YAML frontmatter")

    out: dict[str, str] = {}
    cur_key: str | None = None
    cur_buf: list[str] = []

    def _flush() -> None:
        if cur_key is not None:
            out[cur_key] = " ".join(x.strip() for x in cur_buf if x.strip()).strip()

    for ln in lines[1:end_idx]:
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        if not ln.startswith((" ", "\t")) and ":" in ln:
            _flush()
            k, v = ln.split(":", 1)
            cur_key = k.strip()
            v_clean = v.strip()
            if v_clean in (">-", ">", "|", "|-"):
                cur_buf = []
            else:
                cur_buf = [v_clean.strip('"').strip("'")]
        elif cur_key is not None:
            cur_buf.append(ln.strip())
    _flush()
    return out


def verify_bundle() -> None:
    """Validate v1.4 skill structure, multi-line frontmatter, DSH/Codex policy parity & all 3 scripts."""
    skill_md = SKILL_SRC / "SKILL.md"
    openai_yaml = SKILL_SRC / "agents" / "openai.yaml"
    boot_py = SKILL_SRC / "scripts" / "bootstrap_dual_swarm.py"
    s16_py = SKILL_SRC / "scripts" / "swarm16_harness_template.py"
    evo_py = SKILL_SRC / "scripts" / "evolve_map_elites.py"
    p2_recipe = SKILL_SRC / "references" / "inner-loop-fast-slow-recipes.md"

    for req in (skill_md, openai_yaml, boot_py, s16_py, evo_py, p2_recipe):
        if not req.is_file():
            raise RuntimeError(f"Required bundle file missing: {req}")

    fm = parse_frontmatter_blocks(skill_md.read_text(encoding="utf-8"))
    if fm.get("name") != SKILL_NAME:
        raise RuntimeError(f"SKILL.md name={fm.get('name')!r} != {SKILL_NAME!r}")
    if not re.fullmatch(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", fm["name"]):
        raise RuntimeError(f"Invalid kebab-case skill name: {fm['name']}")
    if len(fm.get("description", "")) < 20:
        raise RuntimeError(f"SKILL.md description is missing or too short: {fm.get('description')!r}")

    disable_model = fm.get("disable-model-invocation", "false").lower() == "true"
    oy_text = openai_yaml.read_text(encoding="utf-8")
    m_imp = re.search(r"allow_implicit_invocation:\s*(true|false)", oy_text)
    if not m_imp:
        raise RuntimeError("agents/openai.yaml missing policy.allow_implicit_invocation boolean")
    codex_manual_only = m_imp.group(1) == "false"
    if disable_model != codex_manual_only:
        raise RuntimeError(
            f"Invocation policy mismatch: SKILL.md disable-model-invocation={disable_model} "
            f"vs openai.yaml manual_only={codex_manual_only}"
        )
    if f"${SKILL_NAME}" not in oy_text:
        raise RuntimeError(f"agents/openai.yaml default_prompt must reference ${SKILL_NAME}")

    for script in (boot_py, s16_py, evo_py):
        proc = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Helper script failed --help check: {script}\n{proc.stderr}")

    print(f"=== VERIFY v1.4 [PASS] {SKILL_NAME} cross-harness metadata & 3 core scripts OK ===")


def _install_dir(src: Path, dst: Path, mode: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink() or dst.is_file():
        dst.unlink()
    elif dst.is_dir():
        shutil.rmtree(dst)

    if mode == "symlink":
        dst.symlink_to(src.resolve())
    else:
        shutil.copytree(
            src,
            dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
        for sh in (dst / "scripts").glob("*.py"):
            sh.chmod(sh.stat().st_mode | 0o111)


def _install_file(src: Path, dst: Path, mode: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink() or dst.exists():
        dst.unlink()
    if mode == "symlink":
        dst.symlink_to(src.resolve())
    else:
        shutil.copy2(src, dst)


def _remove_path(dst: Path) -> bool:
    if dst.is_symlink() or dst.is_file():
        dst.unlink()
        return True
    if dst.is_dir():
        shutil.rmtree(dst)
        return True
    return False


def _resolve_target_paths(tgt: str, scope: str, home: Path, proj: Path) -> tuple[Path, list[tuple[Path, Path]]]:
    extras: list[tuple[Path, Path]] = []
    if scope == "global":
        if tgt == "agy":
            return home / ".gemini" / "config" / "skills" / SKILL_NAME, extras
        if tgt == "dsh":
            return Path(os.environ.get("DSH_HOME", home / ".dsh")) / "skills" / SKILL_NAME, extras
        if tgt == "codex":
            return Path(os.environ.get("CODEX_HOME", home / ".codex")) / "skills" / SKILL_NAME, extras
        if tgt == "agents":
            return home / ".agents" / "skills" / SKILL_NAME, extras
        claude_home = Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".claude"))
        for af in sorted((CLAUDE_EXTRAS / "agents").glob("*.md")):
            extras.append((af, claude_home / "agents" / af.name))
        for cf in sorted((CLAUDE_EXTRAS / "commands").glob("*.md")):
            extras.append((cf, claude_home / "commands" / cf.name))
        return claude_home / "skills" / SKILL_NAME, extras

    if tgt in ("agy", "codex", "agents"):
        return proj / ".agents" / "skills" / SKILL_NAME, extras
    if tgt == "dsh":
        return proj / ".dsh" / "skills" / SKILL_NAME, extras
    for af in sorted((CLAUDE_EXTRAS / "agents").glob("*.md")):
        extras.append((af, proj / ".claude" / "agents" / af.name))
    for cf in sorted((CLAUDE_EXTRAS / "commands").glob("*.md")):
        extras.append((cf, proj / ".claude" / "commands" / cf.name))
    return proj / ".claude" / "skills" / SKILL_NAME, extras


def main() -> int:
    ap = argparse.ArgumentParser(description="Install or uninstall dual-swarm-rsi v1.4 across coding agent harnesses")
    ap.add_argument("--targets", default="all", help="all, or comma-separated subset of agy,dsh,codex,claude,agents")
    ap.add_argument("--scope", choices=("global", "project"), default="global")
    ap.add_argument("--project-dir", default=".")
    ap.add_argument("--mode", choices=("copy", "symlink"), default="copy")
    ap.add_argument("--uninstall", action="store_true", help="Remove installed skill and extras from selected targets")
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    if not args.uninstall:
        verify_bundle()
        if args.verify_only:
            return 0

    raw_targets = [t.strip().lower() for t in args.targets.split(",") if t.strip()]
    targets = list(ALL_TARGETS) if "all" in raw_targets else raw_targets
    unknown = [t for t in targets if t not in ALL_TARGETS]
    if unknown:
        print(f"[ERROR] Unknown --targets: {unknown} (valid: {ALL_TARGETS})", file=sys.stderr)
        return 2

    home = Path(os.path.expanduser("~")).resolve()
    proj = Path(args.project_dir).resolve()

    if args.uninstall:
        removed: list[str] = []
        for tgt in targets:
            skill_dst, extras = _resolve_target_paths(tgt, args.scope, home, proj)
            if _remove_path(skill_dst):
                removed.append(f"[{tgt}] {skill_dst}")
            for _, edst in extras:
                if _remove_path(edst):
                    removed.append(f"[{tgt}:extra] {edst}")
        print(f"=== UNINSTALL [OK] scope={args.scope} removed={len(removed)} ===")
        for line in removed:
            print(f"  {line}")
        return 0

    installed: list[str] = []
    for tgt in targets:
        skill_dst, extras = _resolve_target_paths(tgt, args.scope, home, proj)
        if args.scope == "global" and tgt == "agents" and "agy" in targets:
            agy_dst = home / ".gemini" / "config" / "skills" / SKILL_NAME
            if agy_dst.exists():
                _install_dir(agy_dst, skill_dst, "symlink")
                installed.append(f"[agents] {skill_dst} -> {agy_dst}")
                continue
        _install_dir(SKILL_SRC, skill_dst, args.mode)
        installed.append(f"[{tgt}] {skill_dst}")
        for esrc, edst in extras:
            _install_file(esrc, edst, args.mode)
            installed.append(f"[{tgt}:extra] {edst}")

    print(f"=== INSTALL v1.4 [OK] scope={args.scope} mode={args.mode} ({len(installed)} items) ===")
    for line in installed:
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
