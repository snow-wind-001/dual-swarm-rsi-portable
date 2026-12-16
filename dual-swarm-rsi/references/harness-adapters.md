# Cross-Harness Delegation & Portability Guide

`dual-swarm-rsi` separates **orchestration policy** (`SKILL.md`) from **deterministic enforcement** (`scripts/bootstrap_dual_swarm.py` and `scripts/swarm16_harness_template.py`). Because SHA-256 locking, disjoint allowlist verification, zero-conflict fusion, 16-slice parallel execution, and hash-chained negative-memory tracking all live in zero-dependency Python 3.10+ stdlib scripts, the skill runs identically across **DeepSeek Harness (`DSH`)**, **OpenAI Codex**, **Claude Code**, and **Antigravity**.

---

## 1. DeepSeek Harness (`DSH`)

- **Discovery roots**: `<projectRoot>/.dsh/skills/dual-swarm-rsi`, `<projectRoot>/.agents/skills/dual-swarm-rsi`, `~/.dsh/skills/dual-swarm-rsi`, `~/.agents/skills/dual-swarm-rsi`.
- **Invocation**: Model loads via `skill` tool automatically, or user invokes `/dual-swarm-rsi`.
- **Delegation recipe (`@deepseek-ai/dsh-tool-subagent`)**:
  1. DSH `subagent` returns `{ kind: "activation", subagentId }` asynchronously and delivers a completion notice when settled.
  2. Pass `cwd: "<work_root>/lanes/<lane>/code"` on each Exploration `subagent` call so each worker starts directly inside its isolated lane!
  3. **Depth limit caveat**: DSH defaults `subagent.maxDepth` to `1` (`0` inside children). Therefore, the top-level Coordinator must spawn both Exploration workers and Verification workers directly; Verification workers execute all 16 slices via OS-level concurrency (`python3 swarm16_verifier.py --workers 16`) rather than spawning nested grandchild subagents.
  4. **Heterogeneous backends**: When DSH mounts `subagent-codex` or `subagent-claude-code` alongside `subagent-spawn-in-process`, treat external children as one-shot tasks (include the complete lane brief + allowlist + verification commands in the initial prompt, since external backends do not accept `send_message` follow-ups).

---

## 2. OpenAI Codex CLI (`codex`)

- **Discovery roots**: `<projectRoot>/.agents/skills/dual-swarm-rsi`, `~/.agents/skills/dual-swarm-rsi`, `~/.codex/skills/dual-swarm-rsi` (reads `agents/openai.yaml` for UI metadata and `allow_implicit_invocation: true`).
- **Invocation**: Automatic implicit matching or explicit `$dual-swarm-rsi`.
- **Delegation recipe**:
  1. Ensure multi-agent delegation is enabled (`multi_agent = true` in `~/.codex/config.toml`; if disabled, run lanes sequentially with the same `watchdog -> fuse -> verifier` scripts).
  2. Spawn 3–4 exploration agents in parallel using `spawn_agent` (`agent_type="worker"`), pasting both the `explorer_worker` rules and lane allowlist into the prompt.
  3. Spawn 1–4 verification agents using `spawn_agent` (`agent_type="explorer"` or `"default"` with strict read-only prompt) to build/run `swarm16_verifier.py --workers 16` (or `--slices` shards).
  4. Use `wait` to collect completion results and `send_input` to reuse existing workers in Round 2 / Round 3.
  5. **Sandbox caveat**: Codex workers share the workspace write sandbox; always run `bootstrap_dual_swarm.py watchdog` immediately after `wait` returns to block any out-of-allowlist edits before `fuse`.

---

## 3. Claude Code (`claude`)

- **Discovery roots**: `~/.claude/skills/dual-swarm-rsi` or `<projectRoot>/.claude/skills/dual-swarm-rsi`, plus optional native subagents in `~/.claude/agents/` and command `~/.claude/commands/dual-swarm-rsi.md`.
- **Invocation**: Automatic skill discovery or `/dual-swarm-rsi`.
- **Delegation recipe (`Task` tool)**:
  1. When installed via `install_skill.py --targets claude`, three dedicated subagents are available in `~/.claude/agents/`:
     - `dual-swarm-explorer`: has `Read, Edit, Write, Glob, Grep, Bash` (restricted by prompt + `watchdog` to its lane allowlist);
     - `dual-swarm-verifier`: has **`Read, Glob, Grep, Bash` ONLY** (`Edit` and `Write` omitted at the tool-grant layer so it cannot edit candidate files via file tools!);
     - `dual-swarm-auditor`: has **`Read, Glob, Grep, Bash` ONLY** for forensic anti-shortcut code review.
  2. Emit all parallel `Task` tool calls for a round **in a single assistant response** so Claude Code executes them concurrently.
  3. Because Claude Code subagents cannot invoke `Task` recursively, have the main Coordinator launch `dual-swarm-explorer` lanes and `dual-swarm-verifier` shards directly.

---

## 4. Antigravity (`AGY`)

- **Discovery roots**: `~/.gemini/config/skills/dual-swarm-rsi` and `.agents/skills/dual-swarm-rsi`.
- **Delegation recipe**:
  1. Call `define_subagent` once for `explorer_worker` and `verifier_coach` using the prompts in [subagent-prompts.md](./subagent-prompts.md).
  2. Call `invoke_subagent` in parallel for the 3–4 disjoint exploration lanes and the R0 baseline 16-slice audit; stop calling tools to wait reactively for completion messages, and reuse workers across ratchet rounds via `send_message`.
