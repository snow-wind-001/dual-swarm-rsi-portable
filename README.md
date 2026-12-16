# `dual-swarm-rsi` Portable Multi-Harness Skill Bundle (v1.2.0)

通用 **自动 RSI（递归自我改进）寻优 + “正交探索蜂群 × 16 路只读红队检测指导蜂群”双漏斗棘轮** 技能包（**v1.2.0 全量升级版**）。
零第三方依赖（仅需 Python 3.10+ 标准库），原生兼容 **DeepSeek Harness (`DSH`)**、**OpenAI Codex CLI (`codex`)**、**Claude Code (`claude`)** 与 **Google Antigravity (`AGY`)**。

## v1.2.0 核心升级（五大前沿 RSI 机制全闭环）

1. **OpenEvolve（两级级联评测 + 侧信道制品 + 双皇冠）**：`swarm16_harness_template.py` 支持 `--tier smoke|cascade|full`，先跑秒级 `S01..S04` 门卫切片短路淘汰劣质变体（节省 70%+ 算力），并自动提取 `coaching_artifacts`（失败摘要、最慢切片、脆弱难例）。
2. **Darwin Gödel Machine（DGM 防坍缩谱系树）**：`bootstrap_dual_swarm.py` 新增 `dgm_archive.json`、`select-parent` 与 `checkout-parent`——严格锁死单调晋升主干 `HEAD`，同时容许 `noise_leeway` 内的结构重构作为 `STEPPING_STONE`（跳板分支）入库，并按 $\sigma(q)/(1+\text{children})$ 反垄断采样下一轮亲代，彻底根治多轮棘轮早熟收敛。
3. **Open-Dream-RSI（零泄露合成梦境 + 逐样本向量不回退硬门控）**：新增 `gate-replay` 与 `ledger-record --per-case-json`，在代码层硬性拦截“总分微涨但偷偷挂掉原已过样本”的隐蔽退化。
4. **RSIAgent / JevRSI（`BRS -> DRS` 阶段切换 + `INFRA_SKIP` 免误杀 + 效用衰减熔断）**：区分基础设施偶发超时 `INFRA_SKIP`（`evaluated=False`，绝不误封杀有效突变轴）与真实失败 `REJECT`；追踪指数衰减边际效用 `ema_marginal_utility`，自动指引 `BRS_BROAD -> DRS_DEEP -> CIRCUIT_BREAK_STOP`。
5. **EvoSkill（对比轨迹归因 + 容量受限经验卡片蒸馏）**：新增 `distill-lesson`（强制 `holdout_gain >= 0` 准入与 `<= 15` 条容量淘汰），一键导出跨会话持久化的 `.agents/dual-swarm-lessons.md`；另在 `references/inner-loop-fast-slow-recipes.md` 提供独立解耦的**目标系统在线快慢异步协同架构处方**。

## 一键安装（彻底替换旧版）

```bash
# 1. 一键全局安装/覆盖升级到全部四大平台（DSH + Codex + Claude Code + Antigravity + ~/.agents）
python3 install_skill.py --targets all --scope global

# 2. 安装到某个具体项目仓库内（随 Git 共享给团队）
python3 install_skill.py --targets dsh,claude,agents --scope project --project-dir /path/to/your/repo

# 3. 运行跨平台元数据与 v1.2 核心脚本校验
python3 install_skill.py --verify-only
```

## 各平台触发方式

- **DeepSeek Harness**：直接描述“双蜂群/防坍缩自动RSI调优”，或输入 `/dual-swarm-rsi <调优目标>`
- **OpenAI Codex**：直接描述需求，或输入 `$dual-swarm-rsi <调优目标>`
- **Claude Code**：输入 `/dual-swarm-rsi <调优目标>`，或调用 `dual-swarm-explorer` / `dual-swarm-verifier`
- **Antigravity**：直接描述“使用 `dual-swarm-rsi` 进行双蜂群棘轮调优”（大型项目可结合 `/teamwork` 或 `/goal`）
