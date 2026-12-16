#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Universal Cross-Harness Installer & Validator for `dual-swarm-rsi`.

Supports installing globally or per-project across:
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


def _parse_simple_frontmatter(md_text: str) -> dict[str, str]:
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
    for ln in lines[1:end_idx]:
        if ":" in ln and not ln.startswith((" ", "\t")):
            k, v = ln.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def verify_bundle() -> None:
    """Validate skill structure, DSH/Codex policy parity, and helper CLI execution."""
    skill_md = SKILL_SRC / "SKILL.md"
    openai_yaml = SKILL_SRC / "agents" / "openai.yaml"
    boot_py = SKILL_SRC / "scripts" / "bootstrap_dual_swarm.py"
    s16_py = SKILL_SRC / "scripts" / "swarm16_harness_template.py"
    p2_recipe = SKILL_SRC / "references" / "inner-loop-fast-slow-recipes.md"

    for req in (skill_md, openai_yaml, boot_py, s16_py, p2_recipe):
        if not req.is_file():
            raise RuntimeError(f"Required bundle file missing: {req}")

    fm = _parse_simple_frontmatter(skill_md.read_text(encoding="utf-8"))
    if fm.get("name") != SKILL_NAME:
        raise RuntimeError(f"SKILL.md name={fm.get('name')!r} != {SKILL_NAME!r}")
    if not re.fullmatch(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", fm["name"]):
        raise RuntimeError(f"Invalid kebab-case skill name: {fm['name']}")
    if not fm.get("description"):
        raise RuntimeError("SKILL.md description is empty")

    # Enforce DSH verify-skill-invocation-metadata.ts cross-product rule:
    # Claude/DSH `disable-model-invocation: true` <-> Codex `allow_implicit_invocation: false`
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

    for script in (boot_py, s16_py):
        proc = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Helper script failed --help check: {script}\n{proc.stderr}")

    print(f"=== VERIFY [PASS] {SKILL_NAME} cross-harness metadata & scripts OK ===")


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


def main() -> int:
    ap = argparse.ArgumentParser(description="Install dual-swarm-rsi across coding agent harnesses")
    ap.add_argument(
        "--targets",
        default="all",
        help="Comma-separated targets: all, or subset of agy,dsh,codex,claude,agents (default: all)",
    )
    ap.add_argument(
        "--scope",
        choices=("global", "project"),
        default="global",
        help="Install globally in user home (~) or inside --project-dir (default: global)",
    )
    ap.add_argument("--project-dir", default=".", help="Target repository when --scope=project")
    ap.add_argument(
        "--mode",
        choices=("copy", "symlink"),
        default="copy",
        help="Copy files (standalone) or symlink to bundle location (default: copy)",
    )
    ap.add_argument("--verify-only", action="store_true", help="Run bundle compatibility checks only")
    args = ap.parse_args()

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
    installed: list[str] = []

    for tgt in targets:
        if args.scope == "global":
            if tgt == "agy":
                dst = home / ".gemini" / "config" / "skills" / SKILL_NAME
                _install_dir(SKILL_SRC, dst, args.mode)
                installed.append(f"[agy]    {dst}")
            elif tgt == "dsh":
                dsh_home = Path(os.environ.get("DSH_HOME", home / ".dsh"))
                dst = dsh_home / "skills" / SKILL_NAME
                _install_dir(SKILL_SRC, dst, args.mode)
                installed.append(f"[dsh]    {dst}")
            elif tgt == "codex":
                codex_home = Path(os.environ.get("CODEX_HOME", home / ".codex"))
                dst = codex_home / "skills" / SKILL_NAME
                _install_dir(SKILL_SRC, dst, args.mode)
                installed.append(f"[codex]  {dst}")
            elif tgt == "agents":
                dst = home / ".agents" / "skills" / SKILL_NAME
                agy_dst = home / ".gemini" / "config" / "skills" / SKILL_NAME
                if "agy" in targets and agy_dst.exists():
                    # Symlink to canonical AGY global dir so realpath deduplication holds
                    _install_dir(agy_dst, dst, "symlink")
                    installed.append(f"[agents] {dst} -> {agy_dst}")
                else:
                    _install_dir(SKILL_SRC, dst, args.mode)
                    installed.append(f"[agents] {dst}")
            elif tgt == "claude":
                claude_home = Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".claude"))
                dst = claude_home / "skills" / SKILL_NAME
                _install_dir(SKILL_SRC, dst, args.mode)
                installed.append(f"[claude] {dst}")
                for af in sorted((CLAUDE_EXTRAS / "agents").glob("*.md")):
                    adst = claude_home / "agents" / af.name
                    _install_file(af, adst, args.mode)
                    installed.append(f"[claude-agent]   {adst}")
                for cf in sorted((CLAUDE_EXTRAS / "commands").glob("*.md")):
                    cdst = claude_home / "commands" / cf.name
                    _install_file(cf, cdst, args.mode)
                    installed.append(f"[claude-command] {cdst}")
        else:
            if tgt in ("agy", "codex", "agents"):
                dst = proj / ".agents" / "skills" / SKILL_NAME
                _install_dir(SKILL_SRC, dst, args.mode)
                installed.append(f"[{tgt}:project] {dst}")
            elif tgt == "dsh":
                dst = proj / ".dsh" / "skills" / SKILL_NAME
                _install_dir(SKILL_SRC, dst, args.mode)
                installed.append(f"[dsh:project] {dst}")
            elif tgt == "claude":
                dst = proj / ".claude" / "skills" / SKILL_NAME
                _install_dir(SKILL_SRC, dst, args.mode)
                installed.append(f"[claude:project] {dst}")
                for af in sorted((CLAUDE_EXTRAS / "agents").glob("*.md")):
                    adst = proj / ".claude" / "agents" / af.name
                    _install_file(af, adst, args.mode)
                    installed.append(f"[claude-agent:project] {adst}")
                for cf in sorted((CLAUDE_EXTRAS / "commands").glob("*.md")):
                    cdst = proj / ".claude" / "commands" / cf.name
                    _install_file(cf, cdst, args.mode)
                    installed.append(f"[claude-command:project] {cdst}")

    print(f"=== INSTALL [OK] scope={args.scope} mode={args.mode} ({len(installed)} items) ===")
    for line in installed:
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
