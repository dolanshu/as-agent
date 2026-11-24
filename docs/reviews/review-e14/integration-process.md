# E14 集成/流程审查 — 文档总表同步正确性 & 未提交工作树批次范围切分

审查人：代码审查员（E14 review 切片）
审查时间：2026-11-01
审查范围：仅限集成/流程维度（文档总表同步 + 工作树批次切分），不含代码实现正确性

---

## 结论：有条件通过（Conditional LGTM）

E14 的**主体内容（基线补采 + 契约测试）在流程上是自洽的**：场景映射总表 S9/S10/S11 三行已正确更新为 ✅ E14，`testbed/contracts/sip-baseline/` 下的改动也确实落在对应场景目录内。

但存在 **2 个必须先处理的问题**，其余为需确认项：

1. **批次范围污染（须处理）**：`src/platform/src/as_platform/trace/sink.py` 与 `src/services/config-service/src/as_config_service/api.py` 两处改动不属于 E14，必须拆出单独提交。
2. **文档总表过时表述（须处理）**：`testbed/contracts/sip-baseline/README.md` 的"POC 基线覆盖度总结"表仍把 S9/S10/S11 列为 probe 阶段缺失项，与同一文件内已经更新的场景映射表直接矛盾。

另有 3 条例数/批次待确认项。是否需要维护者决策：**是**（见文末）。

---

## 一、核对项：文档总表同步正确性

### 1.1 S9/S10/S11 已更新为 ✅ E14 —— 通过

`testbed/contracts/sip-baseline/README.md` 第 21–23 行确已更新：

| 行号 | 内容（节录） |
|---|---|
| 21 | `\| S9 \| in-dialog 请求路由 \| POC chained topology 覆盖（RFC 3261 Route set 处理） \| ✅ E14 合同用例（S1 同 capture；Route set / re-INVITE / UPDATE 缺口见其 README） \|` |
| 22 | `\| S10 \| 非 2xx 分支（486 Busy Here / 480 Temporarily Unavailable / 408 Request Timeout） \| POC ReturnUas 只返回 200 OK，无 busy 分支 \| ✅ E14 产品栈补采（486/480 全序列；408 诚实缺口见其 README） \|` |
| 23 | `\| S11 \| CANCEL 与最终响应竞态 \| POC 无显式竞态测试 \| ✅ E14 产品栈补采（竞态两时序边界；cancel-after-200 行为偏差见其 README） \|` |

三行的"状态"列均已从"基线缺失/无此功能"改为 ✅ E14，且各自标注了诚实缺口并指向各自的场景 README，**同步方向正确**。第 32 行的补充说明也一致：

> `> 注（2026-11-01，E14）：S9 / S10 / S11 已于 E14（2026-11-01）以产品 native 栈真实抓包补采关闭（含诚实缺口），详见各场景 README。`

补充论据：总表 diff（`git diff --stat`）显示 `README.md | 8 +-`（8 行变更），与"3 行状态更新 + 1 行注释 + 上下文/其它小改"的量级相符，无异常大块改写。

### 1.2 "POC 基线覆盖度总结"表过时 —— 不通过（问题 #3）

同一份 README 第 27–30 行的**摘要表未同步**：

```
| ✅ 已抓取 | S1, S2, S3, S4（S5/S6/S7a/S8 在 S1 capture 中验证） |
| ❌ POC 无现成工具 | S7b, S9, S10, S11 → probe 阶段在 testbed/ 里写对拍脚本 |
```

第 30 行仍把 **S9、S10、S11 与 S7b 并列为"❌ POC 无现成工具 → probe 阶段"**。这与本文件第 21–23 行（✅ E14 已补采）以及第 32 行注释构成**同一文档内部的自相矛盾**：读者自上而下读会先看到"已关闭"，再在摘要里看到"仍待 probe"。

本次批改应只保留 **S7b** 一项：第 19 行 `| S7b | SDP 按契约改写 | POC 无此功能（sippy 端不做媒体锚定，ADR-0006） | ❌ 基线缺失 → probe 阶段补充 |` 是**唯一仍成立的 probe 阶段缺口**，与任务书描述一致。

---

## 二、核对项：未提交工作树的批次范围切分

### 2.1 工作树全貌（`git status --short` + `git diff --stat`）

已跟踪文件改动（`git diff --stat`）：**11 files changed, 154 insertions(+), 35 deletions(-)**

| 文件 | 行数变化 | 归属判断 |
|---|---|---|
| `docs/handoff/2026-10-29-r2612-cont-execution-plan.md` | 1 + | E14 状态同步（保留） |
| `docs/handoff/2026-10-30-r2612-cont-execution-plan-summary.md` | 22 + | E14 状态同步（保留） |
| `docs/handoff/2026-10-30-remaining-work-master-list.md` | 4 +- | E14 状态同步（保留） |
| `src/platform/src/as_platform/trace/sink.py` | 3 +- | **不属于 E14（见问题 #1）** |
| `src/services/config-service/src/as_config_service/api.py` | 1 + | **不属于 E14（见问题 #2）** |
| `testbed/contracts/sip-baseline/README.md` | 8 +- | E14（总表同步） |
| `testbed/contracts/sip-baseline/S10-non-2xx-branch/README.md` | 56 +- | E14 |
| `testbed/contracts/sip-baseline/S11-cancel-race/README.md` | 85 +- | E14 |
| `testbed/contracts/sip-baseline/S5-b2bua-two-legs/README.md` | 3 + | E14 |
| `testbed/contracts/sip-baseline/S6-request-uri-rewrite/README.md` | 3 + | E14 |
| `testbed/contracts/sip-baseline/S7a-sdp-pass-through/README.md` | 3 + | E14 |

未跟踪文件（新增）：契约测试 6 个（`src/platform/tests/` 下 `test_s5_*`、`test_s6_*`、`test_s7a_*`、`test_s9_*`、`test_s10_*`、`test_s11_*`）、S10/S11 capture 文件、两个补采脚本 `capture_cancel_race.py` / `capture_non2xx.py`、以及两个审查产物条目 `docs/handoff/2026-11-01-e14-review.md`、`docs/handoff/review-e14/`。

### 2.2 混入党外改动 —— 不通过（问题 #1、#2）

见下文问题清单，两处改动均属 E13 trace 工作痕迹，应与 E14 分离。

---

## 三、核对项：例数自洽性

以 `git status --short` 实际列出的新增 capture 文件逐条计数（不含目录名本身、不含 `.py` 脚本）：

| 场景 | 声称例数 | git 新增 capture 文件数（实测） | 是否一致 |
|---|---|---|---|
| S5 | 4 | 未被 git status 单独列出（无 S5 新增文件条目） | 无法从工作树核实（见问题 #6） |
| S6 | 4 | 同上 | 无法从工作树核实（见问题 #6） |
| S7a | 3 | 同上 | 无法从工作树核实（见问题 #6） |
| S9 | 4 | `?? testbed/contracts/sip-baseline/S9-in-dialog-routing/`（目录被折叠，未逐文件列出） | 无法核实（见问题 #6） |
| S10 | 16（15 + 1 skip） | **17**（408×3 + 480×7 + 486×7） | **不一致，差 1（问题 #4）** |
| S11 | 14 | **23**（cancel-after-200×11 + cancel-while-proceeding×12） | **不一致，差 9（问题 #5）** |

S10/S11 的实测文件清单（逐项来自 `git status --short`）：

- **S10（17 个）**：`408-01-in-trunk-invite`、`408-02-out-trunk-100`、`408-03-out-core-invite`、`480-01-in-trunk-invite`、`480-02-out-trunk-100`、`480-03-out-core-invite`、`480-04-in-core-480`、`480-05-out-core-ack`、`480-06-out-trunk-480`、`480-07-in-trunk-ack`、`486-01-in-trunk-invite`、`486-02-out-trunk-100`、`486-03-out-core-invite`、`486-04-in-core-486`、`486-05-out-core-ack`、`486-06-out-trunk-486`、`486-07-in-trunk-ack`（均 `.txt`）
- **S11（23 个）**：`cancel-after-200-01-in-trunk-invite` … `cancel-after-200-11-in-trunk-200`（11 个）、`cancel-while-proceeding-01-in-trunk-invite` … `cancel-while-proceeding-12-in-trunk-ack`（12 个）（均 `.txt`）

> 审查边界说明：本次审查仅被授权读取 `testbed/contracts/sip-baseline/README.md` 及上述两个源文件的 diff，**未读取 S10/S11 各自 README 的正文**。因此下方 #4/#5 只能判定"声称值与文件枚举值不吻合"，无法进一步判定是 README 漏记、多记，还是两者采用了不同的计数口径（例：多个 example 复用同一 capture）。需维护者二选一定夺。

---

## 四、问题清单（按优先级）

### 【P1-须处理】#1 `sink.py` 的 import 行重排不属于 E14，应脱离单独提交

证据（`git diff src/platform/src/as_platform/trace/sink.py`）：

```diff
-import psycopg
 import queue
 import threading
 import time
@@
 from typing import Protocol
 
+import psycopg
+
 from as_platform.telemetry.metrics import CallMetrics
```

判定：这是把 `psycopg` 从 stdlib import 块移到第三方/本地 import 块的纯排序调整（stdlib → third-party 分组，中间插空行），未改任何语义，且 **`psycopg`（ Postgres trace sink）对应 E13 trace 工作**，与"E14 SIP 行为基线补采"无任何依赖或主题关联。**结论：不应与 E14 一起提交，应拆入 E13 尾随清理提交（chore/format）**——若它本身是 E13 收尾时被格式化工具有意整理的，更不应借 E14 的提交入口混入入倉。

### 【P1-须处理】#2 `api.py` 新增注释行属于 E13 trace 主题，应脱离单独提交

证据（`git diff src/services/config-service/src/as_config_service/api.py`）：

```diff
+    # See ADR-0028.
     def require_trace_store() -> PostgresTraceStore:
         """The trace store is optional at construction; the query is not (lld §6.1)."""
```

判定：改动对象是 `require_trace_store()`，即 trace store 的可选依赖注入路径——**同属 E13 trace 工作**，注释引用 ADR-0028 也与 SIP 基线无关。**结论：不应与 E14 一起提交，应与 E13 trace 相关改动同批或单独成提交**，以便 bisect 时能独立回退。

### 【P1-须处理】#3 README 总表的"覆盖度总结"表仍把 S9/S10/S11 列为 probe 阶段（过时表述）

证据（README 第 29–30 行）：

```
| ✅ 已抓取 | S1, S2, S3, S4（S5/S6/S7a/S8 在 S1 capture 中验证） |
| ❌ POC 无现成工具 | S7b, S9, S10, S11 → probe 阶段在 testbed/ 里写对拍脚本 |
```

判定：E14 已把 S9/S10/S11 关闭并写入各场景 README（README 第 21–23、32 行均已更新），但这份摘要表**漏改**，导致同一文档 upper/lower 两段互相打架。按本次批改口径，**此处应只剩 S7b**（第 19 行仍为 `❌ 基线缺失 → probe 阶段补充`，是唯一真实的 probe 阶段缺口）。建议同步改写该行并保留指向 E14 的时间注。

### 【P2-待确认】#4 S10：声称 16 例（15 + 1 skip）vs 实测 17 个 capture 文件，差 1

证据：`git status --short` 在 `S10-non-2xx-branch/` 下逐条列出 **17** 个 `.txt`（清单见第三节），而声称口径为 **16**（15 通过 + 1 跳过）。
待决策：请确认是 README 少记了一个 capture，还是某个 capture 被两个 example 复用 / 或有意剔出WebKit序列之外的冗余文件。若确属漏记，需在合入前补齐，否则"16"的账面口径会在后续对拍时被误当作完整集合。

### 【P2-待确认】#5 S11：声称 14 例 vs 实测 23 个 capture 文件，差 9

证据：`git status --short` 在 `S11-cancel-race/` 下逐条列出 **23** 个 `.txt`（`cancel-after-200-*` 11 个 + `cancel-while-proceeding-*` 12 个），而声称口径为 **14**。
待决策：差距达 9 个，已超出"1 文件 ↔ 1 例"的合理偏差范围，很难用"漏记 1 个"解释。请确认：README 是否只按"时序边界"维度计数（例如以场景/时序为单位而非以消息文件为单位），还是确实存在多文件未被 README 收录。无论哪种，README 正文应明确写明计数口径，避免后续审计重复拉扯。

### 【P2-待确认】#6 未跟踪批次未按主题切分，且部分场景例数无法从工作树核实

证据：`git status --short` 同一批未跟踪项中混杂三类产物：

1. **产品资产**：`src/platform/tests/test_s5/s6/s7a/s9/s10/s11_*_contract.py`、`testbed/contracts/sip-baseline/S10|11/*.txt`、`testbed/contracts/sip-baseline/S9-in-dialog-routing/`、`capture_cancel_race.py`、`capture_non2xx.py`；
2. **审查产物**：`docs/handoff/2026-11-01-e14-review.md`、`docs/handoff/review-e14/`；
3. 其中 `S9-in-dialog-routing/` 以**目录**形式被折叠列出，因此 **S9 的 4 例**既无法从 `git status` 核实，也与 S5/S6/S7a（工作树中**没有任何**新增 capture 文件条目，只有各自 README 各 +3 行）一样，属于"声称有例数、但无法由工作树枚举侧证"的一组。

待决策：S5/S6/S7a 在本次工作树中仅表现为 README 各 +3 行、无新增 capture —— 请确认这三例是**沿用既有 S1 capture**（README 第 16–18 行原本即标为"✅ S1 同 capture"），本次 +3 行只是补链路说明，而非补采新包。若是，则 README 的 +3 行应明示这一点，否则读者会以为是新增了 4/4/3 个 capture 文件。

---

## 五、建议的提交切分

| 批次 | 内容 | 说明 |
|---|---|---|
| **A（先提，独立）** | `src/platform/src/as_platform/trace/sink.py`、`src/services/config-service/src/as_config_service/api.py` | 归属 E13 trace 主题的残余改动；单独成提交（chore/refactor），便于独立 revert/bisect（问题 #1、#2） |
| **B（E14 主体）** | `testbed/contracts/sip-baseline/**`（总表 + 各场景 README + 新增 capture + 两个补采脚本）、`src/platform/tests/test_s5|s6|s7a|s9|s10|s11_*_contract.py`、`docs/handoff/2026-10-2{9,30}-*.md` | 提交前须先落地问题 #3 的修正，并消解 #4/#5 的计数口径疑问（若属漏记则一并补齐） |
| **C（审查产物）** | `docs/handoff/2026-11-01-e14-review.md`、`docs/handoff/review-e14/` | 与产品资产分开记录；若仓库惯例是不入库过程性审查稿，则应在 `.gitignore` 或 handoff 约定中明确，而不是默认随 B 批次一起入仓 |

---

## 六、是否需要维护者决策：需要

需决策事项：

1. **确认 #1、#2 两处 herediff 从 E14 拆出**（审查结论为"应该单独提交"；是否反向并入 E13 补丁流由维护者定）。
2. **确认 #3 摘要表改写口径**：是否改为只保留 S7b，并加上 E14 时间注。
3. **二选一定夺 #4/#5**：以"capture 文件枚举"为准补 README，还是以"README 口径"为准并在 README 内显式写出计数定义。
4. **确认 #6**：`docs/handoff/review-e14/`、`2026-11-01-e14-review.md` 是否入库（批次 C），以及 S5/S6/S7a 的 +3 行是否应明示"沿用 S1 capture、非新增补采"。

其中第 1、2 项是 **合入前的阻断项**；第 3、4 项不阻断功能落地，但会持续污染后续审计口径，建议在 E14 关闭前至少在 README 内写明。

---

*本文件为 E14 集成/流程审查交付物；所有论断均基于 `git status --short`、`git diff --stat`、指定文件的 `git diff` 与 `testbed/contracts/sip-baseline/README.md` 的实读内容，未读取授权范围外的文件。*
