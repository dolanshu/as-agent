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

# E12 草稿：B2 / B3 需求 + ADR 骨架（2026-10-30）

> **性质**：**草稿**，不是已通过的需求。未放进 `docs/requirements/`、**未占用** ADR 编号。原因：`AGENT.md` §3 要求 requirement → ADR → review record 三件齐全才有结论，而 §4.3 的四个启动条件尚缺 ②（RPO / RTO 值）。待四个条件齐备，本文内容再提升为正式 requirement 与 **ADR-0028**（现有编号 0009–0027，下一个为 0028）。
> **你要做的只有一件事**：填本文 §2.2 表格里的**两个数**（RPO / RTO）。其余字段已按磁盘裁决值预填。
> **上游**：[`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §6 E12；[`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3-1 / §4-2 / §7-4；[`2026-10-12-b2-b3-deferred-items.md`](2026-10-12-b2-b3-deferred-items.md) §4。

---

## 1. 启动条件逐条核对（§4.3）

| # | 条件 | 状态 | 依据 |
|---|---|---|---|
| ① | 维护者授权起草 | ⬜ 待确认（按你的「继续」先行起草） | `2026-10-29-r2612-cont-execution-plan.md` §0-8 |
| ② | **B3 RPO / RTO 有值** | ⬜ **唯一硬阻塞项**，见 §2.2 | `next-release-v1.1-plan.md` L114、L194、§7-4 |
| ③ | B2 的 PG 部署形态与 ADR-0026 的关系 | ✅ 我的裁决：**新 ADR（0028）**，不动 ADR-0026。理由见 §3.1 | 磁盘：`next-release-v1.1-plan.md` L98（D5 = 集群内 PG，属 ADR-0026 的 bundled state）；ADR-0026 是「bundled 状态存储」提案，**不含**追踪表结构 / 保留 / 清理语义 |
| ④ | B2 / B3 合并还是分开 | ✅ 我的裁决：**分开**。理由见下方 | `next-release-v1.1-plan.md` §3-1、§4-2 |

**④ 分开做的理由**：两者卡点不同 —— B3 卡在 RPO / RTO（§7-4 外部承诺值，必须你给），B2 卡在实现未落地。合并会把 B2 一并拖在 §0-7 之后；而 `next-release-v1.1-plan.md` L98 / L99 本来就是**两行分开登记**，本文与之对齐。

**提议的 REQ 编号**（待 review 时确认，避免与既有冲突）：现有家族最大号为 `REQ-F-16` / `REQ-NF-16` / `REQ-G-4` / `REQ-S-4`，故提议 **B2 = `REQ-NF-17`**、**B3 = `REQ-NF-18`**。

---

## 2. B3：Redis HA 与容灾（**卡在这一步**）

### 2.1 已裁决值（磁盘事实，不用你再定）

| 项 | 值 | 来源 |
|---|---|---|
| O5 DR 形态 | **站点内 N+1 + 异地 1+1 温备**；**不承诺**机架 / AZ 级容错 | `next-release-v1.1-plan.md` L99；G7 行 |
| D3 Redis 拓扑 | **主备 + Sentinel**（ADR-0008），**不采用** Redis Cluster | 同上 |
| 现状 | Sentinel **实现未落地**；ADR-0008 是否覆盖具体拓扑（Sentinel 数量、quorum、与 K8s 调度的关系）待确认 | 同上 |

### 2.2 待你填的字段（**只填两个数**）

| 字段 | 值 | 含义 |
|---|---|---|
| **RPO** | ‹**待维护者填**› | 恢复点目标：故障切换后**允许丢失**多长时间的数据 |
| **RTO** | ‹**待维护者填**› | 恢复时间目标：从故障到服务**恢复可用**允许多长时间 |

**为什么只能你给**（照抄 §7-4 措辞）：RPO / RTO 是**对外可用性承诺**，属「agent 不得裁决也不得代签」的一类（`next-release-v1.1-plan.md` §7）。我这里没有任何实测 failover 数据可据以推导 —— 现存的只是 kind 集群内的工程切片（`install-guide.md` §10 D 列、`airgap-package.md` §7 caution 8 都写明：chart 仍渲染单副本、**无 failover 实测行为证据**）。没有值，需求就无处写验收准则，这正是 §4.3 条件 ② 的原话。

**建议写法（沿用 O1 的「两值分离」先例）**：

- **内部工程目标值** —— 等 Sentinel 落地后由双站点实测得出，记入 acceptance 层，**不外发**；
- **外部承诺值** —— 你填，**唯一可写进外部材料的那一行**。

与 O1 的处理同构：O1 内部工程目标值（loopback CPS 1280）已落地，外部承诺值仍留空（`report.md` §0.11 边界 4）。

### 2.3 验收准则（草稿；RPO / RTO 到位即生效）

1. 按 D3 拓扑部署后，主备切换能自动完成（Sentinel 判定 + 客户端重连）。
2. 切换后数据丢失窗口 **≤ RPO**（代入你在 §2.2 填的值）。
3. 切换后服务恢复时间 **≤ RTO**（代入你在 §2.2 填的值）。
4. 切换演练**有实测证据**（落 `docs/acceptance/artifacts/`，含时间线与 bis 值），**不得**以 kind 单副本推算。
5. Redis Cluster **不引入**（D3 已裁决）。
6. Sentinel 的**具体拓扑参数**（数量、quorum、与 K8s 调度的关系）在 ADR 中写死 —— 这是 ADR-0008 当前的待确认项。

---

## 3. B2：呼叫追踪保留与存储

### 3.1 与 ADR-0026 的关系（我的裁决：新 ADR，不改 ADR-0026）

ADR-0026 是「**集群内 bundled 状态存储**」提案，提供的是**部署基底**；B2 要裁决的是**追踪**用途的表结构、保留期与清理触发点 —— 后者 ADR-0026 完全没写。故：

- ADR-0026 **不修订**（它是基底，且已被 D5 引用）；
- 新增 **ADR-0028** 承载「呼叫追踪存储与保留」的设计裁决。

### 3.2 已裁决值（磁盘事实）

| 项 | 值 | 来源 |
|---|---|---|
| O4 保留期 | **默认 10 天、部署可配置**；**禁止**描述为「系统已按 10 天清理」（实现未落地） | `next-release-v1.1-plan.md` L98；G6 行 |
| D5 存储选型 | **集群内 PostgreSQL**（ADR-0026 的 bundled state）；Redis 继续做**运行时 checkpoint** | 同上 |
| 现状 | 追踪的**存储 / 查询 / 删除**实现均未落地；**清理触发点与计时起点**未定义（`plan.md` §5.1 O4 明确要求在 LLD 中定义） | 同上；`2026-10-29-r2612-cont-execution-plan.md` §6 E13 |

### 3.3 验收准则（草稿；不依赖 RPO / RTO，可先行）

1. 一条通话（Call-ID）的全量信令消息可在保留期内被检索出来。
2. 保留期默认 **10 天**且**部署可配置**；配置项的含义与边界写进 LLD / 产品文档。
3. **清理触发点与计时起点**在 LLD 中明确定义（`plan.md` §5.1 O4 的硬要求）。计时起点必须唯一 —— **建议取「通话结束时间」而非「写入时间」**，否则回填数据会被过早清理。（建议值，待 ADR-0028 确认；不必等 RPO / RTO）
4. 超期数据被清理，且清理动作**可审计**（与 PDPO、`security-privacy.md` §4.1 一致）。
5. Redis 侧 checkpoint 的生命周期与 PG 侧追踪记录**区分开**（前者运行态，后者留存 payload）。
6. toggle 必须按 ADR-0020 裁决三件套：默认态、金丝雀、移除条件。

---

## 4. ADR-0028 骨架（转正时使用）

正式文件名：`0028-call-trace-storage-and-retention.md`（`Status: Draft`，待 review record 落地才转 Accepted）。

| 段 | 内容 |
|---|---|
| Context | 呼叫追踪需要留存载体；O4 / D5 已裁决（10 天可配置 / 集群内 PG），但**存储形态、清理触发点、查询入口与鉴权**从未裁决 → E13（F-13）无法开工 |
| Decision（草稿） | ① 存储在 ADR-0026 的集群内 PG，**不新增**外部依赖；② 默认 10 天、部署可配置；③ 清理为定时任务，计时起点 = 通话结束时间（待确认）；④ 查询入口需鉴权 + 审计（`AGENT.md` §13）；⑤ toggle 按 ADR-0020 三件套裁决 |
| Consequences | 需新增 PG schema 与迁移；需备份策略覆盖（chart **目前无 backup Job**，`security-privacy.md` §4.1 已如实记录）；PDPO 影响需同步 `security-privacy.md` |
| Non-goals | **不**在本 ADR 处理 RPO / RTO（那是 B3 / ADR-0008 线） |
| Review | 独立 review record 落 `docs/reviews/`（`AGENT.md` §3） |

---

## 5. 这件事为什么卡住 E13（以及为什么建议分开做）

[`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §6 **E13**（F-13 / NF-7 Call-ID 追踪）的硬依赖是 **E12 完成**（requirement / ADR 先行），其**存储**与**保留期**正是本文件的 B2 部分；E13 的 toggle 与 TDD 契约也要等 ADR-0028 的默认态裁决。所以本文转正之后 E13 才能开工 —— 而本文只差你两个数。

---

Written to disk: 2026-10-30. Status: draft, not a requirement, not an ADR, not signed, not committed.

---

## 6. 维护者已定值（2026-10-30）：RPO / RTO

| 字段 | 值 |
|---|---|
| RPO（站内 failover） | **≤ 5 s** |
| RTO（站内 failover） | **≤ 30 s** |
| RTO（异地站点切换） | **分钟级**（按分钟档，不写死秒数） |
| 容错边界 | **明确不承诺 AZ / 机架级容错**（与 O5 已裁决值一致） |
| 对外承诺 | **可以对外承诺，但以测试验证通过为前提** |

**登记方式**（沿用 O1 的两值分离）：

- **内部工程目标值** = 上表数值，**立即生效**，作为需求验收准则的取值；
- **外部承诺值** = 上表数值 + 「**待 Sentinel failover 实测验证通过后生效**」—— 验证通过前**不得**写进任何外部 / 客户材料。

由此 §2.3 的验收准则 2 / 3 直接代入：站内切换数据丢失窗口 ≤ 5 s、恢复时间 ≤ 30 s；异地切换恢复时间按分钟档，且明确不承诺 AZ / 机架级容错。而 §2.3 的验收准则 4（切换演练**必须有实测证据**）正是「外部承诺生效」的前置条件 —— 这两条正好咬合。

→ **§4.3 启动条件 ② 解除**。B3 尚缺的只剩 review record（属 ADR-0008 线）。

**仍待确认（与 RPO / RTO 无关）**：ADR-0008 是否覆盖 Sentinel 的具体拓扑（数量 / quorum / 与 K8s 调度的关系）—— 需在 ADR 中单独写死。
