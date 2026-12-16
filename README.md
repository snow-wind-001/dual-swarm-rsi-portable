# `dual-swarm-rsi` Portable Multi-Harness Skill Bundle (v1.3.0)

工业级通用 **自动 RSI（递归自我改进）寻优 + “正交探索蜂群 × 16 路只读红队检测指导蜂群”双漏斗棘轮** 技能包（**v1.3.0 完备收口版**）。
零第三方依赖（仅需 Python 3.10+ 标准库），原生兼容 **DeepSeek Harness (`DSH`)**、**OpenAI Codex CLI (`codex`)**、**Claude Code (`claude`)** 与 **Google Antigravity (`AGY`)**。

## v1.3.0 核心能力与收口加固

1. **通用多核二维 MAP-Elites 自动寻优引擎（新增 `evolve_map_elites.py`）**：输入 JSON 参数空间与评估命令，自动在多核进程池上执行多岛 2D `Quality × Speed` MAP-Elites 交叉变异，自动继承 `quarantined_axes` 负记忆避障、内置逐样本不回退门控，并输出完整非支配 `pareto_front` 与双皇冠。
2. **速度感知的边际效用与严格 DGM 状态机（修复纯提速误熔断与低分污染）**：
   - 同时度量质量增益与纯延迟提速率（天花板质量下的连续提速冲刺绝不误触发 `CIRCUIT_BREAK_STOP`）；
   - 严格区分 `PASS`（推进 `HEAD`，旧主干自动标记为 `FORMER_HEAD`）、`PARETO_PASS`（更快速度折中点进入 `pareto_front`）、`STEPPING_STONE`（`noise_leeway` 内容噪跳板）、`REJECT` 与 `INFRA_SKIP`（环境超时免误杀）。
3. **大仓库防爆盘硬链接归档 + `flock` 并发文件锁**：自动忽略 `.venv`、`node_modules`、`target`、`build`、大模型权重及 `.dual_swarm_ignore`；不可变 DGM 归档快照间采用 SHA-256 校验硬链接共享未改动文件（节省 99% 磁盘），全程 `fcntl.flock` + 原子 `os.replace` 支持多红队分片高并发安全写入。
4. **目录/Glob 通配白名单与跨轮次重切分**：`--lane "core=src/solver/**"` 支持在自有模块目录内自由新建辅助文件，并提供 `reconfigure-lanes` 在不丢失历史账本与 DGM 树的前提下跨轮次重划通道。
5. **防假绿声明式 16 切片核验器（`swarm16_harness_template.py` v1.3）**：未接线切片显式标记为 `UNWIRED`（`--mode promote` 下强制拦截假 `16/16 PASS`）；支持 `--slices-config slices.json` 零改代码声明式接线；修复 `--direction minimize`（Loss/RMSE/延迟）最差难例排序方向，并兼容 Linux `readelf` 与 macOS `otool`。
6. **EvoSkill 跨代衰减记忆（$0.85^{\Delta \text{gen}}$）**：经验卡片随 `HEAD` 世代演进自动衰减陈旧权重，`select-parent` 自动回显当前高权重活跃经验卡。

## 一键安装 / 升级 / 卸载

```bash
# 1. 一键全局安装/覆盖升级到全部四大平台（DSH + Codex + Claude Code + Antigravity + ~/.agents）
python3 install_skill.py --targets all --scope global

# 2. 安装到某个具体项目仓库内（随 Git 共享给团队）
python3 install_skill.py --targets dsh,claude,agents --scope project --project-dir /path/to/your/repo

# 3. 仅运行跨平台元数据与三大核心脚本自检
python3 install_skill.py --verify-only

# 4. 干净卸载
python3 install_skill.py --targets all --scope global --uninstall
```
