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

# D2：`deploy/alerts/as-alerts.yaml` 逐条规则审计（2026-11-03）

> **性质**：Phase 2 Deploy 计划（[`2026-11-03-r2612-phase2-deploy-plan.md`](2026-11-03-r2612-phase2-deploy-plan.md) §6-D2）D2 批次审计记录。**以磁盘为准**，不照抄 `R2612_Cont.md` 旧描述改代码。
> **范围**：`deploy/alerts/as-alerts.yaml` 实际存在的 10 条 rule（`as.call-path` 5 条 + `as.runtime` 3 条 + `as.platform` 2 条），逐条核对表达式引用的指标定义、阈值语义与 for/duration。
> **证据来源**：2026-11-03 直接读取磁盘文件 `deploy/alerts/as-alerts.yaml` 全文，并用 `src/platform/src/as_platform/telemetry/metrics.py` 实读核实被引用指标。
> **X1 纪律**：X1 scrape 接线是外部硬依赖（停线中，`next-release-v1.1-plan.md` §2 第 7 行 / §9）。本次只做标注，未顺带推进任何 chart scrape 改动（未加 prometheus.io/scrape 注解、未加 ServiceMonitor/PodMonitor）。

## 一、逐条复核结论（10 条）

| # | Rule | expr 引用指标 | 指标已定义 | 阈值语义 | for/duration | 结论 |
|---|------|--------------|-----------|---------|--------------|------|
| 1 | ASHighErrorRatio | `as_sip_responses_total`（`status_class`/`status_code` 标签） | ✅ metrics.py L56，标签 L65-66 | 失败比 > 0.01（5xx + 非 487 的 4xx，除以 clamp_min(总数, 1)），是 RATIO，非容量值 | 5m 窗口 / for 10m，合理 | 通过 |
| 2 | ASTelemetryDropped | `as_telemetry_dropped_total` | ✅ metrics.py L58 | 15 分钟窗口内丢弃事件数 >= 50，是 COUNT，非容量值 | 15m 窗口 / for 15m，合理 | 通过 |
| 3 | ASRestartLoop | `kube_pod_container_status_restarts_total`（kube-state-metrics 提供） | 集群提供，非本仓指标 | 1 分钟重启次数 > 3，是 liveness COUNT | 1m 窗口 / for 0m，合理 | 通过 |
| 4 | ASCallStateStoreUnavailable | `as_state_store_available` | ✅ metrics.py L55 | `min by (use_case) == 0`，二进制可用性 STATE | 2m，合理 | 通过（注：REDIS_URL 为空时序列 ABSENT，规则静默——已在规则注释中如实记录，PromQL 无法修复，不属表达式缺陷） |
| 5 | ASActiveCallsSurge | `as_active_calls` | ✅ metrics.py L53 | 当前值 > 1.3× 30 分钟滚动均值，且均值 > 0（E10-1 已加非零基线前置），纯相对比较 | 10m，合理 | 通过 |
| 6 | ASPodNotReady | `kube_pod_status_ready` | 集群提供 | `== 0` 二进制就绪 STATE | 5m，合理 | 通过 |
| 7 | ASDeploymentReplicasUnavailable | `kube_deployment_status_replicas_available` / `kube_deployment_spec_replicas` | 集群提供 | available < spec，副本可用性 STATE | 10m，合理 | 通过 |
| 8 | ASDownscaleBlocked | `as_downscale_removable`、`as_active_calls` | ✅ metrics.py L54 / L53 | E10-1 已修：`== bool 0` + `and on(...) == 1`，组合存在性判定，不再是恒 0 | 30m，合理 | 通过 |
| 9 | ASStatefulSetUnavailable | `kube_statefulset_status_replicas_ready` / `kube_statefulset_replicas` | 集群提供 | ready < replicas，副本就绪 STATE | 5m，合理 | 通过 |
| 10 | ASServiceEndpointsAbsent | `kube_endpoint_address_available` | 集群提供 | `== 0`，路由可用性 STATE | 5m，合理 | 通过 |

## 二、真问题清单

**无。** 全部 10 条规则的表达式引用的指标均有定义（5 个 `as_*` 指标全部在 `telemetry/metrics.py` L53-58；kube-state-metrics 指标为集群提供）；阈值语义均为比值 / 计数 / 二进制状态，无容量声明（与文件头 SCOPE 注释一致）；for/duration 与表达式窗口无明显失衡。2026-10-30 E10-0/E10-1 已修复的两处缺陷（ASDownscaleBlocked 恒 0、ASActiveCallsSurge 零基线）在磁盘上确认为已修复状态，无回归。

本次**不改任何表达式**（无需修正）。

## 三、与 R2612_Cont.md 旧描述的差异说明

`R2612_Cont.md` §10 中 M5D-1 的旧描述（"6 条死规则 / 4 个不存在的指标 / clamp_min 算术错误 / `> 0` 遥测阈值"）与磁盘不符：磁盘上 10 条 rule 全部存在，5 个 `as_*` 指标全部有定义，`clamp_min` 为合法的 `clamp_min(vector, scalar)` 形态，遥测阈值为 `>= 50`。此结论与 2026-10-30 E10-0 复核记录（[`2026-10-30-e10-alert-rule-review.md`](2026-10-30-e10-alert-rule-review.md)）一致，本次 2026-11-03 实读磁盘再次确认，无变化。禁止照抄旧描述改代码。

## 四、X1 依赖结论

`as_*` 规则（第 1、2、4、5、8 条）依赖 X1 scrape 接线：AS Pod 模板目前无 `prometheus.io/scrape` 注解，chart 无 ServiceMonitor/PodMonitor，标准部署下 `/metrics` 端点无采集器接线，`as_*` 规则无数据源。X1 为外部硬依赖、停线中（`next-release-v1.1-plan.md` §2 第 7 行 / §9），本批次仅在规则文件与运维文档追加依赖标注，未做任何 scrape 配置改动。已标注位置：`deploy/alerts/as-alerts.yaml` 文件头注释区、`docs/operations/alerting.md`。
