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

# E10-0：`deploy/alerts/as-alerts.yaml` 逐条事实复核（2026-10-30）

> **性质**：事实复核记录，替代 `R2612_Cont.md` §10 里 M5D-1 的旧描述。**以磁盘为准**，旧描述凡与磁盘不符者一律以本文为准，禁止照抄旧描述改代码。
> **上游**：[`2026-10-29-r2612-cont-execution-plan.md`](2026-10-29-r2612-cont-execution-plan.md) §4.2 / §6 E10-0；登记位置 `next-release-v1.1-plan.md` §4-4（M5D-1 行）。
> **范围**：`deploy/alerts/as-alerts.yaml` 的 10 条 rule + 其引用的全部指标。**不动** X1 scrape 接线相关的 chart 改动（`next-release-v1.1-plan.md` §9 停线）。
> **证据采集**：2026-10-30，全部来自文件原文与 `src/` 内调用点的直接检查。

---

## 1. 旧描述与磁盘不符的四点（旧描述作废）

| # | 旧描述 | 磁盘事实 | 结论 |
|---|---|---|---|
| 1 | 「6 条死规则」 | 10 条 rule，3 组（`as.call-path` 5 / `as.runtime` 3 / `as.platform` 2）；无一条被注释掉或禁用 | **不成立** |
| 2 | 「4 个不存在指标」 | 规则引用的 5 个 `as_*` **全部有定义**（`src/platform/src/as_platform/telemetry/metrics.py:46-51`）；另有 5 个 kube-state-metrics 系列由集群提供。真正区别是「**有定义 ≠ 有生产者**」，见 §2 B3–B5 | **不成立** |
| 3 | 「`clamp_min` 算术错」 | `as-alerts.yaml:87` 为 `clamp_min(sum(increase(as_sip_responses_total[5m])), 1)`，即合法的 `clamp_min(vector, scalar)`，语义正是防除零 | **不成立** |
| 4 | 「遥测阈值 `> 0` 语义不符」 | `as-alerts.yaml:106` 为 `sum(increase(as_telemetry_dropped_total[15m])) >= 50`，`for: 15m` | **不成立** |

未被任何规则引用的 `as_rule_hits_total`（`metrics.py:50`）确无调用点（`CallMetrics.record_rule_hit` 在 `src/` 内零调用），但**它不是 M5D-1 的问题**，且 `deploy/alerts/README.md` §"Metric contract" 已如实登记。

---

## 2. 真问题清单（以磁盘为准；本地可闭环 = B1 / B2，其余只记录）

| ID | 规则 | 磁盘事实 | 定级 | 本地可否闭环 |
|---|---|---|---|---|
| **B1** | `ASDownscaleBlocked`（`:230-251`） | `max by (pod, use_case) ((as_downscale_removable == 0) and on (pod, use_case) (as_active_calls == 0)) == 1`。PromQL 比较运算符不带 `bool` 时返回**左值**（此处恒为 `0`），`and` 又返回左向量 → 括号内恒为 `0`，故 `== 1` **永假**：该规则即使有数据也**永不触发** | **表达式错误（唯一一条真正的错）** | **可** → 见 §3.1 |
| **B2** | `ASActiveCallsSurge`（`:157-173`） | 当 30 分钟均值为 `0`（从空闲起步）时 `1.3 * 0 = 0`，任何 `as_active_calls > 0` 都满足 → 「空闲后第一通电话就告警」，与「相对突增（REQ-NF-14）」的立意相反 | **阈值语义缺陷** | **可** → 见 §3.2 |
| **B3** | `ASCallStateStoreUnavailable`（`:139-155`） | `as_state_store_available` 仅当 `REDIS_URL` 非空时写入（`src/platform/src/as_platform/__main__.py:138-143`）；未配置时序列**缺失**而非 `0`，`min(...) == 0` 永不成立 → **静默**。PromQL 单靠表达式无法区分「未配置」与「可用」 | 生产者条件性 | **否**（属产品侧决策：无 Redis 时该告警该如何）→ 如实记录 |
| **B4** | `ASTelemetryDropped`（`:104-119`） | **2026-10-31 订正（结论不变，理由变了）**：本行原写「sink 仅当 `OTEL_EXPORTER_OTLP_ENDPOINT` 非空时为 `BoundedQueueSink`」（改前的 `__main__.py:144-149`、`:206-209`），E10-3 落地后该前提**已不成立** —— sink 在**每个**部署中都创建，与 OTLP 无关。序列在默认部署下**仍然缺失**，但原因是：计数器只在**真正发生丢弃**时才被 `record_telemetry_dropped` 递增，而 `NoOpExporter` 持续排空队列，故无丢弃 → 无递增 → 序列缺失（而非 0）。与 E10-3（可观测的丢弃）同源 | 生产者条件性 | **否**（真实 exporter 需 requirement + ADR，`next-release-v1.1-plan.md` §5.3 PM 缺口）→ 如实记录 |
| **B5** | `ASHighErrorRatio`（`:80-102`） | `as_sip_responses_total` **无生产写入者**：`respond_with_metrics`（`sip/adapter.py:163`）与 `record_terminal_decision_response`（`sip/metrics_bridge.py:31`）在 `src/` 内只有测试调用；`__main__.py:110` 的 `record_sip_status_code` 只在一次性探针 `_apply_m5_metrics_probes` 中被调用（依赖 `AS_M5_PROBE_SIP_STATUS`） | M7 缺口，非告警文件问题 | **否**（M7 全量响应埋点未接线）→ 如实记录 |
| **B6** | 全部 5 条 `as_*` 规则 | 根因写在 `as-alerts.yaml:70-76` 自述：AS Pod 模板无 `prometheus.io/scrape` 注解，chart 无 ServiceMonitor / PodMonitor → 标准部署下 `/metrics` 有数据但**无人来刮**。这正是外部项 **X1 scrape 接线** | 外部硬依赖 | **否**（`next-release-v1.1-plan.md` §2 / §9 停线）→ 不得顺带推进 |

`/metrics` 本身的渲染**没有问题**：`src/platform/src/as_platform/runtime/health.py:78-85` 直接 `render_prometheus_text(registry)`，即注册表快照的文本化，不依赖 OTLP sink。所以 B6 是唯一的「有数据没人取」根因。

---

## 3. 本地可闭环的两处修正（E10-1 执行内容）

### 3.1 B1 — `ASDownscaleBlocked`

改前（永不触发）：

```yaml
max by (pod, use_case) (
  (as_downscale_removable == 0)
    and on (pod, use_case) (as_active_calls == 0)
) == 1
```

改后：给两次比较加 `bool` 修饰，使比较结果为 `1` / `0`，`== 1` 才成立。

```yaml
max by (pod, use_case) (
  (as_downscale_removable == bool 0)
    and on (pod, use_case) (as_active_calls == bool 0)
) == 1
```

- 语义不变：`as_downscale_removable == 0` 且 `as_active_calls == 0` 同时成立 → 告警（该实例卡在 draining）。
- 未引入任何容量数字，与文件头「只有比值 / 相对变化 / 状态条件」的自律一致。

### 3.2 B2 — `ASActiveCallsSurge`

改前（空闲后首呼即告警）：

```yaml
sum by (use_case) (as_active_calls)
  > 1.3 * avg_over_time(sum by (use_case) (as_active_calls)[30m:1m])
```

改后：追加「基线非零」前置条件，仍是纯比值比较。

```yaml
sum by (use_case) (as_active_calls)
  > 1.3 * avg_over_time(sum by (use_case) (as_active_calls)[30m:1m])
  and avg_over_time(sum by (use_case) (as_active_calls)[30m:1m]) > 0
```

- 语义：只有当过去 30 分钟确实有过在呼（均值 > 0）时，才做 1.3 倍相对突增判定。
- 未引入任何容量数字；`for: 10m` 与 `severity: warning` 不变。

---

## 4. 复核纪律与遗留

1. 本轮**只改表达式与阈值语义**，不改规则集合、不改组结构、不加新规则、不删规则 → `make alert-check` 仍应为 `SUCCESS: 10 rules found`。
2. **B3–B6 一律如实记录，不假装修好**：`as-alerts.yaml` 文件头与 `deploy/alerts/README.md` 各自写明「`as_*` 规则在 X1 scrape 接线前无数据」。
3. 本机无 `promtool`（`make alert-check` 报 `promtool not found`），本轮**未做 promtool 复验**；YAML 结构与 PromQL 由人工逐条核对，待有 promtool 的环境复跑 `make alert-check`。
4. 遗留登记：`next-release-v1.1-plan.md` §4-4 的 M5D-1 行应指向本文，旧「6 条死规则 / 4 个不存在指标 / `clamp_min` 算术错 / `> 0`」描述作废。

---

Written to disk: 2026-10-30. Status: fact review record; not signed, not committed.
