# `dual-swarm-rsi` Portable Multi-Harness Skill Bundle (v1.1.0)

通用 **自动 RSI（递归自我改进）寻优 + “正交探索蜂群 × 16 路只读红队检测指导蜂群”双漏斗棘轮** 技能包。
零第三方依赖（仅需 Python 3.10+ 标准库），原生兼容四大主流智能体平台：

- **DeepSeek Harness (`DSH`)**：支持 `~/.dsh/skills/`、`.dsh/skills/`、`~/.agents/skills/`，自动匹配 `skill` 工具与 `/dual-swarm-rsi` 命令，适配 `subagent(cwd=...)` 与 `maxDepth=1` 规范。
- **OpenAI Codex CLI (`codex`)**：支持 `~/.codex/skills/`、`~/.agents/skills/`，内置 `agents/openai.yaml` UI 元数据与 `$dual-swarm-rsi` 显式/隐式调用，适配 `spawn_agent` / `wait`。
- **Claude Code (`claude`)**：支持 `~/.claude/skills/`，并额外附带工具权限级只读隔离的原生 Subagent（`dual-swarm-explorer`、`dual-swarm-verifier`、`dual-swarm-auditor`）与 `/dual-swarm-rsi` 命令。
- **Google Antigravity (`AGY`)**：支持 `~/.gemini/config/skills/` 与 `.agents/skills/`，适配 `define_subagent` / `invoke_subagent`。

## 一键安装（任意机器解包后执行）

```bash
# 1. 一键全局安装到全部四大平台（DSH + Codex + Claude Code + Antigravity + ~/.agents）
python3 install_skill.py --targets all --scope global

# 2. 仅安装到指定平台（例如仅 DeepSeek Harness、Codex 与 Claude Code）
python3 install_skill.py --targets dsh,codex,claude --scope global

# 3. 安装到某个具体项目仓库内（随 Git 共享给团队）
python3 install_skill.py --targets dsh,claude,agents --scope project --project-dir /path/to/your/repo

# 4. 仅运行跨平台元数据与脚本自检
python3 install_skill.py --verify-only
```

## 各平台触发方式

- **DeepSeek Harness**：直接描述“双蜂群/自动RSI调优”，或输入 `/dual-swarm-rsi <调优目标>`
- **OpenAI Codex**：直接描述需求，或输入 `$dual-swarm-rsi <调优目标>`
- **Claude Code**：输入 `/dual-swarm-rsi <调优目标>`，或直接让主 Agent 调用 `dual-swarm-explorer` / `dual-swarm-verifier`
- **Antigravity**：直接描述“使用 `dual-swarm-rsi` 进行双蜂群棘轮调优”（大型项目可结合 `/teamwork` 或 `/goal`）
