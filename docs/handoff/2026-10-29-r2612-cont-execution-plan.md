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

# R2612 后续执行计划（R2612_Cont.md 18 项的磁盘复核 + 批次化）

> **性质**：执行计划草案。**不做启动授权、不做里程碑签署、不改任何 status word、不改 `report.md` 计数、不 git commit**（`AGENT.md` §10.4 / `next-release-v1.1-plan.md` §10）。
> **上游**：[`R2612_Cont.md`](R2612_Cont.md)（18 项人话摘要）、[`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md)（权威登记载体）、[`R2612_Struct_Plan.md`](R2612_Struct_Plan.md) §7（E1–E8 已执行批次）。
> **本文与上游的差异只有两点**：① 对 `R2612_Cont.md` 的每一项做了**磁盘复核**，凡与磁盘不符的，以磁盘为准并在 §4 逐条记录校正；② 把可执行的项切成 **E9…E17 批次**，每批给出涉及文件、验证命令与出口条件。
> **编号对齐**：不引入新编号体系。项号沿用 `R2612_Cont.md` 的「第一类 1–7 / 第二类 8–12 / 第三类 13–18」，批次号沿用 `R2612_Struct_Plan.md` §7 已有的 **E 序列**（E1–E8 已完成），本文从 **E9** 续起；权威登记位置一律写成「`next-release-v1.1-plan.md` §X-Y」。
> 证据采集：2026-10-29，全部来自仓库文件系统、`git` 索引与文件原文的直接检查。

---

## 0. 需要我做的事（维护者裁决 / 填值；每条已给一个建议值）

| # | 事项 | 建议值 | 不裁决的后果 |
|---|---|---|---|
| 1 | **performance 层 gate 终态**（`R2612_Cont.md` §15；B5-04；登记于 `next-release-v1.1-plan.md` §5-8） | **选 B**：书面接受「本版本不把 performance 放进 `make gate`」，`make test-perf` 继续独立 target；把结论写进 `report.md` 与本文档 §4.3 | 每个 PR 都会被问「为什么不跑 performance」，且 `FAILCLOSED-performance-gate-terminal-state-2026-10-12.txt` 永久悬挂 |
| 2 | **`defer` 状态词是否长期保留**（§14；D4-03；§5-4） | **保留**：M8 终态计数 pass 27 / defer 4 / blocked 9 / n-a 9 已按它落盘 | 4 个 `defer` 行与终态计数都要改写，验收口径二次漂移 |
| 3 | **M5D-5 AS Pod resources 取值**（§10；§4-4） | **按 kind 实测工程值填**：requests `cpu=200m` / `mem=256Mi`，limits `cpu=1` / `mem=512Mi`，并加「目标环境复测」注（与 `values-onprem` 的 70% 同源） | HPA 的 70% 永远没有分母；Pod 继续 BestEffort、无 startupProbe |
| 4 | **M5D-2 scale-down guard 参数是否接决策**（§10；C-6 / T-1） | **分两步**：先补 on/off 两态行为测试（T-1，可立即做）；参数接决策走一次 ADR-0020 默认态裁决，**默认 off** | guard 读数只打 log 的状态永久保留，「空壳」质疑无法关闭 |
| 5 | **M5D-6 跨站点切换演练**（§10；A-2；ADR-0008） | **回挂外部硬依赖**：登记到 `next-release-v1.1-plan.md` §2（双站点环境），本分支不排期 | 本地永远无法闭环，却一直占着 M5D-6 的行 |
| 6 | **§17 五个二选一 ⑦–⑪** | ⑦ config-service 单 PG 断线重连：**立项**（走 requirement → ADR）；⑧ whitelist OR 语义：**收紧为 AND**；⑨ whitelist 变更纳入审批：**选① 纳入 ChangeOrder**（`§3-10`）；⑩ README 环境变量表 0/16：**补全**；⑪ commit 切分与 tag 时机：**维护者自定** | 五项各自悬空，验收文档与代码事实继续冲突（尤其 ⑨ 与矩阵 L86） |
| 7 | **§16 六项签名 / 填值**（M8 exit 签名、M1 exit 签名、M6 sign-off、RPO/RTO、O1 对外值、A4-4 gate 配置变更授权） | **必须本人完成，无建议值**；建议一次性签完（与 `R2612_Cont.md` Phase 0 同） | 「工程完成 ≠ 里程碑签署」长期并存；O1 对外值缺失使 4 个下游项持续 blocked |
| 8 | **本文档批次授权** | **先授权 E9（文档卫生）+ E10（工程债）**；E11 之后等 E9/E10 结果再逐批授权 | 无 |

---

## 1. 磁盘基线快照（2026-10-29 复核）

| 维度 | 事实 | 证据 |
|---|---|---|
| 分支 / 提交 | `R2612`；工作树 **clean**（`git status --short` = 0 行）；分支上 8 笔提交 `a81e13d → d48785b` | `git log --oneline -12` |
| VERSION | `0.2.0`，未 bump、未 tag | 根 `VERSION` |
| 结构 | 产品源码已收拢到 `src/`（`src/platform`、`src/apps`、`src/services`）；E1–E8 全部完成 | `R2612_Struct_Plan.md` §7 |
| 门禁 | `make gate` **1181 passed / 249 deselected / 0 failed**；`make gate-strict` 全绿（`checked 73 files` / `check_adr_annotations: clean`） | E1 / E6 记录 |
| 其它 target | `make test-e2e` **12 passed**；`make chart-check` OK；`make alert-check` **SUCCESS: 10 rules found** | E3 步骤 7 |
| 集成层 | `uv run pytest -m integration -q`：82 passed / 12 skipped / 137 errors + 1 failed —— **全部为环境性**（本机未起 PG，libpq 拒连措辞不在 skip 签名内），零迁移致因 | E3 步骤 7 / E7 |
| 测试容器 | `as-m4b8-dev-postgres-1`（55432，canonical）、`as-redis-test`（6379）、`as-pg-logical-test`（55433）、`as-pg15-test`（55434）；`as-pg-test` 已移除；四容器 `restart=unless-stopped` | `docs/environments.md` §7 |
| 外部硬依赖类 | 7 项（运营商 PKI / 客户 K8s / 双站点 / 生产 HA / 引流演练 / 真实集群备份 / X1 scrape 接线）**不在本文范围** | `next-release-v1.1-plan.md` §2 |

---

## 2. 项号 → 登记行 → 批次 映射表

| `R2612_Cont.md` 项 | 内容 | 权威登记（`next-release-v1.1-plan.md`） | 本文批次 |
|---|---|---|---|
| 第一类 1 | Call-ID 追踪（F-13 / NF-7） | §3-5 | **E13** |
| 第一类 2 | 通话中途 re-INVITE / UPDATE（F-9） | §3-3 | **E15** |
| 第一类 3 | trunk 侧 Record-Route 转发（F-5） | §3-1 | **E16**（与 E14-S8 联动） |
| 第一类 4 | CANCEL 竞态分支②（F-11） | §3-4 | **E15** |
| 第一类 5 | caller-ID + 正则（F-12 四维 UI） | §3-6 | **E16** |
| 第一类 6 | 零丢失滚动升级（NF-4 增强） | §3-8 | **E17** |
| 第一类 7 | CANCEL 三分支 real-stack parity + native JSON 回调（F-8） | §3-2 | **E15** |
| 第二类 8 | A3 Phase D：S5–S11 + S8 baseline 重抓 | §4-8 | **E14** |
| 第二类 9 | HPA 阈值测量批次 | §4-9 | **已在盘上完成**，见 §4.1 |
| 第二类 10 | M5D-1…M5D-6 | §4-4 / §4.4 | **E10**（M5D-6 回挂 §2） |
| 第二类 11 | PG15 `AmbiguousFunction` | §5-2 | **E11** |
| 第二类 12 | B2 / B3 requirement + ADR 起草 | §4-1 / §4-2 / §4-3 | **E12** |
| 第三类 13 | 五份 stale 文档补注 | §5-1 | **E9** |
| 第三类 14 | `defer` 状态词确认 | §5-4 | 维护者裁决（§0-2），无代码动作 |
| 第三类 15 | performance 层 gate 终态 | §5-8 | 维护者裁决（§0-1），无代码动作 |
| 第三类 16 | 维护者签名 / 填值 6 项 | §7-1…§7-6 | 维护者本人 |
| 第三类 17 | 五个二选一 ⑦–⑪ | §5-9 / §5-10 / §3-10 / §5-11 / §5-6 | 维护者裁决（§0-6） |
| 第三类 18 | REQ-F-1 的 14 条 checkbox | §4-7 | **E9**（仅状态文字）+ **E14 之后**（才允许勾） |

---

## 3. 依赖顺序（谁必须先做）

```text
E9  文档卫生（无产品代码改动）        ── 可最先做
E10 工程债（M5D-1…M5D-5）            ── 需 §0-3 / §0-4 先裁决
E11 PG15 修复（单行 CAST）           ── 独立，随时可做
        ↓
E12 B2 / B3 requirement + ADR       ── 需 §4.3 四个启动条件逐条确认
        ↓
E13 F-13 Call-ID 追踪               ── 硬依赖 E12（先有 requirement 才写代码）
        ↓
E14 A3 Phase D S5–S11（含 S8 重抓）  ── S8 解锁后才轮到 E16 的 F-5
        ↓
E15 F-9 / F-11 / F-8（native 侧）    ── 与 E14 共用真实栈 harness
        ↓
E16 F-5 Record-Route + F-12 四维 UI
        ↓
E17 NF-4 零丢失滚动升级（增强特性，最后）
```

**硬依赖只有两条**：E13 ← E12；E16 的 F-5 ← E14 的 S8 baseline 重抓。其余可并行评估，但仍按 **同一工作树同时只允许一个 writing subagent** 串行执行（`AGENT.md` §10.1）。

---

## 4. 四处事实校正（`R2612_Cont.md` 描述与磁盘不一致，以磁盘为准）

### 4.1 第二类 9「HPA 阈值测量批次」**已在盘上完成**

- 磁盘事实：`deploy/helm/values-onprem.example.yaml` L88-96 的 `autoscaling` 段**已填值**（`enabled: true`、`minReplicas: 2`、`maxReplicas: 4`、CPU/内存均 `70`、`customMetric: null`），`git blame` 指向提交 `0956266`（2026-10-13，M8 batch-5 维护者裁决 #4）。
- 注释原文已写明来源：kind 集群 `kind-as-m5`，2 副本 accept-all 模型，CPS 档位 20/80/320/640/1280，2026-10-12 实测；CPU 主导（约 160 CPS/Pod → request 200m 的 ~50%，约 320 CPS/Pod → ~105%），内存最高档约 256Mi 的 59%；并带「kind 实测、非对外承诺、上线前须目标环境复测」注。
- 证据文件：`docs/acceptance/artifacts/m5/2026-10-12/PASS-nf15-multi-replica-measurement-2026-10-12.txt`、`…/PASS-hpa-threshold-filled-2026-10-12.txt`。
- **校正结论**：`R2612_Cont.md` §9「那次没采 per-pod 资源数据，还不能填阈值」与磁盘不符。**该项应关闭**，剩余动作只有两项：① 在 `next-release-v1.1-plan.md` §4-9 追加一行「已落地 + 证据指针」（不改写原文）；② 若 §0-3 获批，`values.yaml` 的 `resources` 一旦填上，HPA 的 70% 才有分母——这才是真正的遗留项，归入 **E10-5**。

### 4.2 第二类 10「M5D-1 死告警规则」的描述与磁盘有偏差，需先复核再动手

- 磁盘事实：`deploy/alerts/as-alerts.yaml` 共 10 条 rule（3 组）。引用的 `as_*` 指标（`as_sip_responses_total`、`as_telemetry_dropped_total`、`as_state_store_available`、`as_active_calls`、`as_downscale_removable`）**全部有定义**，见 `src/platform/src/as_platform/telemetry/metrics.py` L46-51。
- `clamp_min` 在磁盘上是 `clamp_min(sum(increase(as_sip_responses_total[5m])), 1)`（L87），即合法的 `clamp_min(vector, scalar)` 形态；阈值是 `> 0.01`（L88），不是 `> 0`；遥测阈值是 `sum(increase(as_telemetry_dropped_total[15m])) >= 50`（L106）。`promtool 2.55.1` 校验 `SUCCESS: 10 rules found`。
- 真正的「规则拿不到数据」根因写在文件 L70-76 的自述里：**AS Pod 模板没有 `prometheus.io/scrape` 注解，chart 也没有 ServiceMonitor / PodMonitor** —— 这正是外部项 **X1 scrape 接线**（`next-release-v1.1-plan.md` §2 第 7 行，等运营商监控接入标准）。
- 另有 `as_rule_hits_total`（`metrics.py` L50，README L177 自述「has no caller」）无调用点，但**未被任何告警规则引用**。
- **校正结论**：M5D-1 的「6 条死规则 / 4 个不存在指标 / `clamp_min` 算术错 / `> 0` 语义」这一描述与当前磁盘**不完全吻合**，E10-1 的第一步必须是**逐条复核并以磁盘为准重新列清单**，不得照抄旧描述改代码。能在本地闭环的只有表达式与阈值语义；「让规则活起来」依赖 X1，**不得顺带推进**（`next-release-v1.1-plan.md` §9 停线）。

### 4.3 第三类 18「REQ-F-1 的 14 条 checkbox 勾上」**已被既有裁决覆盖，不能作为「勾 checkbox」任务**

- `docs/acceptance/test-plan.md` 的 REQ-F-1 小节有 2026-10-12 追加段（L56-74），原文明写：checkbox **只允许改状态文字**为「automated subset covered / full text still open」并链到具体用例名，**「the full text must not be checked off while the 14 messages are not compared」**。
- **校正结论**：`R2612_Cont.md` §18 与 `test-plan.md` 的既有裁决冲突。按 `AGENT.md` §3.2「上游文档被推翻时必须整链同步」与「已裁决事项不重新列为待裁决」，本项拆成两步：**E9 只更新状态文字**；**真正勾 checkbox 要等 14 条逐头比较落地**，即 E14（S5–S11 真实栈回放）之后，并在 `test-plan.md` 追加新记录说明依据。

### 4.4 `src/` 收拢后的路径变更

- `R2612_Cont.md` §4 写的 `runtime_module.cxx L1143-1162` 现在位于 **`src/platform/native/resip_runtime/runtime_module.cxx`**；且该区间**已被 BYE 分支占用**（L1133 `RemoteBye`，L1142-1154 是其 try/catch），CANCEL 分支从 **L1157** 开始（L1162 `if (callId == inboundCallId && mOutboundDialogSet != nullptr)`）。执行 E15 时不要按旧行号定位。
- 同理，`plan.md` §5.2 D9 指向的 `platform/src/as_platform/sip/README.md` 现为 `src/platform/src/as_platform/sip/README.md`。

### 4.5 §0 裁决落地记录（2026-10-30；维护者已按建议值裁决）

| §0 项 | 裁决 | 落地位置 |
|---|---|---|
| 1 performance 层 gate 终态 | **选 B**：书面接受「本版本不把 performance 放进 `make gate`」，`make test-perf` 继续独立 target；`make gate` 四步定义不变（`AGENT.md` §9） | `docs/acceptance/report.md` §0.12（新增小节，未改任何 status word 与计数）；`next-release-v1.1-plan.md` §5-8 追加裁决行；`FAILCLOSED-performance-gate-terminal-state-2026-10-12.txt` 由该记录关闭 |
| 2 `defer` 状态词 | **保留** | `next-release-v1.1-plan.md` §5-4 追加裁决行；M8 终态计数 pass 27 / defer 4 / blocked 9 / n-a 9 不动 |
| 3 M5D-5 resources 取值 | **按 kind 实测工程值填**：requests `cpu=200m` / `mem=256Mi`，limits `cpu=1` / `mem=512Mi` + 「目标环境复测」注 | E10-5 执行（`deploy/helm/values.yaml`） |
| 4 M5D-2 guard 参数 | **分两步**：先补 on/off 两态行为测试；参数接决策走 ADR-0020 默认态裁决，**默认 off** | E10-2 执行 |
| 5 M5D-6 跨站点演练 | **回挂外部硬依赖**：登记到 `next-release-v1.1-plan.md` §2，本分支不排期 | E10 出口 |
| 6 §17 五个二选一 ⑦–⑪ | ⑦ 立项；⑧ 收紧为 AND；⑨ 选① 纳入 ChangeOrder；⑩ 补全；⑪ 维护者自定 | ⑦–⑨ 需 requirement → ADR，随 E12 及之后批次；⑩ 文档批次；⑪ 无动作 |
| 7 §16 六项签名 / 填值 | **必须本人完成，无建议值** | 未执行，仍挂 `next-release-v1.1-plan.md` §7-1…§7-6 |
| 8 批次授权 | 已按 §3 顺序推进 E9 / E10 / E11；E12 因 §7-4（B3 RPO / RTO 无值）硬阻塞 | 见文末执行记录 |

---

## 5. 四个流程死结（指出并给可选路径 + 建议值）

| 死结 | 环路 | 可选路径 | 建议 |
|---|---|---|---|
| **A. resources ↔ HPA 分母 ↔ O1 对外值** | M5D-5 被 `plan.md` §5.2-bis 判定「阻塞于 O1 值」→ O1 **对外承诺值**维护者明说「不能只给个数」→ resources 永远填不上 → `values-onprem` 的 70% 永远没有分母 | ① 用 kind 实测工程值填 requests（200m/256Mi、limits 1/512Mi）+「目标环境复测」注，把「工程 sizing」与「对外承诺」解耦；② 保持 BestEffort，接受 HPA 示例值在目标环境不可用；③ 等 O1 对外值（无限期） | **①**（工程值不进任何对外材料，与 HPA 注释同源，不构成承诺） |
| **B. 告警死规则 ↔ X1 scrape 接线** | 规则拿不到数据的根因是 Pod 无 scrape 注解 / 无 ServiceMonitor → X1 等运营商监控标准（外部）→ 本地修任何表达式都「活不了」 | ① 本地只修表达式与阈值语义 + 在文件与文档写明「规则待 X1 接线后才有数据」；② 整组规则标为「待接线」不动；③ 等 X1 | **①**（诚实记录，不假装修好） |
| **C. M5D-6 跨站点演练** | ADR-0008 承诺的演练需**两个生产站点** → 本地单集群无站点边界 → 永远无法闭环，却占着 M5D-6 行 | ① 回挂 `next-release-v1.1-plan.md` §2 外部硬依赖；② 本地做「单站点故障注入」并如实命名（**不**称为 ADR-0008 演练） | **①** |
| **D. REQ-F-1 checkbox ↔ 14 条逐头比较 ↔ S8 baseline** | `test-plan.md` 规定未做 14 条比较不得勾 → 14 条比较依赖 S5–S11 真实栈回放 → S8 因 baseline 缺 Route / Record-Route 被单独阻塞 | ① 只更新状态文字，勾选排到 E14 之后；② 先做 M2 探针重抓 baseline 解锁 S8，再走完整链 | **①**，并把 baseline 重抓并入 **E14** 首个动作 |

---

## 6. 批次计划

> 通用纪律：每批一个 writing subagent 串行执行；主 agent 用 `git status` / `git diff` 核对后跑 §7 的验证链；**不 commit、不 push、不 tag**，commit 切分归维护者（`AGENT.md` §10.4）。规模列：S ≈ 半个工作日，M ≈ 1–2 天，L ≈ 3 天以上。

### E9 文档卫生批次（对应 §13、§18 状态文字、§4.1 登记追加）

| 项 | 内容 |
|---|---|
| 规模 | **S** |
| 动作 | ① 五份文档**补齐未标注的旧值残留**（每份目前只有一处 2026-10-13 注，仍有漏网）：`docs/delivery/airgap-package.md` L30 / L57 / L104 的 `0.0.0-skeleton`、`docs/delivery/install-guide.md` L20 / L73 的「O1 undecided」、`docs/product/ne-datasheet.md` L39 / L73、`docs/operations/rollback-playbook.md` L82 / L162、`docs/product/version-lifecycle.md` L85。遵循「**保留原文 + 追加 annotation**」，不删旧文字、不改表结构 |
| 动作 | ② `docs/acceptance/test-plan.md` REQ-F-1 小节：按 §4.3 只追加状态文字与用例指针，**不动 `- [ ]`** |
| 动作 | ③ `next-release-v1.1-plan.md` §4-9 追加一行「HPA 阈值已于 2026-10-13 落地 + 证据指针」（原文不动），并同步 §5-5 的指针 |
| 依赖 | §0-2（`defer` 词）仅影响验收文档措辞，不阻塞本批 |
| 验证 | `make gate` 1181 passed / 249 deselected / 0 failed；`tests/test_evidence_discipline.py` 与 `test_requirements_registry.py` 绿（E1 曾因字符串预期被拦，注意同步） |
| 出口 | 五份文档无未标注旧值；`test-plan.md` REQ-F-1 checkbox 一个未勾 |

### E10 工程债批次（对应 §10：M5D-1…M5D-5；M5D-6 按 §0-5 回挂外部）

| 子项 | 内容 | 规模 |
|---|---|---|
| **E10-0 事实复核（必须第一步）** | 按 §4.2 逐条复核 `deploy/alerts/as-alerts.yaml` 的 10 条 rule，以磁盘为准重列「真问题清单」，写进 `docs/handoff/` 一份复核记录；**禁止照抄 `R2612_Cont.md` 的旧描述改代码** | S |
| **E10-1 M5D-1** | 只做本地可闭环部分：表达式 / 阈值语义修正 + 在规则文件与文档写明「`as_*` 规则在 X1 scrape 接线前无数据」；**不动 X1 相关 chart 改动** | S–M |
| **E10-2 M5D-2** | 先补 ADR-0020 要求的 **on/off 两态行为测试**（`src/platform/src/as_platform/ops/downscale_guard.py`，`may_remove` / `plan_scale_down` 当前无调用者）；参数是否接决策等 §0-4 裁决后再动 | M |
| **E10-3 M5D-3** | OTLP 导出：`src/platform/src/as_platform/telemetry/__init__.py` L77-98 的 `NoOpSink` / `NoOpExporter` + L176-182 队列满即丢。建议先做「可观测的丢弃」（已有 `as_telemetry_dropped_total`，`__main__.py` L144-148 / L206-208）；**真实 exporter 需 requirement + ADR**，属 §5.3 PM 缺口，本批不擅自引入 | M |
| **E10-4 M5D-4** | `deploy/helm/templates/state-networkpolicy.yaml`：补 `Egress`（DNS + 同 namespace 的 PG/Redis + OTLP collector 出口）、收紧 `from`（当前 L32-36 按 `app.kubernetes.io/part-of` 全放行 → 改为按 `component` + `namespaceSelector`）；收紧粒度需维护者确认出口清单 | M |
| **E10-5 M5D-5** | 按 §0-3 填 `deploy/helm/values.yaml` L115 / L119 / L140 的 `resources`（`deployment.yaml` L128-131 `with` 生效）；`deploy/` 全目录**无 `startupProbe`**，AS 侧补一个；`config-service-deployment.yaml` L90-103 的 `tcpSocket` 与 AS 的 `httpGet` 语义不一致，统一到 `/health` | M |
| 依赖 | §0-3（resources 值）、§0-4（guard 默认态）、E10-4 的出口清单确认 | |
| 验证 | `make gate`；`make chart-check`；`make alert-check`（改了规则必须是 10 rules found）；如删/改了 rule 需 `promtool` 复验 | |
| 出口 | M5D-1…M5D-5 各有落盘动作或书面「本地不可闭环」记录；M5D-6 在 `next-release-v1.1-plan.md` §2 追加一行 | |

### E11 PG15 `AmbiguousFunction` 修复（对应 §11）

| 项 | 内容 |
|---|---|
| 规模 | **S** |
| 根因（磁盘唯一定位） | `src/services/config-service/src/as_config_service/audit_store.py` **L131**：`("pg_default_acl", "defaclnamespace", "defaclobjtype || ':' || defaclrole::text")` —— PG14+ 该列由 `char` 变 `"char"`，与 `\|\|` 组合触发 `operator is not unique: "char" \|\| unknown`。其余 `\|\|` 用法（`distribution_store.py` L191/L209、`change_order_store.py` L222/L240、`managed_rule_store.py` L230/L248）是 PL/pgSQL 触发器内 `text \|\| text`，安全 |
| 动作 | 加显式 CAST（最小改动，不动其它 SQL）；FAIL- 证据保留：`docs/acceptance/artifacts/m5/2026-10-12/FAIL-integration-pg15-2026-10-12.txt` |
| 验证 | ① `AS_PG_TEST_DSN=postgresql://postgres:postgres@127.0.0.1:55434/... uv run pytest src/services/config-service/tests -q`（`as-pg15-test` 已在 `docs/environments.md` §7 登记）；② 回归 canonical PG 12.22（55432）仍绿；③ 死端口对照应 skip 而非 error（E7 已修签名） |
| 出口 | PG15 集成层不再 `AmbiguousFunction`；PG12.22 无回归 |

### E12 B2 / B3 requirement + ADR 起草（对应 §12）

| 项 | 内容 |
|---|---|
| 规模 | **M**（纯文档） |
| 前置 | **四个启动条件逐条确认**（`next-release-v1.1-plan.md` §4.3）：① 维护者授权起草；② **B3 的 RPO / RTO 有值**（否则 requirement 无处写验收准则 → 属 §0-7，必须维护者给）；③ B2 的 PG 部署形态与 ADR-0026 的关系（修订 or 新 ADR）；④ B2 / B3 是否合并为一份「状态与持久化」requirement + ADR |
| 已裁决值 | O4 = 默认保留 **10 天、可配置**；D5 = **集群内 PostgreSQL**（Redis 继续做运行时 checkpoint）；O5 = **站点内 N+1 + 异地 1+1 温备**（不承诺机架 / AZ 级容错）；D3 = **Redis 主备 + Sentinel**（不采用 Redis Cluster） |
| 动作 | 起草 requirement（`docs/requirements/`）+ ADR（**下一个序号为 0028**，现存量 0009–0027）；按 `AGENT.md` §3 走 review，产出独立 review record 到 `docs/reviews/` |
| 出口 | requirement + ADR + review record 三件齐全；**F-13 的前置解除** |

### E13 F-13 / NF-7 Call-ID 追踪（对应第一类 1）

| 项 | 内容 |
|---|---|
| 规模 | **L**（最大的一项；被 2026-10-12 裁决为「相对 POC 基线的能力倒退 / 重大遗漏」） |
| 现状（磁盘） | **零实现**：全仓除架构图（`docs/architecture/system-architecture.md` L430、L650）外无任何 `CallTrace` 代码；`src/platform/src/as_platform/telemetry/` 只有 `__init__.py` + `metrics.py`，**无 tracing 模块**。现存接缝：`sip/resip_runtime.py` L64-83 `emit_native_log_event(... trace_id ...)`；`sip/adapter.py` L55 注释「the kernel keys state and traces on it」（空头注释） |
| 硬依赖 | **E12 完成**（requirement / ADR 先行） |
| 文档链 | requirement → ADR → HLD/LLD → contract → code+tests → acceptance + review record，缺一不可（`AGENT.md` §3） |
| 落点建议 | ① 内核侧新增 tracing 模块（`src/platform/src/as_platform/telemetry/`），按 Call-ID 记录逐条 SIP 消息；② 存储走 ADR-0026 的集群内 PG（`stateStores`），**保留期默认 10 天可配置**（O4）；③ 查询入口：console 或内部 API，需鉴权 + 审计（`AGENT.md` §13）；④ 清理触发点与计时起点在 LLD 中明确定义（`plan.md` §5.1 O4 明确要求）；⑤ **toggle 必须裁决**：默认态、金丝雀、移除条件（ADR-0020） |
| 测试 | 决策层 TDD（`unit`）；存储与查询 `integration`（PG）；消息序列 `contract`；on/off 两态都要有测试与验收证据 |
| 出口 | 可输入 Call-ID 拉出该通话完整信令时序；超期数据被清理；`make gate` 绿；review record 落盘 |

### E14 A3 Phase D：S5–S11 真实栈用例 + S8 baseline 重抓（对应第二类 8 + 第一类 3 的前置）

| 项 | 内容 |
|---|---|
| 规模 | **L** |
| 现状（磁盘） | `testbed/contracts/sip-baseline/` 下 **S1（14 个 txt）/ S2（4）/ S3（4）/ S4（12）已有消息序列**；S5-b2bua-two-legs、S6-request-uri-rewrite、S7a-sdp-pass-through、S8-route-record-route、S10-non-2xx-branch、S11-cancel-race **只有 README 占位、无 case**；**S9 目录不存在** |
| 排期（已裁决，不重排） | **P1 S5 → P2 S7a → P3 S6 → P4 S10 → P5 S9 → P6 S11**；S8 单独阻塞——baseline 缺 Route / Record-Route 头，需 M2 探针重抓后再排 |
| 首个动作 | **M2 探针重抓 baseline**（解锁 S8，同时解除 §5 死结 D 与 E16 的 F-5 前置） |
| 工具 | `testbed/simulators/resip-probe/scripts/m2-native.sh`（`make m2-native-restore / -build / -smoke`）、`testbed/probe/src/as_probe/e1_baseline_probe.py`、`testbed/simulators/tests/test_derived_baseline.py` |
| 验证 | `make gate-native`（会先构建 `_resip_runtime`）；`make m2-native-smoke` / `smoke-tcp`；新增 case 落成 `contract` 层 |
| 出口 | S5–S11 七条 case 各有实现与证据；S8 在 baseline 补齐后补排 |

### E15 native 侧扩展：F-9 / F-11 / F-8 + F-1/F-3（call-trace outbound 捕获）（对应第一类 2、4、7 + F-1/F-3）

| 项 | 内容 |
|---|---|
| 规模 | **L** |
| 现状（磁盘） | ① **F-9**：native 只有 BYE 分支（`runtime_module.cxx` L1133 `RemoteBye`），`onUpdate` / `onUpdatePending` / `onPrack` **0 命中**；`recovery_module.cxx` L209 `isForMe` **只认 BYE**；Python 侧 `call_controller.py` L269 只有 `route_in_dialog_bye`，`adapter.py` L62 的 `method` 仅透传无分支 → **re-INVITE / UPDATE / PRACK 完全未实现**。② **F-11**：分支①已有（`runtime_module.cxx` L1157-1176，L1162 guard）；分支②（任何下游响应都还没来就来 CANCEL）**缺失**，只有 harness 开关 `earlyCancelHarness`（L384-388、L1240-1243、L1252-1255 直接 `return` 由 DUM 自答 487），**不是 B2BUA 向下游发 CANCEL 的 guard**。③ **F-8**：三分支仅在 testbed harness 验证过，未逐个对真实栈；native→Python 的**入参已是 PyObject dict**（L775-776、L1192），但**异步事件仍走 stdout 文本**（L1145 / L1167 `key=value`），Python 侧 `resip_runtime.py` L64-83 解析后自己 `json.dumps` |
| F-1/F-3（call-trace outbound 捕获） | E13 已诚实归 E15（review record 2026-11-01）：F-1 = `emit_native_log_event`(`resip_runtime.py:63`) 运行时无生产调用方；F-3 = C++ bridge 在 Python 边界不暴露 outbound 原始文本。与 F-8 的 native 异步事件结构化回调合并实现；仍须先写探针确认真实 outbound 路径，再在 `resip_runtime.py` 接线 outbound 发射点（参照 call-end 的 Option A 探针纪律） |
| 纪律 | 「SIP 栈行为是观察出来的，不是假设出来的」（`AGENT.md` §5）——先在 `testbed/` 写探针确认真实栈行为，再改产品代码 |
| 风险 | native 改动需 `make m2-platform-resip-build` / `make gate-native`；新开 shell 已由 E8 消毒 `LD_LIBRARY_PATH`，无需再 `env -u` |
| 出口 | 三个 REQ 各自 requirement → ADR → 设计 → 代码 + 测试 → 验收 + review record；三分支 real-stack parity 有对照记录；native 异步事件改结构化回调 |

### E16 F-5 Record-Route 转发 + F-12 caller-ID / 正则四维（对应第一类 3、5）

| 子项 | 现状（磁盘） | 动作要点 |
|---|---|---|
| **F-5** | `buildRouteSetList`（读 `h_RecordRoutes`）唯一定义在 `runtime_module.cxx` L854-879；入站 INVITE 在 `buildUasLegDict` L659 消费；但 **`buildUacLegDict` L713 的 route_set 取自我们自己发出的 `outboundInvite`，不是下游 `outboundAnswer`** —— 即下游 Record-Route 未向上游转发的直接证据。Python 侧只做 checkpoint 序列化（`resip_recovery.py` L70-75、`runtime/sip_stack_service.py` L87-98、`state/call_checkpoint.py` L72）。反向（Recovery 发 BYE 带 Route）只有 `recovery_module.cxx` L281-282 一处 | 需 **E14 的 S8 baseline 重抓**先拿到含 Route / Record-Route 的真实报文；改完后不得以 harness 通过代替真实栈验证 |
| **F-12** | 数据模型**已是 2×2**：`managed_rule.py` L26-37 有 `MatchField.CALLING/CALLED` × `MatchMode.PREFIX/REGEX`；但编译到 runtime 时 `runtime_bundle.py` L65-77 直接拒绝 —— CALLING 报「not representable in RuleDTO v0.1.0」，REGEX 报「not representable」。实际匹配 `decision/rules.py` L99-121 `RuleSet.match` **只对被叫做 `startswith` 前缀匹配**；`apps/anti-fraud/src/as_anti_fraud/decision.py` L78-98 `find_rate_limit` 同样只有被叫前缀 | 需要：① RuleDTO 扩维（v0.1.0 → 新版本，涉及 ADR-0025 managed rule runtime bundle，修订或新 ADR）；② 编译放通；③ 匹配引擎四维化；④ console UI 两个下拉 + 输入框；⑤ 迁移与灰度。规模 **L** |
| 依赖 | F-5 ← E14-S8；F-12 可独立启动 | |

### E17 NF-4 零丢失滚动升级增强（对应第一类 6）

| 项 | 内容 |
|---|---|
| 规模 | **L**，且**方向未定**，排在所有项之后 |
| 现状 | 本版本 REQ-NF-4 是**在「接受实测掉话约 4%」的基础上签 pass**，不是「已做到零丢失」；根因是 reSIProcate 对话状态在进程内存里、无序列化 / 反序列化 API |
| 候选方向 | ① 进程级 drain 时间更长；② S-SBC 透明桥 + Redis 存对话状态；③ 实例 stick 同一 Pod；④ 维护窗口约定 |
| 动作 | 先做**需求 + ADR 裁决方向**，不要直接写代码；如需测量，参考 E14 的 kind 器具 |
| 出口 | 方向裁决落 ADR；若选工程方向，再走完整文档链 |

---

## 7. 每批通用验证链

```bash
git status --short                 # 核对实际改动（Trust but verify，AGENT.md §10.1）
make gate                          # 期望 1181 passed / 249 deselected / 0 failed
make gate-strict                   # gate + REQ-G-3 扫描；期望 checked 73 files / clean
make chart-check                   # 动了 deploy/helm 必须跑
make alert-check                   # 动了 deploy/alerts 必须跑；期望 SUCCESS: 10 rules found
make test-e2e                      # 期望 12 passed
make m2-native                     # 动了 native 必须跑（restore + build + smoke）
```

集成层（可选，需先起 PG 容器）：

```bash
docker start as-m4b8-dev-postgres-1 as-redis-test     # 55432 / 6379，restart=unless-stopped
AS_PG_TEST_DSN=postgresql://postgres:postgres@127.0.0.1:55432/as_config \
  uv run pytest -m integration -q
```

**注意**：本机未起 PG 时，集成层会呈现 137 errors + 1 failed 的**环境性**形态（E3 步骤 7 已甄别，E7 已补 skip 签名使「死端口」转为 skip）。不要把这种红归因为改动。

---

## 8. 停线与纪律（本计划不得越过）

1. **外部硬依赖 7 项不在本文范围**：运营商 PKI / 客户 K8s / 双站点 / 生产 HA / 真实集群引流 / 真实集群备份 / X1 scrape 接线 —— 重启条件统一是「维护者单独裁决 + 外部资源到位」，**不得作为本地工作顺带推进**（`next-release-v1.1-plan.md` §9）。
2. **不动 `make gate` 的四步定义**（`AGENT.md` §9）。performance 是否进 gate 是 §0-1 的裁决对象，未裁决前不改。
3. **不改任何 status word、不改 `report.md` 计数、不签任何 REQ / 里程碑、不 bump `VERSION`、不打 tag**。
4. **不 commit、不 push**（`AGENT.md` §10.4；commit 切分与 tag 归维护者）。
5. **同一工作树同时只允许一个 writing subagent**；主 agent 只规划与核对，不直接写文件。
6. **AI 生成的代码走完全相同的门禁**，PR 需标记 AI 生成（`AGENT.md` §10）。
7. **改上游文档必须整链同步**（requirement / ADR / HLD-LLD / contract / 验收 / review record），只改代码不算完成。
8. 若本计划被后续证据或维护者裁决推翻，**追加一行说明（日期 + 被推翻项 + 依据）**，不得静默替换。

---

## 9. 附录：勘察证据索引（2026-10-29，绝对路径）

| 主题 | 证据 |
|---|---|
| Call-ID 追踪零实现 | `docs/architecture/system-architecture.md` L430、L650（仅架构图）；`src/platform/src/as_platform/telemetry/` 只有 `__init__.py` + `metrics.py`；`src/platform/src/as_platform/sip/resip_runtime.py` L64-83；`sip/adapter.py` L55 |
| re-INVITE / UPDATE 未实现 | `src/platform/native/resip_runtime/runtime_module.cxx` L1133（`RemoteBye`）、`onUpdate`/`onPrack` 0 命中；`src/platform/native/resip_recovery/recovery_module.cxx` L209；`src/platform/src/as_platform/sip/call_controller.py` L269；`sip/adapter.py` L62 |
| Record-Route 未转发 | `runtime_module.cxx` L854-879（`buildRouteSetList`）、L659（入站消费）、**L713（`buildUacLegDict` 取 `outboundInvite` 而非 `outboundAnswer`）**；`recovery_module.cxx` L281-282 |
| CANCEL 分支 | `runtime_module.cxx` L1157-1176（分支①，L1162 guard）；分支②缺失；`earlyCancelHarness` L384-388 / L1240-1243 / L1252-1255 |
| native→Python 回调 | `runtime_module.cxx` L775-776、L1192（`PyObject` 入参）；L1145 / L1167（stdout `key=value`）；`src/platform/src/as_platform/sip/resip_runtime.py` L64-83 |
| 规则四维 | `src/services/config-service/src/as_config_service/managed_rule.py` L26-37；`runtime_bundle.py` L65-77（拒绝 CALLING / REGEX）；`src/platform/src/as_platform/decision/rules.py` L99-121；`src/apps/anti-fraud/src/as_anti_fraud/decision.py` L78-98 |
| M5D-1 告警 | `deploy/alerts/as-alerts.yaml`（10 rules；L70-76 自述无 scrape 注解 / 无 ServiceMonitor；L87 `clamp_min(...)`；L88 `> 0.01`；L106 `>= 50`）；`src/platform/src/as_platform/telemetry/metrics.py` L46-51 |
| M5D-2 guard | `src/platform/src/as_platform/ops/downscale_guard.py`（`protect_above` L84/L106；`may_remove` / `plan_scale_down` 无调用者；docstring L31-32「never calls Kubernetes」）；`src/platform/src/as_platform/__main__.py` L131-137、L178-182；`deploy/helm/templates/configmap.yaml` L82-83 |
| M5D-3 OTLP | `src/platform/src/as_platform/telemetry/__init__.py` L77-98、L141、L176-182；`__main__.py` L144-148、L206-208 |
| M5D-4 NetworkPolicy | `deploy/helm/templates/state-networkpolicy.yaml` L30-31（只有 Ingress）、L32-36（`part-of` 全放行） |
| M5D-5 resources / probe | `deploy/helm/templates/deployment.yaml` L128-131、L132-152（无 startupProbe）；`deploy/helm/values.yaml` L115 / L119 / L140；`deploy/helm/templates/config-service-deployment.yaml` L90-103（tcpSocket） |
| HPA 阈值已填 | `deploy/helm/values-onprem.example.yaml` L88-96（blame `0956266` 2026-10-13）；`deploy/helm/values.yaml` L273-282（保持 null，fail-closed）；`deploy/helm/templates/hpa.yaml` L31-37；证据 `docs/acceptance/artifacts/m5/2026-10-12/PASS-nf15-multi-replica-measurement-2026-10-12.txt`、`PASS-hpa-threshold-filled-2026-10-12.txt` |
| A3 Phase D | `testbed/contracts/sip-baseline/`（S1 14 个 txt / S2 4 / S3 4 / S4 12；S5、S6、S7a、S8、S10、S11 只有 README；S9 缺失） |
| PG15 根因 | `src/services/config-service/src/as_config_service/audit_store.py` L131；证据 `docs/acceptance/artifacts/m5/2026-10-12/FAIL-integration-pg15-2026-10-12.txt` |
| REQ-F-1 裁决 | `docs/acceptance/test-plan.md` REQ-F-1 小节 L56-74（未做 14 条比较前不得勾 checkbox） |
| 测试容器 | `docs/environments.md` §7（55432 canonical / 6379 redis / 55433 logical / 55434 pg15；`as-pg-test` 已移除） |

---

Written to disk: 2026-10-29. Status: planning document only; not signed, not scheduled, not committed.

---

## 10. 执行期更正记录（2026-10-30）

| # | 更正 | 证据 | 授权 |
|---|---|---|---|
| 1 | **§6 E14 的 S8 不再等待 M2 探针重抓，折回排序并排在最前**（新序：S8 → S5 → S7a → S6 → S10 → S9 → S11）。原文「baseline 缺 Route / Record-Route，需重抓后再排」与磁盘不符：S8 的 README 自述「与 S1 同一 capture」，且三条断言在 S1 baseline 中均有 `file:line` 支撑 | `testbed/contracts/sip-baseline/S1-basic-call/01-in-invite-trunk.txt:11`（Route）、`03-out-invite-core.txt:1`（发往 47288）与 Route 计数 0（已消耗）、`07-in-200-core.txt:9`（Record-Route，2026-10-12 补采） | 维护者 2026-10-30「E14 折回」 |
| 2 | E14「首个动作」相应改为 **S8 用例实现**；M2 探针重抓保留给 S5 / S6 / S7a / S9 / S10 / S11（S9 目录不存在） | 同上 | 同上 |
| 3 | E14 执行时将 S8 折回的同款判定扩展到 S5 / S6 / S7a / S9 —— 四个场景的 README 均自述「与 S1 同一 capture」（S9 证据同为 S1 capture 的 in-dialog BYE 段），基线证据在磁盘齐备，「M2 探针重抓」的前提（基线缺失）不成立，故按既有 capture 落合同用例，未重抓；S10 / S11 基线真缺失，改用产品 native 栈真实抓包补采（`capture_non2xx.py` / `capture_cancel_race.py`） | 四个场景 README：`testbed/contracts/sip-baseline/S5-b2bua-two-legs/README.md`、`S6-request-uri-rewrite/README.md`、`S7a-sdp-pass-through/README.md`、`S9-in-dialog-routing/README.md`；summary 登记行：[`2026-10-30-r2612-cont-execution-plan-summary.md`](2026-10-30-r2612-cont-execution-plan-summary.md) §4.2 | E14 执行批（依据 S8 折回先例外推，待维护者追认） |

> 原文（§6 E14 的排期行）**保留不动**，以本表追加更正 —— 该排期行原文标注「已裁决，不重排」，故以追加方式记录，不改写原文。
