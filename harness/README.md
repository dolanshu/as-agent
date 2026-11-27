# harness/ — agent-loop 编排底座（普通目录，非 uv workspace 成员）

`harness/` 是本仓的 agent-loop 编排底座：单仓一体化（WHY：吸取 ntas-ml 三仓胶水教训），承载 loop 编排所需的全部资产——领域无关 CLI、制品 schema、参考契约、角色定义、技能（skill）与历史归档。给谁用：编排会话按本文进入工作流；角色 subagent 按 `agents/<role>.md` 与 `skills/<skill>/SKILL.md` 行事；维护者经 RUNBOOK §8 闸门介入。

先例：`scripts/`、`tools/` 同为非成员工具目录。harness/ 不声明 pyproject、不参与 make gate 的 ruff/mypy 成员检查；其质量由四个 harness 自测守护（复跑命令见 [RUNBOOK.md](RUNBOOK.md) §10），产品代码质量由 `make gate` 守护——两个扫描面互不替代。

## 一、CLI 工作流顺序图

一轮 feature 交付的完整序列（一行流程）：

```
sdlc-precheck 预检 → dev-loop 8 步 → build-verify 证据 → archive_round 归档 → critic 审计 → retro 复盘回写
```

| 节点 | 核心 CLI / 写入通道 |
|---|---|
| sdlc-precheck 预检 | `harness/skills/sdlc-precheck/scripts/precheck.py`（BLOCKED → STOP 上报，禁自行修好再跑） |
| dev-loop Step 0 Setup | 无 CLI：收集 7 项输入、记录 `loop_base_ref = git rev-parse HEAD`、kickoff 确认 |
| dev-loop Step 1（可选）Solution | 无 CLI：planner 写 `execution/<fid>/solution.md`，用户选型 |
| dev-loop Step 2 Plan | `append_task`（建 dev_plan 树）；`check_plan_quality all` 收尾 lint |
| dev-loop Step 3 Plan-Review | `find_task` + `compute_parallel_batches --max-parallel`（只读批并行）→ `append_task`（findings）→ `update_requirement`（四前提 unblock）→ `check_review_quality` |
| dev-loop Step 4 Implement | `find_task`（取任务批）→ `update_status`（R3.1 append-only）；单写者严格串行 |
| dev-loop Step 5 Task-Review | `find_task` + `compute_parallel_batches` → `append_task`（findings）→ `update_status`（critical 置 blocked）→ `check_review_quality` |
| dev-loop Step 6 Fix | `find_task`（pending/blocked findings）→ `update_status`（done/blocked/disagreed 三路径）→ 回环 Step 5 |
| dev-loop Step 7 Summary | `count_diff_lines --repo . --target-branch <loop_base_ref>`（行数表）→ `archive_round`（round 冻结快照） |
| build-verify 证据 | 非 loop CLI：`make gate` + Evidence protocol（先落盘证据 → 预测 tally → `make gate` → 实测对照，漂移必解释） |
| critic 审计 | 审计冻结快照（非活树）；P0/P1 gap 经 `append_task` 提单走 Fix → 独立复核完整回环 |
| retro 复盘回写 | 无 CLI：`retro.md` 追加（append-only，不改写快照内容；与快照 commit 分离） |

步骤细节与闸门规则不复述：8 步全文见 [`skills/dev-loop/SKILL.md`](skills/dev-loop/SKILL.md) + `steps/step-0~7`；每大步骤 approve/revise 闸门见 `common/reference/loop_step_gating.md`。

## 二、10 个 CLI 速览表

全部位于 `harness/common/script/cli/`（Phase 1 移植 9 个 + Phase 3 archive_round）：

| CLI | 一行用途 |
|---|---|
| `find_task` | 按 id / status 定位 plan 任务或 self-review 块（每个 per-task 步骤枚举工作批的入口，禁肉眼扫树） |
| `append_task` | 追加 plan 任务或 self-review 块/finding；新 `--category` 自动建类目；`depends_on` 形状校验（自引用/重复拒绝） |
| `update_status` | 外科式更新单任务/单 finding 的 status、done、what_is_done、passed_commit（保状态机不变式，per-task flock） |
| `update_requirement` | 原位重写单任务 `task_requirement`（plan-review 驱动；其余 key 一律拒绝） |
| `compute_parallel_batches` | 按 `depends_on` 拓扑分批（`--max-parallel` 切层）；**exit 3 = 依赖环** → STOP 上报 |
| `check_plan_quality` | plan 树 lint/normalise（dedupe / renumber / status / yaml / all；renumber 需 `--fix-id-gap` opt-in） |
| `check_review_quality` | self-review 树 lint/normalise（merge / status / yaml / all；永不改号） |
| `count_diff_lines` | `git diff <target>..<source>` 行数统计（total / ex_ut / ex_ut_ex_comment），Summary 行数表数据源 |
| `unwrap_md` | 撤销 markdown 手工换行（保 frontmatter / 标题 / fence / 表格 / 引用）；`--check` 有变更 exit 1 |
| `archive_round` | round 一键快照 → `execution/<fid>/roundNNN/` + `round_meta.yaml` 可比性字段；目标已存在 **exit 3 拒绝，无 --force**（保史） |

**统一调用约定**（单源：[`common/reference/loop_cli_scripts.md`](common/reference/loop_cli_scripts.md) 与 [`common/script/cli/README.md`](common/script/cli/README.md)，此处不复述契约正文）：

- 入口统一：`uv run --with pyyaml python harness/common/script/cli/<name>.py …`（PyYAML 经 `--with` 注入，workspace pyproject 不改）。
- 必须从仓根运行（`execution/` 相对 CWD 解析）。
- 先 `-h` 拿紧凑摘要 + exit codes + 全契约指针，再读模块 docstring 全契约（WHY(F3)：`-h` 长输出会被 IDE 终端截断，文件读取不会）。
- 制品禁手改：mutating CLI 是制品唯一写入通道（hard constraint）。
- flock 锁约定：per-task / loop-dir 级锁；单机有效（局限与对策见 RUNBOOK §9 L3），锁 sidecar `*.lock` 永不删除、永不 add。

## 三、IDE 降级模式使用方式（本环境实测默认路径）

实测结论单源：[`agents/README.md`](agents/README.md) §1——IDE 原生 skill/agent 注册目录不可确证，一律走降级方案。本节为浓缩操作要点，细节与证据单源：[RUNBOOK.md](RUNBOOK.md) §2（loop 调用）/ §8（维护者闸门）/ §9（局限对策 L1/L4/F12）。

1. **无原生 skill 注册 → 显式读取**：编排会话进入任何 loop 前，显式 Read `harness/skills/<skill>/SKILL.md` 全文与当前 step 文件（`steps/step-N-*.md`）后再行动；不依赖 IDE 自动触发或斜杠命令。
2. **角色经 IDE Agent/Task 机制派发**（工具名按 `AGENT.md` §10.1 对照表选择；用错机制会静默降级为只读）。spawn prompt 必须**自包含**（追加消息无法打断运行中的 turn），五要素缺一不可：
   - `harness/common/reference/hard_constraints.md` 链接（要求 subagent 开工前读取）；
   - 文件 allowlist（可读/可写路径清单）；
   - `Feature ID:` + `Requirement file:`（按任务另附 `Category:` / `Task:`）;
   - 角色定义路径 `harness/agents/<role>.md` + `Scenario:` / `Scope:` 参数；
   - 目标 / 边界 / 验证命令 / 报告格式。
3. **无派发工具 → 降级单会话顺序扮演**：停下报告维护者，经明确批准后由主会话顺序扮演角色；**每次角色切换必须重读 `harness/agents/<role>.md` 并以其约束为准**——reviewer / critic 阶段不得沿用 implementer 立场（F12：critic 独立性缺口须在 self_critic.md Header 与 critic-review §5 显式登记，独立复核/签字节留白）。
4. **人工 approve 闸门代行（pilot 专用）**：仅当任务专属指令授权 pilot 代行 approve 时允许，且制品逐处显式标注「pilot 代行批准」；**HARD-RULE 强制回环（critical/major → Fix → re-Review）不可被代行绕过**；状态回写 / 签字 / 合并分支等维护者闸门（RUNBOOK §8 清单）永不代行；无授权时一律停下等维护者。
5. **无 model pinning（局限 L1）**：所有角色用会话默认模型；`round_meta.yaml` 如实记 `ide_model: unpinned`；跨轮对比时注明模型不可比。

## 四、文档地图

| 文档 / 目录 | 定位 |
|---|---|
| [`RUNBOOK.md`](RUNBOOK.md) | 操作手册：预检 → loop → 证据 → 归档 → 审计 → 复盘 → git 纪律全序列；已知局限与对策；维护者闸门；自测复跑 |
| [`DATA_CONTRACT.md`](DATA_CONTRACT.md) | 制品契约：`execution/` 布局、schema 引用、状态机、CLI 唯一写入通道、round_meta、产物双轨、gitignore 边界 |
| [`agents/`](agents/README.md) | 角色定义（planner / implementer / reviewer / fixer / critic）+ IDE 派发薄适配层 |
| [`skills/`](skills/) | 技能入口：sdlc-precheck / dev-loop / build-verify / critic（test-loop 留待后续批次） |
| [`common/reference/`](common/reference/) | hard_constraints、loop 闸门 / timing / 终局 summary、dev artifact / anti-patterns、loop_cli_scripts |
| [`common/schema/`](common/schema/) | 4 个制品 YAML schema（dev-plan / self-review / category / test-plan） |
| [`common/script/cli/`](common/script/cli/README.md) | 10 个域无关 mutating CLI（速览表见本文第二节；全契约与自测见其 README / SELFTEST） |
| [`hooks/`](hooks/README.md) | IDE hook 治理层（Trae/Qoder 项目级注册、PreToolUse 拦截、PostToolUse 审计、第四套自测） |
| [`legacy/`](legacy/README.md) | 原 .trae / .codebuddy 资产归档（只读备查） |
| [`CLI-REPLAY.md`](CLI-REPLAY.md) | 纯 CLI 模式逐命令重放手册（FEAT-002 蓝本）：三种等价运行形态、逐步四栏命令序列、纯人工模式简化指引与 exit code 对照 |
| [`EXECUTION-MODEL.md`](EXECUTION-MODEL.md) | 分层执行模型（编排 / 制品 / 验证三层正交）："CLI 模式"术语澄清、Pilot B 精确还原、换 IDE 影响面、与 ntas-ml 差异 |

WHY：单仓一体化 harness，吸取 ntas-ml 三仓胶水教训；loop 编排入口为 [`harness/skills/dev-loop`](skills/dev-loop/SKILL.md)，派发对照见 `AGENT.md` §10 修订注记。
