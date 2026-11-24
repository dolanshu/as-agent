<!--
Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-->

# 执行计划摘要 + 剩余项归属裁定（2026-10-30）

> **被摘要的文档**：[`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md)（R2612 后续执行计划：对 `R2612_Cont.md` 18 项做磁盘复核后批次化）。
> **本文性质**：①该计划的一页摘要（章节与批次顺序以磁盘标题为准）；②把剩余待办逐条裁成「**我自行处理**」与「**必须维护者裁决 / 提供 input**」两类。
> **裁定原则**：凡能靠**磁盘事实**（读 ADR、读代码、跑命令）推出唯一答案的，不拿来问；凡需要**对外承诺值**或**批次授权**的，才往上抛。
> **状态**：未 commit、未 tag，`VERSION` 仍 `0.2.0`。

---

## 1. 计划一页摘要

| § | 标题 | 内容 |
|---|---|---|
| 0 | 需要我做的事（8 项裁决） | 全部**已按建议值裁决**：performance gate 选 B、`defer` 保留、resources 取 kind 工程值、guard 走 ADR-0020 两态、M5D-6 回挂外部硬依赖、§17 五个二选一（⑦–⑪）、§16 六项须本人、批次按授权推进。其中 **§0-7 无建议值**（必须本人完成） |
| 1 | 磁盘基线快照 | 2026-10-29 复核的主要结果与偏差起点 |
| 2 | 项号 → 登记行 → 批次 映射表 | 把 18 项挂到 `plan.md` / `next-release-v1.1-plan.md` 的具体行，再映射到 E9–E17 |
| 3 | 依赖顺序 | 谁必须先做；**硬依赖只有两条**：E13 ← E12，E16 的 F-5 ← E14 的 S8 baseline 重抓 |
| 4 | 四处事实校正 | 4.1 HPA 阈值测量批次**已在盘上**；4.2 M5D-1 描述与磁盘有偏差，**须先复核再动手**；4.3 REQ-F-1 勾选**已被既有裁决覆盖**，不能当「勾 checkbox」任务；4.4 `src/` 收拢后路径变更；4.5 §0 裁决落地记录 |
| 5 | 四个流程死结 | 每条给可选路径 + 建议值 |
| 6 | 批次计划 | E9 文档卫生 → E10 工程债 → E11 PG15 → E12 需求/ADR → E13 追踪 → E14 真实栈 → E15 native → E16 转发/正则 → E17 滚动升级；每批含【内容】【为何必须现在做】【出口判别式】 |
| 7 | 每批通用验证链 | 统一的最小验证集合 |
| 8 | 停线与纪律 | 本计划不得越过的边界（含外部依赖不在本批开工、须本人签名项不得代理签等） |
| 9 | 附录：勘察证据索引 | 绝对路径清单 |

---

## 2. 剩余项归属裁定

### 2.1 我自行处理（不需要 input）

| 项 | 磁盘事实依据 | 处理 |
|---|---|---|
| **Sentinel 变量名不一致** | chart 渲染 `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME`，代码读 `AS_REDIS_SENTINEL_HOSTS` / `AS_REDIS_SENTINEL_MASTER`；而 `load_redis_store_from_env` 的 **docstring 自己声明**要读的正是这组变量 → 指向唯一结论：这是接线 bug，不是设计选择 | ✅ **已修**：代码侧双名兼容（`AS_*` 优先，chart 名作别名），chart 契约不动，新增 2 例单测。判据：ADR-0020 L39「off 走既有默认路径」——本修复是恢复既有路径，非新增分支。已如实记录「修好的是接线，不是 HA（O5/D3 仍未落地）」 |
| **§0-4「默认 off」的确切含义** | ADR-0020 L39：开关**只在既有能力上做 on/off**，off 时走**既有默认路径**，不新增 off 状态外部分支；L43「默认 off」约束的是**新引入的开关** | 结论：新增开关默认关闭 **≠** 把既有 guard 的在呼保护关掉（后者违反 ADR-0010「有在呼即保护」）。**不动** `AS_DOWNSCALE_GUARD_ENABLED` 默认值（保持 `true`）；两态行为测试已落盘，「空壳」质疑可关闭；**维护者已确认（2026-10-31）** |
| **M5D-4 是否放行 OTLP egress** | 该 NetworkPolicy 只选中 `state-postgres` / `state-redis`，**这两个 component 不产 OTLP 遥测**；chart 内**没有**选中 AS Pod 的 NetworkPolicy | 「给状态存储放行 OTLP」是伪需求 → 记录为 open question，**不放行** |
| **M5D-4 是否按 `component` 收紧 `from`** | AS Pod 只有 `name` / `instance` / `use-case` / `part-of`，**无 `component` 标签**（`as.useCaseLabels`）→ 按 component 收紧会把 AS 锁在门外 | 已按 namespace 收紧（`part-of` + `namespaceSelector`）；按 component 收紧登记为 follow-up |
| **`alert-check` 未跑** | 本机无 `promtool`，属环境限制，与改动无关；也从未 claim 通过 | 记录待复跑，不构成挂起项 |
| **§0-6 ⑦–⑨（立项 / 收紧为 AND / 纳入 ChangeOrder）** | 三者都要走 requirement → ADR，受 §0-8 批次授权约束，不属自行开工范围；也不阻塞 Phase A 其余批次 | 保持在 E12 之后，不自行开工 |

### 2.2 必须维护者裁决 / 提供 input（**只有 3 项**）

| # | 项 | 为什么只能你来 | 建议值 |
|---|---|---|---|
| 1 | **B3 的 RPO / RTO 数值** | 是对客户的 **SLA 承诺值**；O1 的既有先例是「内部工程目标值」与「外部承诺值」**分成两行**，外部那行只能你填。我不能替你承诺一个数 | 我先把需求与 ADR 骨架写好，RPO/RTO 留成两个待填字段（含取值依据与算式），你只填两个数；**或**你先给内部工程目标值，外部承诺值留空，沿用 O1 的两值分离写法 |
| 2 | **是否在等待期开 E14**（A3 Phase D，S5–S11） | E14 不硬依赖 E12，技术上现在可做；但它是 **L 规模**（多天、需 native 环境），且 §0-8 要求**逐批授权**。排产权不能我自取 | **建议现在开 E14**：不依赖 RPO/RTO，且能提前解锁 E16 的 F-5。你同意我就开工；不同意则 Phase A 在等第 1 项 |
| 3 | **§0-7 / §16 六项签名与填值** | 明文规定「**必须本人完成，无建议值**」：M8 exit 签名、M1 exit 签名、M6 sign-off、**RPO / RTO**、**O1 对外值**、A4-4 gate 配置变更授权。其中后三项是 Phase A 后续批次的取值/授权来源 | 我把每项待签位置列成「文档 + 行号」清单，你照单一次性签完（计划建议与 `R2612_Cont.md` Phase 0 同批签），不必自己找 |

> **状态更新（2026-10-31）**：master-list §4 所列 **7 项待裁决已于 2026-10-31 由维护者全部按建议值裁决**（其中 2 项确认类即时关闭，5 项待随后批次执行），明细见 [`2026-10-30-remaining-work-master-list.md`](2026-10-30-remaining-work-master-list.md) §4.1。

---

## 3. 当前磁盘状态（本轮rev 结束时）

| 检查项 | 结果 |
|---|---|
| `make gate` | 1191 passed / 249 deselected / **0 failed** |
| `make gate-strict` | `checked 73 files` / **clean** |
| `make type` | 94 source files，no issues |
| `make chart-check` | **OK** |
| `make test-e2e` | 12 passed |
| PG 12.22 集成回归 | 160 passed / 3 skipped / **0 failed** |
| PG 15.18 | `AmbiguousFunction` 已消失；余下一条约束反解析形态差异，已单独登记 |
| `VERSION` | `0.2.0`（未 bump） |
| git | 未 add / 未 commit / 未 tag |

---

## 4. E14 kickoff: S8 is NOT blocked by baseline re-capture (disk fact)

The execution plan (§6 E14) says S8 is blocked because "the baseline lacks Route /
Record-Route headers, so it must wait for an M2 probe re-capture". **That premise
does not hold on disk**:

- `testbed/contracts/sip-baseline/S8-route-record-route/README.md` states the
  message source is **the same capture as S1** ("与 S1 同一 capture"), citing
  `../S1-basic-call/01-in-invite-trunk.txt` (Route header) and
  `../S1-basic-call/03-out-invite-core.txt` (out-leg INVITE to the core port).
- `01-in-invite-trunk.txt` does carry `Route: <sip:127.0.0.1:47288;lr>` (line 11).
- `07-in-200-core.txt` already has `Record-Route:` — **supplemented 2026-10-12**
  per the README's own 补采记录.

So all three of S8's key assertions already have baseline data. The planned
"re-capture to unlock S8" would have been work spent on a false premise (the same
class of stale-description error as M5D-1 in E10-0).

**Suggested handling (needs your one-line confirmation, because it changes the
already-adjudicated P1-P6 ordering):** fold S8 back into the ordering as **P0 or
P1** instead of leaving it un-scheduled; keep the M2 probe re-capture only for
scenarios whose baselines are genuinely absent (S5 / S6 / S7a / S9 / S10 / S11
each hold only a README placeholder, and **S9 has no directory at all**).

## 5. Signature / value checklist (§7-1 … §7-6, your items to sign)

| §7 | Item | Where to sign / fill |
|---|---|---|
| 7-1 | M8 exit signature (own signature) | `docs/reviews/m8-exit-review-2026-10-06.md` (reviewer field: maintainer countersignature PENDING) |
| 7-2 | M1 exit signature | `docs/acceptance/report.md` — M1 report head (signature still a historical item) + `## 6. Signatures` table |
| 7-3 | M6 milestone sign-off | `docs/acceptance/report.md` (M2/M6/M7 engineering complete ≠ milestone sign-off) + `## 6. Signatures` |
| 7-4 | **B3 RPO / RTO** | `docs/next-release-v1.1-plan.md` §4-2 (B3 row) and §7-4 — **only two numbers needed** |
| 7-5 | **O1 externally committed value** | `docs/product/ne-datasheet.md` §3 (capacity model values unfilled; §3.6 prerequisites not all closed) |
| 7-6 | A4-4 gate configuration-change authorization | `docs/next-release-v1.1-plan.md` §7-6 |

---

## 6. 本轮新增 handoff 文档状态（2026-10-30 更新）

| 文档 | 状态 |
|---|---|
| `2026-10-29-r2612-cont-execution-plan.md`（执行计划） | **执行中**：E9 / E10 / E11 / §0-6⑩ 已完成；§10 已登记 S8 折回更正；E14 的 S8 已开工（contract 用例 4 项通过） |
| `2026-10-30-e10-alert-rule-review.md` | **完成** —— 事实复核 + 2 处表达式修复已落盘并验证（10 条规则不变） |
| `2026-10-30-e11-pg15-cast.md` | **完成** —— CAST 已修，PG15 / PG12 双向验证；新发现的第 2 条 PG15 不兼容（约束反解析形态）已登记待裁决 |
| `2026-10-30-root-readme-env-var-table.md` | **完成** —— 65 个变量表已补；Sentinel 名不一致**已修**并补 2 例单测；chart 注入但 `src/` 无读取方的键仍登记待裁决 |
| `2026-10-30-e12-b2-b3-requirement-draft.md` | **草稿 → 可进 review** —— RPO / RTO 已由维护者定值（§6），启动条件 ② 解除；待提升为正式 `REQ-NF-17` / `REQ-NF-18` + ADR-0028 + review record |
| `2026-10-30-r2612-cont-execution-plan-summary.md` | 本文，随执行滚动更新 |

## 7. 本轮新增代码 / 测试

| 文件 | 内容 |
|---|---|
| `src/platform/tests/test_s8_route_record_route_contract.py` | S8（Route / Record-Route）baseline contract，4 例：入腿带 Route、出腿发往 Route 目标、Route 被消耗、下游 200 OK 带 Record-Route。基于既有 S1 capture，**未重抓** |
| `src/platform/tests/test_downscale_guard_on_off.py` | ADR-0020 要求的 guard on/off 两态行为测试，9 例 |
| `src/platform/tests/test_redis_sentinel_store.py`（改） | Sentinel 双名兼容的 2 例新测试 + 既有用例补 `delenv` |
| `src/platform/src/as_platform/state/redis_store.py`（改） | Sentinel 变量名双名兼容 |
| `src/services/config-service/tests/test_api.py`（改） | `GET /health` 免鉴权用例 |

**状态更新（2026-10-30 末）**：E12 已完成 —— REQ-NF-17 / REQ-NF-18 + ADR-0028 + review record 三件套已落盘，并已登记进 ADR 表与 PRD 索引；仅差 review record 的维护者本人签名。签名后 E12 关闭、E13 前置解除。


### 4.1 S8 折回（已获维护者确认 2026-10-30）+ baseline 证据

维护者确认「E14 折回」后，S8 不再等待 M2 探针重抓，直接排入。三条关键断言的
baseline 支撑（均在既有的 S1 capture 内，file:line 可核）：

| S8 断言 | 证据 | 结论 |
|---|---|---|
| 入腿 INVITE 带 S-SBC 插入的 `Route` | `testbed/contracts/sip-baseline/S1-basic-call/01-in-invite-trunk.txt:11` → `Route: <sip:127.0.0.1:47288;lr>` | 有数据 |
| AS 将 INVITE 发往 Route 指向的地址 | `…/03-out-invite-core.txt:1` → `INVITE sip:013800138000@127.0.0.1:47288 SIP/2.0`（目标端口即 47288） | 有数据 |
| Route 在 AS 侧被消耗（出腿不再携带） | `…/03-out-invite-core.txt` 内 `Route:` 计数 = **0** | 有数据 |
| 下游 200 OK 带 Record-Route | `…/07-in-200-core.txt:9` → `Record-Route: <sip:127.0.0.1:47288;lr>`（2026-10-12 补采） | 有数据 |

**折回后的排序**（其余相对次序沿用已裁决的 P1–P6，只把 S8 插到最前）：

`S8（新 P0，先行） → S5 → S7a → S6 → S10 → S9 → S11`

理由：S8 的 baseline 齐备、可立即开工，且它解锁 E16 的 F-5（trunk 侧 Record-Route
转发）。M2 探针重抓**只保留给**真正缺 baseline 的场景：S5 / S6 / S7a / S9 / S10 / S11
（各只有 README 占位，其中 **S9 目录不存在**）。

**状态更新（2026-11-01）**：E12 review record 已获维护者授权签署（chat 授权，Dolan Shu，2026-11-01）→ E12 关闭、E13 硬依赖解除。

### 4.2 E14 S5–S11 落盘（2026-11-01）

E14 末批（批次 E）落盘 S5–S11：S5 / S6 / S7a / S9 按既有 S1 capture 落合同用例（同款判定见 §4.1 与执行计划 §10 更正 #3）；S10 / S11 基线真缺失，改用产品 native 栈真实抓包补采。

| S# | 用例文件 | 例数 | 基线来源 | 诚实缺口 |
|---|---|---|---|---|
| S5 | `src/platform/tests/test_s5_two_leg_b2bua_contract.py` | 4 | S1 同 capture | — |
| S6 | `src/platform/tests/test_s6_request_uri_rewrite_contract.py` | 4 | S1 同 capture | — |
| S7a | `src/platform/tests/test_s7a_sdp_pass_through_contract.py` | 3 | S1 同 capture | — |
| S9 | `src/platform/tests/test_s9_in_dialog_routing_contract.py` | 4 | S1 同 capture（in-dialog BYE 段） | Route set / re-INVITE / UPDATE 未覆盖（见其 README） |
| S10 | `src/platform/tests/test_s10_non_2xx_branch_contract.py` | 15 passed + 1 skipped | 产品 native 栈补采（486/480 全序列） | 408 上游最终响应未采到（8s 内无上游最终响应，Timer B ≈32s 已注记） |
| S11 | `src/platform/tests/test_s11_cancel_race_contract.py` | 14 | 产品 native 栈补采（竞态两时序边界） | cancel-after-200 行为偏差待裁决（见下） |

补采脚本（产品 native 栈真实抓包）：

- `testbed/contracts/sip-baseline/capture_non2xx.py` → `testbed/contracts/sip-baseline/S10-non-2xx-branch/`
- `testbed/contracts/sip-baseline/capture_cancel_race.py` → `testbed/contracts/sip-baseline/S11-cancel-race/`

门禁（2026-11-01 实测）：`make gate` = 1355 passed / 1 skipped（skip 即 S10 408 诚实缺口的合同层表达）/ 0 failed；`make gate-strict` = check_adr_annotations: clean（含对 E13 遗留的 trace/sink.py I001 与 api.py require_trace_store ADR 标注两处顺带修复）；`make test-e2e` = 12 passed。

**待维护者裁决：cancel-after-200 行为偏差** —— 产品栈对已建立对话上的迟到 CANCEL 回 **200**（非 481 / 静默）并主动向上游发 BYE 终结呼叫，与 ADR-0019 §5 S11 引用的 RFC 3261 §9.1「Accepted 后 CANCEL 被忽略、呼叫继续」预期不符；且下游腿拆除未观测到，疑似出腿泄漏。本批仅落基线 capture 与合同用例，不改产品代码；处置（接受为基线行为 / 立项修复）待裁决。

**状态更新（2026-11-02）**：本摘要覆盖范围止于此（E14 末批，2026-11-01）。E15（native bridge，2026-11-01 落地）、E19（批次① call-end 接线 + 批次② glare 矩阵/终答时限，2026-11-02 完成）与 E15 收口批（D3/D4/D9/D10/D11 按建议值补齐）均已执行并裁决；E15/E19 的状态、剩余项（review record 维护者签字 O-1；M8 matrix/PRD 登记等授权 O-4）与当前门禁数字（gate = gate-native = 1378 passed / 1 skipped / 0 failed）以权威记录 [`2026-10-30-remaining-work-master-list.md`](2026-10-30-remaining-work-master-list.md) §1 E15/E19 行及其文末状态行为准，本摘要不重复展开。
