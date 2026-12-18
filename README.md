# `dual-swarm-rsi` Portable Multi-Harness Skill Bundle (v1.4.0 · build `1.4.0+20261218.r3`)

工业级通用 **目标对齐 + 统计显著性门禁 + 防坍缩自动 RSI 寻优 + 双蜂群棘轮** 技能包（**v1.4.0 取证加固版**）。
零第三方依赖（仅需 Python 3.10+ 标准库），原生兼容 **DeepSeek Harness (`DSH`)**、**OpenAI Codex CLI (`codex`)**、**Claude Code (`claude`)** 与 **Google Antigravity (`AGY`)**。

## v1.4.0 六大核心进化与全链路完整性护栏

1. **目标对齐与外部转化率熔断闸门（`align-objective` & `probe-transfer`）**：开工前强制量化真实评分公式中各维度的剩余分值杠杆（支持 `current=...,ceiling=...` 自动推导 headroom），自动标记 `<5%` 份额的 **`LOW_LEVERAGE_TRAP`** 与不可本地观测的主导轴（规划早期线上 A/B 探针）；当 `probe-transfer` 发现本地正增益对应外部零/负增益时触发 `REALIGN_OBJECTIVE` 熔断，重对齐后自动解封恢复。
2. **随机/噪声环境的配对统计显著性门禁（`--eval-mode deterministic|stochastic|auto`）**：支持等长多种子数组与 `case@seed` 配对输入（`swarm16` 聚合与 `evolve_map_elites` 配对非回退小门禁同步兼容），内置 **分层配对 Bootstrap 置信区间 + 精确配对符号翻转置换检验（`p_perm <= alpha_eff`）+ 最小有效非平局样本数门槛（`>= 3`）+ `>=2` 种子家族全败拦截 + 留出集重用预算控制（精确 Šidák 校正 $\alpha_{\text{eff}} = 1 - (1 - \alpha_0)^{1/k}$，仅对通过门禁的超预算候选降级 `STEPPING_STONE`，失败候选严格维持 `REJECT`）**，并对 `--anchor-cases` 执行 `1e-6` 确定性锁死。
3. **负面证伪知识持久化与精确碰撞拦截 + 正面经验严格 `> 0` 门槛（`distill-lesson --kind positive|falsified`）**：正面规则强制 `holdout_gain > 0`；反例记忆（`--kind falsified`）绝不隐式污染前序 `PASS` 机制轴，永久写入 `.agents/dual-swarm-lessons.md` Section B 并在 `ledger-record` / `evolve_map_elites.py` 中对显式已证伪 `--axes` 执行程序化拦截。
4. **带锚点/质量底线护栏与全量留痕的治理裁定（`ADJUDICATED_PASS` & `overrides_used`）**：`ADJUDICATED_PASS` 要求 `--adjudicator` 与 `>=16` 字符实质性证据并默认拦截锚点回退与质量坍缩；所有 override 开关强制校验凭证公式/新种子证据，并全量记入哈希链账本 `overrides_used` 字段。
5. **防篡改与全量纲自适应预测校准账本（`predict-external` & `reconcile-external`）**：已对账记录只读不可覆写且整表受 `integrity_sha256` 校验保护；最小区间宽度按真实指标量级 $\max(|\text{low}|, |\text{high}|)$ 的 `5%` 自适应（跨 `10^-4` loss、`[0, 1]` 胜率与 `0..100+` 榜单分通用）；覆盖率 `<50%`、存在乐观偏差或校准锚点 `<2` 个时硬禁点预测。
6. **密码学基线/代码双绑定、被拒代码留档与 `verify-ledger` 全链路取证（`hash-tree` & `verify-ledger`）**：提供 `hash-tree` 子命令在评测时刻锁定 `--expected-code-sha256`（`swarm16` 同步输出 `target_code_sha256`）；账本同时哈希绑定 `code_sha256` 与基线 `per_case_sha256`；`lite` 单泳道在 `REJECT` 回滚前自动将被拒源码只读归档至 `archive/_rejected/`；`verify-ledger` 一键核验全链哈希、归档快照、`dgm_archive.json` 基线分数/逐例向量及预测账本完整性。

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
