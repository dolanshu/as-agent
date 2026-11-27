# 后续批次建议清单（as-agent-loop，2026-11-24）

> **性质：建议索引，不是排期、不是裁决、不是执行授权。** 每项启动仍需维护者显式授权（`AGENT.md` §3 / next-release-v1.1-plan §9 启动前置）。
> 依据：[`docs/next-release-v1.1-plan.md`](../next-release-v1.1-plan.md)（单一登记载体，本清单只写指针不逐项复述其正文）+ [`2026-10-30-remaining-work-master-list.md`](2026-10-30-remaining-work-master-list.md) + 双试点 handoff/retro。
> 本文档 append-only；后续修订以追加行说明，不改写既有行。

---

## 1. 建议顺序（仅本地可闭环项；外部硬依赖停线项不入列，见 §2）

排序原则：已裁决的小修复先行 → 解锁后续工作的裁决/合并 → 大实现批。每项均可走 dev-loop（`harness/RUNBOOK.md`），requirement → ADR 先行者按 features.md 分配 FEAT 编号。

| 序 | 批次建议 | 内容与依据（指针） | 前置条件 |
|---|---|---|---|
| 1 | **PG15 第二处不兼容修复**（`audit_event_metadata_safe_check`） | 已裁决按建议值：`_normalize_constraint_definition` 加 `POSITION(...)` 形态归一化 + PG 12.22/15.x 双版本测试，不动审计校验严格性。next-release §5-2（2026-10-31 裁决行）；master-list §4.1 item 1 | 裁决已具备；PG15 测试容器可用（`as-pg15-test`，master-list §6）；改动小，适合作为 harness 修复后的首个真实代码回归批 |
| 2 | **Pilot B 分支合并裁决 + FEAT-002 收尾**（维护者动作，非 agent 批次） | `feat/feat-002-whitelist-and`（20 commits，gate 1470 passed/1 skipped，D4-02 OR→AND 实现 + ADR-0033 draft）保留待裁决；合并后才有 FEAT-002 默认态翻转/toggle 移除的落点。Pilot B handoff §4–§5（feature 分支） | 维护者评审 ADR-0033 D1–D5 与 Open items (a)(b)(c)；m2-native 环境补包后复跑（见 §3.2）；合并/不合并均须留裁决记录 |
| 3 | **config-service 单 PG 连接断线重连（B3-04）** | 已裁决立项（requirement → ADR）。next-release §5-9（2026-10-31 裁决行）；master-list §4.1 item 5 | 起草授权单独给出；建议分配 FEAT 编号走 dev-loop 全流程（真实代码 + 集成验证，PG 容器 55432 在位） |
| 4 | **FEAT-001 实现阶段**（zero-call-loss drain + 实例粘性） | 方向已裁决（①+③，2026-11-03）；ADR-0032 draft 已由 Pilot A 落盘。features.md FEAT-001 行；next-release §3-8；Pilot A handoff §8 | **ADR-0032 维护者评审定稿（draft→accepted）**+ REQ-NF-19 判据固化 + features.md 状态回写（见 §3.1）；实现批走 dev-loop Step 1–7 全链 |
| 5 | **D4-01 whitelist 变更纳入 ChangeOrder 审批（选项①）** | 已裁决选项①（v1.1 新功能，requirement → ADR 单独批次单独授权）。next-release §3-10（2026-10-31 裁决行）；master-list §4.1 item 4 | 起草授权单独给出；**建议排在序 2 之后**——同属 whitelist 域，先落定 D4-02 合并结果可避免规格/代码冲突 |
| 6 | **文档卫生批**（无外部依赖，可穿插） | 五份 stale 文档"原文保留+批注"（next-release §5-1）；M8 行 draft 措辞合并（§5-3）；E16 三条 follow-ups（多 RR 逆序 / RE2 类引擎加固 / bundle 版本戳，master-list E16 行，登记不排期）；chart 无读取方键的专项清理（master-list §4.1 item 2） | 各项处置方式待维护者确认（§5-1 明确"awaiting a maintainer decision"）；纯文档批可用 dev-loop doc-only 路径（F8 替代收敛口径，RUNBOOK §9） |
| 7 | **harness 后续打磨**（试点复盘遗留的流程类建议，非缺陷） | F8 官方 doc-only 裁剪模式（替代 exit 标签）；F12 官方 critic 降级模式（补偿控制模板）；F10 timing 持久化机制化；test-loop skill 落地（schema/CLI 已支持 test_* 树）。两试点 retro §3 建议列 | 维护者批准改机制（本轮 Phase 5 按任务裁决只文档化不改机制）；改动须过三自测 + 不弱化纪律条款 |
| 8 | **B2/B3 实现批**（trace 存储已完成 E13；剩 Redis Sentinel HA） | O5/D3 值已裁决、实现未落地。next-release §4-2 + §4.3 四条启动条件（逐条确认后才可开工） | §4.3 四条件：起草授权 / RPO-RTO 已定值（✅）/ B2 PG 形态与 ADR-0026 关系确认 / B2/B3 合并或分开确认；Sentinel failover 实测演练是外部承诺闸门 |

其余登记项（REQ-F-1 十四个逐头 checkbox、A3 Phase D 剩余授权分批、Lane D 4.2/4.3、FM、D1 Python 3.10 EOL 正式迁移等）：见 next-release §3/§4 对应行，**本清单不重复排期**——启动一律按 §9 前置逐项授权。

## 2. 不入列项（外部硬依赖停线）

next-release §2 全部行（运营商 PKI/外网 S-SBC、客户 K8s、双站点演练、生产 HA 拓扑、真机割接/备份恢复、X1 scrape 接线）与 §6"已裁决不做"类：**停线项不入本清单**。重启条件统一 = 单独维护者裁决 + 外部资源到位（next-release §9）；接受风险 ≠ 验证通过，重启 ≠ 自动开工。明细只读指针：next-release §2/§6，master-list §5。

## 3. 维护者待办汇总（两试点待回写清单合并索引）

agent 一律不代改（hard_constraints 块 B）；以下为合并索引，正文以各 handoff 为准。

### 3.1 Pilot A（FEAT-001 / ADR-0032，main 已合入）

出处：[`2026-11-24-feat-001-adr-0032-pilot-a.md`](2026-11-24-feat-001-adr-0032-pilot-a.md) §8。

1. features.md FEAT-001 行状态词推进（ADR draft 已落盘，"not yet drafted" 已过时）。
2. REQ-NF-19 头部 Carried ADR 行 + Status 行回写（指向 `docs/architecture/adr/0032-zero-loss-rolling-upgrade.md` draft）。
3. requirements/README.md 索引登记（如需）。
4. prd.md / m8-test-plan-matrix.md：REQ-NF-19 判据定稿后登记。
5. ADR-0032 评审：draft→accepted + adr/README Register + system-architecture.md §0/§6.2 ledger 同步。
6. VERSION / CHANGELOG：本试点不发版；feature 实现批再议。

### 3.2 Pilot B（FEAT-002 / ADR-0033，feature 分支保留待裁决）

出处：`docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md` §5（在 `feat/feat-002-whitelist-and` 分支，`git show` 读取）。

1. **分支合并裁决**：`feat/feat-002-whitelist-and`（自 main@93aa5ec，20 commits，gate 1470/1）——合并、继续保留或要求修订，均须留裁决记录。
2. features.md FEAT-002 状态词（in implementation → 下一状态，验收裁决后）。
3. m8-test-plan-matrix.md REQ-S-1 行 status/signed_by 翻转（本轮仅 append evidence 注记）。
4. ADR-0033 评审：D1–D5 与 Open items (a)(b)(c)；draft→accepted。
5. test-plan.md §3 两条 draft checkbox 勾选与状态词。
6. 默认态翻转（Open item (a)）与 toggle 移除条件（ADR-0033 toggle 节）。
7. **m2-native 环境补包**：apt 安装 `libpopt-dev` / `libc-ares-dev` 后复跑 m2-native 链（诚实 FAIL 证据在案：feature 分支 `docs/acceptance/artifacts/feat-002/2026-11-24/`）。
8. VERSION：本轮不动，发布节奏维护者定。
9. critic 独立性缺口：Pilot B 同会话降级执行的 critic，其独立复核/签字节留白（`docs/reviews/2026-11-24-feat-002-critic-review.md` §5，feature 分支）——维护者独立复核或授权换会话复核。

### 3.3 既有批次遗留（指针，不逐项复述）

- E16 三份 review record 签字（F-5 route-set + F-12 docs/impl，无代签授权）：master-list §1 E16 行。
- O-4 PRD / M8-matrix 登记（E13/E15/E16 冻结口径，待单独授权）：next-release §3 各 implementation note。
- E14 遗留（408 上游终响补采、REQ-F-1 checkbox）：master-list §1 E14 行。
- 环境限制复跑（promtool 在位后 alert-check 复核 E10 告警改动）：master-list §6（注：Phase 1 实测本机 helm/kubectl/kind/promtool 已在位，`tools/env-probe.sh --markdown` 为准）。

## 4. 边界

1. 本清单不改任何状态词、不签任何字、不预支任何授权；与 next-release §10 边界条款一致。
2. 建议顺序仅是建议；维护者可任意重排、合并或否决。
3. 已被后续裁决推翻的行以追加注记说明（日期 + 依据），不静默改写。

---

Written to disk: 2026-11-24（Phase 5 / 任务板 Task #7）。Status: suggestion index only — not scheduled, not authorized, not started.

> 2026-11-27 追加：hooks/model-pinning 局限的具体化计划见 [2026-11-27-next-batch-hook-pack-plan.md](2026-11-27-next-batch-hook-pack-plan.md)；本清单其余条目不变。