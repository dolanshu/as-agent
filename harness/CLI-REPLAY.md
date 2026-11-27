# CLI-REPLAY — 纯 CLI 模式逐命令重放手册（FEAT-002 蓝本）

面向维护者：如果没有 IDE Agent 派发、只有一台终端，一轮 dev-loop 到底应该怎么跑。本手册以 Pilot B（FEAT-002 主叫白名单 OR→AND，分支 `feat/feat-002-whitelist-and`）的真实执行过程为蓝本——Pilot B 当时就是单会话降级模式（无 IDE Agent 派发，显式读 SKILL.md + 终端跑 CLI），所以纯 CLI 重放与实际过程同构，不是另一套流程。所有命令参数均提取自真实契约（`harness/common/script/cli/` 各脚本模块 docstring 与 `-h` 输出）与实际制品（`git show feat/feat-002-whitelist-and:<路径>` 只读提取），不凭记忆编造；规则正文不复述，单源链接见各节。

## 0. 模式说明：CLI 管状态机，内容靠角色产出

**三种等价运行形态。** 同一套 harness 契约可以在三种形态下运行，制品与纪律完全一致：① IDE Agent 派发——编排会话经 IDE Agent/Task 机制派发 `harness/agents/<role>.md` 角色 subagent（原生注册目录未确证，实际走显式 Read SKILL.md 的降级方案，见 [`agents/README.md`](agents/README.md) §1–2）；② 单会话 AI 扮演——派发不可用时，经维护者明确批准，由一个 AI 会话顺序扮演全部角色，每次切换重读对应角色定义（Pilot A/B 实际采用，见 [`RUNBOOK.md`](RUNBOOK.md) §2.4）；③ 纯人工扮演——维护者本人按本手册逐条执行命令，自己产出 plan 文本、finding 结论与代码。三者只是"谁来产出内容"不同，状态机写入通道、HARD-RULE 矩阵、证据纪律、git 纪律完全相同。

**边界（必须讲透）：CLI 管制品状态机，内容靠角色产出。** 10 个 CLI（速览表见 [`README.md`](README.md) §二）只负责制品的落盘、校验与锁：`append_task` 追加任务/finding、`update_status` 翻状态、`update_requirement` 重写规格、`check_*_quality` lint、`compute_parallel_batches` 拓扑分批、`archive_round` 冻结快照等。它们不生成任何内容——plan 的 `task_requirement` 文本、finding 的结论与 severity 分级、代码改动本身，全部由扮演 planner/reviewer/implementer/fixer 角色的人或任意 AI 会话产出，再经 CLI 落盘。**harness 不是无人值守调度器**：没有后台进程替你跑步骤、替你判断 severity、替你批准闸门；每一步的"目的/角色/命令/验证"都要由执行者主动走完。制品禁手改（hard_constraints 块 A）：`execution/<fid>/dev_plan/`、`dev_self_review/` 下任何文件（含 `category.yaml`、`summary.yaml`）只能经 mutating CLI 写入。

**与 IDE 降级模式的关系。** 本手册 = RUNBOOK §2.4 降级单会话模式去掉"AI 会话"后的操作化展开：把"重读角色定义 → 产出内容 → 调 CLI → commit → 闸门"拆成可直接复制的命令序列。纪律单源不变：[`hard_constraints.md`](common/reference/hard_constraints.md)（块 A/B/C/D）、[`RUNBOOK.md`](RUNBOOK.md)（操作序列与局限对策）、[`DATA_CONTRACT.md`](DATA_CONTRACT.md)（制品契约）、`skills/dev-loop/steps/step-0~7`（步骤全文）。本手册与它们冲突时以单源为准。

**统一调用约定。** 全部命令从仓根（`/home/shudong/project/as-agent-loop`）运行——`execution/` 相对 CWD 解析；入口统一 `uv run --with pyyaml python harness/common/script/cli/<name>.py …`（PyYAML 经 `--with` 注入，不改 workspace pyproject）。首次使用某 CLI 前先 `-h` 拿紧凑摘要 + exit codes，再读模块 docstring 全契约（WHY(F3)：`-h` 长输出会被 IDE 终端截断，文件读取不会）。长 payload 用 **scratch JSON 文件 + `$(cat …)` 传参**（Pilot B retro §4 与 RUNBOOK §9 F6 的稳定手法，长 finding 文本无引号逃逸问题）；scratch 目录放工作区内仓外（如 `/home/shudong/project/pilot-b-scratch/`）或仓内 gitignored `tmp/`，不要放 `/tmp`（IDE Write 工具禁写，F6）。Pilot B 实际还用 Python 脚本批量构造 payload（`pilot-b-scratch/mkpayloads.py`、`fix_round2.py`，`json.dumps(..., ensure_ascii=False)` 经 subprocess 传参），与 `$(cat)` 等价，任选其一。下文示例中 `scratch/` 均指你的 scratch 目录。

**FEAT-002 蓝本常量（示例参数真实值）。** feature-id `FEAT-002`；需求文件 `docs/requirements/prd.md`（REQ-S-1 §4 peer allowlist validation，裁决 D4-02 2026-10-31）；分支 `feat/feat-002-whitelist-and`（自 `main@93aa5ec` 切出，保留不合并）；`loop_base_ref = 93aa5ec`；类目 `adr-and-requirements`（C01，T01/T02）、`transport-semantics`（T03/T04）、`build-and-verify`（T05）；依赖图 T01←T02、T01←T03、T03←T04、{T02,T03,T04}←T05。重放其它 feature 时替换规则：`FEAT-002`→你的已登记 FEAT 编号（`docs/requirements/features.md` 是唯一分配器）、`93aa5ec`→你的 kickoff HEAD、类目/任务名→你的 plan 内容；命令结构不变。

**分层执行模型与 Pilot B 还原见 [`EXECUTION-MODEL.md`](EXECUTION-MODEL.md)：本文"三种等价运行形态"即该文编排层的三种形态，"CLI 模式"的术语澄清与三层正交定义以该文为准。**

## 1. 逐步手册

每步固定四栏：**目的 / 扮演角色与产出内容 / 精确命令 / 产物路径与验证方式**。步骤编号沿用 dev-loop 8 步（Step 1 Solution 可选，FEAT-002 按裁决 D4-02 方向已定而跳过，重放时若需要见 `steps/step-1-solution.md`）。

### Step 0 — Setup（预检 + 收集输入）

**目的。** 开跑前把地基核清（分支/基线 tag/workspace 同步/execution 状态/gate 可跑/feature 登记），收集 7 项输入并记录 diff 基线，避免在脏地基上写制品。

**扮演角色与产出内容。** 编排者（无 subagent）。产出：预检报告留痕、kickoff 确认块（feature-id / 需求文件 / allowlist / Solution 开关 / task_parallel_count / 分支决策 / `loop_base_ref`）。纯人工模式下这些就是你自问自答并写进 scratch 记录的清单；allowlist 示例（FEAT-002 真实范围）：`src/platform/src/as_platform/`、`src/platform/tests/`、`docs/`。

**精确命令。**

```bash
# 预检（只读，不修复；--json 供机器判读，缺省逐行文本）
uv run --with pyyaml python harness/skills/sdlc-precheck/scripts/precheck.py \
    --feature-id FEAT-002 --json
# FEAT 未登记但有 REQ 引用时加 --req REQ-XX；基线 tag 默认 base-r2612-e254292，可 --base-tag 覆盖

# 记录 diff 基线（Step 7 行数表用）；可选切 feature 分支
git rev-parse HEAD                       # FEAT-002 当时 = 93aa5ec
git checkout -b feat/feat-002-whitelist-and   # 可选；默认留在当前分支

# 已实现痕迹预检（防重复实现；rg 不在位时用 grep 等价，WHY(F1)）
git log --oneline -i --grep 'FEAT-002'
grep -rilE 'FEAT-002' src/ testbed/ tests/ docs/
```

**产物路径与验证方式。** 预检 verdict 判读（单源 [`sdlc-precheck/SKILL.md`](skills/sdlc-precheck/SKILL.md)）：全 PASS → `READY`（exit 0，直接进 loop）；无 FAIL 有 WARN → `READY-WITH-WARNINGS`（exit 0，逐条呈现 WARN，`execution_state` RESUME 必须确认续跑还是清场重开）；任一 FAIL → `BLOCKED`（exit 1，**STOP 上报，禁自行"修好再跑"**——登记 feature/补 tag/sync 都是写动作，须维护者确认）；用法错误 exit 2（含未从仓根运行）。FEAT-002 真实输出（`pilot-b-scratch/precheck-feat002.json`）：6 项全 PASS，verdict READY，`execution/FEAT-002/ absent — clean start`。预检报告贴入 Step 0 记录留痕（append-only）。

### Step 2 — Plan（建类目 + 任务树）

**目的。** 把需求拆成依赖有序的原子任务树，每个任务带 E18 规格（7 节：gap 清单/设计/同步更新清单/执行步骤表/DoD/toggle 裁决/scope guard），落盘为可被后续 CLI 读取的 YAML。

**扮演角色与产出内容。** planner（角色定义 [`agents/planner.md`](agents/planner.md)，Scenario: plan-design）。产出内容 = 类目划分 + 每任务 `name` / `depends_on` / `task_requirement` 全文。规格模板 exemplar：`docs/handoff/2026-11-03-e18-work-plan.md`；字段语义单源 `common/schema/dev-plan.schema.yaml` 与 `category.schema.yaml`。CLI 只负责编号、校验、落盘——规格写得多好完全取决于你。

**精确命令。** 先把 payload 写成 scratch JSON 文件（结构取自真实 `task_T03.yaml`；`task_id` 可省略由脚本全局自动分配 T<max+1>，给了就必须等于 T<max+1>；`depends_on` 必填，基础任务传 `[]`）：

```bash
cat > scratch/task-t03.json <<'EOF'
{
  "name": "Add PeerPolicy.require_both_dimensions + AND branch in authorize_peer + seam/rejection UTs",
  "depends_on": ["T01"],
  "task_requirement": "## 1. Requirement clauses / gap list\n\nRealises REQ-S-1 under D4-02 …（此处为节选示意；重放时写完整 E18 七节规格，FEAT-002 全文见 git show feat/feat-002-whitelist-and:execution/FEAT-002/dev_plan/transport-semantics/task_T03.yaml）\n\n## 5. DoD\n\n| command | expected |\n|---|---|\n| make gate | green; passed count >= baseline + new tests |",
  "what_is_done": "",
  "status": "pending",
  "done": false
}
EOF

# 首次进入新类目必须带 --category-description（脚本自动建类目 + category.yaml + self-review 镜像目录）
uv run --with pyyaml python harness/common/script/cli/append_task.py \
    --type dev-plan --feature-id FEAT-002 \
    --category transport-semantics \
    --category-description 'The only category touching src/: authorize_peer AND-mode semantics behind PeerPolicy.require_both_dimensions (default off), env wiring AS_PEER_WHITELIST_MATCH_AND, and production-shaped unit tests including the REQ-S-1 403 rejection path.' \
    --task-json "$(cat scratch/task-t03.json)"

# 已有类目追加后续任务：省略 --category-description（给了也被静默忽略）
uv run --with pyyaml python harness/common/script/cli/append_task.py \
    --type dev-plan --feature-id FEAT-002 \
    --category transport-semantics \
    --task-json "$(cat scratch/task-t04.json)"

# 全树 lint（每个类目+任务落盘后、final commit 前必跑；子命令 dedupe/renumber/status/yaml/all）
uv run --with pyyaml python harness/common/script/cli/check_plan_quality.py \
    all --type dev-plan --feature-id FEAT-002

# 拓扑分批（验证 depends_on 无环；--max-parallel 对应 task_parallel_count）
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id FEAT-002 \
    --status pending --max-parallel 2 --output json

# 收尾 commit（explicit paths；含 CLI 自动刷新的 summary.yaml / category.yaml，WHY(F5)）
git add execution/FEAT-002/dev_plan/
git commit -m "FEAT-002: add implementation plan — REQ-S-1 coverage + E18 task specs (T01-T05) with ADR-0020 toggle adjudication and sync-update lists, so downstream implementer/reviewer work from an adjudication-faithful, dependency-ordered plan"
```

**产物路径与验证方式。** 产物：`execution/FEAT-002/dev_plan/<category>/task_T<NN>.yaml` + `category.yaml` + 两侧 `summary.yaml`（CLI 自动刷新）。验证：`append_task` stdout 一行 `# <path>:<line> category=<NAME> task_id=<T??> appended`（exit 0）；`check_plan_quality all` exit 0 且报告 compliant（dedupe/renumber/status/yaml；renumber 改号需显式 `--fix-id-gap` opt-in，默认保号稳定）；`compute_parallel_batches` exit 0 输出 batches（exit 3 = 依赖环，STOP）。FEAT-002 真实结果：5 任务 3 类目，commit `eace240`。注意 `--type` 是 loop 绑定的：dev-loop 只传 `dev-plan`/`dev-self-review`，混传 test-* 会污染锁命名空间（块 A）。

### Step 3 — Plan-Review（多轮；HARD-RULE 不可绕过）

**目的。** 逐任务 + 全树两轮审查 plan 规格，critical/major 强制再轮，直至收敛（none/0 或 minor/0 人裁量）才许进 Implement。reviewer 同时是 plan 级 fixer（`update_requirement` 重写规格 + 推荐新任务），没有单独的 planner 重规划子步。

**扮演角色与产出内容。** reviewer（[`agents/reviewer.md`](agents/reviewer.md)，Scenario: plan-review，Scope: per-task 每任务一次 + Scope: overall 每轮尾部一次）。产出内容 = finding 文本（`finding_requirement` 必须以字面前缀 `[severity: critical|major|minor] — ` 开头，接双标注 P-tag `[P0]`/`[P1]`/`[P2]`，severity 理由只引 rubric 原文禁先例引证，符号锚点禁裸行号——块 C）、规格重写全文、Final Report 机器行。单会话/纯人工模式下按任务顺序各审一遍再全树审一遍，overall 必须带上各 per-task 的 severity 表以去重。

**精确命令。** ① 枚举本轮审查批（round 1 只 pending；round 2+ 含 blocked；推荐驱动轮只审新追加任务 `--task-id T??,…`）：

```bash
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id FEAT-002 \
    --status pending --max-parallel 1 --output json   # 单会话/纯人工固定 --max-parallel 1
```

② reviewer 立 finding（真实格式取自 `dev_self_review/transport-semantics/task_T03.yaml` finding 0，节选）：

```bash
cat > scratch/finding-t03.json <<'EOF'
{
  "task_id": "T03",
  "finding": {
    "finding_requirement": "[severity: critical] — [P0] D3.1 file path must resolve on disk — FAILED. task_T03.yaml §2 caller chain cites 'ResipRuntimeListener._on_invite (src/platform/src/as_platform/runtime/resip_runtime.py)'; that path does not exist. Actual location: src/platform/src/as_platform/sip/resip_runtime.py. Rubric: nonexistent file cited in a spec = critical (unimplementable citation as written). Expected: every resip_runtime.py reference in the spec carries the sip/ path.",
    "what_is_done": "",
    "status": "pending",
    "done": false
  }
}
EOF
uv run --with pyyaml python harness/common/script/cli/append_task.py \
    --type dev-self-review --feature-id FEAT-002 \
    --category transport-semantics \
    --task-json "$(cat scratch/finding-t03.json)"
```

payload 两种形态：向**已有** task 块追加单条 finding 用 `"task_id" + "finding": {…}`（上例）；**新建** task 块用 `"task_id" + "findings": [{…}, …]`（plan 侧类目必须已存在，self-review 侧不自动建类目）。③ 有 critical 时把 plan 任务置 blocked：

```bash
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-plan --feature-id FEAT-002 \
    --update-data '{"task_id":"T03","status":"blocked","what_is_done_append":"--- plan-review-block (2026-11-24) ---\nPlan-review round 1 filed 1 critical (D3.1 wrong path) + 1 major (D5.1 missing caller enumeration). See dev_self_review/transport-semantics/task_T03.yaml findings 0-1."}'
```

④ 下一轮 reviewer-as-fixer 重写规格（`update_requirement` 传**完整**修订后规格，禁 diff/禁空值；Pilot B 真实手法：读盘上 YAML → 字符串替换 → 全量回写，见 `pilot-b-scratch/fix_round2.py`）：

```bash
cat > scratch/rewrite-t03.json <<'EOF'
{"task_id": "T03", "task_requirement": "<完整修订后的七节规格全文——把 runtime/resip_runtime.py 全部改为 sip/resip_runtime.py，并补直接测试调用方枚举 + seam-agreement 不变式>"}
EOF
uv run --with pyyaml python harness/common/script/cli/update_requirement.py \
    --type dev-plan --feature-id FEAT-002 \
    --update-data "$(cat scratch/rewrite-t03.json)"
```

⑤ 关闭 finding（`finding_index` 0-based，与 `finding_requirement_match` 二选一；`what_is_done_append` 首行非 `--- … ---` 头时脚本自动插 `--- round N (日期) ---`，WHY(F4)）：

```bash
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-self-review --feature-id FEAT-002 \
    --update-data '{"task_id":"T03","finding_index":0,"status":"done","what_is_done_append":"--- round 1 (2026-11-24) ---\nupdate_requirement.py rewrote task_T03.yaml §2: every resip_runtime.py reference now carries the verified path src/platform/src/as_platform/sip/resip_runtime.py. The nonexistent-path failure mode is removed from the spec."}'
```

⑥ 四前提满足后解禁 T03（blocked→pending；四前提单源 [`agents/reviewer.md`](agents/reviewer.md)：当前 blocked / 本轮无新 critical / 3a 重写已移除失败模式或 3b 新任务覆盖或 3c 新实证推翻 / 未静默放宽；真实 payload 取自 `fix_round2.py`）：

```bash
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-plan --feature-id FEAT-002 \
    --update-data '{"task_id":"T03","status":"pending","what_is_done_append":"--- plan-review-unblock (2026-11-24) ---\nRound 2: no new critical filed for T03. Precondition 3a satisfied — update_requirement.py rewrites removed both cited failure modes. Findings 0-1 closed done in dev_self_review. Re-read revised spec on disk; unblocked for Implement."}'
```

⑦ Final Report 机器行与抓取（每份 reviewer 报告末尾必须有；orchestrator 唯一读取通道）：

```
max_finding_severity = critical|major|minor|none
append_recommendation_count = N
```

```bash
# 报告存盘后抓取（step 文件用 rg；rg 不在位时 grep -E 等价，WHY(F1)）
grep -E '^max_finding_severity = ' scratch/reviewer-t03-r1.txt
grep -E '^append_recommendation_count = ' scratch/reviewer-t03-r1.txt
```

**HARD-RULE 三分支决策表**（折叠 per-task + overall 后取 `round_max_severity` 与 `round_append_count`；正文单源 `steps/step-3-plan-review.md`）：

| 分支 | 条件 | 决策 |
|---|---|---|
| 强制再轮（severity 驱动） | `round_max_severity ∈ {critical, major}` | 必须再跑一整轮（per-task 批 + overall sweep）；approve/proceed 选项灰掉，只能 proceed-to-next-round 或 revise |
| 强制再轮（推荐驱动） | severity ≤ minor 但 `round_append_count > 0` | orchestrator 先经 `append_task --type dev-plan` 落盘推荐任务（subagent 自己永不建 plan 任务），再只对新 task_id 审一轮 + overall 全树；任何 plan 任务未经至少一轮 plan-review 不得进 Implement |
| 人裁量 | `minor/0` 或 `none/0` | proceed（默认）/ another-round / revise |

**产物路径与验证方式。** finding 落 `execution/FEAT-002/dev_self_review/<category>/task_T<NN>.yaml`；规格重写落 plan 侧原文件；每轮收尾 `check_review_quality.py all --type dev-self-review --feature-id FEAT-002` + `check_plan_quality.py all --type dev-plan --feature-id FEAT-002`，commit explicit paths（`dev_self_review/` + `dev_plan/`）。FEAT-002 真实回环：R1 立 4 findings（T03 critical 错路径 + major 缺调用方；T01/T04 minor），T03 blocked，commit `d6a55ae`；R2 重写 + 4 findings 全 done + 四前提解禁，none/0 → proceed，commit `ce8d60b`。纯人工模式下机器行仍必须写出并读取——它是你给自己设的不可绕过闸门，不是给 AI 看的装饰。

### Step 4 — Implement（单写者严格串行）

**目的。** 按拓扑序逐任务实现代码 + UT，跑 DoD 验证，把审计轨迹与状态翻回制品。writing 并行度恒为 1（块 D），与 task_parallel_count 无关。

**扮演角色与产出内容。** implementer（[`agents/implementer.md`](agents/implementer.md)），每任务一次。产出内容 = 代码改动 + 测试 + `what_is_done` 审计文本（Files / Anchors verified / Scenario matrix / DRY / Validators 五段，真实范例见 `task_T03.yaml` what_is_done round 1）。**此步没有"改代码"的制品 CLI**——代码用编辑器/任意工具改，CLI 只管改完后的状态衔接：验证绿 → `update_status` 把任务 pending→done 并 append round-N 审计 → commit。

**精确命令。**

```bash
# 工作批枚举（--max-parallel 1 固定；exit 1 = 无 pending，直接到闸门；exit 3 = 依赖环 STOP）
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id FEAT-002 \
    --status pending --max-parallel 1 --output json

# 按 task_requirement 改代码 + UT 后，跑该任务 DoD（T03 真实 DoD）：
uv run pytest src/platform/tests/test_transport_seam.py src/platform/tests/test_req_s1_whitelist_rejection.py
make gate          # 绿于基线（动态口径见 build-verify 节）；禁弱化断言换绿

# 状态衔接：pending → done + round-N append（首行 --- round N --- 可自带给定，否则脚本自动插）
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-plan --feature-id FEAT-002 \
    --update-data '{"task_id":"T03","status":"done","what_is_done_append":"--- round 1 (2026-11-24) ---\nFiles: src/platform/src/as_platform/sip/transport.py (PeerPolicy gains require_both_dimensions: bool = False; authorize_peer final return splits AND/OR by flag) + 2 test files (11 new tests).\nValidators: uv run pytest two files -q -> 44 passed; make gate -> 1441 passed, 1 skipped (baseline 1430 + 11 new); make gate-strict -> clean."}'

# commit（explicit paths 含两侧 summary.yaml 与变更的 category.yaml，WHY(F5)；message 解释 WHY）
git add src/platform/src/as_platform/sip/transport.py src/platform/tests/test_transport_seam.py \
        src/platform/tests/test_req_s1_whitelist_rejection.py \
        execution/FEAT-002/dev_plan/ execution/FEAT-002/dev_self_review/
git commit -m "feat(FEAT-002/T03): authorize_peer AND mode behind require_both_dimensions (default off)"
```

**产物路径与验证方式。** 代码落 allowlist 内路径；审计落 plan 任务 `what_is_done`（append-only，块 B）；`update_status` stdout `# <path>:<line> task_id=T03 status=done done=true`（status/done 不变式由脚本强制）。每任务交回必核 `git status --porcelain`（必须干净）+ `git diff HEAD~1 --stat` 对照自报（trust but verify）；未 commit 交回 = 失败，STOP。FEAT-002 真实链：T01 `718f10b`（ADR-0033 draft）→ T02 `467693a`（文档注记）→ T03 `46d8541`（AND 分支 + 11 UT）→ T04 `8414290`（env wiring + 13 UT）→ T05 `3614129`（证据 + handoff）。

### Step 5/6 — Task-Review ↔ Fix 回环（直至 none/0）

**目的。** 对已实现代码逐任务 + 全树审查；critical/major 强制 Fix→再 Review，minor 人裁量，none 默认 declare-done。Step 6 永远回灌一轮新 Step 5（task_review_round + 1），Step 5/6 之间没有新闸门。

**扮演角色与产出内容。** reviewer（Scenario: task-review，per-task + overall）产出代码级 finding（同 Step 3 前缀格式，critical 时把 plan 任务 done→blocked）；fixer（[`agents/fixer.md`](agents/fixer.md)）产出代码修复 + finding 关闭审计（fix / block / disagreed 三路径，disagreed 须 rubric 实证，禁静默丢弃）。Step 5 机器行只有 `max_finding_severity = …`（无 append_recommendation_count——Task-Review 不建 plan 任务；跨任务缺口记 Open risks 留待下轮 Step 3）。

**精确命令（回环序列）。**

```bash
# ① Step 5 round 1 范围 = 全部 done 任务（round 2+ = step6_touched_tasks，用 --task-id）
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id FEAT-002 --status done --max-parallel 1 --output json

# ② reviewer 立 finding：append_task --type dev-self-review（payload 同 Step 3 ②；真实例：T03 minor 陈旧行号锚点）
#    critical 时：update_status --type dev-plan '{"task_id":"T??","status":"blocked",…}'

# ③ 闸门：round_max_severity ∈ {critical,major} → 强制 proceed-to-fix；minor → 人裁量；none → declare-done

# ④ Step 6 枚举未闭 finding（exit 1 = 无未闭，回环空转一轮 Step 5 即收敛；--limit 10 截断则续跑）
uv run --with pyyaml python harness/common/script/cli/find_task.py \
    --type dev-self-review --feature-id FEAT-002 \
    --status pending,blocked --limit 10 --no-body

# ⑤ fixer 工作批拓扑序（依赖图在 plan 侧，不在 self-review 侧）
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id FEAT-002 \
    --task-id T01,T03 --max-parallel 1 --output json

# ⑥ fixer 改代码 + 跑 DoD（make gate 绿）后逐 finding 关闭（真实 payload 见 scratch/critic-gap-fix.json 同构）
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-self-review --feature-id FEAT-002 \
    --update-data '{"task_id":"T03","finding_index":2,"status":"done","what_is_done_append":"--- round 1 (2026-11-24) ---\nFix: replaced stale resip_runtime.py line citations with symbol anchors in test_req_s1_whitelist_rejection.py module docstring. Validator: make gate exit 0 — 1468 passed, 1 skipped."}'

# ⑦ 全部 finding done 后，若 plan 任务仍 blocked 则解禁回 done
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-plan --feature-id FEAT-002 \
    --update-data '{"task_id":"T03","status":"done","what_is_done_append":"--- round 2 (2026-11-24) ---\nAll findings closed done; unblocked."}'

# ⑧ commit 后回到 ①（round 2+ 用 --task-id <step6_touched_tasks>），直至某轮 none/0 → declare-done
```

**产物路径与验证方式。** finding/审计落 `dev_self_review/<category>/task_T<NN>.yaml`；每轮收尾 `check_review_quality.py all --type dev-self-review --feature-id FEAT-002`；跨任务 re-assignment（fixer 把 finding 标 blocked + `reassign_recommendation`，orchestrator 经 `append_task` 转挂 owner + `update_status` 重开 owner 为 blocked）的完整命令见 `steps/step-6-task-review-fix.md`——任何被重开的 owner 仍 blocked 时禁 declare-done。FEAT-002 真实回环：R1 立 2 minor（T01/T03，commit `6b37f64`）→ Fix 两批次（`979dc6c`、`6a84766`）→ R2 复核实质解决 none/0 → declare-done；标准 exit 标签 `step-6-then-step-5-clean`。

### build-verify — 验证链与证据（Step 4/6 的 DoD 底座，T05 专职跑全链）

**目的。** 每个验收结论都骑在可失败的验证 + 四层证据机制上；结论只覆盖实际运行的步骤，skip 永不算 green。

**扮演角色与产出内容。** implementer/fixer 跑任务 DoD 命名的链段；T05（build-and-verify 类目）跑全链并落证据 + handoff。产出内容 = 每步一份证据文件（命令 + exit code + 完整相关 stdout + 环境具名 + 三元组）+ 批次索引行。单源 [`build-verify/SKILL.md`](skills/build-verify/SKILL.md)。

**精确命令（按序；各步独立，一步 FAIL 不豁免其它步）。**

```bash
tools/env-probe.sh --markdown        # 环境实测具名（注册表 docs/environments.md；禁匿名「本机」）
make gate                            # ① ruff format --check + ruff check + mypy + pytest -m "unit or contract"（四步定义不可变）
make gate-strict                     # ② gate + scripts/check_adr_annotations.py（ADR 注解扫描）
make chart-check                     # ③ helm lint + template guards（缺 helm → FAILCLOSED，绝不 skip 算绿）
make alert-check                     # ④ promtool check rules deploy/alerts/as-alerts.yaml → SUCCESS: N rules found
make m2-platform-resip-build         # ⑤ 前置：native 扩展（test-e2e 必需；缺 _resip_runtime 是 FAIL 不是 skip）
make test-e2e                        # ⑤ uv run pytest -m e2e -q（TCP/TLS 用例受 known-issue segfault 影响，如实归因）
make m2-native                       # ⑥ restore → build → smoke（cmake + C++ 工具链 + vendor 前提）
# 侧链（DoD 命名时才跑）：make test-integration / test-integration-compose（PG 55432）/ gate-native；make test-perf 永不做 commit gate
```

**期望计数口径（动态，WHY(F9)）。** 不照抄任何文档里的历史数字：以当前 HEAD 谱系**最近一份 PASS gate 证据**为基线，按 Evidence protocol 第 5 条预测漂移。FEAT-002 真实漂移链：1430（Pilot A 收口）→ T03 +11 → 1441 → T04 +13 → 1454 → 7 个证据文件落盘 +14（`test_evidence_discipline` 每文件参数化 2 例）→ 1468 → closeout 证据自身 +2 → 1470；**0 failed 恒为强制**，1 skipped 为既有 honest-gap。本手册写作时 main 基线 = 1432 passed / 1 skipped（`docs/acceptance/artifacts/phase5/2026-11-24/PASS-phase5-final-verification-2026-11-24.txt`）。tally 自指规程（F7/F13）：**先落盘证据（含预测 tally）→ 跑 make gate → 实测追加进证据正文并对照预测**，漂移必须解释机理。

**产物路径与验证方式。** 证据落 `docs/acceptance/artifacts/<批次>/<日期>/`（FEAT-002 真实批次 `feat-002/2026-11-24/`），文件名即裁决，守护正则：

```
^(PASS|FAILCLOSED|FAIL)-[a-z0-9-]+(-sample)?-\d{4}-\d{2}-\d{2}\.txt$
```

PASS- 绿跑 / FAIL- 实跑非零（exit code + 真实错误输出）/ FAILCLOSED- 缺前置拒绝（记录拒绝了什么、为什么）；FAIL/FAILCLOSED 正文必须非空真实转录；`-sample` 标记抽样不得冒充全链。每个状态断言 = 三元组（结论, 证据文件, 日期）；索引中 FAIL/FAILCLOSED 行同行标 "Not pass evidence"。FEAT-002 真实证据：6 PASS + 1 诚实 FAIL（`FAIL-m2-native-2026-11-24.txt`：restore=0 / build=2，环境缺 libpopt-dev/libc-ares-dev，既有前提缺口非本变更引入）+ closeout `PASS-gate-closeout-2026-11-24.txt`（1470/1）。历史证据 append-only，永不删改。

### Step 7 — Summary（行数表 + commit 链核验 + 待回写清单）

**目的。** 仅在 Step 5 闸门 declare-done 后运行一次：核验自动 commit 链、算行数表、写一次性 summary、生成待回写清单，然后归档。无 subagent，编排者直接做。

**扮演角色与产出内容。** 编排者。产出内容 = `output/dev-loop_FEAT-002_<loop-start-timestamp>_summary.md`（gitignored，本地一次性制品，永不入库永不改）+ 待回写清单（状态词/验收矩阵/VERSION/CHANGELOG 留维护者，块 B——loop 只列清单不代改）。

**精确命令。**

```bash
git status --porcelain                       # 必须空；有残留 = 未上报的失败，STOP 上报
git log --oneline 93aa5ec..HEAD              # commit 链核验（93aa5ec = loop_base_ref；每条 message 应解释 WHY）

uv run --with pyyaml python harness/common/script/cli/count_diff_lines.py \
    --repo . --target-branch 93aa5ec --json
# 三个头条数：total / ex_ut / ex_ut_ex_comment（UT 与 comment 分类规则单源 = 模块 docstring）
# 可选 --emit-detail 逐文件分解；total=0 记 (no changes) 继续
```

**产物路径与验证方式。** summary 含 header 输入回显 + 行数表 + 各步 timing/计数器（tasks_planned / rounds_run / tasks_implemented）+ `Final exit reason`（FEAT-002 = `step-6-then-step-5-clean`）+ 待回写清单。FEAT-002 真实待回写清单（handoff §5，7 项全留维护者）：features.md 状态词、m8 矩阵 REQ-S-1 status/signed_by、VERSION、ADR-0033 draft→accepted、test-plan draft checkbox、默认态翻转与 toggle 移除、m2-native 环境前提补装复跑。timing 持久化局限（F10）：bookend 即时 append 到 scratch timing 文件，压缩丢失区间用 git commit 时间戳（转 UTC）作代理并逐格标注 proxy，不伪造。

### 归档 — archive_round（Summary 后、critic 前）

**目的。** 一条 CLI 冻结本轮 plan/self-review 精确状态 + 可比性元数据，供 critic 审计冻结快照（活树会被后续 loop 改动，不可审计）。

**扮演角色与产出内容。** 编排者。无内容产出——纯快照；`round_meta.yaml` 由脚本自动生成。

**精确命令（FEAT-002 真实参数值，以 round001/round_meta.yaml 为准）。**

```bash
uv run --with pyyaml python harness/common/script/cli/archive_round.py \
    --feature-id FEAT-002 \
    --req-version docs/requirements/prd.md \
    --round 1
# --model 省略 → 如实记 unpinned（本仓无 model pinning，局限 L1）；显式 --model unpinned 等价
# --round 省略 → 自动递增过最高 roundNNN；目标已存在 exit 3 拒绝，无 --force（保史）

git add execution/FEAT-002/round001/
git commit -m "FEAT-002: archive loop round 001 — frozen plan/self-review snapshot for critic audit"
```

**产物路径与验证方式。** `execution/FEAT-002/round001/`（dev_plan/ + dev_self_review/ 逐字拷贝，排除 `.*`、`*.lock`、`__pycache__`；test_* 存在才快照）。真实 `round_meta.yaml`：`feature_id: FEAT-002 / round: 1 / requirement_version: docs/requirements/prd.md / harness_commit: 6a84766（调用时 git rev-parse --short HEAD 自动）/ ide_model: unpinned / date: '2026-11-24' / file_counts: dev_plan 9, dev_self_review 6`。要求 dev_plan/ 与 dev_self_review/ 双树齐备（缺一 exit 2，不得伪造）。stdout `archived round001 -> execution/FEAT-002/round001`。真实 commit `e9915b6`。锁 sidecar `*.lock` 已 gitignore，永不 add（F2）。

### critic 审计（dev-loop 之外；Summary → archive → critic）

**目的。** 对冻结快照做四维穷尽审计（A1 需求符合 / A2 计划符合 / A3 纪律符合 / A4 遗漏面），只立带实证的 gap，不修复、不关闭、不签字；裁决/处置/独立复核/签字四角色分离留维护者。

**扮演角色与产出内容。** critic（[`agents/critic.md`](agents/critic.md) + [`critic/SKILL.md`](skills/critic/SKILL.md)；独立会话或降级扮演——降级时独立性缺口须在 self_critic.md Header 与 critic-review §5 显式登记，F12）。输入：round 快照 + round_meta、需求文件、`git diff <base>..<feature>`、既有裁决（docs/reviews/）、证据库。产出：`execution/FEAT-002/round001/self_critic.md`（gap 表 G-P0/P1/P2-N + 8 列 Adjudication 建议表，裁决列一律 `待裁决`、状态列一律 `—（留维护者）` + 机器行 `max_gap_severity = P0|P1|P2|none`）。

**精确命令（P0/P1 gap 的 CLI 提单回环，G-P1-1 真实先例）。** critic 本身不写制品 CLI；gap 处置由编排器走完整回环：

```bash
# ① 提单：把 gap 立为 T05 的 finding（真实 payload = pilot-b-scratch/critic-gap-finding.json，commit 682e6bc）
uv run --with pyyaml python harness/common/script/cli/append_task.py \
    --type dev-self-review --feature-id FEAT-002 \
    --category build-and-verify \
    --task-json "$(cat scratch/critic-gap-finding.json)"
# finding_requirement 真实开头："[severity: major] — [P1] Evidence-triple discipline (hard_constraints block B; critic round001 gap G-P1-1 …)"

# ② fixer 处置：落 closeout 证据 + handoff 补记（append）+ 索引行，跑 make gate（1470/1），commit a0ba9c4

# ③ 关闭 finding（真实 payload = pilot-b-scratch/critic-gap-fix.json）
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-self-review --feature-id FEAT-002 \
    --update-data "$(cat scratch/critic-gap-fix.json)"

# ④ reviewer 独立复核轮：重跑 gate 实证 → none/0 收敛；结论记录落 docs/reviews/2026-11-24-feat-002-critic-review.md（commit 2272745）
```

**产物路径与验证方式。** self_critic.md 落 round 目录内（快照之后追加不改写快照）；gap 无悬空（每条有处置去向）；复查轮 `-round2` 并存不取代。FEAT-002 真实结果：1 P1 gap（1468 复跑结论缺证据三元组，handoff↔PASS-gate 循环指向），40/40 REQ 条款覆盖，1 疑似误报经一次复核通道立案前拦截。

### retro 复盘（归档之后，append-only）

**目的。** 把本轮执行模式、回环统计、harness 摩擦点、成本如实回写，供后续批次修订。

**扮演角色与产出内容。** 编排者/执行者。落 `execution/FEAT-002/round001/retro.md`——**快照之后追加，不改写快照内容，与快照 commit 分离**（真实：快照 `e9915b6`，retro `a633ba0`）。内容基准（FEAT-002 retro 真实结构）：§1 执行模式（降级声明 + 角色切换序列）；§2 回环轮数与 finding/gap 统计（Plan-Review 2 轮 4 findings、Task-Review 2 轮 + Fix 1 轮 2 minor、critic 1 P1 gap、噪声率 4/7、误报 0、空转 0）；§3 摩擦点表（F 编号接续 Pilot A，含绕过方式与修订建议；FEAT-002 新增 F9–F13）；§4 成本感受（墙钟/token 大头/payload 手法）；§5 与上轮对比 + 结论。

**精确命令。** 无制品 CLI（retro.md 是 round 目录内的普通 markdown，不在四棵制品树内，可直接写）；收尾 `git add execution/FEAT-002/round001/retro.md && git commit`（message 解释 WHY）。摩擦点可修项修 harness 后必跑 RUNBOOK §10 三自测（selftest.sh 85 检查 / selftest_archive_round.sh 34 检查 / hard_rule_dryrun.py 48 检查）。

## 2. 附：纯人工模式简化指引与常见错误

### 2.1 人扮演全部角色时：哪些必须遵守，哪些可简化

**仍必须遵守（纪律不随形态降级）。** ① CLI-only 写入：四棵制品树禁手改，状态机不变式（status/done 耦合、全局连续编号）靠脚本强制，手改必坏；② severity rubric：finding 前缀 `[severity: …] — [P…]` + 只引 rubric 原文 + 符号锚点 + doc-only ≤ minor（块 C），人审同样禁先例引证与severity 通胀；③ HARD-RULE 不可绕过：critical/major 必须再轮，机器行必须写出并读取，"我觉得差不多了"不是 converge 依据；④ approve 代行标注：维护者本人批准就是真批准（无需标注）；若是 AI pilot 经授权代行，制品逐处标「pilot 代行批准」，且 HARD-RULE 强制回环不可被代行绕过（RUNBOOK §8）；⑤ 证据三元组 + 四层证据机制 + tally 自指规程；⑥ 单写者纪律与 explicit-paths commit（禁 `git add -A`，message 解释 WHY，无 push）；⑦ 历史 append-only：已裁决文本/已归档快照/历史证据永不改写；⑧ 维护者闸门清单（状态词/矩阵/VERSION/签字/合并）——纯人工模式下你既是执行者又是维护者，也要先以执行者身份产清单、再以维护者身份另行回写，不混在同一制品动作里。

**可简化。** ① spawn prompt 五要素不需要——没有 subagent，角色定义自己重读即可（每次切换仍重读 `harness/agents/<role>.md`，不沿用上一角色立场）；② 并行度天然为 1：`--max-parallel 1`，task_parallel_count 旋钮失去意义；③ overall sweep 与 per-task 批可由同一人顺序完成，但 overall 仍须独立过一遍全树并带 per-task severity 表去重，不能省；④ timing bookends 可简化为 scratch 记录 + git 时间戳代理（如实标注 proxy）；⑤ IDE 结构化问答闸门退化为自问自答的 plain-text 选项记录——但每个大步骤的 approve/revise 决策仍要留痕。

### 2.2 常见错误与 exit code 对照

| CLI | exit | 含义 | 常见触发与处置 |
|---|---|---|---|
| append_task | 0 / 2 | 成功 / 用法·运行错误 | 新类目缺 `--category-description`；`task_id` 给了但不等于 T<max+1>（连续编号）；`depends_on` 自引用/重复/形状错；self-review 侧 plan 类目不存在；坏 JSON；锁超时 |
| update_status | 0 / 2 | 成功 / 用法·运行错误 | 无此 task/finding；`finding_index` 与 `finding_requirement_match` 同时给或都不给；多余 key（防误改 task_requirement）；`passed_commit` 仅 test-plan 且须 `--passed-commit-repo` |
| update_requirement | 0 / 2 | 成功 / 用法·运行错误 | `--type` 传了 self-review（拒绝）；`task_requirement` 空值；dev-plan 传 test-plan 专属 key；无此 task |
| find_task | 0 / 1 / 2 | 有匹配 / 无匹配 / 错误 | exit 1 在 Step 6 = 无未闭 finding（正常收敛信号）；在 Step 5 round 1 = Step 4 没产出（blocker） |
| compute_parallel_batches | 0 / 1 / 2 / 3 | 有批 / 无任务 / 错误 / **依赖环** | exit 3 = `depends_on` 成环，plan-quality blocker，STOP 上报经 update_requirement 破环；exit 1 按步骤语义判读（Step 4 = 排空） |
| check_plan_quality / check_review_quality | 0 / 2 | 合规 / 解析·IO 错误 | plan 子命令 dedupe/renumber/status/yaml/all；review 子命令 merge/status/yaml/all；renumber 改号须 `--fix-id-gap` |
| count_diff_lines | 0 / 2 | 成功 / 错误 | `--repo` 路径错 / git diff 失败；`--target-branch` 不自动探测，必须给 loop_base_ref |
| archive_round | 0 / 2 / 3 | 成功 / 错误 / **round 已存在** | exit 3 拒绝覆盖（无 --force）：去掉 `--round` 自动递增或选空号；exit 2 含缺 dev_plan/dev_self_review、非 git 仓、锁超时 |
| precheck.py | 0 / 1 / 2 | READY 或 WARN / BLOCKED / 用法错误 | BLOCKED 禁自行修好再跑；未从仓根运行 = exit 2 |
| unwrap_md | 0 / 1 | 无变更 / `--check` 有变更 | 本手册"一段一物理行"纪律可用 `unwrap_md.py --check <file>` 核验 |

**高频摩擦（两试点实测，RUNBOOK §9 单源）。** F2：CLI 再生 0 字节 `.lock` sidecar——已 gitignore，永不 add、永不删除（历史误入库的保史不改写）；F3：`-h` 长输出被终端截断——全契约读模块 docstring 文件；F4：`what_is_done_append` 忘 round 首行——脚本已自动插 `--- round N (日期) ---`，自带 `--- … ---` 头则原样保留；F5：mutating CLI 刷新两侧 `summary.yaml` 与 plan 侧 `category.yaml`——commit 必须显式包含它们；F6：zsh 不对未加引号变量分词、Write 工具禁写 `/tmp`——CLI 用完整字面路径、长 payload 用 scratch JSON + `$(cat …)`；F7/F13：gate tally 随证据参数化漂移——先落盘预测再跑再对照；F9：基线数字动态——以最近 PASS 证据为准；F10：timing 即时落 scratch；F12：critic 独立性缺口显式登记。

## 3. 来源与核验

本手册命令契约提取自 `harness/common/script/cli/` 10 脚本的模块 docstring 与 `-h` 实测输出；步骤纪律提取自 `skills/dev-loop/SKILL.md` + `steps/step-0~7`、`skills/build-verify/SKILL.md`、`skills/critic/SKILL.md`、`skills/sdlc-precheck/SKILL.md`、`RUNBOOK.md`、`hard_constraints.md`；FEAT-002 真实参数值提取自分支 `feat/feat-002-whitelist-and` 制品（`git show` 只读）：`dev_plan/` T01–T05、`dev_self_review/` findings、`round001/round_meta.yaml`、`round001/retro.md`、`docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md` §4 commit 链，以及 `pilot-b-scratch/` 真实 payload 文件（critic-gap-finding.json / critic-gap-fix.json / precheck-feat002.json / mkpayloads.py / fix_round2.py）。源仓 3rdparty-as 与 ntas-ml 全程只读。规则正文以各单源文件为准，本手册只做操作化展开；发现契约漂移时以脚本实际行为为准并回写本手册。