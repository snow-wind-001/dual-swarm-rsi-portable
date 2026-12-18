# `dual-swarm-rsi` Portable Multi-Harness Skill Bundle (v1.4.0)

工业级通用 **目标对齐 + 统计显著性门禁 + 防坍缩自动 RSI 寻优 + 双蜂群棘轮** 技能包（**v1.4.0 实战复盘进化版**）。
零第三方依赖（仅需 Python 3.10+ 标准库），原生兼容 **DeepSeek Harness (`DSH`)**、**OpenAI Codex CLI (`codex`)**、**Claude Code (`claude`)** 与 **Google Antigravity (`AGY`)**。

## v1.4.0 六大核心进化（源自 B05 与 RA Arena 真实实战复盘）

1. **目标对齐与外部转化率熔断闸门（`align-objective` & `probe-transfer`）**：开工前强制量化真实评分公式中各维度的剩余分值杠杆，自动标记 `<5%` 份额的 **`LOW_LEVERAGE_TRAP`（低杠杆陷阱，严禁牺牲速度去换饱和质量分）** 与不可本地观测的主导轴（强制规划早期线上 A/B 探针）；当 `probe-transfer` 发现本地正增益对应外部零/负增益时，立即触发 `REALIGN_OBJECTIVE` 熔断。
2. **随机/噪声环境的配对统计显著性门禁（`--eval-mode deterministic|stochastic|auto`）**：针对多局博弈、RL/RTS 对战与随机种子评测，支持多种子数组与 `case@seed` 配对输入，内置 **分块配对 Bootstrap 置信区间 + 精确二项符号检验**，同时继续对未改路径（`--anchor-cases`）执行 `1e-6` 确定性锚点锁死，彻底告别“被单种子运气平局卡死”。
3. **负面证伪知识一等公民持久化 + 正面经验严格 `> 0` 门槛（`distill-lesson --kind positive|falsified`）**：正面规则门槛收紧为 `holdout_gain > 0`（剔除 0 增益废话）；被证伪的失败机制（`--kind falsified`）作为独立记忆永久写入 `.agents/dual-swarm-lessons.md` 的 **Section B: Falsified Mechanisms — DO NOT RE-TRY** 并在 `select-parent` 中自动警示。
4. **独立治理裁定状态（`--status ADJUDICATED_PASS`）**：要求显式记录 `--adjudicator` 与 `--adjudication-evidence`，在不涂改历史门禁记录的前提下完成 `HEAD` 晋升与基线向量自动重锚。
5. **预测校准账本（`predict-external` & `reconcile-external`）**：存在不可观测外部变量或校准锚点 `<2` 个时**硬性禁止输出点预测**，强制使用诚实区间，并在拿到真实成绩后自动计算区间覆盖率与乐观偏差预警（`optimism_bias_alert`）。
6. **自适应轻量默认路径（`--profile auto|lite|full`）**：单泳道任务默认进入 `lite` 模式（`ledger-record` 直接快照单泳道，免去多余 `fuse` / `16-slice` 仪式成本）；多模块或连续参数空间任务无缝切换至 `full` 模式（多泳道融合 + 多核 2D MAP-Elites + 16 切片级联核验）。

## 一键安装 / 升级 / 卸载

```bash
# 1. 一键全局安装/覆盖升级到全部四大平台（DSH + Codex + Claude Code + Antigravity + ~/.agents）
python3 install_skill.py --targets all --scope global

# 2. 安装到某个具体项目仓库内
python3 install_skill.py --targets dsh,claude,agents --scope project --project-dir /path/to/your/repo

# 3. 跨平台元数据与三大核心脚本自检
python3 install_skill.py --verify-only

# 4. 干净卸载
python3 install_skill.py --targets all --scope global --uninstall
```
