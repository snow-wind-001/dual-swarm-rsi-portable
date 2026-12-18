# `dual-swarm-rsi` Portable Multi-Harness Skill Bundle (v1.4.0)

工业级通用 **目标对齐 + 统计显著性门禁 + 防坍缩自动 RSI 寻优 + 双蜂群棘轮** 技能包（**v1.4.0 实战复盘进化版**）。
零第三方依赖（仅需 Python 3.10+ 标准库），原生兼容 **DeepSeek Harness (`DSH`)**、**OpenAI Codex CLI (`codex`)**、**Claude Code (`claude`)** 与 **Google Antigravity (`AGY`)**。

## v1.4.0 六大核心进化（源自 B05 与 RA Arena 真实实战复盘）

1. **目标对齐与外部转化率熔断闸门（`align-objective` & `probe-transfer`）**：开工前强制量化真实评分公式中各维度的剩余分值杠杆，自动标记 `<5%` 份额的 **`LOW_LEVERAGE_TRAP`（低杠杆陷阱，严禁牺牲速度去换饱和质量分）** 与不可本地观测的主导轴（强制规划早期线上 A/B 探针）；当 `probe-transfer` 发现本地正增益对应外部零/负增益时，立即触发 `REALIGN_OBJECTIVE` 熔断。
2. **随机/噪声环境的配对统计显著性门禁（`--eval-mode deterministic|stochastic|auto`）**：针对多局博弈、RL/RTS 对战与随机种子评测，支持等长多种子数组与 `case@seed` 配对输入（`swarm16` 与 `evolve_map_elites` 全链路贯通），内置 **分层配对 Bootstrap 置信区间 + 精确配对符号翻转置换检验（`p_perm <= 0.25`）+ 最小有效非平局样本数门槛（`>= 3`）+ `>=2` 种子家族全败拦截 + 留出集重用预算控制**，同时继续对未改路径（`--anchor-cases`）执行 `1e-6` 确定性锚点锁死。
3. **负面证伪知识一等公民持久化与碰撞硬拦截 + 正面经验严格 `> 0` 门槛（`distill-lesson --kind positive|falsified`）**：正面规则门槛收紧为 `holdout_gain > 0` 并绑定 `--ledger-seq` 溯源；被证伪的失败机制（`--kind falsified --axes ...`）永久写入 `.agents/dual-swarm-lessons.md` 的 **Section B**，并在 `ledger-record` 与 `evolve_map_elites.py` 中对撞车参数轴执行程序化硬拦截。
4. **带锚点/质量底线护栏的治理裁定（`--status ADJUDICATED_PASS`）**：要求显式记录 `--adjudicator` 与实质性 `--adjudication-evidence`（`>=16` 字符），默认严禁绕过锚点回退或大幅质量坍缩，在不涂改历史门禁记录的前提下完成 `HEAD` 晋升与基线自动重锚。
5. **只追加防篡改与量纲自适应预测校准账本（`predict-external` & `reconcile-external`）**：已对账记录永久只读不可覆写；最小区间宽度按指标量纲自适应（`5%` 相对尺度，同时兼容 `[0, 1]` 胜率/精度与 `0..100+` 榜单分）；历史覆盖率 `<50%`、存在乐观偏差或校准锚点 `<2` 个时**硬性禁止输出点预测**。
6. **密码学代码绑定、单路 `REJECT` 自动回滚与 `verify-ledger` 全链路取证（`--profile auto|lite|full`）**：每条账本绑定候选源码树 `code_sha256`（支持 `--expected-code-sha256` 防评测后偷改代码）并交叉校验 `--quality` 与 `--per-case-json` 一致性；归档快照封存为只读（`0o444`）；`lite` 单泳道在 `REJECT` 后自动回滚脏改动至父版本；效用熔断全面采用无量纲相对增益；自带 `verify-ledger` 命令与 `tests/` 回归测试套件 + GitHub Actions CI。

## 一键安装 / 升级 / 卸载

```bash
# 1. 一键全局安装/覆盖升级到全部四大平台（DSH + Codex + Claude Code + Antigravity + ~/.agents）
python3 install_skill.py --targets all --scope global

# 2. 安装到某个具体项目仓库内
python3 install_skill.py --targets dsh,claude,agents --scope project --project-dir /path/to/your/repo

# 3. 跨平台元数据、三大核心脚本自检与全量回归单元测试
python3 install_skill.py --verify-only
python3 -m unittest discover -s tests -v

# 4. 干净卸载
python3 install_skill.py --targets all --scope global --uninstall
```
