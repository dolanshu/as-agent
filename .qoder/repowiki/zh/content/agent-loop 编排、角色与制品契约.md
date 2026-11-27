# agent-loop 编排、角色与制品契约

<cite>
**本文引用的文件**   
- [harness/README.md](file://harness/README.md)
- [RUNBOOK.md](file://harness/RUNBOOK.md)
- [DATA_CONTRACT.md](file://harness/DATA_CONTRACT.md)
- [skills/dev-loop/SKILL.md](file://harness/skills/dev-loop/SKILL.md)
- [skills/dev-loop/steps/step-0-setup.md](file://harness/skills/dev-loop/steps/step-0-setup.md)
- [skills/dev-loop/steps/step-2-plan.md](file://harness/skills/dev-loop/steps/step-2-plan.md)
- [skills/dev-loop/steps/step-3-plan-review.md](file://harness/skills/dev-loop/steps/step-3-plan-review.md)
- [skills/dev-loop/steps/step-4-implement.md](file://harness/skills/dev-loop/steps/step-4-implement.md)
- [skills/dev-loop/steps/step-5-task-review.md](file://harness/skills/dev-loop/steps/step-5-task-review.md)
- [skills/dev-loop/steps/step-6-task-review-fix.md](file://harness/skills/dev-loop/steps/step-6-task-review-fix.md)
- [skills/dev-loop/steps/step-7-summary.md](file://harness/skills/dev-loop/steps/step-7-summary.md)
- [common/reference/loop_step_gating.md](file://harness/common/reference/loop_step_gating.md)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与并发特性](#性能与并发特性)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)

## 引言
本仓的 `harness/` 是 agent-loop 编排底座，负责把一次功能交付从预检、八步开发循环、构建验证证据、归档快照、critic 审计到 retro 复盘串联起来。它不是 uv workspace 成员，不参与产品 `make gate` 的 ruff/mypy/pytest 扫描面；其自身质量由 harness 自测守护。对使用者而言，编排会话按技能进入工作流；角色 subagent 按 `agents/<role>.md` 与 `skills/<skill>/SKILL.md` 行事；维护者经 RUNBOOK 闸门介入。

## 项目结构
`harness/` 围绕“编排 + 角色 + 技能 + CLI + 制品契约”组织：
- 编排入口：`skills/dev-loop/SKILL.md` 与 `steps/step-0~7`。
- 角色定义：`agents/planner|implementer|reviewer|fixer|critic.md`。
- 技能入口：`skills/sdlc-precheck`、`skills/build-verify`、`skills/critic`。
- 领域无关 mutating CLI：`common/script/cli/*`（find_task、append_task、update_status、compute_parallel_batches、check_plan_quality、check_review_quality、count_diff_lines、unwrap_md、archive_round 等）。
- 制品契约：`DATA_CONTRACT.md` 与 `common/schema/*.schema.yaml`。
- 参考纪律：`common/reference/hard_constraints.md`、`loop_step_gating.md`、`loop_cli_scripts.md`、`dev_artifact.md`、`loop_final_summary.md`。

```mermaid
graph TB
Orchestrator["编排会话<br/>dev-loop SKILL.md"] --> Precheck["预检 sdlc-precheck"]
Orchestrator --> Steps["八步步骤<br/>step-0 ~ step-7"]
Steps --> Roles["角色 subagent<br/>planner/implementer/reviewer/fixer"]
Roles --> CLIs["mutating CLI<br/>find_task/append_task/update_status/..."]
Steps --> Evidence["构建验证 build-verify"]
Steps --> Archive["归档 archive_round"]
Archive --> Critic["critic 审计"]
Archive --> Retro["retro 复盘回写"]
CLIs --> Artifacts["execution/ 制品<br/>dev_plan / dev_self_review / roundNNN"]
```

**图示来源** 
- [skills/dev-loop/SKILL.md:1-87](file://harness/skills/dev-loop/SKILL.md#L1-L87)
- [harness/README.md:7-30](file://harness/README.md#L7-L30)
- [RUNBOOK.md:30-66](file://harness/RUNBOOK.md#L30-L66)

**章节来源**
- [harness/README.md:1-87](file://harness/README.md#L1-L87)
- [RUNBOOK.md:1-112](file://harness/RUNBOOK.md#L1-L112)

## 核心组件
- 八步 dev-loop：Step 0 Setup → Step 1 Solution（可选）→ Step 2 Plan → Step 3 Plan-Review → Step 4 Implement → Step 5 Task-Review → Step 6 Fix → Step 7 Summary。
- 预检：sdlc-precheck 在 Step 0 最先执行，BLOCKED 必须 STOP 上报。
- 构建验证：build-verify 走四层证据机制与 tally 自指规程，先落盘证据再跑 `make gate`，漂移必解释。
- 归档：Step 7 内调用 `archive_round.py` 冻结 `roundNNN` 快照，目标已存在 exit 3 拒绝。
- critic：审计冻结快照，产出 self_critic.md，P0/P1 gap 提单走 Fix→re-Review 完整回环。
- retro：归档后追加 `retro.md`，不改写快照内容。
- 角色派发：IDE Agent/Task 机制 spawn 自包含 prompt；无原生 skill 注册时走显式 Read 降级模式。
- 人工闸门：每大步骤 approve/revise；状态词/验收矩阵/VERSION/签字等维护者专属。

**章节来源**
- [skills/dev-loop/SKILL.md:30-87](file://harness/skills/dev-loop/SKILL.md#L30-L87)
- [RUNBOOK.md:9-66](file://harness/RUNBOOK.md#L9-L66)
- [harness/README.md:7-30](file://harness/README.md#L7-L30)

## 架构总览
下图展示一轮 feature 交付的端到端序列：预检 → 八步 loop → 构建验证证据 → 归档 → critic → retro。

```mermaid
sequenceDiagram
participant User as "用户"
participant Orchestrator as "编排会话"
participant Precheck as "sdlc-precheck"
participant Planner as "planner"
participant Implementer as "implementer"
participant Reviewer as "reviewer"
participant Fixer as "fixer"
participant CLI as "mutating CLI"
participant Archive as "archive_round"
participant Critic as "critic"
participant Retro as "retro"
User->>Orchestrator : 启动一轮 dev-loop
Orchestrator->>Precheck : 预检BLOCKED→STOP
Orchestrator->>Planner : Step 1/2 生成 solution/plan
Planner-->>CLI : append_task/check_plan_quality
Orchestrator->>Reviewer : Step 3 Plan-Review多轮
Reviewer-->>CLI : append_task/update_requirement
Orchestrator->>Implementer : Step 4 Implement单写者串行
Implementer-->>CLI : update_status
Orchestrator->>Reviewer : Step 5 Task-Review多轮
Reviewer-->>CLI : append_task/update_status
Orchestrator->>Fixer : Step 6 Fix单写者串行
Fixer-->>CLI : update_status
Orchestrator->>Orchestrator : Step 7 Summary
Orchestrator->>Archive : 冻结 roundNNN
Archive-->>Critic : 审计快照
Archive-->>Retro : 追加 retro.md
```

**图示来源**
- [harness/README.md:7-30](file://harness/README.md#L7-L30)
- [skills/dev-loop/SKILL.md:70-87](file://harness/skills/dev-loop/SKILL.md#L70-L87)
- [RUNBOOK.md:30-66](file://harness/RUNBOOK.md#L30-L66)

## 详细组件分析

### 八步 dev-loop 流程
- Step 0 Setup：收集 feature-id、requirement-file、allowlist、Solution 开关、task_parallel_count、分支决策，记录 `loop_base_ref`，kickoff 确认。
- Step 1 Solution（可选）：planner 写 `solution.md`，用户选型。
- Step 2 Plan：planner 通过 `append_task` 建 dev_plan 树，收尾 `check_plan_quality all`。
- Step 3 Plan-Review：per-task 批 + overall sweep；HARD-RULE 基于 `max_finding_severity` 与 `append_recommendation_count` 强制回环。
- Step 4 Implement：严格单写者串行实现 pending 任务。
- Step 5 Task-Review：per-task 批 + overall sweep；HARD-RULE 基于 `max_finding_severity` 决定 Fix 或收敛。
- Step 6 Fix：fixer 串行修复 pending/blocked finding，并可能跨任务 reassign；完成后回到 Step 5。
- Step 7 Summary：校验提交轨迹、计算行数表、写 summary、归档 round。

```mermaid
flowchart TD
S0["Step 0 Setup"] --> S1{"是否运行 Solution？"}
S1 --> |是| S1A["Step 1 Solution<br/>planner 写 solution.md"]
S1 --> |否| S2["Step 2 Plan<br/>append_task + check_plan_quality"]
S1A --> S2
S2 --> S3["Step 3 Plan-Review<br/>多轮 HARD RULE"]
S3 --> S4["Step 4 Implement<br/>单写者串行"]
S4 --> S5["Step 5 Task-Review<br/>多轮 HARD RULE"]
S5 --> |critical/major| S6["Step 6 Fix<br/>串行修复并重入 Step 5"]
S5 --> |minor/none| S7["Step 7 Summary<br/>summary + archive_round"]
S6 --> S5
```

**图示来源**
- [skills/dev-loop/steps/step-0-setup.md:1-117](file://harness/skills/dev-loop/steps/step-0-setup.md#L1-L117)
- [skills/dev-loop/steps/step-2-plan.md:1-92](file://harness/skills/dev-loop/steps/step-2-plan.md#L1-L92)
- [skills/dev-loop/steps/step-3-plan-review.md:1-317](file://harness/skills/dev-loop/steps/step-3-plan-review.md#L1-L317)
- [skills/dev-loop/steps/step-4-implement.md:1-86](file://harness/skills/dev-loop/steps/step-4-implement.md#L1-L86)
- [skills/dev-loop/steps/step-5-task-review.md:1-265](file://harness/skills/dev-loop/steps/step-5-task-review.md#L1-L265)
- [skills/dev-loop/steps/step-6-task-review-fix.md:1-148](file://harness/skills/dev-loop/steps/step-6-task-review-fix.md#L1-L148)
- [skills/dev-loop/steps/step-7-summary.md:1-152](file://harness/skills/dev-loop/steps/step-7-summary.md#L1-L152)

**章节来源**
- [skills/dev-loop/SKILL.md:70-87](file://harness/skills/dev-loop/SKILL.md#L70-L87)
- [skills/dev-loop/steps/step-0-setup.md:1-117](file://harness/skills/dev-loop/steps/step-0-setup.md#L1-L117)
- [skills/dev-loop/steps/step-7-summary.md:1-152](file://harness/skills/dev-loop/steps/step-7-summary.md#L1-L152)

### 预检 sdlc-precheck
- 每次 loop 启动/resume 前只读执行。
- BLOCKED → STOP 上报，禁止自行修好再跑。
- RESUME WARN 需与用户确认续跑或清场重开。
- 报告贴入 Step 0 留痕；环境实测具名。

**章节来源**
- [RUNBOOK.md:9-18](file://harness/RUNBOOK.md#L9-L18)
- [skills/dev-loop/steps/step-0-setup.md:7-10](file://harness/skills/dev-loop/steps/step-0-setup.md#L7-L10)

### 构建验证证据
- 结论只覆盖实际运行的步骤；skip 不算 green。
- 四层证据机制：文件名即裁决、环境实测具名、结论三元组、索引 FAIL/FAILCLOSED 行标。
- tally 自指规程：先落盘证据（含预测 tally）→ 跑 `make gate` → 实测 tally 对照，漂移必解释机理。
- 基线动态：以当前 HEAD 谱系最近 PASS gate 证据为准。

**章节来源**
- [RUNBOOK.md:30-38](file://harness/RUNBOOK.md#L30-L38)
- [DATA_CONTRACT.md:69-79](file://harness/DATA_CONTRACT.md#L69-L79)

### 归档 archive_round
- Step 7 内由编排器执行。
- 自动递增 round 号；目标已存在 exit 3 拒绝，无 --force。
- 要求 dev_plan/ 与 dev_self_review/ 双树齐备。
- 快照排除 `.lock`、`.gitignore` 覆盖锁 sidecar。
- `round_meta.yaml` 字段用于可比性（feature_id、requirement_version、harness_commit、ide_model、date、source_paths/file_counts）。

**章节来源**
- [RUNBOOK.md:39-50](file://harness/RUNBOOK.md#L39-L50)
- [DATA_CONTRACT.md:54-67](file://harness/DATA_CONTRACT.md#L54-L67)
- [skills/dev-loop/steps/step-7-summary.md:103-125](file://harness/skills/dev-loop/steps/step-7-summary.md#L103-L125)

### critic 审计
- 审计对象为冻结快照 `execution/<FEAT>/roundNNN/`，不得审计活树。
- 四维穷尽摄取：需求符合性、计划符合性、纪律符合性、遗漏面。
- 产出 `self_critic.md`，gap 表 + Adjudication 建议表（裁决列一律待裁决，状态列留维护者）。
- P0/P1 gap 由编排器走 CLI 提单 → fixer 处置 → reviewer 独立复核完整回环。

**章节来源**
- [RUNBOOK.md:52-60](file://harness/RUNBOOK.md#L52-L60)

### retro 复盘回写
- 落 `execution/<FEAT>/roundNNN/retro.md`，快照之后追加，不改写快照内容。
- 基准包括执行模式、回环轮数、finding 统计、摩擦点表、成本感受、结论。
- 摩擦点可修项修 harness，环境/流程类写入手册局限与对策。

**章节来源**
- [RUNBOOK.md:62-66](file://harness/RUNBOOK.md#L62-L66)

### 角色派发与 IDE 降级模式
- 首选 IDE Agent/Task 机制 spawn 自包含 prompt（含 hard_constraints 链接、allowlist、Feature ID、Requirement file、角色路径、Scenario/Scope、Category/Task）。
- 无原生 skill 注册 → 显式 Read `SKILL.md` 与当前 step 文件。
- 无派发工具 → 降级单会话顺序扮演，每次切换重读对应角色约束。
- 无 model pinning：如实记录 `ide_model: unpinned`。

**章节来源**
- [harness/README.md:57-71](file://harness/README.md#L57-L71)
- [skills/dev-loop/SKILL.md:26-29](file://harness/skills/dev-loop/SKILL.md#L26-L29)

### 人工闸门与维护者权限
- 每大步骤 approve/revise 闸门；并行化选项仅适用于只读 review 批。
- 维护者闸门：状态词/验收矩阵/VERSION/CHANGELOG 回写、Adjudication 裁决与签字、需求偏离批准、分支合并、features.md/ADR 定稿。
- pilot 代行 approve 仅限任务专属指令授权，且 HARD-RULE 强制回环不可绕过。

**章节来源**
- [common/reference/loop_step_gating.md:7-20](file://harness/common/reference/loop_step_gating.md#L7-L20)
- [RUNBOOK.md:76-87](file://harness/RUNBOOK.md#L76-L87)

### 关键数据流与状态机
- plan task：pending → done | blocked；done ⇔ done=true。
- finding：pending → done | blocked | disagreed。
- audit trail：what_is_done append-only，按 round 分隔首行自动生成。
- 机器行：reviewer Final Report 提供 `max_finding_severity` 与 `append_recommendation_count`；critic 提供 `max_gap_severity`。

```mermaid
stateDiagram-v2
[*] --> Pending
Pending --> Done : "完成"
Pending --> Blocked : "严重问题"
Done --> [*]
Blocked --> Pending : "解除阻塞"
[*] --> FindingPending
FindingPending --> FindingDone : "修复"
FindingPending --> FindingBlocked : "保留缺陷"
FindingPending --> Disagreed : "复核分歧"
FindingDone --> [*]
FindingBlocked --> [*]
Disagreed --> [*]
```

**图示来源**
- [DATA_CONTRACT.md:36-42](file://harness/DATA_CONTRACT.md#L36-L42)

**章节来源**
- [DATA_CONTRACT.md:36-52](file://harness/DATA_CONTRACT.md#L36-L52)

## 依赖关系分析
- 编排层依赖 skills/dev-loop 的步骤文件与 common/reference 纪律文档。
- 角色 subagent 依赖 agents/<role>.md 与 hard_constraints。
- 所有 mutating 操作统一走 common/script/cli/*，并通过 DATA_CONTRACT 约定的 schema 校验。
- 构建验证证据依赖仓库根 `make gate` 与 acceptance artifacts 命名正则。
- 归档依赖 archive_round.py 与 round_meta 可比性字段。

```mermaid
graph LR
DevLoop["dev-loop SKILL.md"] --> Steps["step-0~7"]
Steps --> Gating["loop_step_gating.md"]
Steps --> CLIs["common/script/cli/*"]
CLIs --> Schema["common/schema/*.schema.yaml"]
Steps --> Evidence["build-verify SKILL.md"]
Steps --> Archive["archive_round.py"]
Archive --> Critic["critic SKILL.md"]
Archive --> Retro["retro.md"]
```

**图示来源**
- [skills/dev-loop/SKILL.md:1-87](file://harness/skills/dev-loop/SKILL.md#L1-L87)
- [common/reference/loop_step_gating.md:1-32](file://harness/common/reference/loop_step_gating.md#L1-L32)
- [DATA_CONTRACT.md:27-52](file://harness/DATA_CONTRACT.md#L27-L52)

**章节来源**
- [harness/README.md:32-55](file://harness/README.md#L32-L55)
- [DATA_CONTRACT.md:27-52](file://harness/DATA_CONTRACT.md#L27-L52)

## 性能与并发特性
- 只读 review 批可并行（Step 3/5 per-task batch），由 `compute_parallel_batches.py --max-parallel` 控制。
- 写入步骤（Step 4 Implement、Step 6 Fix）严格串行，确保单机 flock 语义下的单写者纪律。
- overall sweep 始终串行，避免跨任务审查竞争。
- 不发布容量结论；O1 未解决，testbed 结果不代表现网吞吐/延迟。

**章节来源**
- [common/reference/loop_step_gating.md:16-31](file://harness/common/reference/loop_step_gating.md#L16-L31)
- [skills/dev-loop/steps/step-4-implement.md:5-21](file://harness/skills/dev-loop/steps/step-4-implement.md#L5-L21)
- [skills/dev-loop/steps/step-6-task-review-fix.md:9-37](file://harness/skills/dev-loop/steps/step-6-task-review-fix.md#L9-L37)

## 故障排查指南
- 预检 BLOCKED：停止并上报失败检查项，不自行“修好再跑”。
- 依赖环：`compute_parallel_batches` exit 3 表示 depends_on 环，STOP 并路由回 Plan-Review 修正。
- 工件手改：任何 execution/ YAML 必须通过 mutating CLI；手改违反 hard_constraints。
- 归档冲突：round 目录已存在 → exit 3，无 --force；历史保史不改写。
- 证据漂移：tally 自指规程要求先落盘预测 tally，再跑 `make gate`，实测对照并解释漂移机理。
- 人工闸门越权：状态词/验收矩阵/VERSION/签字等必须由维护者处理，subagent 不得代行。

**章节来源**
- [RUNBOOK.md:9-18](file://harness/RUNBOOK.md#L9-L18)
- [skills/dev-loop/steps/step-3-plan-review.md:83-86](file://harness/skills/dev-loop/steps/step-3-plan-review.md#L83-L86)
- [DATA_CONTRACT.md:43-52](file://harness/DATA_CONTRACT.md#L43-L52)
- [RUNBOOK.md:39-50](file://harness/RUNBOOK.md#L39-L50)
- [RUNBOOK.md:30-38](file://harness/RUNBOOK.md#L30-L38)
- [RUNBOOK.md:76-87](file://harness/RUNBOOK.md#L76-L87)

## 结论
`harness/` 通过八步 dev-loop 将预检、计划、实现、评审、修复、总结、归档、审计与复盘固化为可复现的工作流。它以 mutating CLI 为唯一写入通道，以 schema 与 DATA_CONTRACT 为制品契约，以 HARD-RULE 与人工闸门保障质量边界。critic 与 retro 分别承担冻结快照审计与经验沉淀，角色派发与 IDE 降级模式保证在不同环境下仍可稳定执行。对于生产 SIP 栈与平台代码，harness 是实验性编排底座，不应被误认为产品品牌或运维自动化全部能力。