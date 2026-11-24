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

# R2612 已完成部分评审 · 整改验收（2026-10-31）

> **被验收对象**：[`2026-10-31-r2612-e9-e11-completed-review.md`](./2026-10-31-r2612-e9-e11-completed-review.md) 的 **N1–N3 / M-1 / O-1…O-6**，整改落在 4 个 commit —— `1fe81f2`（N1–N3 + M-1 + 记录本体）、`b7d1ec3`、`2cd3f87`（O-1 / O-2 / O-3 / O-4 / O-6）、`9dd23ec`（记录收尾）。`HEAD` = `9dd23ec`，分支 `R2612`。
> **方法**：逐条在磁盘上独立复核 —— `git show` 全量 diff、`make gate`、Python 脚本重算表格口径并做断言的双向判别力检验、`yaml.safe_load`、链接存在性脚本、`scripts/check_adr_annotations.py`。
> **不采信 commit message 自述**：下表"证据"列均为本次实测输出；凡与自述冲突者以实测为准。
> **未执行**：`chart-check` / `alert-check`（本机无 helm、无 promtool）、docker / kind。
> **git 写操作：无**（不 commit / 不 push / 不 tag / 不 branch）。本验收**不改任何产品文件**。
> **编号说明**：`V-*` 仅是本验收文件内部编号，不进入仓库级编号体系。

---

## 0. 需要维护者做的事（2 项，每条给建议值）

| # | 事项 | 建议值 |
|---|---|---|
| **V-1** | **口径未同步**：`docs/handoff/2026-10-30-remaining-work-master-list.md:32`（§0-6⑩ 行）仍写「**65 个变量**全部有表」，而根 `README.md` 经 N2/N3 后定稿为 **53 行 / 68 个变量名**。同一件事在唯一入口清单与权威表格上两个数字 | 该格改为「**53 行 / 68 个变量名**全部有表（口径见根 README 表格导语；旧口径 0/16 偏保守）」，**1 行**，其余不动 |
| **V-2** | **E12 review record 的本人签名仍空**（`2026-10-30-e12-b2-b3-review.md` §4）。这是唯一一个 commit 无法代劳的项，且它**锁着 E13**：不签则 E12 不关闭、E13 不解锁 | 签完即可解锁 E13；若暂不签，建议在 master-list §3「新」行把"待签"改为带日期的"暂缓，原因 ___"，避免它一直显示为可立即执行的动作 |

---

## 1. 逐条验收结论

| 发现 | 主题 | 状态 | 实测证据 |
|---|---|---|---|
| **N1** | `ASTelemetryDropped` 静默原因的因果链被同 commit 的 E10-3 推翻 | ✅ **已闭环** | 三处文本（`as-alerts.yaml` rule 注释 + 文件头、`e10-alert-rule-review.md` B4 行）均改为「sink 无条件创建；计数器只在真正丢弃时递增，NoOpExporter 持续排空 → 无丢弃 → 序列缺失」；**结论保留、理由替换**，与 `__main__.py:218` 的 `BoundedQueueSink(capacity=256)` 无条件创建一致 |
| **N2** | README 表漏 chart 拼写的两个 Sentinel 变量 | ✅ **已闭环** | 表内实测含 `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME`，`Set by` = chart、落点 `configmap.yaml:59-60`；**53 行 / 68 个变量名**，表格无畸形行（每行 ≥3 个 `\|`） |
| **N2 附带** | 同段 3 处失效行号 | ✅ **已闭环** | `redis_store.py` 285→**288**（`AS_REDIS_URL`/`REDIS_URL`）、288→**292**（`AS_REDIS_SENTINEL_HOSTS`）、289→**296**（`AS_REDIS_SENTINEL_MASTER`）与磁盘逐一相符；`__main__.py:139` 实测准确，未被动 |
| **N3** | 变量计数口径 65 / 66 / 68 | ✅ **已闭环** | 导语「Counting rule」段在盘中，写明 53 行 / 68 名及 65→66→68 的来源，表格实测与之相符（残留见 V-1） |
| **M-1 / O-5** | egress 假设 DNS 在 `kube-system` | ✅ **已闭环** | `state-networkpolicy.yaml` 在「not added, and why」之后追加 precondition 注释；`install-guide.md` 前置表新增**第 7 行**，两条链接均存在、**策略本身未动**（diff 仅注释/表格） |
| **O-1** | telemetry 模块头称默认 sink 是 `NoOpSink` | ✅ **已闭环** | `telemetry/__init__.py:18-27` 改为同时说明两者：E10-3 后进程无条件创建 `BoundedQueueSink`、no-op 的是 **exporter**（`NoOpExporter`）、`default_sink()` 退为测试/未配置路径；与代码一致 |
| **O-2** | 「PG15 clean」过度概括 | ✅ **已闭环** | master-list §1 E11 格首现「⚠️ **PG15 非全绿**」并给出实测形状 `1 failed, 62 passed, 100 errors`（PG 15.18）、PG12.22 `160 passed / 0 failed`；与 E11 记录 §2 一致 |
| **O-3** | S8 契约缺第 4 条断言 | ✅ **已闭环（非空断言）** | 新增 `test_the_as_needs_no_record_route_on_its_uac_leg`：基准 `03-out-invite-core` 有 1 条 Via、0 条 Record-Route → 通过；**注入 Record-Route 后失败**、**移除 Via 后失败**（本次实测两向均判红），故断言有判别力 |
| **O-4** | `_SCENARIO` 死代码 | ✅ **已闭环** | 常量已删；docstring 同步改为「all four of S8's key assertions」 |
| **O-6** | config-service resources 占位值与 AS 逐字相同 | ✅ **已闭环（按裁决不动数值）** | `values.yaml` 追加 4 行说明「字符级相同是因为从 AS 块复制占位，不是因为两者测出同值」，**渲染值未变**（实测 `requests 200m/256Mi`、`limits 1/512Mi`，与 AS 一致） |

---

## 2. 回归证据（本次实测）

| 项 | 结果 |
|---|---|
| 门禁 | `make gate` → **1198 passed, 249 deselected**，exit 0（与 `2cd3f87` 自述一致） |
| S8 新断言判别力 | 注入 `Record-Route` → 断言失败；移除 `Via` → 断言失败；基准 → 通过（**两向均红**，非空断言） |
| 告警文件 | `yaml.safe_load(deploy/alerts/as-alerts.yaml)` → 3 组、**10 条规则**（与 e10 记录 §4.1「仍应为 10 rules」的预期一致） |
| chart 值 | `yaml.safe_load(values.yaml)` → config-service 与 AS 的 `resources` 均 `200m/256Mi` / `1/512Mi`，**数值未变** |
| 表格口径 | 脚本重算根 README 环境变量段：**53 行 / 68 个不同变量名**，含两个 chart 别名；无畸形行 |
| 断链 | `install-guide.md`、本验收引用的 review 记录、`docs/reviews/README.md` 的相对链接**零断链** |
| ADR 批注门禁 | `python3 scripts/check_adr_annotations.py` → `check_adr_annotations: clean`，**exit 0** |
| 越界检查 | 4 个 commit 触碰 6 个文件，逐一比对全部落在 N1–N3 / M-1 / O-1…O-6 范围内，**无夹带**；未触碰 `__main__.py`、`redis_store.py`、`api.py`、`audit_store.py` |

---

## 3. 结论

**验收通过（accept）** —— 评审记录的 **9 项发现全部落地**（N1–N3、M-1 即 O-5、O-1…O-4、O-6），且**均为注释 / 文档 / 测试级，无产品行为改动**：产品侧只新增了 1 条断言，其余是措辞、行号、口径与前置假设的补齐。

- 实测与两个 commit 的自述一致：门禁 1198 passed、S8 断言两向判红、告警仍 10 条、resources 渲染值未变。
- 残留 2 项（V-1 口径 1 行、V-2 签名）**均不阻塞 push**；V-2 是唯一 commit 无法代劳的项，且其状态直接决定 E13 能否开工。
- 本验收的"绿"限于 §2 实测项：`chart-check` / `alert-check` / docker / kind 未跑。

## 4. 签署

| Role | Name | Date | Signature |
|---|---|---|---|
| Reviewer（AI agent，代） | AI agent | 2026-10-31 | 见上文 |
| **Maintainer（本人签署）** | | | **待维护者填写** |

## 5. Adjudication

| ID | 来源 | 问题摘要 | 裁决 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|
| N1 / N2 / N3 | `1fe81f2` | 告警注释因果链、漏两变量、计数口径 | 按建议值整改 | **已闭环** | `git show` + 脚本重算 + `grep` | N2 附带订正 3 处行号，已单列 |
| M-1（O-5） | `1fe81f2` | egress 的 DNS 命名空间假设未写明 | 按建议值：两处散文，不动策略 | **已闭环** | 读模板 diff + `install-guide.md` 第 7 行 | 客户环境可能踩到，已前置化 |
| O-1 / O-2 / O-4 / O-6 | `2cd3f87` | 文档措辞与死代码 | 维护者裁决：记录级整改，不改行为 | **已闭环** | `git show` + `yaml.safe_load` | O-6 数值按裁决**故意不动** |
| O-3 | `2cd3f87` | S8 缺第 4 条断言 | 补 1 条断言 | **已闭环** | 双向判别力脚本 | 非空断言已实测 |
| **V-1** | 本验收发现 | master-list 仍写 65，与 README 定稿 68 不一致 | 需修（1 行） | 待处理 | `grep -n "65 个变量"` | 不阻塞 push |
| **V-2** | 本验收发现 | E12 review record 本人签名仍空，锁着 E13 | 需维护者签 | 待处理 | 读该记录 §4 | commit 无法代劳 |

---

Written to disk: 2026-10-31. Status: review verification; not signed, not committed.

---

> **V-2 follow-up (2026-10-31)**: per the maintainer's explicit authorisation in chat on 2026-10-31, the E12 review record signature was **proxy-signed by the AI agent** (not a handwritten signature). E12 is therefore closed and E13 unblocked; the three sync points in `master-list` (§1 E12 row → ✅, §2 `E13 ← E12` → "satisfied 2026-10-31", §3 signing row → ✅) were updated correspondingly. The V-2 row in §0 / §5 above is retained verbatim for traceability.
>
> **V-1 follow-up (2026-10-31)**: re-checked on disk after the maintainer's intervening commits — `master-list:32` (§0-6⑩ row) now already reads "53 行 / 68 个变量名", matching the README preamble. The 65-vs-68 mismatch described in V-1 **no longer exists on disk**; no further change is required for V-1. Both review findings are now closed.
