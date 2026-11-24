# Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.

# R2612 Phase 2 Deploy — 执行摘要（2026-11-03/04）

本文件是 `docs/handoff/2026-11-03-r2612-phase2-deploy-plan.md`（§6-D1…D6）
各批次执行结果的结构化摘要。资源数据一律不作数（§0 口径）；
「真实集群首次部署」仍归外部硬依赖，本文不将其写为已完成。

## D1 — 证据纪律与 stale 文档

- 五份 stale 文档的 9 处旧值在前序批次（2026-10-13/30/31）已带标注；
  本次实际改动仅 `docs/acceptance/test-plan.md` REQ-F-1 追加
  2026-11-03 状态复核（checkbox 未动）。
- 验证：`tests/test_evidence_discipline.py` + `tests/test_requirements_registry.py`
  = 165 passed。

## D2 — 告警规则复核

- 10 条 rule 逐条复核通过，表达式零改动。
- 审计记录：`docs/handoff/2026-11-03-alert-rule-audit.md`（新）。
- `deploy/alerts/as-alerts.yaml` 头部追加 X1 依赖标注（+10 行注释）。
- `docs/operations/alerting.md` 为新建文件（计划引用但磁盘原本不存在）。
- `make alert-check` 本机因缺 promtool 环境性失败；等价校验：
  promtool 2.55.1（quay.io/prometheus/prometheus:v2.55.1 容器）
  = `SUCCESS: 10 rules found`。

## D3 — NetworkPolicy 收紧

- `state-networkpolicy.yaml` 补 Egress 四条：
  kube-system DNS 53/UDP+TCP、同 namespace state-postgres 5432、
  state-redis 6379、OTLP 门控段 fail-closed（enabled 无 cidr 渲染即 fail）；
  生产外部 Service 注释占位。
- Ingress.from 收紧为三个同 namespace peer：
  use-case Exists / component: config-service / config-migrate。
- 偏差：AS Pod 无 component 标签（只有 use-case），故 AS 来源用
  `app.kubernetes.io/use-case: Exists` 放行（模板注释已注明）；
  as-console 不在 chart 中，未放行。留待维护者复核。

## D4 — resources 与探针

- `values.yaml` 三处 resources 前序已填
  （requests 200m/256Mi → limits cpu "1"/512Mi，与裁决一致），
  本次补「目标环境复测」注。
- AS startupProbe 用 httpGet /health/live —— **偏差**：裁决写 /health，
  但 AS health server 无 /health 路由，只有 /health/live 与 /health/ready
  （`src/platform/src/as_platform/runtime/health.py` L69-77 实读确认），
  留待裁决方复核。参数 10s/10s/30。
- config-service 探针改 httpGet /health（/health 端点已存在于
  `src/services/config-service/src/as_config_service/api.py` L2119）
  并补同参数 startupProbe。

## D6 — 远端 jd-jump 基线实测（2026-11-03/04）

- 正式打包链（`bundle-images.sh`：4 tar + 3rdparty-as-0.2.0.tgz +
  SHA256SUMS + MANIFEST.txt）本地 sha256sum -c 全绿；scp 传输后远端
  sha256sum -c 全绿。
- `load-images.sh` 导入 4 镜像；`preflight.sh`（交付物 3.1）
  集群起后复跑 PASS=8 FAIL=0。
- kind 集群 as-m5（kind v0.25.0 + kindest/node v1.31.0；v1.31.2 按 digest
  拉不到，用本地缓存版本 `--image` 指定）。
- `helm install` 后 **6 Pod 全 Ready**（translation / anti-fraud /
  config-service / postgres-0 / redis + migrate Job Complete）。
- Pod 内 /metrics 断言 as_active_calls 存在 OK；
  config-service port-forward HTTP 200；
  AS Pod 连 PG 5432 通、外部 443 被拒（egress 抽查）；
  startupProbe 配置在 Pod spec 确认生效（AS /health/live、
  config-service /health）。

### D6 实测发现并已修复的 4 个缺陷（首次端到端实测的核心产出）

1. `docs/delivery/scripts/load-images.sh` 路径双重前缀
   （images/images/...，5 处 `${BUNDLE_DIR}/images/${t}` → `${BUNDLE_DIR}/${t}`），
   `--load` 必然失败；已修。
2. `deploy/kind/scripts/m5-helm-install.sh` 假 TLS Secret（literal "dev"）
   → reSIProcate "Failed opening PEM chain file" fail-closed；
   改为脚本内 openssl 自签名开发证书（SAN，--from-file，trap 清理）。
3. chart 交付缺口：AS 进程要求 AS_SIP_ADVERTISED_ADDRESS
   （bind 0.0.0.0 时，transport_env.py）但 chart 从未注入 →
   缺省安装 CrashLoop；已加 `values.sip.advertisePodIp`
   （缺省 true，Pod IP:5060 广告）+ `sip.advertisedAddress`（运维覆盖）；
   failure: "AS_SIP_ADVERTISED_ADDRESS is required when AS_SIP_BIND_ADDRESS is 0.0.0.0"。
4. config-service 缺 schema：需 `stateStores.migrateJob.enabled=true`
   （bootstrap 模式 owner DSN 自算），migrate Job Complete 后
   config-service Ready。

### 环境注意项

- 远端 docker 29.8.0 为 containerd 镜像存储：docker save 多平台
  manifest list 后 ctr import 报 content digest not found；
  workaround = `docker save --platform linux/amd64`
  （记为 kind/harness 环境注意项）。
- `images.txt` 已按 D6 计划改写：两行产品镜像 → localhost:5000/...:0.2.0，
  postgres:12.22 / redis:7-alpine 取消注释（bundled profile）。

## D5 — 交付白名单与复核登记（本批次）

- HPA 分母复核：`values-onprem.example.yaml` HPA 70% 阈值段
  （autoscaling L88-96）与 `values.yaml` 三处 resources 的
  requests（cpu 200m / memory 256Mi）齐备，70% 有分母；
  Chart.yaml version 0.2.0 / appVersion "0.2.0"，tag 空走 appVersion，
  两份 values 的 postgres:12.22 / redis:7-alpine 口径一致。
- 交付白名单落盘：`docs/delivery/delivery-manifest.md`（新）。
- 复核登记追加行：`docs/next-release-v1.1-plan.md` §4-9 后追加一行。
- `docs/delivery/airgap-package.md` 追加 D6 实测补注。

## 改动文件清单

- `deploy/alerts/as-alerts.yaml`
- `deploy/helm/templates/config-service-deployment.yaml`
- `deploy/helm/templates/deployment.yaml`
- `deploy/helm/templates/state-networkpolicy.yaml`
- `deploy/helm/values.yaml`
- `deploy/kind/scripts/m5-helm-install.sh`
- `docs/acceptance/test-plan.md`
- `docs/delivery/scripts/images.txt`
- `docs/delivery/scripts/load-images.sh`
- `docs/handoff/2026-11-03-r2612-phase2-deploy-plan.md`（维护者自己改的，非本执行产生）
- 新文件：`docs/handoff/2026-11-03-alert-rule-audit.md`、`docs/operations/alerting.md`、
  本文件、`docs/delivery/delivery-manifest.md`

## 验证命令与结果

- `make gate`：1428 passed / 1 skipped / 271 deselected / 0 failed
  （D6 落盘后本机复跑）。
- `make gate-strict`：checked 80 files / clean。
- `make chart-check`：OK。
- `make alert-check`：本机缺 promtool 环境性失败；
  等价校验 promtool 2.55.1 = `SUCCESS: 10 rules found`。
- `tests/test_evidence_discipline.py` + `tests/test_requirements_registry.py`
  = 165 passed。

## 偏差与遗留项

- 偏差一（D4）：AS startupProbe /health/live vs 裁决的 /health
  （AS health server 无 /health 路由），留待裁决方复核。
- 偏差二（D3）：AS Pod 无 component 标签，egress/ingress 用 use-case Exists
  放行，留待维护者复核。
- 遗留：X1 scrape 接线停线中（外部硬依赖）。
- 遗留：真实集群引流 = 外部硬依赖，不因本次 kind 基线而关闭。
- 环境注意项：远端 containerd 镜像存储需 `docker save --platform linux/amd64`。

### 偏差处置（维护者 2026-11-04，按建议值采纳）

1. **D4 startupProbe 路径**：采纳 `/health/live`。AS health server 无 `/health` 路由（`src/platform/src/as_platform/runtime/health.py` 仅 `/health/live`、`/health/ready`、`/metrics`），startupProbe 的语义是「进程存活」，`/health/live` 正确；就绪语义由既有 readinessProbe `/health/ready` 承担。不改代码补路由。
2. **D3 Ingress AS 来源标签**：采纳 `app.kubernetes.io/use-case Exists`。AS Pod 模板只有 name/instance/use-case/part-of 标签，加 `component` 标签属独立语义变更，不在 Phase 2 Deploy 范围；本批偏差形态即最终形态。
3. **images.txt 还原**：`localhost:5000/...:0.2.0` 仅为 D6 实测产物，已还原为 `registry.example.com` 占位模板（本节落盘同时执行）；正式交付时按 airgap-package.md「方式 A/B」由交付方改写，实测用值保留在 D6 执行记录与本摘要的 D6 节。
4. **commit 切分**：归维护者（AGENT.md §10.4），建议三批：D1–D4 chart+docs / D6 交付脚本修复 / handoff 摘要+白名单。
