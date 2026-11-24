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

# 剩余工作总表（2026-10-30）

> **性质**：唯一入口清单。**只做索引与状态**，不替代各权威文档的正文 —— 每格都给出落点，细节回原文档看。
> **状态**：未 commit、未 tag，`VERSION` 仍 `0.2.0`。
> **图例**：✅ 已完成 · 🟡 进行中 / 部分完成 · ⬜ 未开工 · 🔒 本地不可闭环（外部依赖）

---

## 1. 批次状态（E9–E16；E17 已迁移至 FEAT-NNN 流水线）

权威明细：[`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §6（E9:161 / E10:173 / E11:187 / E12:197 / E13:207 / E14:219 / E15:231 / E16:241 / E17:249）。
> **E17 现由 FEAT-001 跟踪**（`docs/requirements/features.md`），本表不再跟踪，详见下表 E17 行。

| 批次 | 状态 | 已完成什么 | 剩什么 | 硬依赖 |
|---|---|---|---|---|
| **E9** 文档卫生 | ✅ | 5 份文档 11 处批注（原文保留）；`test-plan.md` REQ-F-1 排序追补，6 个 `- [ ]` 一个没勾；`next-release` §4-9 HPA 证据 + §5-4/5-5/5-8 裁决行；`report.md` §0.12 | — | — |
| **E10** 工程债 | ✅ | M5D-1 事实复核 + 2 处表达式修复（10 条规则不变）；M5D-2 两态测试 9 例；M5D-3 可观测丢弃；M5D-4 NP 收紧 + Egress(DNS)；M5D-5 resources + startupProbe + 探针语义统一；M5D-6 回挂外部 | — | — |
| **E11** PG15 CAST | ✅ | ⚠️ **PG15 非全绿** —— 单行显式 CAST；PG15 上的 `AmbiguousFunction` 已消失，但 PG15 全套集成测试实测 **`1 failed, 62 passed, 100 errors`**（失败者是第 2 条不兼容）；PG12.22 回归 160 passed/0 failed | 新发现的第 2 条 PG15 不兼容 → 见 §4 | — |
| **§0-6 ⑩** 环境变量表 | ✅ | 53 行 / 68 个变量名全部有表（口径见根 README 表格导语；旧口径 0/16 偏保守）；Sentinel 名不一致**已修** + 2 例单测 | chart 无读取方的键 → 见 §4 | — |
| **E12** B2/B3 需求+ADR | ✅ | REQ-NF-17 / REQ-NF-18 / ADR-0028 / review record 三件套齐全，已登记 ADR 表 + PRD 索引；RPO/RTO 已由维护者定值 | — | — |
| **E13** F-13/NF-7 追踪 | ✅ | 设计(lld §6.1)+contract+内核 trace 模块+PG store+retention/cleanup+查询 API(鉴权+审计)+chart+文档链同步 已落地(2026-11-01,批次 A-D)；make gate 1311 passed 全绿；PG12 集成证据落盘；**review record 已代签(2026-11-01)** | **call-end/outbound 捕获诚实归 E15**(F-2/F-1/F-3，native-bridge 域，不声称 REQ-NF-17 criterion 1 完整)；PRD/m8-matrix 登记仍待维护者授权（本 commit 未做） | 硬依赖 **E12 已于 2026-10-31 签** → 已开工并完成 |
| **E14** S5–S11 | ✅（附诚实缺口注记） | S5/S6/S7a/S9 合同用例（S1 同 capture，共 15 例）+ S10/S11 产品栈补采（capture_non2xx.py / capture_cancel_race.py，31 + 29 例中 pass/skip 明细 15+1 skipped / 14）+ 3+1 README + sip-baseline 总表同步 | 408 上游最终响应补采（Timer B 窗口）、S11 cancel-after-200 行为偏差待裁决（疑似出腿泄漏）、REQ-F-1 六个 checkbox 仍不动（等 14 条逐头比较，test-plan.md ③） | E16 的 F-5 解锁（S8 早已具备）；S10/S11 下游腿生命周期与 E15/F-11 关联 |
| **E15** F-9/F-11/F-8 + F-1/F-3(call-trace outbound 捕获) | ✅ | **探针先行**（pre-fix 基线：`probe_e15_in_dialog.py` + 47 捕获 + NOTE 观察记录）；文档链前半（REQ-F-9/F-11/F-8 + ADR-0029/0030/0031 `proposed` + lld §6.2）；**实现落地**（`runtime_module.cxx` 跨腿 in-dialog 中继 / `forwardCancelDownstream` 分支②转发 / `WireCaptureHandler` 结构化事件；`resip_runtime.py` `_on_event` → NF-13 JSON + trace outbound 捕获，**关闭 E13 F-1/F-3**）；测试 5 集成 + 7 单元；分支②修复后补采（29 文件）+ 三分支 PARITY 记录（含 8 条诚实缺口）；`make gate` 1364 passed/1 skipped(S10 408 既有)/0 failed、`gate-native` 同、e2e 12 passed（主 agent 2026-11-01 复跑，**未落 PASS-\* 证据文件**）；**review record 未签**（`docs/reviews/2026-11-01-e15-native-bridge-review.md`，无代签授权）；**O-1 已由维护者授权代签（2026-11-02，chat「授权代签」，非手写签名，落 review record §9），D5/D7 随签关闭，review record 全部关闭** | **D1/D2 已裁决（2026-11-02）：conformant，非偏差** —— 带 offer 的 UPDATE 前向 2xx 在 out-term leg answer 取得后回且带 answer（RFC 3311 §3/§5.2、RFC 6337 §2.2 Pattern 6）；出腿以 re-INVITE 承载写入决策正文；无体 UPDATE 本地 200 + 转发并行 = conformant（RFC 6337 §2.2 NOTE）；ADR-0029 决策 1/2 已修订（新增决策 7/8：glare 矩阵 + 终答时限）、REQ-F-9 criterion 3/4 已改写、术语定名 in-term/out-term leg（淘汰 "forwarded leg"）；**遗留 glare 四条件 + 终答时限未实现 → E19（新增）**；**D3/D4/D9/D10/D11 已按建议值补齐关闭（2026-11-02 收口批，review record「E15 收口批执行记录」）**：D3 raw-send CANCEL 补发 `WIRE_OUT`（raw=实发文本，与语义事件并存不双记，注释写明）；D4 新增 486-Busy 无 CANCEL 集成用例 → `UAS_FAILURE_MAPPED` 恰好一次；D9 新建 `test_e15_cancel_branch2_contract.py` 4 例回放 `E15-cancel-branch2/branch2-silent-core` 语料（contract 标记入 gate）；D10 新增 PRACK-405 复查用例 + branch-② 零重传断言（criterion 5 由 E19 ② 用例覆盖）；D11 `artifacts/e15/2026-11-02/PASS-e15-native-gate-2026-11-02.txt` 落盘（gate-native = gate = 1376 passed / 1 skipped(S10 408 既有) / 0 failed 采集时；终态复跑 1378 = 证据文件落盘后 evidence-discipline 每文件两例的自引用增量，e2e 12，ruff/mypy 绿）；D8 与 F-2 已由 E19 批次①关闭（见 E19 行）；M8 matrix defer 行与 PRD 登记未动（冻结，等授权）；剩余 = 仅 O-4（PRD / M8-matrix 登记，等单独授权） | 真实栈观察（已满足）；后续 = 维护者签 review record（O-1，已签——2026-11-02 代签）；D9 契约用例已落（2026-11-02 收口批）、E19 glare/时限已落（批次②，见 E19 行） |
| **E16** F-5 + F-12 | ✅（附诚实缺口注记） | **F-5 ✅（2026-11-02）**：缺陷修复（`runtime_module.cxx` `buildUacLegDict` route_set 实参 outboundInvite → outboundAnswer，下游 2xx Record-Route，RFC 3261 §12.1.2 / REQ-F-5 point 4）+ pre/post 真实栈抓包（`testbed/contracts/sip-baseline/E16-f5-route-set/` 根目录 pre-fix（`uac_leg_route_set == []`）+ `postfix/`（`uac_leg_route_set == ["sip:127.0.0.1:46969;lr"]` 恰含下游 RR 一个元素））+ 集成回归测试 `src/platform/tests/test_e16_f5_route_set_integration.py`（1 passed）+ `make gate` 与 `make gate-native` 均 1378 passed / 1 skipped（S10-408 既有）/ 0 failed + PASS 证据 `docs/acceptance/artifacts/e16/2026-11-02/PASS-e16-f5-real-stack-2026-11-02.txt` + 文档同步（lld §6.2 per-leg route-set 推导段、`S8-route-record-route/README.md` 2026-11-02 补采行、`E16-f5-route-set/README.md` pre/post 对照）+ review record 落盘（`docs/reviews/2026-11-02-e16-f5-route-set-review.md`，结论 pass 附待裁决项）；**F-12 ✅（2026-11-02 文档链 + 实现批）**：REQ 专文 `docs/requirements/req-f-12-caller-regex-extension.md`（F1–F11 代码事实核对 + 契约正文定稿于 `contract.py` 之 v0.2.0 变更点（RuleDTO 三可选字段 + `INTERNAL_API_VERSION`→0.2.0）+ 验收判据 7 条 + 开关裁决 = 无运行时 toggle）+ ADR-0025 追加 v0.2.0 扩维章节（v0.1.0 原文与 Status 行不动）+ adr/README 表 0025 行注记 + lld §2.1 四维匹配段 + prd §2.6 行注记 + review record（`docs/reviews/2026-11-02-e16-f12-docs-review.md`，提案 1–7 待裁决，未签）；**实现批（2026-11-02）**：`contract.py` RuleDTO 三可选字段（match_field/match_mode/pattern 缺省 called/prefix/None）+ regex 必带 pattern wire 校验 + `INTERNAL_API_VERSION`=0.2.0、`rules.py` 三新字段缺省向后兼容 + `match(calling, called)` 四维候选池 + specificity（前缀=归一化前缀长度、正则=0）+ 并列 `rule_id` 升序确定性 + fail-loud（未知 match_mode ValueError/未知 match_field KeyError）+ REQ-F-7 排序不变、`decide.py` 两参调用、`ruleset_loader.py` 透传三新键（旧 JSON 缺键给缺省）、`runtime_bundle.py` 撤销 CALLING/REGEX 拒绝 + REGEX `re.compile` 校验 → typed `RuleCompileError(rule_id)` 整包失败、`managed_rule.py` match_value ≤256、`api.py` 保存时正则预校验 422、anti-fraud `find_rate_limit(calling, called, limits)` 四维、console 移除 hidden 选项与 legacy 锁 + 表单 match field/mode 生效（maxlength=160 未动）；测试 9 文件（`test_rules` +253 行四维矩阵/fullmatch 锚定/specificity/确定性/off 态不变、`test_decide`、`test_api_contract`、`test_ruleset_loader`、`test_runtime_bundle`、`test_managed_rule`、anti-fraud `test_decision`、`test_api`、`test_postgres_activation_integration`），TDD 匹配引擎先红（21 failed）后绿（38 passed）；门禁 `make gate` **1426 passed / 1 skipped（S10-408 既有）/ 0 failed**（主 agent 独立复跑同数）+ `make test-e2e` 12 passed + `make test-integration-compose` 255 passed / 3 skipped；review record 两份均未签：docs（`2026-11-02-e16-f12-docs-review.md`，R1–R10 待裁决）+ impl（`docs/reviews/2026-11-02-e16-f12-impl-review.md`，B1–B7，结论 pass 附待裁决项） | 维护者裁决已全部落盘（A2/A3/B2/B3/B4/B6 ✅ 2026-11-03，依据 RFC 3261 §12.1.1/§12.1.2 + RFC 7092 + OWASP C3/CWE-1333 + Kamailio/Asterisk/Fowler 惯例；A2 = test-plan §1.1 REQ-F-5 判据第 5 条按选项 ① 修订，A3 = §12.1.1 合规勘误（原文即 Record-Route，实现合规），B2-B4/B6 = 按建议值接受关闭）；剩 = 三份 review record 签字（F-5 route-set + F-12 docs/impl，本批无代签授权）+ CHANGELOG（commit 批，A5/B7）+ follow-ups 3 条（A6 多 RR 逆序 / RE2 类非回溯引擎加固 / bundle internal_api_version 版本戳，均登记不排期）；test-plan §1.4 v1.1 判据补入与 m8-matrix 登记未动（docs record R9 冻结口径，随授权执行） | **F-5 ← E14-S8 已满足并闭环**（真实栈 Record-Route 抓包证据具备）；F-12 实现批已落地（2026-11-02） |
| **E17** NF-4 零丢失（FEAT-001 / REQ-NF-19） | ✅ **已迁移至 FEAT-NNN 流水线** | feature ID = **FEAT-001**（FEAT-NNN 新流水线首条，登记于 `docs/requirements/features.md`）；方向已由维护者裁决（2026-11-03）：候选 **①+③**（进程级 drain 修正 + 实例粘性）；需求专文已落 `docs/requirements/req-nf-19-zero-loss-rolling-upgrade.md` | **后续跟踪仅在 FEAT-001 流水线**（`docs/requirements/features.md` + 后续 ADR/HLD/LLD/实现/验收），**本表不再跟踪** | — |
| **E18** S11 缺陷清理（E14 review 暴露） | ✅ **2026-11-03 完成** | ① **S11 出腿泄漏（P1）**：`runtime_module.cxx:1520` 新增无条件出腿拆除块（存在映射即 `mDum->end` + `eraseForwardedCall`，与 `reason` 无关）；② **S11 180 不转播（Story）**：`runtime_module.cxx:1472` 实现 `onProvisional` 转发下游 provisional 到上游 | 真实栈观察完成（本地装 libssl1.1 后）；capture 重采 25 文件（新增 `out-trunk-180`、`out-core-bye`）；`make gate`/`gate-native` 1427 passed；review record 已签（Dolan Shu 授权签署 2026-11-03）；PASS 证据落盘 `artifacts/e18/2026-11-03/` |
| **E19** F-2/D8 call-end 接线 + glare 拒绝矩阵/终答时限 | ✅ | **① 已完成（2026-11-02，维护者指令「尽快完成 F-2」）**：native `onTerminated` 两条腿各发一条 `RESIP_RUNTIME_LEG_TERMINATED` 事实事件（direction=该腿 in/out、call_id=该腿 Call-ID、双腿 ID 当 per-call record 存活、`reason` token 映射 DUM `TerminatedReason`；既有语义事件 BYE/CANCEL/terminal-correlation 保留不双记；record 被对腿语义分支 erase 后以 DUM session 类定腿）；Python `_on_event` → `notify_leg_terminated` → `_emit_trace_call_end`（first-writer-wins）+ controller drop —— **F-2 关闭，`notify_leg_terminated` 生产调用方就位**；幂等 = controller pop 语义 + store first-writer-wins（lld §6.1）+ connection-hook guard，`_on_dialog_terminated` decrement-only 旧路径不变；单测 +4（call-end mark / controller 迁移 / 重复事件不双计 / 未知 call-id）+ 集成 +1（真实栈 BYE → 两腿事件 + trace call-end 落盘）；REQ-F-8 / lld §6.2 状态行已更新（历史标注保留）；review record **D8/D6 → 已修改**（测试通过+行为观察）；证据 `artifacts/e19/2026-11-02/PASS-e19-1-call-end-wiring-2026-11-02.txt`。**② 已完成（2026-11-02）**：glare 四条件按 ADR-0029 决策 7 落地 —— ①③（同 dialog 前一 UPDATE 无终态 / 已收 offer 未答 + 新 offer）由 vendor DUM 状态机内建 500+Retry-After(Random%10) 应答（`dispatchReceivedUpdateOrReinvite`，无 handler 回调；**更正本行原「vendor 无 500+Retry-After 路径」的实现现状描述：该路径存在且在中继流中可达，裁决原文不动**）；②（本端已发 offer 未收 answer）由 vendor Sent\* 状态内建 491（`dispatchSentReinvite` 等；实测形态 = core 发 re-INVITE(offer) → AS 中继向主叫 → 主叫 answer 前发 UPDATE(offer) → 491）；bridge 经 `onReadyToSend` 检出 vendor glare 自动应答 → 结构化事件 `RESIP_RUNTIME_IN_DIALOG_GLARE_REJECTED`（REQ-F-8 事件面；事件名与 reason token=offer_outstanding/request_pending 为 agent 择定，决策 7 未命名）；④ 488+Warning / 504 桥层无检出面（SDP 透传、无用户交互面），按决策 7 原文登记为非桥层行为；终答时限（决策 8）= per-call `inTermAnswerPending` + **16s 桥层上限（Timer F 32s 之半，agent 择定留重传余量；决策 8 只定上界未定超时动作）**，超时回映射 500（无 Retry-After；RFC 4320 §4.2 禁 408）+ `RESIP_RUNTIME_IN_DIALOG_RELAY_TIMEOUT`，主循环 50ms 节奏扫描；测试真实栈集成 +4（①②③ + 时限 <20s 宽松断言 + RFC 4320 §4.1 非 100 1xx 断言；②兼覆盖 REQ-F-9 criterion 5 下游发起方向）；证据 `artifacts/e19/2026-11-02/PASS-e19-2-glare-matrix-2026-11-02.txt`；**O-1 已由维护者授权代签（2026-11-02，chat「授权代签」，非手写签名），事件命名 / 16s 超时动作两个 agent 择定项经 O-1 代签一并确认** | —（原「review 待签（O-1）」与「agent 择定项待 review 确认」均随 O-1 代签关闭，2026-11-02）；对称方向（out-term 终答等主叫 answer）不在决策 8 字面内，未设防（core 自身 Timer F 兜底），如实登记 | 来源 = 维护者 2026-11-02 裁决（review record 裁决记录段 + ADR-0029 决策 7/8）+ F-2 尽快完成指令；真实栈观察（native 运行时） |

## 2. 两条硬依赖

| 依赖 | 说明 |
|---|---|
| E13 ← E12 | E12 完成（requirement/ADR 先行）后 E13 才能开工 — **已于 2026-10-31 满足**（E12 review record 已签） |
| E16 的 F-5 ← E14 的 S8 | 需含 Route/Record-Route 的真实报文；S8 baseline 证据已具备 |

其余批次**可并行评估**，但同一工作树同时只允许一个 writing 执行。

## 3. 等你签名 / 填值（§7 + 新增）

签名清单明细：[`2026-10-30-r2612-cont-execution-plan-summary.md`](2026-10-30-r2612-cont-execution-plan-summary.md) §5。

| # | 事项 | 状态 | 落点 |
|---|---|---|---|
| 7-1 | M8 exit 签名 | ✅ 2026-11-01 由 AI agent 按维护者授权代签（非手写签名） | `docs/reviews/m8-exit-review-2026-10-06.md` |
| 7-2 | M1 exit 签名 | ✅ 2026-10-31 由 AI agent 按维护者授权代签（非手写签名） | `docs/reviews/m1-exit-review.md` §Confirmation and sign-off |
| 7-3 | M6 sign-off | ✅ 2026-11-01 由 AI agent 按维护者授权代签（非手写签名） | `report.md` / `m8-exit-review-2026-10-06.md` §3 |
| 7-4 | **RPO / RTO** | ✅ 已定值：站内 RPO ≤5 s / RTO ≤30 s；异地 RTO 分钟级；不承诺 AZ/机架级 | `req-nf-18-redis-ha-and-dr.md`；外部承诺**以实测演练通过为闸门** |
| 7-5 | **O1 对外值** | ✅ 2026-10-31 维护者裁决：外部承诺值 = **CPS 1280**（= loopback 内部目标值；非饱和点、非产品容量保证）；下游 4 项依赖已可解除阻塞 | `docs/next-release-v1.1-plan.md` §7-5 |
| 7-6 | A4-4 gate 配置变更授权 | ✅ 2026-10-31 维护者裁决：**不授权**（e2e 不纳入 `make test`、kind e2e 不设 PR required） | `next-release-v1.1-plan.md` §7-6 |
| 新 | **E12 review record 签名** | ✅ 2026-10-31 由 AI agent 按维护者授权代签（非手写签名）；2026-11-01 维护者再确认 | `docs/reviews/2026-10-30-e12-b2-b3-review.md` §4 |

## 4. 待你裁决（我提出的，未擅自改）

明细：[`2026-10-30-r2612-cont-execution-plan-summary.md`](2026-10-30-r2612-cont-execution-plan-summary.md) §2.2。

> **总注（2026-10-31）**：本表 7 项已于 2026-10-31 由维护者**全部按建议值裁决**，逐条明细见下文 §4.1。

| # | 事项 | 建议值 |
|---|---|---|
| 1 | **E11 第 2 条 PG15 不兼容**（PG14+ `position` 反解析形态变了，约束校验比对失败） | `_normalize_constraint_definition` 加归一化 + 双版本测试；不动审计校验的严格性 → ✅ 2026-10-31 按建议值裁决 |
| 2 | **chart 注入但 `src/` 无读取方**的键（`LOG_LEVEL` / `CONFIG_DB_*` / `CONFIG_VERSION` / `AS_PAYLOAD_LOGS_ENABLED`） | 保留并在 chart README 写明用途；删除走专项清理批次 → ✅ 2026-10-31 按建议值裁决 |
| 3 | **§0-6 ⑧** whitelist OR → **AND** | 收紧；走 requirement→ADR → ✅ 2026-10-31 按建议值裁决 |
| 4 | **§0-6 ⑨** whitelist 变更纳入审批 | 选① 纳入 ChangeOrder → ✅ 2026-10-31 按建议值裁决 |
| 5 | **§0-6 ⑦** config-service 单 PG 断线重连 | 立项，走 requirement→ADR → ✅ 2026-10-31 按建议值裁决 |
| 6 | **M5D-2「默认 off」**的解读 | 我按 ADR-0020 定为「**新增**开关默认 off」，既有 guard 默认保持 on（关掉＝关掉在呼保护，违反 ADR-0010）→ **需你确认一句** → ✅ 2026-10-31 按建议值裁决 |
| 7 | **M5D-4 按 `component` 收紧 `from`** | 需先给 AS Pod 加 `component` 标签（现在没有）→ 已挂 follow-up → ✅ 2026-10-31 按建议值裁决 |

### 4.1 裁决记录（2026-10-31）

**维护者裁决（2026-10-31，全部按建议值）**。上表 7 项逐条落盘如下；各行原文未动，执行类条目（1–5）状态为「待修改」，随后批次执行。

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| 1 | [`2026-10-30-e11-pg15-cast.md`](2026-10-30-e11-pg15-cast.md) §3（登记 `../next-release-v1.1-plan.md` §5-2） | E11 第 2 条 PG15 不兼容：PG14+ 起 `position(x IN y)` 反解析形态变化，审计 CHECK 约束完整性校验比对失败 | 接受 | `_normalize_constraint_definition` 加归一化 + 双版本测试；不动审计校验严格性 | 待修改（代码修复随后批次执行） | 测试通过（双版本测试，随后批次） | 裁决行已追加至 `../next-release-v1.1-plan.md` §5-2 下 |
| 2 | [`2026-10-30-root-readme-env-var-table.md`](2026-10-30-root-readme-env-var-table.md) §3（登记 `../next-release-v1.1-plan.md` §5-11） | chart 注入但 `src/` 无读取方的 4 个键（`LOG_LEVEL` / `CONFIG_DB_*` / `CONFIG_VERSION` / `AS_PAYLOAD_LOGS_ENABLED`） | 接受 | 保留并在 chart README 写明用途；删除走专项清理批次 | 待修改（README 注记随后批次执行） | 文档更新（chart README 注记，随后批次） | 裁决记录见本组文档 §3 追加行；`../next-release-v1.1-plan.md` §5-11 原文未动 |
| 3 | [`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §0-6 ⑧（登记 `../next-release-v1.1-plan.md` §5-10） | §0-6 ⑧：`authorize_peer` whitelist 匹配 OR → AND | 接受（收紧） | 收紧，走 requirement→ADR 立项 | 待修改（起草另批授权） | 文档更新（requirement/ADR 起草后） | 裁决行已追加至 `../next-release-v1.1-plan.md` §5-10 下 |
| 4 | [`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §0-6 ⑨（登记 `../next-release-v1.1-plan.md` §3-10） | §0-6 ⑨：whitelist 变更纳入审批（D4-01 两选一） | 接受 | 选① 纳入 ChangeOrder | 待修改（起草另批授权） | 文档更新（requirement/ADR 起草后） | 裁决行已追加至 `../next-release-v1.1-plan.md` §3-10 下 |
| 5 | [`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §0-6 ⑦（登记 `../next-release-v1.1-plan.md` §5-9） | §0-6 ⑦：config-service 单 PG 断线重连（B3-04） | 接受（立项） | 立项，走 requirement→ADR | 待修改（起草另批授权） | 文档更新（requirement/ADR 起草后） | 裁决行已追加至 `../next-release-v1.1-plan.md` §5-9 下 |
| 6 | [`2026-10-30-r2612-cont-execution-plan-summary.md`](2026-10-30-r2612-cont-execution-plan-summary.md) §2.1「§0-4 默认 off」行（登记 `../next-release-v1.1-plan.md` §4-4 / §4.4） | M5D-2「默认 off」的解读：是否连既有 guard 默认一起关 | 确认 | 仅约束**新增**开关默认 off；既有 guard（`AS_DOWNSCALE_GUARD_ENABLED`）默认保持 on | 已关闭 | 维护者确认 | 「空壳」质疑随之关闭；裁决行已追加至 `../next-release-v1.1-plan.md` §4.4 M5D-2 相关段下 |
| 7 | [`2026-10-30-r2612-cont-execution-plan-summary.md`](2026-10-30-r2612-cont-execution-plan-summary.md) §2.1 M5D-4 行（follow-up 登记） | M5D-4 是否按 `component` 收紧 `from` | 确认（维持 follow-up 登记） | 需先给 AS Pod 加 `component` 标签（现在没有）；维持 follow-up | 已关闭 | 维护者确认 | 维持 follow-up 登记，不另行排期 |

## 5. 外部阻塞（本地不可闭环）

明细：[`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §2。

| 项 | 缺什么 |
|---|---|
| 🔒 X1 scrape 接线 | 运营商监控对接标准；chart 未动 |
| 🔒 D-1 / S-2 / S-3 | 运营商 PKI 实验室 + 外网 S-SBC 对联窗口 |
| 🔒 D-2 / NF-1 live | 客户 K8s 集群 |
| 🔒 ADR-0008 跨站切换演练 | 双站点（客户/生产）环境 —— 也是 RPO/RTO 转外部承诺的闸门 |
| 🔒 D12 / O5-HA | 客户生产拓扑（Sentinel/流复制/PITR） |
| 🔒 打包 2.4 / 2.5 | 真机演练（流量割接、备份恢复） |

## 6. 环境限制（如实记录）

- 本机**无 `promtool`** → `make alert-check` **未跑**；E10 的告警改动是人工逐条核对，待有 promtool 的环境复跑。
- 为跑 E11 启动了 `as-pg15-test`（原 Exited），现仍在运行。

## 7. 权威文档对照

| 想知道 | 看哪 |
|---|---|
| 批次做什么、怎么排、出口判别式 | [`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §6 |
| 每一项挂在哪一行登记 | [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md)（§2/§3/§4/§5/§7/§8） |
| 本轮执行到哪了 | [`2026-10-30-r2612-cont-execution-plan-summary.md`](2026-10-30-r2612-cont-execution-plan-summary.md) |
| E12 需求正文 | [`../requirements/req-nf-17-call-trace-retention.md`](../requirements/req-nf-17-call-trace-retention.md) · [`../requirements/req-nf-18-redis-ha-and-dr.md`](../requirements/req-nf-18-redis-ha-and-dr.md) · [`../architecture/adr/0028-call-trace-storage-and-retention.md`](../architecture/adr/0028-call-trace-storage-and-retention.md) |

---

Written to disk: 2026-10-30. Status: index and status only; not a decision record, not signed, not committed.；E14 更新 2026-11-01；E18 缺陷登记 2026-11-01；E15 更新 2026-11-01（🟡：实现+证据落地，D1/D2 待裁决，review record 未签）；E15 D1/D2 裁决落盘 2026-11-02（conformant，ADR-0029 决策 1/2 修订 + 决策 7/8 新增，REQ-F-9 criterion 3/4 改写，术语定名 in-term/out-term leg）；E19 登记 2026-11-02（glare 矩阵 + 终答时限，⬜ 未评估，源 = 维护者 2026-11-02 裁决）；E19 扩充 2026-11-02（F-2/D8 列为子项①优先，glare 为子项②，维护者指令）；E15 收口批 2026-11-02（D3/D4/D9/D10/D11 按维护者裁决「按建议值 = 全部补齐」关闭：D3 WIRE_OUT 补发 / D4 486 用例 / D9 branch-② 契约 4 例入 gate / D10 PRACK-405 复查 + 零重传断言 / D11 PASS-e15-native-gate 证据落盘（gate 采集时 1376 passed、终态 1378 passed）；E15 剩余 = O-1 签字）；O-1 代签 2026-11-02，E15/E19 翻 ✅（维护者 chat 授权「授权代签」，非手写签名；E15 仅剩 O-4 冻结项待单独授权）；E16 F-5 更新 2026-11-02（代码+证据+review record 落盘，A2/A3 待裁决）；E16 F-12 更新 2026-11-02（文档链前半落盘：REQ 专文 + ADR-0025 v0.2.0 扩维章节 + adr/README 注记 + lld §2.1 四维段 + prd §2.6 注记 + review record（提案 1–7 待裁决，未签）；代码批未动）；E16 F-12 更新 2026-11-02（文档链+代码+测试+review record 落盘，B2-B4/B6 待裁决，签字待维护者）；E16 裁决落盘 2026-11-03（A2 判据修订 + A3 合规勘误 + B2-B4/B6 按建议值关闭，3 条 follow-up 登记；签字待维护者）；E17 方向裁决 2026-11-03（维护者裁决 ①+③，REQ-NF-19 需求专文落盘，ADR 未起草，实现未开工）；E17 feature ID 登记 2026-11-03（维护者裁决 FEAT-001，FEAT-NNN 新流水线首条，登记于 requirements/features.md）；**E17 迁移至 FEAT-NNN 流水线 2026-11-03（本表不再跟踪，后续仅在 `docs/requirements/features.md` + FEAT-001 关联 ADR/HLD/LLD/实现/验收跟踪）**；**E18 完成 2026-11-03（代码修复 + capture 重采 + 1427 passed + review record 签署 Dolan Shu 授权，PASS 证据落盘）**
