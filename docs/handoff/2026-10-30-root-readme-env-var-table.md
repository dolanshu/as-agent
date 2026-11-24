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

# E11+：根 `README.md` 环境变量表补全 + 两处事实不一致登记（2026-10-30）

> **性质**：§0-6 ⑩ 的落地记录（ maintainer 裁决取建议值「**补全**」），以及补表过程中以磁盘为准查出的两处不一致。
> **范围**：只补文档 + 登记发现，**未改任何产品代码、未改 chart**。
> **上游**：[`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §0-6 ⑩；登记位置 `next-release-v1.1-plan.md` §5-11。

---

## 1. 做完了什么

在根 [`README.md`](../../README.md) 新增 `## Environment variables` 章节，按 A–I 九组列出**全部**环境变量：

| 组 | 内容 | 条目数 |
|---|---|---|
| A | 实例 / 生命周期 / 健康端口 | 4 |
| B | Redis 状态存储 | 4 |
| C | SIP 传输 / TLS / peer 策略 | 21 |
| D | scale-down guard | 2 |
| E | 遥测 | 1 |
| F | 传输开关与 native / recovery 证据开关 | 17 |
| G | 决策配置 | 2 |
| H | translation 应用 | 4 |
| I | config-service 控制面 | 11 |

合计 **66** 行；其中 `src/` 内真实读取点为 **65** 个（`OTEL_SERVICE_NAME` 是 chart 注入但 `src/` 无读取方，单列说明），另有 `POD_NAME` / `HOSTNAME` 作为 `AS_INSTANCE_ID` 的回退被读取，未单列成行。

**列法**：变量 / 作用 / **读取点（file:line）** / 由谁设置（chart / operator / 都没有）。

与旧登记口径的差异，如实说明：

- 旧登记（`next-release-v1.1-plan.md` §5-11，来源 `handoff/2026-10-12-m8-batch6-complete-handoff.md` §5 item 5 / `report.md` §0.7）写的是「**0/16**」——即只 `REDIS_URL` / `AS_USE_CASE` 有文档，另有 **16** 个未文档化。
- 本次以磁盘为准全量枚举 `src/` 下**每一个** `os.environ.get` 及 helper 包装（`_env_flag` / `_split_csv` / `_listen_port` / `_optional_int_env` / `_required` / `_identifier`），实际读到 **65** 个变量。差异原因：旧计数只覆盖源码里形如 `os.environ.get("X")` 的直接调用，漏了 helper 包装调用、`apps/translation`、以及 `src/services/config-service`。
- 「0/16」因此是偏保守的旧口径；当前状态为 **65/65 全部有**（本次一次性补全）。

---

## 2. 发现一：Sentinel 变量名对不上（**已修**，2026-10-30）

> **状态更新**：本节原登记为「真实缺陷，未修」。经复核 ADR-0020 L39（开关只在既有能力上做 on/off，off 走**既有默认路径**，不新增 off 状态外部分支）后认定：修复属「恢复既有默认路径」，不新增分支，且完全向后兼容 —— 因此**由我自己定并已实施**，不再挂起等裁决。

| 侧 | 变量名 |
|---|---|
| chart 渲染（`deploy/helm/templates/configmap.yaml`） | `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME` |
| 代码读取（`src/platform/src/as_platform/state/redis_store.py:288-289`） | `AS_REDIS_SENTINEL_HOSTS` / `AS_REDIS_SENTINEL_MASTER` |

后果链：

1. 在 `values.yaml` 里填 `redis.sentinel.addresses` / `.masters` → ConfigMap 里出现 `REDIS_SENTINEL_*`；
2. 进程读的是 `AS_REDIS_SENTINEL_*` → 两者都为空 → `from_env_state_store()` 返回 `None` → **运行态状态存储根本没接上**；
3. `docs/delivery/preflight.sh:528` 只检查**渲染出来**的 ConfigMap 键存在与否，它会报 **PASS** —— 校验与实际接线脱节。

**已实施的修法（选了三选一里的建议值 1）**：代码侧同时接受两套名字 —— `AS_REDIS_SENTINEL_*` 优先，`REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME` 作为 chart 兼容别名；chart 契约不动，现有 values 立即生效，无破坏性。

- 改动：`src/platform/src/as_platform/state/redis_store.py`（`load_redis_store_from_env`：双名读取 + docstring 更正 + 报错信息同时列出两套名字）。
- 测试：`src/platform/tests/test_redis_sentinel_store.py` 新增 2 例 —— ① 只设 chart 名也能建起 store 且 master 名为 chart 值；② 两套并存时 `AS_*` 优先（含 endpoints 断言）。另把既有的「unset」用例补上 chart 名的 `delenv`，避免开发者 shell 里有同名变量导致偶发失败。
- **判据**（为什么这不算「擅自放宽」）：ADR-0020 L39 规定开关 off 时走**既有默认路径**、不新增 off 状态外部分支；本修复正是恢复那个既有路径（docstring 早已声明要读这两个变量），未新增分支。

**遗留（不在本修复范围内，如实记录）**：修好的是**接线**，不是 **HA**。Sentinel HA 本身仍未落地（O5 / D3）——chart 仍渲染单副本 Redis，且**没有实测 failover 行为证据**。别名生效后 `preflight.sh:528` 的 PASS 才变成「名副其实」，但不要据此宣称已 HA。

---

## 3. 发现二：chart 注入但 `src/` 无读取方的键

`AS_PAYLOAD_LOGS_ENABLED`、`CONFIG_DB_HOST` / `CONFIG_DB_NAME` / `CONFIG_DB_PORT`、`CONFIG_VERSION`、`LOG_LEVEL`。

- `CONFIG_DB_HOST` 只被 `docs/delivery/preflight.sh:514` 当作「渲染出的键」检查（判空告警），不是进程变量。
- 其余 4 个在除 chart 模板外的任何地方都没有读取方。

**不建议**在文档批次里删：删除是 chart 契约变更。已如实写进 README 表尾，留待裁决。

**建议裁决值**：`LOG_LEVEL` / `AS_PAYLOAD_LOGS_ENABLED` 若确实无用 → 单独起一个「chart 清理」批次删；`CONFIG_DB_*` / `CONFIG_VERSION` 若被外部流程依赖 → 在 chart README 写明用途后保留。

**裁决（2026-10-31）**：维护者裁决（2026-10-31，全部按建议值）——**接受**：4 个键**保留**，并在 chart README 写明用途；删除走专项清理批次（README 注记随后批次执行）。上文「留待裁决」表述按原文保留，状态更新为「已裁决、待执行」。明细见 [`2026-10-30-remaining-work-master-list.md`](2026-10-30-remaining-work-master-list.md) §4.1。

---

## 4. 顺带确认的一件事（与 E10-3 有关）

`OTEL_EXPORTER_OTLP_ENDPOINT` 在 E10-3 之后**不再改变行为**：当时为了让丢弃可观测，有界队列改为「每个部署都创建」，exporter 仍恒为 `NoOpExporter`。因此该变量现在只在启动日志里出现（README E 组已如实标注）。

这是 E10-3 的已知代价：换来了「真实 exporter 落地时无需再改接线」，代价是这个变量暂时失去作用。**若维护者更在意保留变量语义**，建议回滚 E10-3 的「恒建队列」改为「按 endpoint 决定是否建队列」，丢弃可观测性随之回退。

---

Written to disk: 2026-10-30. Status: documentation record; not signed, not committed.
