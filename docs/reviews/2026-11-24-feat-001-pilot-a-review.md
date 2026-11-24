# FEAT-001 Pilot A — Plan-Review round 1 评审记录（2026-11-24）

- **对象**: execution/FEAT-001/dev_plan/（T01/T02/T03，Step 2 落盘稿）
- **角色/模式**: reviewer（单会话降级模式，重读 harness/agents/reviewer.md 后以 reviewer 约束执行；不沿用 planner 立场）
- **rubric**: harness/common/script/cli/self-review.schema.yaml（severity 定义）+ harness/common/reference/hard_constraints.md 块 C（防噪声：符号锚点、severity 只引 rubric、doc-only≤minor——有需求覆盖影响时不适用上限）
- **轮次窗口**: 2026-11-24T14:00:28Z – 14:04:02Z（UTC）
- **结构**: per-task batch（compute_parallel_batches --max-parallel 1：T01/T02/T03 顺序）+ 1 overall sweep（收 per-task severity 表 verbatim 去重）

## 1. 实证核验记录（立案前逐项磁盘核对）

- T01/T02/T03 规格全部引用路径逐一 ls/grep 核对存在（REQ-NF-19、PASS-nf4、README、0031/0020/0009、E17 handoff、build-verify SKILL、critic SKILL §5.1、test_evidence_discipline.py）。
- README Register 磁盘表头实测 `| ADR | Decision | §0 | Status |`（无日期列）——T02 规格表述与之不符 → 立案 T02-F1。
- REQ-NF-19 §Acceptance criteria 判据 4 原文 "a decided, per-deployment-configurable value recorded in the carried ADR"——T01 规格 2.d 缺可配置属性 → 立案 T01-F2。
- REQ-NF-19 §Explicitly not selected / not claimed 末段（证据边界/X1-D1）在 T01 设计节 2.a–h 无落点 → 立案 T01-F1。
- `§3-8` 引用约定核验：为 next-release-v1.1-plan.md §3 表第 8 行的行引用（非字面节号），锚点可解析，不立案。
- EVIDENCE_NAME 正则（tests/test_evidence_discipline.py）与 T03 证据命名一致性核验通过。

## 2. per-task severity 表（overall sweep 输入，verbatim）

| task | finding | severity | priority |
|---|---|---|---|
| T01 | F1 证据边界条款无设计落点 | major | P1 |
| T01 | F2 判据 4 可配置属性缺失 | major | P1 |
| T02 | F1 登记行格式与磁盘表头不符 | minor | P2 |
| T03 | F1 batch-index 条件纪律未声明 | minor | P2 |
| overall | OV-F1 待回写清单缺 REQ-NF-19 头部行（host T03，affects T01） | minor | P2 |

## 3. Adjudication 表（8 列；裁决/状态列留维护者）

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| T01-F1 | reviewer round 1；锚点 req-nf-19-zero-loss-rolling-upgrade.md §Explicitly not selected / not claimed 末段 | [major/P1] T01 §1 声明覆盖 REQ 证据边界条款（UDP-only/kind/test-CA/模拟 S-SBC、TCP/TLS 不外推、真实运营商 S-SBC 亲和外部未知 X1/D-1），但设计节 2.a–h 无任何内容项承载，实现者须自行猜测落点 | 待裁决 | update_requirement 重写 T01：新增设计节 2.i"证据边界与外部未知节"，锚定 REQ 条款；步骤表同步 2.a–i（round 2 已执行） | —（留维护者） | 重读磁盘修订稿 2.i 存在且锚点可解析；ADR-0032 正文 Evidence boundary and external unknowns 专节落地（T01 产出） | rubric：major=missing coverage；有需求覆盖影响，不适用 doc-only≤minor 上限（块 C）。loop 内机械关闭=done（dev_self_review findings[0]），不代替维护者裁决 |
| T01-F2 | reviewer round 1；锚点 REQ-NF-19 §Acceptance criteria (draft) 判据 4 | [major/P1] 判据 4 要求边界为 "a decided, per-deployment-configurable value"；T01 2.d 仅要求候选值+待裁决标注，遗漏 per-deployment-configurable 属性，边界可能被写成固定常量提案致下游返工 | 待裁决 | update_requirement 重写 T01 2.d：增补按部署可配置属性 + ADR-0006 版本化配置管线配置面（仅键提案）+ 2.c 映射表判据 4 三要素（round 2 已执行） | —（留维护者） | 重读磁盘修订稿 2.d 三要素齐；ADR-0032 Decision 4 含 proposed 300s + per-deployment-configurable + pending adjudication | rubric：major=missing coverage；不适用 doc-only 上限。loop 内机械关闭=done（findings[1]） |
| T02-F1 | reviewer round 1；锚点 docs/architecture/adr/README.md "## Register" 表头行 + 0031/0025 先例行 | [minor/P2] T02 §2 写登记行含"日期"，但磁盘表头 \| ADR \| Decision \| §0 \| Status \| 无日期列，且 §0 取值未说明 | 待裁决 | update_requirement 重写 T02 §2：对齐实际 4 列；§0 按 0031 先例取 REQ-NF-19 引用并注明 ledger 登记留维护者（round 2 已执行） | —（留维护者） | 修订稿与 README 表头逐列比对一致；T02 产出行 1 insertion/0 deletion | rubric：minor=cosmetic；纯文档格式 scope，按块 C doc-only 上限定 minor。loop 内机械关闭=done |
| T03-F1 | reviewer round 1；锚点 harness/skills/build-verify/SKILL.md 步骤 4 "Index honesty"；先例 docs/acceptance/artifacts/e18/（无索引）、m5/README.md（有索引） | [minor/P2] T03 规格未声明 batch-index 条件性纪律（索引可选；若写索引 FAIL-/FAILCLOSED- 行须同行标 "Not pass evidence"） | 待裁决 | update_requirement 重写 T03 §2 增补 batch-index 纪律段（round 2 已执行） | —（留维护者） | 重读磁盘修订稿含该段；T03 产出未写索引（仅 PASS 证据，e18 先例） | rubric：minor=cosmetic/comments；条件性要求、无覆盖影响，doc-only 上限适用。loop 内机械关闭=done |
| OV-F1 | reviewer round 1 overall sweep；锚点 req-nf-19-zero-loss-rolling-upgrade.md 头部 "Carried ADR: to be drafted (planned number ADR-0032)" 行与 Status 行 | [minor/P2] 跨任务覆盖并集缺口（host T03，affects T01）：待回写清单遗漏 REQ-NF-19 文档自身回写项——draft 落盘后 "to be drafted" 表述过时，须维护者回写指向 draft 文件（REQ 编辑不在本 loop 写权限内） | 待裁决 | update_requirement 重写 T03 §2 待回写清单增补该项（与 T03-F1 同轮一次重写承载；round 2 已执行） | —（留维护者） | 重读磁盘修订稿清单含该项；handoff §8 待回写清单含 REQ-NF-19 头部两行 | rubric：minor=cosmetic/comments；清单完整性 scope，doc-only 上限适用。与 T03-F1 不同缺陷不同锚点，非重复。loop 内机械关闭=done |

## 4. Final Report（round 1）

- findings 立案：5（2 major/P1 + 3 minor/P2）；全部经 append_task.py 落 dev_self_review/（commits c7a3cfe / e44cdd7 / e05619e / 1faba01）。
- 0 disagreed；0 空转/凑数 finding（每条均附磁盘符号锚点与 rubric 引据）。
- HARD-RULE 收敛矩阵：round_max = major → **强制进入 round 2**（critical/major 不可 approve 放行；处置走 update_requirement/update_status CLI）。分流记录为 pilot 代行批准（记录性，矩阵强制无可选项）。
- 复查记录见 docs/reviews/2026-11-24-feat-001-pilot-a-review-round2.md（append-only 并存）。

max_finding_severity = major
append_recommendation_count = 0