# self_critic.md 固定模板（critic v1）

标题文本与层级 **pinned**（后续工具按标题 grep）；表格 markdown 风格。占位符 `<…>` 全部替换后才算交付。落盘路径：`execution/<FEAT>/roundNNN/self_critic.md`。

证据单元格约定（继承 ntas critic 抽象层，去掉 GT 列）：每条 gap / 每行对照的实证 = **符号锚点**（`文件路径` + 函数/类/ADR 编号/REQ 条款 id/task_id）+ 可选短引文（≤100 字符，截断用 `…`）。行号仅作辅助提示，且须本轮重新核实；快照内制品引用以快照文件为准（如 `round001/dev_plan/<cat>/task_T01.yaml` + `task_requirement` 字段名）。

````markdown
# Critic Report — <FEAT-NNN> / round<NNN>

## Header

| Field | Value |
|---|---|
| feature_id | <FEAT-NNN> |
| round | <NNN>（与 round_meta.yaml 一致） |
| type | self-critic (v1, no ground truth) |
| requirement_version | <round_meta.yaml 值> |
| harness_commit | <round_meta.yaml 值> |
| ide_model | <round_meta.yaml 值；无 pinning 如实 unpinned> |
| run_timestamp | <ISO-8601> |
| requirement_file | <docs/requirements/req-*/… 路径> |
| diff_refs | <base-ref>..<feature-ref> |

## Inputs under review

| 输入 | 路径 | 核验 |
|---|---|---|
| round 快照 | execution/<FEAT>/roundNNN/ | round_meta.yaml 字段齐全 ✓/✗ |
| dev_plan / dev_self_review | <快照内路径> | <文件数，与 meta file_counts 一致 ✓/✗> |
| test_plan / test_self_review | <路径或 absent> | — |
| 既有裁决 | docs/reviews/<相关文件> | <已读 ✓；已裁决项清单或 none> |

## Audit A1: 需求符合性（逐 REQ 条款）

| REQ/RQ 条款 | 条款摘要 | 状态 | 实现/计划实证（符号锚点） | 备注 |
|---|---|---|---|---|
| <REQ-F-NN / RQ0010> | <一句话> | 已覆盖 / 计划覆盖未实现 / 缺失或偏离 | <文件+符号 / task_T??+字段> | <偏离说明；gap 引用 G-…> |

（穷尽：需求文件每条编号条款一行，不得只列有问题的。）

## Audit A2: 计划符合性（逐 dev_plan task）

| task_id | 规格要点 | diff 实证（符号锚点） | 判定 | 备注 |
|---|---|---|---|---|
| <T01> | <task_requirement 摘要> | <文件+符号> | 符合 / 部分 / 缺失 / 计划外 | <交叉引用去重备注> |

计划外改动清单（超出全部 task 规格）：<逐条列 diff 位置 + 有无 ADR/裁决依据，或 none>

## Audit A3: 纪律符合性（hard_constraints 逐条）

| 条款（块/项） | 核验对象 | 结论 | 证据（符号锚点 / 证据三元组路径） |
|---|---|---|---|
| B/gate 证据 | <Summary 门禁声称> | 合规 / gap | <运行证据路径；结论是否超出实际运行范围> |
| B/ADR 注解 | <非显然代码> | … | <# See ADR-00NN 位置 / ADR 文件> |
| B/证据三元组 | <验收结论> | … | <docs/acceptance/artifacts/<batch>/<date>/PASS|FAIL-…-日期.txt；缺失即 gap> |
| B/保史 | <制品/文档> | … | <append-only 核验> |
| C/符号锚点·rubric·doc-only | <self_review findings> | … | <finding 锚点与 rubric 引文核验> |
| B/待回写清单 | <状态词/矩阵/VERSION> | … | <有无越权回写> |

## Audit A4: 遗漏面（deferred/TODO 扫描）

| 标记/遗漏 | 位置（符号锚点） | 去向与触发条件 | gap 引用 |
|---|---|---|---|
| <TODO/deferred/…> | <文件+符号> | <登记处 + 触发条件；需求级遗漏归 A1> | <G-… 或 —> |

## Gap 清单（P0 / P1 / P2）

| ID | 维度 | 分级（双标注） | 问题描述 | 符号锚点实证 | rubric 引文 | 建议修复 |
|---|---|---|---|---|---|---|
| G-P0-1 | A1 | P0 (critical) | <一句话诉求> | <文件+符号/REQ 条款> | <rubric 原文摘句> | <建议> |
| G-P1-1 | A3 | P1 (major) | … | … | … | … |
| G-P2-1 | A4 | P2 (minor) | … | … | … | … |

（分级换算 critical→P0 / major→P1 / minor→P2；severity 只引 rubric 原文禁先例；doc-only ≤ P2；每条 ID 唯一，复查轮用 G2-* 前缀。）

## Adjudication（建议表 — 裁决/状态留维护者）

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| G-P0-1 | critic round<NNN> A1 | <摘要> | 待裁决 | <建议方案> | —（留维护者） | <建议验证方式，须可落到证据三元组> | critic 建议：接受/部分接受/驳回 + 一句理由 |

（8 列格式对齐 harness/legacy/trae/rules/review-adjudication.md。critic 不填裁决/状态、不关闭 finding、不签字。）

## Summary

- gap 统计：P0=<N> P1=<N> P2=<N>（合计 <N>）
- 需求条款覆盖：<已覆盖 N / 计划覆盖未实现 N / 缺失或偏离 N，共 N 条>
- 一句话结论：<本轮审计头条发现>
- 证据缺失项：<逐条列出或 none>
- 已裁决项引用（未重开）：<清单或 none>

max_gap_severity = P0|P1|P2|none
````

末行 `max_gap_severity = …` 为机器可读行（取值四选一，删掉其余），供编排器处置分流；它不是关闭动作。