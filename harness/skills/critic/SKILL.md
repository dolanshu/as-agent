---
name: critic
description: Feature-agnostic offline critic for as-agent-loop — audits one archived round (execution/<FEAT>/roundNNN/) against the requirement, dev_plan, and hard_constraints discipline; emits a gap table (P0/P1/P2, symbol-anchor evidence) plus an 8-column Adjudication suggestion table into self_critic.md. v1 has no ground-truth scoring. Never closes findings, never signs; adjudication/status stay with the maintainer.
---

# critic — feature 无关的离线评审编排（v1：纪律/需求审计，无 GT 打分）

WHY：ntas-ml 的 critic 框架（维度自包含、穷尽摄取、去重不变式、证据单元格、固定标题报告）是可迁移的抽象层，但其 GT 对照打分依赖人类金标准——本仓首轮没有 GT，**不做覆盖率/recall/precision 打分**（GT 框架留作 v2）。本 skill 把该抽象层与 3rdparty-as `review-record` 纪律（gap ID + P0/P1/P2、Adjudication 8 列裁决表、四角色分离、-round2 并存、签字留维护者）合流：critic 只产出**带实证的 gap 与建议**，裁决、处置、复核、签字由后续角色按纪律完成。

约束单源：本 skill 及其派发的 subagent 受 [`hard_constraints.md`](../../common/reference/hard_constraints.md) 全部条款约束（此处只链接，不复述）；防噪声新规见其块 C。IDE 注册/派发方式见 [`harness/agents/README.md`](../../agents/README.md)（显式读取本 SKILL.md + IDE 派发）。角色边界见 [`harness/agents/critic.md`](../../agents/critic.md)。Adjudication 表格式权威：[`harness/legacy/trae/rules/review-adjudication.md`](../../legacy/trae/rules/review-adjudication.md)；评审记录纪律权威：[`harness/legacy/trae/skills/review-record/SKILL.md`](../../legacy/trae/skills/review-record/SKILL.md)。

## 一、与 archive_round.py 的衔接（Summary 后先归档再 critic）

dev-loop / test-loop 的 Summary 步完成后，**编排器**（不是 critic）先归档，再派发 critic：

```bash
# 1. 归档（编排器执行，从仓根；round 号自动递增，已存在则 exit 3 拒绝——保史，无 --force）
uv run --with pyyaml python harness/common/script/cli/archive_round.py \
    --feature-id FEAT-NNN --req-version <Setup 捕获的需求版本> [--model <IDE/模型标识>]

# 2. 派发 critic（独立会话/只读 subagent），审计对象 = execution/FEAT-NNN/roundNNN/
```

critic 开工第一步核验 `roundNNN/round_meta.yaml` 存在且字段齐全（feature_id / round / requirement_version / harness_commit / ide_model / date / source_paths）；缺失 → STOP 上报编排器补归档，不得审计未归档的活树（活树在 critic 运行期间可能被后续 loop 改动，快照才是可比审计对象）。

## 二、输入（Non-Negotiable，spawn prompt 必须逐项给出）

| 输入 | 路径/形式 | 用途 |
|---|---|---|
| feature-id | `FEAT-NNN`（features.md 既有编号） | 定位制品与记录 |
| requirement 文件 | `docs/requirements/req-*/`（prd / req 条款）或 `execution/requirement/<fid>-req.md` | A1 逐条款对照的权威 |
| round 快照 | `execution/<FEAT>/roundNNN/dev_plan/`、`dev_self_review/`（及 test_* 如有）+ `round_meta.yaml` | A2/A3 审计对象（冻结态） |
| 代码 diff | `git diff <base-ref>..<feature-ref>`（refs 由编排器在 prompt 中指明） | A1/A2/A4 的实现侧证据 |
| 既有裁决 | `docs/reviews/` 下相关 review record 的 Adjudication 节 | 禁重开已裁决项（块 B） |
| 证据库 | `docs/acceptance/artifacts/<batch>/<date>/` | 验证类结论的三元组出处 |

git 使用窄例外（critic 专属，须在 allowlist 中显式列出）：只读 `git diff <base>..<feature>` 与 `git rev-parse`；不得从历史恢复需求/决策上下文（块 A）。

## 三、审计维度（v1 四维，各维自包含；无 GT、不打分）

每维独立摄取、独立出 gap；维度间不互相代偿（A2 计划符合 ≠ A1 需求符合——计划本身可能偏离需求）。

### A1 需求符合性
逐 REQ/RQ 编号条款对照实现（diff）与计划（快照 task_requirement）。每条需求条款必须落到三态之一：`已覆盖`（附实现侧符号锚点）/ `计划覆盖未实现`（附 task 引用）/ `缺失或偏离`（gap）。**穷尽摄取**：需求文件的每一条编号条款都必须在对照表出现，不得只挑有问题的；静默降级/硬编码 fallback/"偏差注记"一律按需求违背计（块 A STOP 条款的审计侧）。

### A2 计划符合性
实现 vs dev_plan 每个 task 的规格（task_requirement / depends_on / 同步更新清单）。逐 task 对照：规格声称的每处改动在 diff 中是否有对应实证；diff 中超出全部 task 规格的改动单列（计划外改动，须有 ADR 或裁决依据，否则 gap）。**去重不变式**：同一符号/同一改动跨 task 交叉引用只计一行，归属实际执行该改动的 task，其余引用记入证据备注。

### A3 纪律符合性
逐条审计 hard_constraints 可客观核验的项（引用条款编号，不复述规则）：
- gate 证据：Summary/制品声称的门禁结论是否有对应运行证据，且结论不超出实际运行范围（块 B）；
- ADR 注解：非显然代码是否带 `# See ADR-00NN`，ADR 是否与改动同批落盘（块 B）；
- 证据三元组：每个验收结论 = 结论 + `PASS|FAIL-<item>-<date>.txt` + 日期，落 `docs/acceptance/artifacts/`；**缺证据文件的"测试通过"断言本身就是 gap**；
- 保史：制品/文档是否 append-only，有无重写已裁决文本（块 B）；
- 符号锚点：self_review findings 引用是否符号锚点、severity 是否只引 rubric、doc-only 是否超 minor（块 C）；
- 待回写清单：状态词/矩阵/VERSION 是否被 agent 越权回写（块 B）。

### A4 遗漏面
扫描 diff 与快照中的 `TODO` / `FIXME` / `deferred` / "out of scope" / "后续处理" 等标记，以及需求条款被悄悄推迟的痕迹。每条遗漏必须给去向与触发条件（review-record 不变式 3）；**需求条款级遗漏归 A1 按需求违背分级，不得降格为普通 TODO**。

## 四、分级与防噪声（绑定块 C，此处只定换算）

- 双标注换算：`critical→P0`、`major→P1`、`minor→P2`。P0 = 阻塞下一步。
- severity 理由**只引 rubric 原文**（`harness/common/schema/self-review.schema.yaml`：critical = functional bug / requirement violation / build breakage；major = needs significant rework or missing coverage；minor = cosmetic / naming / comments），**禁先例引证**（"同 F12"一律无效）。
- doc-only gap 上限 minor（P2）；文档问题掩盖需求违背时，按违背本身分级并给符号锚点。
- 每条 gap 附**符号锚点实证**（文件 + 函数/类/ADR 编号/REQ 条款 id）；行号仅辅助，且须在**本轮**对当前工作树重新 grep 核实后方可写入（快照内引用以快照文件为准）。
- **不得重开已裁决项**：写 gap 前读 `docs/reviews/` 既有 Adjudication；已裁决/已关闭项除非维护者经新 ADR 重开，否则只可引用不可重诉。疑似误报走编排器的一次复核通道（块 C），critic 不自行二次翻案。

## 五、输出

### 5.1 self_critic.md（critic 唯一主制品）

落 `execution/<FEAT>/roundNNN/self_critic.md`，固定标题模板见 [`reference/self_critic_template.md`](reference/self_critic_template.md)（标题文本与层级 pinned，供后续工具 grep）。要点：

- gap 表每条带 ID（`G-P0-1` / `G-P1-1` / `G-P2-1`；复查轮 `G2-*`）、维度归属、符号锚点实证、rubric 引文、建议修复。
- **Adjudication 建议表对齐 8 列**：`| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |`。critic 只填 ID / 来源 / 问题摘要 / 修改方案（建议）/ 验证方式（建议）/ 备注（含建议裁决：接受/部分接受/驳回 + 一句理由）；**裁决列一律 `待裁决`、状态列一律 `—（留维护者）`**。critic 不自动关闭任何 finding、不签字、不代填裁决。
- 验证类结论必须指向证据三元组的具体文件路径；无证据文件时如实写"证据缺失"并按 A3 立 gap，不得凭空断言"测试通过"。
- 报告末尾机器可读行：`max_gap_severity = P0|P1|P2|none`（供编排器处置：P0/P1 → 修复/裁决流程，P2 → 人裁量，none → 本轮收敛）。该行只驱动编排，不构成 critic 的关闭动作。

### 5.2 结论性评审记录（编排器组织，不在 critic 写权限内）

critic 交付 self_critic.md 后，编排器按 review-record 纪律组织结论性记录：`docs/reviews/YYYY-MM-DD-<feat>-critic-review.md`（gap 清单 + Adjudication 表 + 后续裁决/处置/独立复核/签字节）。复查轮用 `-round2` 后缀**并存**，不取代前轮。裁决→处置→独立复核→签字四角色分离：写 gap 的 critic 不得参与关闭自己的 gap；复核须换 agent 回正文逐条实证（不采信 Adjudication 表自述）；签字是维护者动作。

## 六、执行流程（独立会话/派发）

1. **编排器**：Summary 完成 → `archive_round.py` 归档 → 组装自包含 spawn prompt 派发 critic（只读审计者，可与其它只读 review 并行；writing 并行度=1 纪律见块 D）。
2. **spawn prompt 必须自包含**（追加消息无法打断运行中的 turn）：目标与轮次、`harness/common/reference/hard_constraints.md` 链接（开工前读取）、文件 allowlist（可读：round 快照 / requirement 文件 / docs/reviews / docs/acceptance/artifacts / diff 涉及的源码路径；可写：仅 `execution/<FEAT>/roundNNN/self_critic.md` 与 round 内报告）、`feature-id` 与 `Requirement file: <path>`、diff 的 base/feature refs、角色定义路径 `harness/agents/critic.md`、报告格式（本 skill §五 + 模板）。
3. **critic**：核验 round_meta → 读既有裁决 → 按 A1→A2→A3→A4 穷尽摄取 → 分级立 gap → 写 self_critic.md → 回报编排器（路径 + gap 统计 + max_gap_severity 行）。
4. **编排器**：trust but verify（`git status`/`git diff` 核对 critic 只写了允许路径）→ 组织 docs/reviews 结论记录与后续裁决/处置/复核 → 每独立子任务自动 commit（message 说明 WHY，块 D）。
5. 派发不可用时的兜底：独立会话扮演 critic（顺序执行，纪律不变），见 `harness/agents/README.md` §2.2。

## 七、反面教训（继承 review-record 实战，审计时逐条对照）

1. 等价映射会掩盖未关闭项：跨轮 gap 映射必须逐条验证语义等价，不得按 ID 表面映射。
2. 半同步比不同步更危险：决策改动须同步全部引用处；发现"改了一处漏了引用"按 A3 立 gap。
3. "已修复"必须带当前实证：行号一经编辑即漂移，引用前重新核实（块 C 符号锚点）。
4. 复核查"表面关闭"：有对应文字 ≠ 诉求兑现；回到 gap 原文逐句比对。
5. 不自行扩大范围：critic 只审计立 gap，不顺手修任何东西（修复属处置角色）。