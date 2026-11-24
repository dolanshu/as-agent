# as-agent-loop 建仓方案：在 3rdparty-as 工程纪律上落地 agent-loop 工作流

- 日期：2026-11-24
- 状态：Phase 0（建仓与基线）已完成（执行记录见文末追加节）；本文档为方案落盘稿，供后续阶段追溯
- 来源：整理自项目方案文件（as-agent-loop 新项目方案，只读参考），按仓内文档格式改写；保史纪律适用，后续修订以追加注记方式进行
- 基线：`3rdparty-as` 分支 R2612 @ `e254292`（快照时工作树干净，已核实）；本仓首 commit tag `base-r2612-e254292`

## 一、两项目调研结论摘要

### 1.1 ntas-ml（映射源）

本质：Cursor 上的显式 agent-loop 编排——`tas_dev/.cursor/skills/dev-loop`（Setup→Solution→Plan→Plan-Review 多轮→Implement→Task-Review 多轮→Fix→Summary 共 8 步，每步人工 approve 闸门）+ 18 个 model-pinned subagent + `tas_dev_critic` 离线评审（对照人类金标准 GT 打分，round001~006 实验归档）。

核心可迁移资产（IDE 中立）：`.cursor/common/` 下 4 个 YAML schema、9 个制品 CLI（flock 锁 + 状态机 + 拓扑并行分批 + 质量 lint）、`hard_constraints.md` 等纪律文档、HARD-RULE 收敛矩阵（reviewer 报告末尾 `max_finding_severity = ...` 机器可读行驱动 Fix↔Review 回环）。

必须吸取的教训：557 条 findings 中 96% 是行号漂移类噪声（severity 通胀空转）→ 新项目出生即带符号锚点引用、禁先例式 severity、doc-only finding 上限 minor；UT 输入须对齐生产形态；跨仓人工拷贝丢 round → 单仓一体化。

必须剥离：GitLab MR 自动化、Robot/tafe/tas-node 测试栈、Windows CDP 外围。「每任务自动 commit、message 说明 WHY」的 git 自动化纪律保留（新仓已解除 git 操作限制）。

### 1.2 3rdparty-as（目标域，分支 R2612 已实测确认，工作树干净）

工程形态：uv workspace Python monorepo（201 个 .py）+ 3 个 reSIProcate C++ native 扩展；`make gate`（ruff→mypy strict→unit/contract 1427 passed）四步门禁 + gate-strict/gate-native/test-e2e 验证链；无 CI，全靠本地门禁 + 5 个守护测试（workspace layout / requirements registry / evidence discipline 等）。

已有高度同构的人工循环：`.trae/skills/review-record`（gap P0/P1/P2→Adjudication 裁决表→处置→独立复核 -round2→维护者签字）；需求链 REQ-F/NF/S/G + FEAT-NNN 登记 + ADR + handoff 批次计划 + artifacts 证据（`PASS|FAIL-…-日期.txt` 正则强制）。

原仓关键约束：主 agent 不写文件、同一工作树单 writing subagent、git 红线（不 push/逐次批准才 commit）、保史 append-only、状态回写须维护者授权。新仓继承工程纪律，但解除全部 git 操作限制（见第二节）。

R2612 剩余工作试点池：FEAT-001/REQ-NF-19（已裁决、ADR-0032 未起草）、whitelist OR→AND（已裁决待立项）、PG 断线重连等；TCP/TLS segfault 与外部硬依赖项不适合首批。

## 二、新项目形态（决策）

独立新仓 `/home/shudong/project/as-agent-loop`（快照基线，不留历史，不考虑回流）：

- 以当前 R2612（HEAD `e254292`，工作树已确认干净）的文件快照为 base version：rsync 拷贝产品代码与文档，排除 `.git/`、`.venv/`、各类缓存（.mypy_cache/.pytest_cache/.ruff_cache/.cache）、node_modules（任意层级）、airgap-out 大制品、__pycache__；随后 `git init -b main` 全新仓，首个 commit 打 tag `base-r2612-e254292` 并在 README 记录来源仓路径与源 commit。
- 与原仓完全独立：不设 remote、无共同历史、不做回流；原仓后续演进与本项目脱钩（如需吸收上游改动，属未来可选的人工重放，不在本期范围）。源仓 3rdparty-as 与 ntas-ml 全程只读、零改动。
- 保留：全部产品代码、tests/ 守护测试、docs/ 文档链、Makefile 门禁——工程纪律原样继承，作为 agent-loop 的 hard_constraints 底座。
- 替换：`.trae/`、`.codebuddy/` 人工流程编排资产移出主路径（归档到 `harness/legacy/` 备查）；AGENT.md 修订 §10 派发章节指向新 harness、删除 git 红线条款（就地标注失效、原文保史），其余工程条款保留。
- 新增：`harness/`（普通目录，非 uv 成员，先例 scripts/、tools/）+ `execution/`（round 制品，大文件 gitignore）。
- git 纪律全面放开：agent 可自动 commit、建分支、打 tag（ntas-ml「每完成独立任务自动 commit、message 解释 WHY」纪律原样保留）；push 仅在用户自行配置远端后启用。唯一保留的 git 相关工程约束：不 force-push 共享分支、不跳过 hook（若启用）。

## 三、harness 架构（单仓一体化，吸取 ntas-ml 三仓胶水教训）

```
as-agent-loop/
├── src/ testbed/ tests/ docs/ Makefile …     # 原样继承（含守护测试与门禁）
├── harness/
│   ├── common/
│   │   ├── schema/          # 移植 4 个 schema（dev-plan/test-plan/self-review/category）
│   │   ├── script/cli/      # 移植 9 个域无关 CLI（find/append/update_status/update_requirement/
│   │   │                    #   compute_parallel_batches/check_plan_quality/check_review_quality/
│   │   │                    #   count_diff_lines/unwrap_md），stdlib+PyYAML
│   │   └── reference/       # hard_constraints（合并版，见下）、loop_step_gating、
│   │                        #   artifact 契约、anti_patterns（含防噪声新规）
│   ├── skills/
│   │   ├── dev-loop/        # 8 步编排骨架移植，域词替换（见四）
│   │   ├── test-loop/       # pytest 分层版（unit/contract/integration/e2e）
│   │   ├── build-verify/    # make gate → gate-strict → chart/alert-check → test-e2e → m2-native
│   │   │                    #   验证链 + PASS-/FAIL- 证据落盘（替代 ntas 的 docker/tafe skill）
│   │   ├── critic/          # feature 无关评审 skill：gap 表 + Adjudication 格式 + 证据三元组
│   │   └── sdlc-precheck/   # uv 成员/native 可构建/execution 干净/分支确认 预检
│   ├── agents/              # IDE 适配层：planner/implementer/reviewer/fixer/critic 角色定义
│   └── legacy/              # 原 .trae/.codebuddy 资产归档
├── execution/
│   ├── requirement/         # 输入需求（引用 docs/requirements/req-*，FEAT/REQ 作 slug）
│   └── <FEAT-NNN>/
│       ├── dev_plan/ dev_self_review/        # CLI 唯一写入通道
│       └── roundNNN/                          # critic 归档快照 + self_critic.md（同仓免拷贝）
└── docs/ …                  # 结论性产物仍按原仓纪律落 handoff/reviews/artifacts
```

### 3.1 纪律合并（hard_constraints 合并版，方案核心）

保留 ntas-ml：需求完整性（禁静默偏离，STOP 上报）、禁读其他 agent 对话史、制品只走 mutating CLI、allowlist 外源码禁读。

保留 3rdparty-as：make gate 四步定义不得改动、decide() 纯函数、ADR 注解、SIP 行为须探针实测、证据三元组（结论+PASS/FAIL 文件+日期）、保史 append-only、不得重开已裁决项、状态词/矩阵/VERSION 回写留维护者。

出生即带防噪声新规：reviewer 引用一律符号锚点（函数/类/ADR 编号，禁裸行号）；severity 只允许引用 rubric 原文，禁先例引证；doc-only finding 上限 minor；编排器对疑似误报有一次复核通道。

git 条款（新仓已解除限制）：每完成独立任务自动 commit，message 说明每处有意义编辑的 WHY；可按 feature/round 建分支与 tag；Summary 步产出「待回写清单」（状态词/矩阵/VERSION 回写仍留维护者闸门，这是工程治理而非 git 限制）。

### 3.2 IDE 适配（Qoder/Trae 系，非 Cursor）

分层原则：schema/CLI/reference/loop 步骤文档全部 IDE 中立；`harness/agents/` 为薄适配层。

Cursor 专属机制的替代：model pinning → 放弃（记为局限）；hooks 治理（deny-generalPurpose/enforce-model）→ 改为 sdlc-precheck 脚本 + spawn prompt 内嵌硬约束；`Task(subagent_type=…)` → 当前 IDE 的 subagent/Agent 派发机制（AGENT.md §10 已有 Trae/CodeBuddy 对照，沿用并补 Qoder）。

并行策略：writing subagent 并行度=1（单写者纪律保留——这是防同树写冲突的工程约束，与 git 限制无关）；只读 plan-review/task-review 可并行；`compute_parallel_batches.py` 保留用于批次排序。

Phase 1 首个动作是实测当前 IDE 的 skill 注册目录与 subagent 定义语法（用 create-skill/create-subagent 能力验证），适配层路径以实测为准，不预设。

## 四、域词替换映射（dev-loop 移植对照表）

| ntas-ml 概念 | as-agent-loop 对应 |
|---|---|
| feature-id ntasfm-13193 | FEAT-NNN / REQ-*（features.md 既有编号，不新设序列） |
| requirement 文件 | docs/requirements/req-*.md + prd.md（直接引用不复制） |
| C++/YANG/SBL planner 角色 | Python/as_platform/reSIProcate C++ engineer |
| dev_plan task 规格 | E18 work-plan 范本 + toggle 裁决节（ADR-0020）+ 同步更新清单 |
| self-review finding severity | P0/P1/P2 与 critical/major/minor 双标注（换算 Critical→P0） |
| critic audit | Adjudication 表格式（裁决/状态列留维护者），证据须指向 artifacts 三元组 |
| Robot FT / tafe / tas-node | pytest markers 分层 + testbed simulators + compose；iron rule「design for failure、禁弱化断言」原样保留 |
| create_mr.py（GitLab） | 移除；Summary 改为自动 commit（每仓一 feature 分支可选）+ 待回写清单 |
| HARD-RULE 收敛矩阵 | 原样保留（max_finding_severity 机器可读行 + critical/major 强制 Fix 回环） |
| round 归档人工拷贝 | 同仓 execution/<FEAT>/roundNNN/ 一键快照（CLI 新增 archive_round.py） |

## 五、实施阶段

### Phase 0 — 建仓与基线（0.5 天）

rsync 快照（排除 .git/.venv/缓存/node_modules/airgap-out）→ `git init` → 首 commit + tag `base-r2612-e254292` → README 记录来源；`uv sync` 后跑 `make gate` 确认基线绿（预期 1427 passed）。

归档 .trae/.codebuddy 到 harness/legacy/；建 harness/、execution/ 骨架；跑守护测试确认新目录不违规。

将本方案文档落盘 `docs/handoff/2026-11-24-as-agent-loop-bootstrap-plan.md`（含两项目调研摘要），供后续追溯。

### Phase 1 — 中立底座移植（1~2 天）

复制 4 schema + 9 CLI + reference 文档；CLI 逐个 `-h` 与最小样例自测（append→update_status→check_quality→batches 全链）。

实测当前 IDE skill/subagent 机制，写 harness/agents/ 适配层与 sdlc-precheck。

编写合并版 hard_constraints 与防噪声 rubric。

### Phase 2 — dev-loop 域化（2~3 天）

移植 dev-loop SKILL + 8 步文档，按第四节映射表替换域词；planner/implementer/reviewer/fixer 四角色定义。

编写 build-verify skill：验证链命令 + 期望计数 + PASS-/FAIL- 证据落盘（env-probe.sh 具名环境）。

test-loop 暂缓到 Pilot B 之后（首批用 build-verify 覆盖测试执行）。

### Phase 3 — critic 与 round 归档（1~2 天）

critic skill：输入 dev_plan/self_review/diff，输出 gap 表（P0/P1/P2 + 符号锚点实证）+ Adjudication 建议列；不自动关闭 finding、不签字。

archive_round.py：Summary 后快照 round 目录 + 记录可比性字段（需求版本/harness commit/模型/日期）。

首轮暂不做 GT 对照打分（无人类金标准），critic 以需求符合性 + 纪律符合性审计为主；GT 框架留作 v2。

### Phase 4 — 双试点（2~4 天）

Pilot A（纯文档，验证循环机制）：FEAT-001 / ADR-0032 起草。只跑 Setup→Plan→Plan-Review 多轮→Summary，产物落 docs/handoff + docs/reviews（-round2 并存），不动代码。验收：HARD-RULE 回环真实触发并收敛、Adjudication 表格式合规、守护测试全绿。

Pilot B（小代码需求，验证全链）：whitelist OR→AND（已裁决）。全 8 步 + build-verify + critic round001。验收：make gate/gate-strict 绿、证据文件落 artifacts、critic gap 全部处置或裁决、feature 分支自动 commit 且历史清晰可审计。

每试点结束写复盘 `execution/<FEAT>/roundNNN/retro.md`：噪声率、回环轮数、成本感受，回写 anti_patterns。

### Phase 5 — 固化与推广（0.5 天）

固化 RUNBOOK（开场预检→loop 调用→归档→复盘）与 DATA_CONTRACT 文档；基于双试点复盘修订 anti_patterns 与 rubric。

给出后续批次建议（PG 断线重连、FEAT-001 实现阶段等），本项目自此作为独立开发仓持续运转。

## 六、测试与验证计划

Phase 0/1：make gate 基线绿；5 个守护测试通过（证明 harness/execution 目录不违规）；CLI 全链自测脚本。

Phase 2/3：sdlc-precheck 干跑；用构造的迷你 plan 树验证 HARD-RULE 矩阵三分支（critical 强制回环 / minor 人裁量 / none 收敛）。

Phase 4：两试点即端到端验证；证据文件通过 test_evidence_discipline.py 正则与三元组检查。

全程原仓 /home/shudong/project/3rdparty-as 零改动（只读快照来源）。

## 七、风险与假设

IDE 机制假设：当前 IDE 的 skill/subagent 能力以 Phase 1 实测为准；若 subagent 派发不可用，降级为「单 agent 顺序执行 loop 步骤 + 独立会话扮演 critic」，循环纪律不变。

基线冻结：base version 固定在 R2612 `e254292`，与原仓后续演进脱钩；若原仓出现重大修复（如 TCP/TLS segfault），需人工评估是否重放，本项目不自动同步。

无 model pinning 与 hooks 治理，agent 行为一致性弱于 ntas-ml 原环境，靠 prompt 内嵌约束 + precheck + 制品 lint 兜底。

critic 无 GT 金标准，首轮评分是纪律/需求审计而非覆盖率打分，结论强度有限（已在 Phase 3 说明）。

成本：effort 不预设最高档；writing 并行度=1；review 噪声防护是最大控本杠杆。

## 八、交付物清单

新仓 /home/shudong/project/as-agent-loop（含 harness、execution、双试点产物与复盘，base tag `base-r2612-e254292`）。

方案/调研落盘文档（本文档）。

RUNBOOK + DATA_CONTRACT + 合并版 hard_constraints。

双试点复盘与后续批次建议清单。

## 九、Phase 0 执行记录（2026-11-24 追加，保史不改原文）

源仓核实：`git -C /home/shudong/project/3rdparty-as status --short` 干净，分支 R2612，HEAD `e254292`，与预期一致；快照后复查仍干净、HEAD 不变（全程只读）。ntas-ml 非 git 仓，未做任何改动。

快照与建仓：rsync 按方案排除项拷贝至 /home/shudong/project/as-agent-loop；`git init -b main`，首 commit `f5d9bfb`，tag `base-r2612-e254292`；不设 remote。README 末尾追加「项目来源」节（原文未改）。

归档与骨架：`.trae`→`harness/legacy/trae`、`.codebuddy`→`harness/legacy/codebuddy`（git mv；teams/ 为 gitignore 会话状态，文件系统移动并补新路径忽略规则）；harness/common/{schema,script/cli,reference}、harness/skills、harness/agents、execution/requirement 骨架各带 README；execution/ 大制品（*.zip、round 对话 dump）已追加 gitignore（含 WHY 注记）。

AGENT.md 修订：新增 §10.5 新仓 git 纪律（每独立任务自动 commit、message 说明 WHY、可建分支/tag、不 force-push 共享分支、不跳 hook）；旧 git 红线（§10.1/§10.3 示例、§10.4 closing 第 4 步、§11 逐次批准）就地划线标注失效、原文保留；派发对照表补注 harness/ 与 harness/skills/dev-loop（Phase 2）；门禁四步、文档链、编码约定、证据纪律、状态回写须维护者授权等工程条款全部保留。

环境就绪：`uv sync` 成功（uv 0.12.15，无网络受限问题）。

make gate 实测（四步定义未改）：ruff format --check 664 files already formatted → ruff check All checks passed → mypy strict 101 source files 无问题 → pytest unit/contract **1428 passed, 1 skipped, 271 deselected, 0 failed**，pytest 段 11.40s，make gate 总耗时 12.23s。计数与方案预期 1427 差 1：源仓 docs/handoff/2026-11-03-phase2-deploy-summary.md 已记录 1428 passed / 1 skipped / 271 deselected，1427 为 E18 时期（2026-11-03 前）旧计数，实测与源仓最新记录完全一致；skip 为 S10 408 子例诚实缺口（既有，非本次引入）。

守护测试确认：tests/ 下 5 个守护文件（workspace_layout / requirements_registry / evidence_discipline / version_consistency / layer_boundaries）均带 `pytest.mark.unit`，随 gate 的 `-m "unit or contract"` 全量收集（无豁免），显式运行 216 passed；tests/ 全量 228 passed。harness/、execution/ 为非 uv 成员普通目录，不在 pytest testpaths / mypy files / ruff src 扫描面内，未触发任何布局违规。

偏差与问题：① 预期计数 1427 为旧值，实际 1428（已核实来源，非异常）；② 首次 make gate 后台运行输出未能捕获，重跑一次记录完整输出（两次均绿，日志 tmp/gate-baseline.log，tmp/ 已 gitignore）；③ .codebuddy/teams 移动后原忽略规则失配，已补新路径规则（保持会话状态不入库原意）。无门禁定义改动、无测试弱化。