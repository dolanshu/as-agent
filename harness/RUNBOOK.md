# RUNBOOK — as-agent-loop harness 操作手册（Phase 5 固化，2026-11-24）

面向编排会话与维护者：从零启动一轮 dev-loop 到归档、审计、复盘回写的完整操作序列。 本手册**只链接单源、不复述规则正文**：纪律条款以 [`hard_constraints.md`](common/reference/hard_constraints.md)（块 A/B/C/D）为准，制品契约以 [`DATA_CONTRACT.md`](DATA_CONTRACT.md) 与 `common/schema/*.schema.yaml` 为准，步骤细节以 `skills/dev-loop/steps/step-0~7` 为准。 双试点复盘（缺陷 F1–F13 的出处）：`execution/FEAT-001/round001/retro.md`（main）与 `execution/FEAT-002/round001/retro.md`（feature 分支 `feat/feat-002-whitelist-and`，`git show` 读取）。

---

## 1. 开场预检（每次 loop 启动 / resume 前，只读）

```bash
uv run --with pyyaml python harness/skills/sdlc-precheck/scripts/precheck.py \
    --feature-id FEAT-NNN [--req REQ-XX] [--json]
```

- 6 项检查与 verdict 处置规则单源：[`sdlc-precheck/SKILL.md`](skills/sdlc-precheck/SKILL.md)。**BLOCKED → STOP 上报，禁自行"修好再跑"**；RESUME WARN 必须与用户确认续跑还是清场重开。
- 预检报告贴入 Step 0 记录留痕（append-only）。
- 环境实测具名：`tools/env-probe.sh --markdown`（注册表 `docs/environments.md`）；匿名「本机」措辞被守护测试禁止。

## 2. loop 调用（编排会话）

1. **显式 Read** [`dev-loop/SKILL.md`](skills/dev-loop/SKILL.md) 全文 + 当前 step 文件后再行动（原生 skill 注册目录未确证，采用显式读取降级方案，见 [`agents/README.md`](agents/README.md) §1–2）。
2. Step 0 收集 7 项输入（feature-id / requirement 文件 / allowlist / Solution 开关 / 选项 / task_parallel_count / 分支决策），记录 `loop_base_ref = git rev-parse HEAD`，kickoff 确认后才进大步骤。
3. **角色派发**：经 IDE Agent/Task 机制（工具名对照 `AGENT.md` §10.1），spawn prompt 必须**自包含**（追加消息无法打断运行中的 turn）：目标/边界/验证命令/报告格式 + hard_constraints 链接 + allowlist + `Feature ID:` / `Requirement file:` + 角色文件路径与 Scenario/Scope 参数 +（按任务）Category/Task。角色索引与唯一可写制品表：[`agents/README.md`](agents/README.md) §4。
4. **降级单会话模式**（派发不可用时，两试点实际采用）：停下报告维护者，经明确批准后由主会话顺序扮演角色；**每次切换重读对应 `harness/agents/<role>.md` 并以其约束为准**，不沿用上一角色立场；制品如实记录降级模式。critic 的独立性缺口另见 §9 F12 对策。
5. **单写者纪律**：writing 并行度=1（Step 4/6 严格顺序）；只读 review 批可并行（task_parallel_count）；编排器对每个 writer 以 `git status`/`git diff` 对照自报核验（trust but verify）后再派发下一个。
6. **HARD-RULE 收敛矩阵**（不可绕过）：reviewer Final Report 机器行 `max_finding_severity = critical|major|minor|none` + `append_recommendation_count = N`（+ task-review 的 `reassign_recommendation_count = N`）是编排器唯一读取通道；critical/major 强制 Fix→re-Review（approve 灰掉），minor 人裁量，none 收敛。正文单源：step-3 / step-5 文件。
7. 每大步骤 approve/revise 闸门：[`loop_step_gating.md`](common/reference/loop_step_gating.md)；计时 bookends：[`loop_step_timing.md`](common/reference/loop_step_timing.md)（持久化局限见 §9 F10）。

## 3. build-verify 证据规程

单源：[`build-verify/SKILL.md`](skills/build-verify/SKILL.md)（链 table + 铁律 + Evidence protocol 1–5）。操作要点：

- 结论只覆盖实际运行的步骤；skip 永不算 green；缺前置 → FAILCLOSED 具名记录，绝不静默跳过。
- **四层证据机制**（`tests/test_evidence_discipline.py` 守护）：文件名即裁决（正则见 DATA_CONTRACT §6）；环境实测具名；结论三元组（结论, 证据文件, 日期）；索引 FAIL/FAILCLOSED 行标 "Not pass evidence"。
- **tally 自指规程（Evidence protocol 第 5 条，WHY(F7/F13)）**：先落盘证据（含预测 tally = 最近 PASS gate 证据基线 + 2×新增证据文件数）→ 跑 `make gate` → 实测 tally 追加进证据正文并对照预测，漂移必须解释机理；0 failed 恒为强制。
- 基线口径是**动态**的（WHY(F9)）：以当前 HEAD 谱系最近 PASS gate 证据为准，不照抄任何文档里的历史数字。

## 4. archive_round 归档（Step 7 内，编排器执行）

```bash
uv run --with pyyaml python harness/common/script/cli/archive_round.py \
    --feature-id FEAT-NNN --req-version <需求版本或路径> [--model <标识>]
```

- 完整契约 = 模块 docstring（`-h` 只有紧凑摘要 + exit codes + 指针，WHY(F3)）。
- round 号自动递增；目标已存在 **exit 3 拒绝，无 --force**（保史）；要求 dev_plan/ 与 dev_self_review/ 双树齐备。
- 快照排除 `.*`、`*.lock`、`__pycache__`；`round_meta.yaml` 可比性字段见 DATA_CONTRACT §5。
- 快照以 explicit paths commit（它就是历史）；`output/` 下的一次性 summary 文件不入库（gitignored）。
- 锁 sidecar（`*.lock`）已被 `.gitignore` 覆盖（WHY(F2)），**永不 add**；已入库的历史锁文件保史不改写。

## 5. critic 审计（Summary → archive → critic，dev-loop 之外）

单源：[`critic/SKILL.md`](skills/critic/SKILL.md) + [`agents/critic.md`](agents/critic.md)。

- 审计对象 = `execution/<FEAT>/roundNNN/` **冻结快照**（开工先核验 round_meta 齐全；不得审计活树）。
- 四维穷尽摄取 A1 需求符合性 / A2 计划符合性 / A3 纪律符合性 / A4 遗漏面；维度间不互相代偿。
- 产出 `self_critic.md`（固定模板）：gap 表（G-P0/P1/P2-N，符号锚点 + rubric 引文）+ 8 列 Adjudication 建议表（**裁决列一律 `待裁决`、状态列一律 `—（留维护者）`**）+ 机器行 `max_gap_severity = P0|P1|P2|none`。
- critic 只立 gap 不修复、不关闭、不签字；P0/P1 gap 由编排器走 CLI 提单（append_task）→ fixer 处置 → reviewer 独立复核的完整回环（Pilot B G-P1-1 实战先例）。
- 结论性评审记录落 `docs/reviews/YYYY-MM-DD-<feat>-critic-review.md`；复查轮 `-round2` 并存不取代。

## 6. 复盘回写（retro，归档之后）

- 落 `execution/<FEAT>/roundNNN/retro.md`：**快照之后追加，不改写快照内容**；retro 与快照 commit 分离（append-only）。
- 内容基准（两试点先例）：执行模式 / 回环轮数与 finding 统计（噪声率、误报率、空转轮数）/ harness 摩擦点表（F 编号接续，含绕过方式与修订建议）/ 成本感受 / 结论。
- 摩擦点回写路径：可修项修 harness（每处注释 WHY(F#)，不弱化纪律条款，修后跑 §10 三自测）；环境/流程类写入本手册 §9 局限与对策，不改机制。

## 7. git 纪律（块 D 单源，此处仅操作提醒）

- **每独立子任务自动 commit**：explicit paths（禁 `git add -A` / `commit -a`），message 解释 WHY；working tree 交回未 commit = subagent 失败。
- **聚合文件必须随任务 commit**（WHY(F5)）：mutating CLI 会刷新两侧 `summary.yaml` 与 plan 侧 `category.yaml` summary 块——它们是本任务 deliverables 的一部分（角色文件 Final git commit 节已列明）。
- 分支/tag 允许（按 feature/round）；**无 remote：不 push、不加 remote**；禁 force-push 共享分支、禁 skip hooks。
- 历史 append-only：已裁决文本、已归档快照、历史证据永不改写； corrections 走新日期文件/追加。
- 源仓 `3rdparty-as`、`ntas-ml` 全程只读零改动。

## 8. 维护者闸门清单（agent 永不代行）

| 事项 | 规则 |
|---|---|
| 状态词 / 验收矩阵 / VERSION / CHANGELOG 回写 | 块 B 维护者专属；loop 只产出**待回写清单**（Step 7） |
| Adjudication 裁决列 / 签字 | critic 只建议；裁决→处置→独立复核→签字四角色分离，签字是维护者动作 |
| 已裁决项重开 | 仅维护者经新 ADR；agent 不得在 finding 里 re-litigate |
| 需求偏离批准 | 块 A：用户是唯一权威；subagent 静默弱化覆盖 = 流程违规 |
| feature 分支合并 | 维护者裁决（当前 `feat/feat-002-whitelist-and` 保留不合并即此规则的应用） |
| features.md 登记 / ADR 定稿 | 维护者动作；agent 产出 draft 与登记建议 |
| **approve 代行标注**（pilot 专用） | 任务专属指令授权 pilot 代行 approve 时，制品必须逐处标注「pilot 代行批准」；HARD-RULE 强制回环（critical/major）**不可**被代行 approve 绕过；无授权时一律停下等维护者 |

## 9. 已知局限与对策（如实记录，不改机制）

| # | 局限 | 对策 |
|---|---|---|
| L1 | **无 model pinning**：所有角色用会话默认模型（IDE model 字段语义不可确证，方案允许放弃；`agents/README.md` §3） | round_meta `ide_model: unpinned` 如实记录；跨轮对比时注明模型不可比 |
| L2 | **无 hooks 治理**：仓未装 pre-commit hooks，纪律靠守护测试 + 角色条款 + 编排器 trust-but-verify（2026-11-27 起**部分解除**：IDE hook 层已启用——Trae/Qoder 项目级 PreToolUse 拦危险命令与 `execution/**/*.yaml` 直写、PostToolUse 审计，单源见 `hooks/README.md`；**git pre-commit hook 仍未安装**，L2 原文所指的该层不变；hooks 可被关闭/漏配，属增强层非安全边界） | gate 四步不可变；`--no-verify` 条款保留（将来装 hooks 即生效）；每 writer 交回必核 `git status`/`git diff` |
| L3 | **单机 flock**：CLI 锁（`common/file_lock.py`）仅单机有效，NFS/多机无并发保护；锁 sidecar 永不删除（0 字节，gitignored） | 单工作树单写者纪律（块 D）本身就是并发上界；不跨机共享 execution/ 工作树 |
| L4 | **原生 skill/agent 注册目录未确证**（`agents/README.md` §1） | 显式 Read SKILL.md 降级方案；日后确证注册目录则追加注记，skill 内容无需改动 |
| L5 | **双 IDE hook 层残余风险**（2026-11-27 登记）：个人 hook 无 fail-closed、项目配置需信任+设置开关、工具名/matcher 随 IDE 升级可能漂移、Trae 无 subagent/SessionEnd 事件 | 脚本内强判 + exit 2 deny；hook 改动与 IDE 升级后必跑 `bash harness/hooks/selftest.sh`；gate/precheck/评审兜底；审计日志当天无新行 = hook 根本没跑（比没有 hook 更糟），按 `hooks/README.md` 排障节处置 |
| F6 | **IDE 工具边界**：Write 工具禁写 `/tmp`（error 45405）；zsh 不对未加引号变量分词，裸 `$CLI` 拼接调用失败 | scratch 目录放工作区内仓外（如 `/home/shudong/project/<name>-scratch/`）或仓内 gitignored `tmp/`；CLI 调用用 shell 函数包装 / 完整字面路径；长 payload 用 scratch JSON 文件 + `$(cat …)` 传参 |
| F8 | **doc-only 裁剪无官方 exit 标签**：纯文档 loop 跳过 Step 5 时无标准退出标签 | summary 如实记录替代收敛路径（如 `step-3-converged + doc-deliverable pass`），不伪造 Step 5 裁决；官方 doc-only 模式留作后续批次（见 next-batches 建议） |
| F10 | **timing 持久化缺口**：`loop_step_timing.md` 规定 bookends 仅存编排器 scratchpad、终局才落 summary——上下文压缩即丢失 | bookend 捕获后**即时 append** 到 gitignored scratch timing 文件（`output/` 或仓外 scratch；视为 scratchpad 的磁盘延伸，非正式制品、不入库、不进 subagent prompt）；压缩恢复后缺失区间用 git commit 时间戳（转 UTC）作代理，summary **逐格标注 proxy**，不伪造实测值 |
| F12 | **critic 独立性 vs pilot 降级**：`critic.md` 降级条款禁止实现会话自评自证，pilot 任务指令可能要求同会话执行 critic | 任务专属指令优先时：重读 critic.md + critic SKILL + hard_constraints 后再切换立场；独立性缺口在 self_critic.md Header 与 critic-review §5 **显式登记**；独立复核/签字节留白给维护者；无专属指令时严格按 critic.md 停下报批 |
| F7/F13 | **gate tally 随证据参数化漂移**：每新增 1 个证据文件 +2 用例，"关于 gate 的证据改变 gate" | 口径：tally 以运行时刻 HEAD 为准；按 build-verify Evidence protocol 第 5 条先落盘、预测计数、实测对照、漂移解释机理；文档/角色文件一律不写死数字（F9 已修） |

## 10. 自测复跑（harness 改动后必跑，全绿才可 commit）

```bash
bash harness/common/script/selftest.sh                          # CLI 全链（85 检查）
bash harness/skills/critic/scripts/selftest_archive_round.sh    # archive_round（34 检查）
uv run --with pyyaml python harness/skills/dev-loop/scripts/hard_rule_dryrun.py  # HARD-RULE 矩阵（48 检查）
bash harness/hooks/selftest.sh                                  # hooks 治理层（146 检查，末行 N checks passed, 0 failed）
```

- 四者均在仓内 `tmp/` 一次性沙箱运行，不触碰真实 execution/ 树（hooks 自测的审计/提醒经 `AS_HOOK_LOG_DIR` / `AS_HOOK_REPO_ROOT` 接缝重定向，见 `hooks/README.md`）。
- `make gate` 的 tally 基线依赖主仓已构建 native 扩展：干净克隆首跑会有 native 用例 skip、计数漂移（评审 A5/S6-A5，2026-11-27 登记）；复现记录值前先构建 native 或在既有环境执行。
- harness Python 在 ruff/mypy 扫描面之外（pyproject `extend-exclude`，Phase 1 裁决）；harness 质量由上述自测守护，产品代码质量由 `make gate` 守护——两个扫描面互不替代。
- 断言依赖旧行为时：同步更新断言并在 commit message 说明（先例：F4 的 `grep --` 防选项误判、F5 的 harness_commit 引号形态兼容）。