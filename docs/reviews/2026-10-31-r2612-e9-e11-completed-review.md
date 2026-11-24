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

# R2612 已完成部分评审：E9 / E10 / E11 / §0-6⑩ / E12 / E14-S8（2026-10-31）

> **被评审对象**：单个 commit `f4d0d48`「feat: R2612 E9-E11 completed portion + E12 drafts + S8 contract」（38 文件，+2285 / −34），分支 `R2612`。
> **方法**：逐项在磁盘上独立复核 —— `git show` 全量 diff、`uv run pytest`、`grep` 交叉核对 chart 与代码、baseline 报文逐行比对、Python 脚本统计表格口径。
> **不采信 commit message 自述**：下表"证据"列均为本次实测输出，凡与自述冲突者一律以实测为准并在 §1 记录。
> **未执行**：`make gate` 全量 / docker / kind / `make alert-check`（本机无 `promtool`）。
> **编号说明**：`N1`–`N3` 是本文件的内部编号（沿用本轮评审对话中的叫法），**不是**仓库级编号体系；本文件不新增 G / P / X / S 之类的仓库级编号。
> **Reviewer**：AI agent，代维护者。**需维护者会签** —— 本记录不替代会签、不闭环任何里程碑。
> **git 写操作**：本次评审的裁决项已按建议值落到工作区（未 commit、未 push、未 tag、未 branch）。

---

## 0. 需要维护者做的事（2 项，每条给建议值）

| # | 事项 | 建议值 |
|---|---|---|
| **M-1** | 观察项 **O-5**：`state-networkpolicy.yaml` 的 egress 只放行 `kube-system:53`。若目标集群 DNS 不在 `kube-system`（OpenShift 的 `openshift-dns`、自管 DNS namespace、托管集群改过 CoreDNS 部署位置），安装后 bundled PG / Redis 的名字解析立即失败——这个失败模式比模板注释里记的两条（OTLP、同命名空间客户端角色）更可能在客户环境踩到 | 在 `state-networkpolicy.yaml` 注释与 `docs/delivery/install-guide.md` 各加一句前置假设：「bundled 状态组件的 DNS 必须位于 `kube-system`；若不是，需把该 namespace 加入 egress 白名单」。**约 2 行**，不改策略本身 |
| **M-2** | 本轮 N1–N3 的改动仍**未提交**（4 个文件）。另：E12 review record 的**本人签名**仍未签，签完 E12 关闭、E13 解锁 | 与 M-1 同批提交；签名按你的节奏（它不在本评审范围内，此处只提示依赖） |

---

## 1. 裁决项（N1–N3，已按建议值执行）

| # | 问题摘要 | 裁决 | 已执行的修改 |
|---|---|---|---|
| **N1** | **同一 commit 内自相矛盾**：`as-alerts.yaml` 新加的 `ASTelemetryDropped` 注释称「main() only creates [BoundedQueueSink] when `OTEL_EXPORTER_OTLP_ENDPOINT` is set」，但同一 commit 的 `__main__.py` 改成**无条件**创建；`e10-alert-rule-review.md` B4 行按改前行为与改前行号（`__main__.py:144-149`、`:206-209`）描述同一件事。**结论仍对**（默认部署该序列缺失），但**因果链已被自己的代码推翻** | 按建议值改注释：保留结论、换掉理由 | `deploy/alerts/as-alerts.yaml`（rule 注释 + 文件头各一处）、`docs/handoff/2026-10-30-e10-alert-rule-review.md` B4 行 |
| **N2** | **README 环境变量表漏 2 个变量**：本 commit 让 `state/redis_store.py` 开始读 `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME`（chart 在 `configmap.yaml:59-60` 渲染），表格 B 段却没有这两行，只在 ⚠️ 散文里提过——与表格自称「single authority = `src/` 读点」不符 | 按建议值补行，`Set by` = **chart** | `README.md` B 段新增 1 行（两个变量并列） |
| **N3** | **变量计数口径 65 vs 66**：按表格 *Variable* 列去重实测为 **66**（`AS_CONFIG_SCHEMA` 重复出现已去重），声明为 65，差 1 | 按建议值：不改数字，写明口径 | `README.md` 表格导语新增「Counting rule」段 |

### N2 的附带订正（执行时发现，一并改，不隐藏）

补行时顺带核对了 B 段的行号引用，发现**三行全部失效**——本 commit 在同一函数里插入别名代码，把后续行号整体推后：

| 变量 | 表内旧引用 | 实测 |
|---|---|---|
| `AS_REDIS_URL` / `REDIS_URL` | `state/redis_store.py:285` | **288** |
| `AS_REDIS_SENTINEL_HOSTS` | `state/redis_store.py:288` | **292** |
| `AS_REDIS_SENTINEL_MASTER` | `state/redis_store.py:289` | **296** |

已按实测订正。同一行的 `__main__.py:139`（`REDIS_URL` 的 `as_state_store_available` 门控）实测**准确**，未动。

### N3 的定稿数字

补入两个 chart 别名后重算：表格为 **53 行 / 68 个不同变量名**。导语写明 65 → 66 → 68 的来源（65 排除了 `TMPDIR`；66 是首版实测；68 是补入 Sentinel chart 拼写后），使三个数字可核对而非重新争论。

---

## 2. 观察项（未裁决，仅登记）

| # | 观察 | 为什么提出 |
|---|---|---|
| **O-1** | `src/platform/src/as_platform/telemetry/__init__.py:20` 模块头仍写「The default sink is `NoOpSink`」；E10-3 后 `default_sink()` 只剩测试在用（`test_telemetry.py:97-101`），生产默认路径是无条件 `BoundedQueueSink` + `NoOpExporter` | 与 N1 同源的"文档落后于代码"，但落在模块 docstring 而非告警注释；改它属于 E10-3 的收尾，不是新缺陷 |
| **O-2** | commit message 写「**PG15 clean**」过度概括：E11 记录 §2 实测 PG15 是 `1 failed, 62 passed, 100 errors`（第二条不兼容），只是 `AmbiguousFunction` 消失。master-list §1 的 E11 格表述是准确的 | 已提交的 message 改不了；建议在 master-list E11 格补「**PG15 非全绿**」五字，避免下次读 message 的人以为 PG15 已通过 |
| **O-3** | `test_s8_route_record_route_contract.py` 未覆盖 S8 README 的第 4 条关键断言（「AS 作为 UAC 发 INVITE 时在 Via 携带自己地址，**不需要** Record-Route」）；测试的第 4 条断言是下游 200 OK 带 Record-Route（2026-10-12 补采，测试已如实标注） | 契约测试应覆盖 README 列的全套断言；补 1 行（断言 `03-out-invite-core` 无 Record-Route）即可 |
| **O-4** | 同一测试文件里 `_SCENARIO = "S8-route-record-route"` 定义了但**未使用** | 死代码 1 行；要么删，要么用它做 skip 提示 |
| **O-5** | NetworkPolicy egress 假设 DNS 在 `kube-system` | 见 §0 **M-1** |
| **O-6** | `values.yaml` 里 config-service 的 `resources` 注释自称「NO per-component measurement exists … a placeholder」，却填了与 AS **完全相同**的 `200m / 256Mi / 1 / 512Mi` | 形状相同容易被后续读成"测量值"；建议改成明显不同的占位值或在注释里点破"与 AS 形状相同纯属占位" |

---

## 3. 复核证据（本次实测）

| 项 | 实测结果 |
|---|---|
| 新增/修改的测试 | `uv run pytest -q` 四个文件（`test_downscale_guard_on_off.py`、`test_redis_sentinel_store.py`、`test_s8_route_record_route_contract.py`、`src/services/config-service/tests/test_api.py`）→ **103 passed** |
| Sentinel 别名对得上 | chart 渲染 `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME`（`configmap.yaml:59-60`）与代码新增别名（`redis_store.py:293,297`）**逐字一致**；`AS_*` 优先的覆盖测试已覆盖 |
| S8 四条断言的证据 | `01-in-invite-trunk.txt:11` = `Route: <sip:127.0.0.1:47288;lr>` ✅；`03-out-invite-core.txt:1` 请求行含 `127.0.0.1:47288` ✅；`03` 全文零 `Route:` ✅；`07-in-200-core.txt` 首行 `SIP/2.0 200` 且 `:9` = `Record-Route:` ✅ |
| PromQL 修复（`bool`） | `== bool` 使比较返回 1/0，外层 `== 1` 才可能成立 ✅；且 `as_active_calls` 与 `as_downscale_removable` 都带 `pod` + `use_case`（`metrics.py:190-210`，`_LABEL_POD` / `_LABEL_USE_CASE`），故 `and on (pod, use_case)` **能匹配**——不是第二层永不触发 |
| `ASActiveCallsSurge` 前置条件 | `and` 优先级低于比较，等价 `(A > 1.3*B) and (B > 0)` ✅；两侧标签均为 `use_case`，默认匹配成立 |
| README 行号抽查 | `__main__.py` 213（`AS_USE_CASE`）/ 226（`OTEL_…ENDPOINT`）/ 240（`AS_HEALTH_PORT`）/ 107（`AS_M5_PROBE_SIP_STATUS`）与改动后文件**逐一相符**；B 段三行不符，已订正（见 §1） |
| E9 批注 | 抽查 `version-lifecycle.md`：保留原表行 + 追加「Note (added 2026-10-30)」批注，未改写原文 ✅ |
| 登记完整性 | `docs/next-release-v1.1-plan.md` §4-4 的 M5D-1 行已重指向 `handoff/2026-10-30-e10-alert-rule-review.md`，旧「6 条死规则 / 4 个不存在指标」描述标注作废 ✅ |
| E12 | REQ-NF-17 / REQ-NF-18 / ADR-0028 / review record 四件齐全；review record §4 明确「Maintainer (own signature) — to be filled in」，不替代会签 ✅ |

---

## 4. 结论

**accept（已完成部分按实测成立）**，裁决项 N1–N3 已按建议值落地，观察项 O-1…O-6 均为文档/注释级或 1 行级，**不阻塞 push**。

- 本 commit 的技术内容经实测站得住：测试全绿、别名对得上、S8 证据属实、PromQL 修复正确、E9 批注守纪律。
- 唯一实质问题是 **N1**：一处注释被同一 commit 内的代码推翻。它没有让任何规则变错（结论巧合仍对），但会误导下一次按此推理的人——已修。
- **未执行** `make gate` 全量、docker/kind、promtool，本评审的"绿"限于 §3 实测项。

## 5. 签署

| Role | Name | Date | Signature |
|---|---|---|---|
| Reviewer（AI agent，代） | AI agent | 2026-10-31 | 见上文 |
| **Maintainer（本人签署）** | | | **待维护者填写** |

## 6. Adjudication

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| **N1** | `f4d0d48`（`as-alerts.yaml` 注释 vs `__main__.py`） | `ASTelemetryDropped` 静默原因的因果链被同 commit 的 E10-3 推翻（sink 不再只在 OTLP 已配置时创建） | 按建议值：保留结论、换掉理由 | 告警 rule 注释 + 文件头 + e10 记录 B4 行，共 3 处 | **已执行** | 重读三处文本；`grep BoundedQueueSink src/platform/src/as_platform/__main__.py` | 结论「默认部署序列缺失」不变，变的是为什么 |
| **N2** | `f4d0d48`（README 表 vs `redis_store.py`） | 表格自称覆盖 `src/` 全部读点，却漏了本 commit 新增的 `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME` | 按建议值：补行，`Set by` = chart | B 段新增 1 行；顺带订正同段 3 处失效行号 | **已执行** | Python 脚本重算表格：53 行 / 68 名 | 附带订正已在 §1 单独列出，未混入裁决项 |
| **N3** | `f4d0d48`（README 表 vs 自述 65） | 变量数 65 vs 实测 66（补行后 68），口径未写明 | 按建议值：不改数字，写明口径 | 导语新增「Counting rule」段，交代 65 → 66 → 68 | **已执行** | 脚本统计 *Variable* 列去重 | 三个数字同源，可核对 |
| **O-1** | `telemetry/__init__.py:20` | 模块头仍称默认 sink 是 `NoOpSink` | 不裁决，登记 | 随 E10-3 收尾一起改 | 待处理 | `grep -n "default sink" src/platform/src/as_platform/telemetry/__init__.py` | 与 N1 同源，非新缺陷 |
| **O-2** | `f4d0d48` commit message | 「PG15 clean」与 E11 记录中 PG15 `1 failed / 100 errors` 冲突 | 不裁决，登记 | master-list E11 格补「PG15 非全绿」 | 待处理 | 读 `docs/handoff/2026-10-30-e11-pg15-cast.md` §2 | message 本身无法改 |
| **O-3** | `test_s8_...py` vs S8 README | 契约测试未覆盖 README 第 4 条断言（出腿不带 Record-Route） | 不裁决，登记 | 补 1 条断言 | 待处理 | `pytest` | 1 行 |
| **O-4** | `test_s8_...py` | `_SCENARIO` 常量未使用 | 不裁决，登记 | 删或用 | 待处理 | `grep _SCENARIO` | 死代码 |
| **O-5** | `state-networkpolicy.yaml` | egress 假设 DNS 在 `kube-system` | 不裁决，**转 §0 M-1** | 模板注释 + 安装指南各 1 句 | 待处理 | 目标集群 `kubectl get ns kube-system` | 客户环境可能踩到 |
| **O-6** | `values.yaml`（config-service `resources`） | 注释称"未测量占位"，数值却与 AS 测量值完全相同 | 不裁决，登记 | 换占位值或点破 | 待处理 | 读 `values.yaml` 该段 | 防后续误读为测量值 |

---

Written to disk: 2026-10-31. Status: review record; not signed, not committed.

> **Note (added 2026-10-31)**: the record above is kept as written — including the
> header line saying nothing had been committed. Everything the record left undone
> in the worktree landed afterwards in **`1fe81f2`** (`docs: apply the 2026-10-31
> review rulings (N1-N3) and M-1, plus the record`): N1 / N2 / N3 as adjudicated,
> and **M-1 (O-5)** as two pieces of prose — a precondition note in
> `state-networkpolicy.yaml` and row 7 of the prerequisites table in
> `install-guide.md`; the egress policy itself was **not** touched, so nothing
> about O-5 changed behaviourally. Still open by this record's own choice, for the
> maintainer to rule on: **O-1 / O-2 / O-3 / O-4 / O-6**. The maintainer signature
> row in §5 remains empty, so nothing here is closable yet.
>
> **Second note (added 2026-10-31, after the maintainer accepted the suggested
> values)**: the five observations left open above landed in **`2cd3f87`**
> (`chore: close the five registered observations of the 2026-10-31 review`), all
> of them records or tests with **no behaviour change**: O-1 the telemetry module
> docstring, O-2 「PG15 非全绿」plus the measured shape in the master list's E11
> row, O-3 the missing S8 assertion (AS-as-UAC needs no Record-Route), O-4 the
> unused `_SCENARIO`, O-6 the config-service resources placeholder — whose
> **numbers were deliberately left alone**, only told why they match the AS
> figures. Every finding in this record now has a commit: N1–N3 in `1fe81f2`,
> O-5 as M-1 in `1fe81f2`, O-1…O-4 / O-6 in `2cd3f87`. The one thing §6 cannot
> close is still open: **the maintainer signature in §5** — without it E12 does
> not close and E13 stays locked. Nothing has been pushed.
