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

# E16-F5 review record：UAC 腿 route_set 来源（RFC 3261 §12.1.2 / REQ-F-5 point 4）（2026-11-02）

> **评审对象（E16-F5，已落地 2026-11-02；未 commit，分支 R2612）**
> - 实现：`src/platform/native/resip_runtime/runtime_module.cxx` `buildUacLegDict`（原 L755：route_set 实参由 AS 自己发出的 outbound INVITE 改为下游 2xx 应答 `outboundAnswer`（`onAnswer` 存储的消息），RFC 3261 §12.1.2 / REQ-F-5 point 4）
> - 探针与基线：`testbed/contracts/sip-baseline/probe_e16_f5_route_set.py` + `E16-f5-route-set/`（pre-fix，根目录 11 条 wire + 观察 JSON）+ `E16-f5-route-set/postfix/`（post-fix 隔离子目录）+ [`E16-f5-route-set/README.md`](../../testbed/contracts/sip-baseline/E16-f5-route-set/README.md)（pre/post 对照）
> - 回归测试：`src/platform/tests/test_e16_f5_route_set_integration.py`（真实栈 integration，1 passed）
> - 证据：[`docs/acceptance/artifacts/e16/2026-11-02/PASS-e16-f5-real-stack-2026-11-02.txt`](../acceptance/artifacts/e16/2026-11-02/PASS-e16-f5-real-stack-2026-11-02.txt)
> - 文档：`docs/architecture/lld.md` §6.2 per-leg route-set 推导段；`testbed/contracts/sip-baseline/S8-route-record-route/README.md` 2026-11-02 补采行
>
> **评审日期**：2026-11-02
> **评审人**：AI agent（writing subagent）。方法与边界（如实声明）：缺陷修复、探针抓包、门禁复跑由前两批（探针批 + 修复批）完成并核实，本记录基于落盘证据撰写——核对了各落盘文件的存在与关键内容（README pre/post 对照、PASS 证据原文、lld §6.2 / S8 README 文档行、测试文件断言），观察值与门禁数字均引自落盘原文，本记录本身未重新执行门禁或抓包，也未改动任何代码。
> **结论**：**pass（附待裁决项）** —— F-5 主修复（A1）已验证成立；A2/A3 为语义裁决事项，超出 agent 权限，留待维护者；A4 已关闭；A5 登记 commit 批次提醒。
> **签字**：待维护者签署（如授权代签请注明授权语境与日期）——本记录**不代签**（本批无任何代签授权）。*（Update 2026-11-03：维护者 chat 授权「E16授权代签」——本记录已由 AI agent 按授权代签，非手写签名；见 §8。）*
> **上游**：[`docs/handoff/2026-10-30-remaining-work-master-list.md`](../handoff/2026-10-30-remaining-work-master-list.md) E16 行（硬依赖 F-5 ← E14-S8 真实栈）；`docs/acceptance/test-plan.md` §1.1 REQ-F-5 判据第 1–5 条；handoff `R2612_Cont.md` §3「trunk 侧 Record-Route 头转发」。

## 1. 评审范围与起始条件

| # | 条件 | 结果 |
|---|---|---|
| ① | 纪律：探针先行（pre-fix 基线先于修复落盘） | ✅ `E16-f5-route-set/` 根目录 pre-fix 抓取（2026-11-02，真实栈）先于修复，README 独立记录缺陷证据；post-fix 输出隔离到 `postfix/` 子目录，根目录 pre-fix 文件原样保留 |
| ② | 门禁数字（引自执行批落盘证据） | ✅ `make gate` 与 `make gate-native` 均 **1378 passed / 1 skipped（S10-408 既有诚实缺口）/ 0 failed**；证据文件 `PASS-e16-f5-real-stack-2026-11-02.txt` |
| ③ | 范围边界 | 「trunk 侧 Record-Route 头转发」（上游 200 OK 是否携带下游 Record-Route）**不在本批范围**——登记为观察项 A2；UAS 腿 route_set 语义为 pre-existing 行为，本批未改——登记为观察项 A3 |
| ④ | 本记录只读；除本文件与总表 E16 行（含落盘时间戳行）外不改任何文件 | ✅ |

## 2. 已核实事实（逐域，引自执行批落盘证据）

| # | 域 | 事实 |
|---|---|---|
| 1 | 缺陷定位与修复 | `runtime_module.cxx` `buildUacLegDict` 原 L755 把 UAC 腿 route_set 取自 AS 自己发出的 outbound INVITE（该消息无任何 Record-Route 头）→ 观察值恒为 `[]`；已改为取下游 2xx 应答 `outboundAnswer`（RFC 3261 §12.1.2 / REQ-F-5 point 4），单行为变更，`buildUasLegDict`（in-term 腿，取入站 INVITE 的 Record-Route）未动 |
| 2 | pre-fix 基线 | 真实栈抓取（native reSIProcate `_resip_runtime`，UDP loopback，trunk/core 双 peer + FORWARD 规则）：core 200 OK 携带 `Record-Route: <sip:127.0.0.1:47549;lr>`（`04-in-core-200.txt`），而观察到的 `uac_leg_route_set == []`；与 `03-out-core-invite.txt`（AS 出腿 INVITE 无 Record-Route 头）互相印证缺陷位置 |
| 3 | post-fix 观察 | `E16-f5-route-set/postfix/`：**`uac_leg_route_set == ["sip:127.0.0.1:46969;lr"]`** —— 恰含 core 200 OK 的 Record-Route URI 一个元素（reSIProcate `Uri::toString()` 形态，无尖括号；wire 侧 `postfix/04-in-core-200.txt`）；UAS 腿 route_set 仍 `[]`（入腿 INVITE 只有 Route 头、无 Record-Route，未被修复波及） |
| 4 | 相邻观察（本批未改） | AS 中继给上游的 200 OK **不携带**下游 Record-Route（观察 JSON `upstream_200_ok_record_route_headers: []`；`postfix/05-out-trunk-200.txt`）→ 观察项 A2 |
| 5 | 回归测试 | `src/platform/tests/test_e16_f5_route_set_integration.py`（真实栈 integration）：断言 UAC 腿 route_set 取下游 200 OK Record-Route、UAS 腿 route_set 取入站 Record-Route、入腿 Route 头不进 route_set；**1 passed** |
| 6 | 门禁 | `make gate` 与 `make gate-native` 均 1378 passed / 1 skipped（S10-408 既有）/ 0 failed |
| 7 | 证据 | `docs/acceptance/artifacts/e16/2026-11-02/PASS-e16-f5-real-stack-2026-11-02.txt`（变更摘要 + post-fix 探针观察原文 + 测试输出） |
| 8 | 文档同步 | `lld.md` §6.2 新增 per-leg route-set 推导段（in-term 取入站 INVITE 的 Record-Route、out-term 取下游 2xx 的 Record-Route、`buildRouteSetList` 只读 `h_RecordRoutes`、S-SBC 式入腿 Route 头只驱动路由不进 route set、pre/post 语料指针）；`S8-route-record-route/README.md` 2026-11-02 补采行（`E16-f5-route-set/` 取代 2026-10-12 手工补采作为 REQ-F-5 point 4 证据来源，原行保留不动）；`E16-f5-route-set/README.md` pre/post 对照 |

## 3. 问题清单（A1–A5，按重要度排序）

| ID | 级别 | 域 | 问题 | 证据 | 处置建议 |
|---|---|---|---|---|---|
| **A1** | 主修复 | F-5 / `buildUacLegDict` | UAC 腿 route_set 取自 AS 自己的 outbound INVITE（无 Record-Route）→ `on_dialog_established` 观察值恒为 `[]`，违反 RFC 3261 §12.1.2 / REQ-F-5 point 4 | pre-fix `uac_leg_route_set == []` vs `04-in-core-200.txt` 带 RR；post-fix `["sip:127.0.0.1:46969;lr"]` | 已修复并验证（测试 + 行为观察 + PASS 证据），见 Adjudication |
| **A2** | 观察项（**待裁决**） | test-plan §1.1 REQ-F-5 判据第 5 条 | 判据第 5 条要求「Record-Route 出现在 upstream 200 OK 且与下游一致」（RFC 3261 §12.1.2 Route Set 反推），但本批 post-fix 实测 upstream 200 OK 无 Record-Route（`upstream_200_ok_record_route_headers: []`）。是否要求 AS 把下游 Record-Route 中继进上游 200，涉及 **B2BUA 腿独立语义**（AS 每腿是独立 UA，上游腿 route set 属于主叫↔AS 对话），**不能擅自实现** | `postfix/05-out-trunk-200.txt`（无 RR）；`E16-f5-route-set/README.md` 相邻断言 A3；handoff `R2612_Cont.md` §3 | 由维护者裁决：① 判据第 5 条按 B2BUA 腿独立语义修订；② 或立项独立工作项实现转播。详见 §4 |
| **A3** | 观察项（**待裁决**） | UAS（in-term）腿 route_set 语义 | UAS 腿 route_set 取自入站 INVITE 的 Record-Route（`buildRouteSetList` 只读 `h_RecordRoutes`），而非 §12.1.1 字面所说的 Route 头；入腿只有 Route 头（如本轮基线）时 UAS 腿 route_set 为 `[]` | `E16-f5-route-set/README.md` pre/post 两轮外层 UAS leg 观察均为 `[]`；`test_e16_f5_route_set_integration.py` 按真实行为断言 | 维护者确认 UAS 腿 route_set 语义（RR 推导）是否接受，或另立对齐 §12.1.1 字面的工作项。详见 §5 |
| **A4** | 运维风险 | 探针复跑覆盖 pre-fix 基线 | `probe_e16_f5_route_set.py` 复跑会覆盖根目录捕获（pre-fix 基线的运维风险） | 已由执行批用备份-还原流程规避（md5 校验一致），post-fix 输出隔离到 `postfix/` 子目录 | 已关闭（见 Adjudication） |
| **A5** | 文档卫生 | CHANGELOG | CHANGELOG 未写本批条目 | — | commit 切分与 CHANGELOG 由维护者掌握，此处仅登记提醒：commit 批次补 CHANGELOG 条目（见 Adjudication） |

## 4. A2 详解 —— upstream 200 OK 无 Record-Route vs REQ-F-5 判据第 5 条

**判据原文**（`docs/acceptance/test-plan.md` §1.1 REQ-F-5 第 5 条）：「Assert that Record-Route is present in the upstream 200 OK and that its value matches the downstream Record-Route (RFC 3261 §12.1.2 Route Set reverse derivation)」。

**实测**：post-fix 真实栈中，core 的 200 OK 带 `Record-Route: <sip:127.0.0.1:46969;lr>`，而 AS 中继给 trunk 的上游 200 OK 无 Record-Route 头（`postfix/05-out-trunk-200.txt`；观察 JSON `upstream_200_ok_record_route_headers: []`）。判据第 5 条字面不满足。

**为什么不能由 agent 擅自实现**：这是 B2BUA 腿独立语义问题，不是单点缺陷。RFC 3261 §12.1.2 的 route set 反推属于**单个对话**的语义——AS 每条腿是独立 UA，下游 Record-Route 属于「AS↔被叫」对话；上游腿（主叫↔AS）的 route set 只应由上游对话自己的消息（上游侧的 Record-Route）决定。把下游 Record-Route 中继进上游 200，等价于 AS 在上游对话里冒充 Record-Route 路由器，会改变主叫侧对路径的认知（后续 in-dialog 请求的 Route 头将指向 core，而主叫↔AS 对话并无此路径约束），是否合意是产品/部署语义裁决，不是实现缺口。

**两个选项（供维护者）**：
- **选项 ①**：判据第 5 条按 B2BUA 腿独立语义修订（下游 RR 属下游对话，不上游转播）——与 E15 裁决定名的 in-term/out-term leg 独立语义一致；
- **选项 ②**：立项独立工作项实现转播（= `E16-f5-route-set/README.md` 相邻断言 A3「trunk 侧 Record-Route 头转发」，handoff `R2612_Cont.md` §3 已登记；与本记录观察项编号 A3 同名不同物，引用时注意）。

本记录不裁决。

**2026-11-03 维护者裁决（选项 ①，A2 已关闭）**：upstream 200 OK 的 Record-Route = 上游 INVITE 携带的 Record-Route——RFC 3261 §12.1.1（UAS）："the UAS MUST copy all Record-Route header field values **from the request** into the response"，与下游 RR 无关；下游 RR 属 out-term 对话（RFC 3261 §12.1.2 的 route set 反推属单对话语义 + RFC 7092 §3.1.2/§4：B2BUA 两腿为独立对话，"No SIP header field is guaranteed to be copied from the received request on the UAS side to the generated request on the UAC side"）。现状实现（upstream 200 OK 无 RR ⇔ 上游 INVITE 无 RR）合规；`test-plan.md` §1.1 REQ-F-5 判据第 5 条已按此改写（2026-11-03，见该文档注记与 Adjudication A2 行）。以上原文保留。

## 5. A3 详解 —— UAS（in-term）腿 route_set 来源（RR 推导 vs §12.1.1 字面）

**实现现状**：`buildRouteSetList` 只读 `h_RecordRoutes`。入站 INVITE 只有 S-SBC 式 `Route` 头、无 Record-Route 时，UAS 腿 route_set 为 `[]`（pre/post 两轮基线一致）；入站 INVITE 带 Record-Route 时，UAS 腿 route_set 取自该 Record-Route（§12.1.1 方向：请求侧）。

**争议点**：评审指出 RFC 3261 §12.1.1 字面说的是 **Route** 头进入 UAS route set，实现取的是 Record-Route——两者存在字面出入。是按字面对齐，还是按实现语义确认，超出 agent 权限。

**缓解事实**：真实部署中 S-SBC 插入的是 **Record-Route**（本轮基线入腿的 `Route` 头是 S1/S8 baseline 的探针构造形态），故按 RR 推导的 route_set 对 recovery BYE 路由是可用的；该行为为 pre-existing，本批未改，回归测试按真实行为断言（`test_e16_f5_route_set_integration.py`：UAS 腿 route_set 取入站 Record-Route、入腿 Route 头不进 route_set）。

**本记录不裁决**：由维护者确认 UAS 腿 route_set 语义（RR 推导）是否接受，或另立对齐 §12.1.1 字面的工作项。

**2026-11-03 维护者裁决（A3 已关闭，含勘误）**：RFC 3261 §12.1.1 原文明确 UAS route set = "the list of URIs in the **Record-Route** header field from the request"——本节原争议点「§12.1.1 字面说的是 **Route** 头」为**错误前提**，特此勘误；现状实现（`buildRouteSetList` 只读 `h_RecordRoutes`）恰为 §12.1.1 标准行为，无需改动。裁决同时新登记 follow-up **A6**（RFC 3261 §12.1.2 要求 UAC route set 按响应 Record-Route **逆序**（"taken in reverse order"）取值；`buildRouteSetList` 按报文顺序存储——单条 RR（现部署仅 S-SBC 一跳）无影响，多条 RR 时 recovery BYE 的 Route 头顺序会反转；小工作项 = 反转迭代 + 多 RR 用例，不阻塞本批），见 Adjudication A6 行。以上原文保留。

## 6. 结论与建议

**结论：pass（附待裁决项）。** F-5 主修复（A1）已由 pre/post 真实栈抓包、集成回归测试与门禁复跑验证成立，文档链（lld §6.2 / S8 README / 基线 README）已同步；A2/A3 是语义裁决事项（B2BUA 腿独立语义、UAS 腿 route_set 来源），已如实登记并给出选项，不阻塞本修复的落地记录；A4 已关闭；A5 跟随 commit 批次。

签字前建议：① 裁决 A2（判据第 5 条修订 or 立项转播工作项）；② 确认 A3（UAS 腿 route_set 语义）；③ commit 批次补 CHANGELOG（A5）。

## 7. 待维护者事项（不在 agent 权限内）

| # | 事项 | 建议 |
|---|---|---|
| O-1 | 本 review record 维护者签字 | ~~待签署（agent 不代签；如授权代签请注明授权语境与日期）~~ *（已签 2026-11-03：维护者 chat 授权「E16授权代签」，AI agent 按授权代签，非手写签名；见 §8）* |
| O-2 | A2 裁决：REQ-F-5 判据第 5 条按 B2BUA 腿独立语义修订，或立项「trunk 侧 Record-Route 头转发」工作项 | 见 §4 两选项 |
| O-3 | A3 裁决：确认 UAS 腿 route_set 语义（RR 推导），或另立对齐 §12.1.1 字面的工作项 | 见 §5 |
| O-4 | A5：commit 批次补 CHANGELOG 条目 | 跟随维护者的 commit 切分 |

## 8. 签字

| 角色 | 姓名 | 日期 | 签字 |
|---|---|---|---|
| 评审人（AI agent） | AI agent | 2026-11-02 | 正文即评审记录 |
| **维护者（本人签字）** | Dolan Shu — proxy-signed by AI agent under maintainer authorisation (chat, 2026-11-03 「E16授权代签」; not a handwritten signature) | 2026-11-03 | **Approved** |

## Adjudication

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| A1 | §3/§2（主修复） | F-5：`buildUacLegDict` route_set 取自 AS 自己的 outbound INVITE（无 Record-Route）→ UAC 腿 route_set 恒为 `[]`，违反 RFC 3261 §12.1.2 / REQ-F-5 point 4 | 接受 | route_set 实参由 `outboundInvite` 改为 `outboundAnswer`（下游 2xx 应答，`onAnswer` 存储的消息）；单行为变更，`buildUasLegDict` 未动 | 已验证 | 测试通过（`test_e16_f5_route_set_integration.py` 1 passed，入 gate）+ 行为观察（真实栈 pre/post：pre-fix `[]` → post-fix `uac_leg_route_set == ["sip:127.0.0.1:46969;lr"]`，恰含下游 RR 一个元素）+ 文档更新（lld §6.2 / S8 README / `E16-f5-route-set/README.md`）+ 门禁复跑（`make gate` 与 `make gate-native` 均 1378 passed / 1 skipped（S10-408 既有）/ 0 failed） | 证据 `docs/acceptance/artifacts/e16/2026-11-02/PASS-e16-f5-real-stack-2026-11-02.txt` |
| A2 | §3/§4（观察项，待裁决） | test-plan §1.1 REQ-F-5 判据第 5 条要求「Record-Route 出现在 upstream 200 OK 且与下游一致」（RFC 3261 §12.1.2 Route Set 反推），但 post-fix 实测 upstream 200 OK 无 Record-Route（`upstream_200_ok_record_route_headers: []`） | 接受（选项 ①，2026-11-03 维护者裁决） | 由维护者裁决：① 判据第 5 条按 B2BUA 腿独立语义修订（下游 RR 属下游对话，不上游转播）；② 或立项独立工作项实现转播（= `E16-f5-route-set/README.md` 相邻断言 A3「trunk 侧 Record-Route 头转发」，与本记录观察项编号 A3 同名不同物）——**裁决取 ①** | 已关闭 | 维护者确认（2026-11-03，依据 RFC 3261 §12.1.1：UAS MUST copy Record-Route from the request；§12.1.2 + RFC 7092：B2BUA 两腿独立对话）+ 文档更新（test-plan 判据第 5 条已改写） | 涉及 B2BUA 腿独立语义（AS 每腿是独立 UA，上游腿 route set 属于主叫↔AS 对话），agent 不擅自实现。**裁决（2026-11-03）**：upstream 200 OK 的 Record-Route = 上游 INVITE 携带的 Record-Route（§12.1.1 MUST copy from request），与下游 RR 无关；下游 RR 属 out-term 对话；test-plan §1.1 REQ-F-5 判据第 5 条已改写；现状实现（upstream 200 无 RR 当入腿无 RR）合规 |
| A3 | §3/§5（观察项，待裁决） | UAS（in-term）腿 route_set 取自入站 INVITE 的 Record-Route（`buildRouteSetList` 只读 `h_RecordRoutes`），而非 §12.1.1 字面所说的 Route 头；入腿只有 Route 头时 route_set 为 `[]` | 接受（确认实现语义，含勘误，2026-11-03 维护者裁决） | 维护者确认 UAS 腿 route_set 语义（RR 推导）是否接受，或另立对齐 §12.1.1 字面的工作项——**裁决：接受现状实现，含勘误** | 已关闭 | 维护者确认（2026-11-03，依据 RFC 3261 §12.1.1 原文：route set 取自 request 的 **Record-Route** 头） | 真实部署中 S-SBC 插入的是 Record-Route，取 RR 对 recovery BYE 路由可用；pre-existing 行为，本批未改；测试按真实行为断言。**勘误声明（2026-11-03）**：本行原「§12.1.1 字面所说的 Route 头」前提错误——RFC 3261 §12.1.1 原文明确 route set 取自 request 的 Record-Route（非 Route 头）；现状实现恰为 §12.1.1 标准行为，无需改动。裁决新登记 follow-up A6（见下行） |
| A6 | §5 裁决记录（2026-11-03 裁决时新登记，维护者确认） | RFC 3261 §12.1.2 要求 UAC route set 按响应 Record-Route **逆序**（"taken in reverse order"）取值；`buildRouteSetList` 按报文顺序存储——单条 RR（现部署仅 S-SBC 一跳）无影响，多条 RR 时 recovery BYE 的 Route 头顺序会反转 | 接受（登记 follow-up） | 小工作项：`buildRouteSetList` 反转迭代顺序 + 补多条 RR 集成用例 | 待修改 | 测试通过（随后批次） | 单 RR 无影响，不阻塞本批；登记不排期，随 F-5 后续批次执行 |
| A4 | §3（运维风险） | 探针复跑会覆盖根目录 pre-fix 捕获的运维风险 | 接受 | post-fix 输出隔离到 `postfix/` 子目录，根目录 pre-fix 文件原样保留；执行批复跑时用备份-还原流程规避（md5 校验一致） | 已关闭 | 行为观察（md5 校验 + 目录隔离可复核） | 无遗留 |
| A5 | §3（文档卫生） | CHANGELOG 未写本批条目 | 接受 | commit 批次补 CHANGELOG 条目（commit 切分与 CHANGELOG 由维护者掌握，此处仅登记提醒） | 待修改 | 文档更新（commit 批次补 CHANGELOG 条目） | 跟随维护者的 commit 批次执行，见 §7 O-4 |
