# Helm 交付、可观测性与运行保障

<cite>
**本文引用的文件**   
- [Chart.yaml](file://deploy/helm/Chart.yaml)
- [values.yaml](file://deploy/helm/values.yaml)
- [deployment.yaml](file://deploy/helm/templates/deployment.yaml)
- [service.yaml](file://deploy/helm/templates/service.yaml)
- [hpa.yaml](file://deploy/helm/templates/hpa.yaml)
- [pdb.yaml](file://deploy/helm/templates/pdb.yaml)
- [configmap.yaml](file://deploy/helm/templates/configmap.yaml)
- [secret.yaml](file://deploy/helm/templates/secret.yaml)
- [state-postgres.yaml](file://deploy/helm/templates/state-postgres.yaml)
- [state-redis.yaml](file://deploy/helm/templates/state-redis.yaml)
- [state-networkpolicy.yaml](file://deploy/helm/templates/state-networkpolicy.yaml)
- [state-migrate-job.yaml](file://deploy/helm/templates/state-migrate-job.yaml)
- [validate-install.yaml](file://deploy/helm/templates/validate-install.yaml)
- [NOTES.txt](file://deploy/helm/templates/NOTES.txt)
- [_helpers.tpl](file://deploy/helm/templates/_helpers.tpl)
- [0009-issu-draining.md](file://docs/architecture/adr/0009-issu-draining.md)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构与生产交付形式](#项目结构与生产交付形式)
3. [Helm Chart 参数与渲染规则](#helm-chart-参数与渲染规则)
4. [状态依赖与数据面拓扑](#状态依赖与数据面拓扑)
5. [健康探针与启动顺序](#健康探针与启动顺序)
6. [指标、告警与可观测性接线](#指标告警与可观测性接线)
7. [缩容保护与 HPA 边界](#缩容保护与-hpa-边界)
8. [ISSU 排空与滚动升级](#issu-排空与滚动升级)
9. [部署检查清单与故障排查](#部署检查清单与故障排查)
10. [结论](#结论)

## 引言
本仓库以 `deploy/helm` 作为唯一生产交付形式，面向单租户、本地部署的第三方 IMS Application Server。系统位于运营商 IMS 网络之外，仅实现 ISC 接入；不实现媒体、CDR/计费、LI、Diameter Sh、多租户或 Kubernetes Operator。架构主干是五个产品成员：platform 内核、translation 与 anti-fraud 信令应用、config-service 控制面服务以及 console 控制台。

需要特别注意：ADR-0002 的目标形态是每个用例独立 Deployment，但当前 Helm 仍渲染单个 AS Deployment 组（每个 enabled 的用例一个 Deployment），不得把“每用例一进程”的目标拓扑误写成已落地事实。代码与守护测试是判断当前行为的首要证据，README、ADR 与设计文档用于解释意图；当文档之间存在历史状态差异时，应指出差异而不是静默消除。

## 项目结构与生产交付形式
- `deploy/helm`：生产 Helm chart，包含 AS、可选 config-service、可选 in-cluster PostgreSQL/Redis、HPA、PDB、NetworkPolicy 等模板。
- `deploy/compose`：开发用途，不是生产依赖。
- `deploy/kind` 与 `testbed/sim-platform`：验证环境与证据收集环境，不属于生产交付。
- `src/platform`：SIP 栈 Python 胶合层、原生扩展、运行时、状态、遥测、trace 等核心逻辑。
- `src/apps`：translation 与 anti-fraud 信令应用，不是 Web 前端。
- `src/services/config-service` 与 `src/services/console`：控制面服务。

```mermaid
graph TB
subgraph "生产 Helm 交付"
CHART["deploy/helm<br/>Chart.yaml / values.yaml / templates"]
AS_DEPLOY["AS Deployment<br/>translation / anti-fraud"]
CONFIG_SVC["config-service<br/>可选"]
STATE_PG["PostgreSQL<br/>可选 in-cluster"]
STATE_REDIS["Redis<br/>可选 in-cluster"]
HPA["HorizontalPodAutoscaler"]
PDB["PodDisruptionBudget"]
NETPOL["NetworkPolicy"]
end
CHART --> AS_DEPLOY
CHART --> CONFIG_SVC
CHART --> STATE_PG
CHART --> STATE_REDIS
CHART --> HPA
CHART --> PDB
CHART --> NETPOL
AS_DEPLOY --> STATE_REDIS
AS_DEPLOY --> STATE_PG
CONFIG_SVC --> STATE_PG
```

**图表来源**
- [Chart.yaml:13-24](file://deploy/helm/Chart.yaml#L13-L24)
- [values.yaml:88-149](file://deploy/helm/values.yaml#L88-L149)
- [deployment.yaml:29-48](file://deploy/helm/templates/deployment.yaml#L29-L48)
- [hpa.yaml:38-89](file://deploy/helm/templates/hpa.yaml#L38-L89)
- [pdb.yaml:23-44](file://deploy/helm/templates/pdb.yaml#L23-L44)
- [state-networkpolicy.yaml:13-156](file://deploy/helm/templates/state-networkpolicy.yaml#L13-L156)

**章节来源**
- [Chart.yaml:13-24](file://deploy/helm/Chart.yaml#L13-L24)
- [values.yaml:69-78](file://deploy/helm/values.yaml#L69-L78)

## Helm Chart 参数与渲染规则
chart 名称为 `3rdparty-as`，版本 `0.2.0`，要求 Kubernetes `>=1.23`。渲染入口是 `useCases` 列表：每个 enabled 的用例生成独立的 Deployment、Service，并在满足条件时生成 HPA 和 PDB。未启用的用例不渲染任何对象。

关键参数分组如下：

| 参数路径 | 含义 | 默认值或约束 | 生产注意事项 |
|---|---|---|---|
| `image.repository` / `image.tag` / `image.pullPolicy` | AS 镜像引用 | repository 占位符；tag 为空时使用 `appVersion` | 必须指向客户内部镜像仓库 |
| `useCases[].enabled` | 是否渲染该用例 | translation 与 anti-fraud 默认启用 | false 时不渲染 Deployment、Service、HPA、PDB |
| `useCases[].replicaCount` | 副本数 | null 时渲染为 1 | 1 只是渲染回退，不是容量结论 |
| `useCases[].resources` | CPU/memory requests/limits | 工程 sizing 示例 | 不得直接复制为外部承诺 |
| `services.configService.enabled` | 是否渲染 config-service | false | 启用需要外部 Secret 与 NOLOGIN 角色 |
| `sip.peerAllowlist` | S-SBC 白名单 | 空字符串 | 空表示 fail-closed，生产必须设置 |
| `sip.advertisedAddress` / `sip.advertisePodIp` | SIP 对外地址 | 默认 Pod IP 形式 | NodePort/LB 场景需显式覆盖 |
| `stateStores.enabled` | 是否渲染 in-cluster PG/Redis | false | 生产通常使用外部状态存储 |
| `redis.url` / `redis.sentinel.*` | 运行时状态 Redis | 空 | Sentinel 拓扑尚未最终决定 |
| `postgres.host` / `postgres.database` / `postgres.secretName` | 治理库连接与凭据 Secret | 空 | 生产建议外部 Secret |
| `tls.enabled` / `tls.secretName` | 端到端 TLS | enabled=true 时必须提供 Secret | 证书旋转热重载，不重启 Pod |
| `autoscaling.enabled` | 是否启用 HPA | false | 开启时必须提供 min/max 与至少一个目标 |
| `downscaleGuard.enabled` / `protectWhenActiveCallsAbove` | 缩容保护 | true / 0 | 有在途呼叫时禁止删除 Pod |
| `probes.*` | liveness/readiness/startup | 均启用 | readiness 走 `/health/ready` |
| `telemetry.otlpEndpoint` | OTLP 导出端点 | null | null 表示 NoOp，无阻塞但无可观测 |
| `podDisruptionBudget.minAvailable` | 自愿中断保护 | null | null 不渲染 PDB |
| `draining.preStopSleepSeconds` / `terminationGracePeriodSeconds` | ISSU 排空窗口 | 5s / 300s | 超时后 SIGKILL，属于操作参数 |

渲染阶段的关键校验包括：
- TLS 启用但未提供 Secret 时报错。
- SIP peerAllowlist 为空且未开启测试豁免时报错。
- stateStores 启用但未提供 bootstrapDevCredentials 或 postgres.secretName 时报错。
- autoscaling 启用但未提供 minReplicas、maxReplicas 或缺少所有扩缩容目标时报错。
- podDisruptionBudget 未设置 minAvailable 时不渲染 PDB，避免凭空给出可用性底线。

**章节来源**
- [Chart.yaml:13-24](file://deploy/helm/Chart.yaml#L13-L24)
- [values.yaml:88-149](file://deploy/helm/values.yaml#L88-L149)
- [values.yaml:210-243](file://deploy/helm/values.yaml#L210-L243)
- [values.yaml:245-313](file://deploy/helm/values.yaml#L245-L313)
- [values.yaml:314-340](file://deploy/helm/values.yaml#L314-L340)
- [values.yaml:342-367](file://deploy/helm/values.yaml#L342-L367)
- [values.yaml:368-418](file://deploy/helm/values.yaml#L368-L418)
- [values.yaml:420-454](file://deploy/helm/values.yaml#L420-L454)
- [deployment.yaml:23-28](file://deploy/helm/templates/deployment.yaml#L23-L28)
- [hpa.yaml:13-37](file://deploy/helm/templates/hpa.yaml#L13-L37)
- [pdb.yaml:13-22](file://deploy/helm/templates/pdb.yaml#L13-L22)
- [validate-install.yaml:13-25](file://deploy/helm/templates/validate-install.yaml#L13-L25)

## 状态依赖与数据面拓扑
AS 的数据面依赖两类状态：
- 运行时状态：Redis 或 Redis Sentinel，保存会话、对话、调用状态等可恢复事实。
- 治理状态：PostgreSQL，保存配置、审计等控制面数据。

```mermaid
graph LR
SSBC["S-SBC"] --> SVC["AS Service<br/>UDP/TCP/TLS"]
SVC --> POD_T["AS Pod: translation"]
SVC --> POD_AF["AS Pod: anti-fraud"]
POD_T --> REDIS["Redis<br/>运行时状态"]
POD_AF --> REDIS
POD_T --> PG["PostgreSQL<br/>治理状态"]
POD_AF --> PG
CFG["config-service<br/>可选"] --> PG
```

**图表来源**
- [service.yaml:13-48](file://deploy/helm/templates/service.yaml#L13-L48)
- [deployment.yaml:83-158](file://deploy/helm/templates/deployment.yaml#L83-L158)
- [configmap.yaml:54-67](file://deploy/helm/templates/configmap.yaml#L54-L67)
- [state-postgres.yaml:37-135](file://deploy/helm/templates/state-postgres.yaml#L37-L135)
- [state-redis.yaml:13-66](file://deploy/helm/templates/state-redis.yaml#L13-L66)

渲染逻辑说明：
- Service 默认 ClusterIP，并启用 `sessionAffinity: ClientIP`，作为双保险之一；真正保证副本无关正确性的是 Redis 中的会话表。
- 当 `sip.serviceHeadless=true` 时渲染 headless Service，使 SIP 能直接看到 Pod 地址。
- ConfigMap 注入非敏感配置，Secret 注入数据库与 Redis 凭据；TLS 证书通过外部 Secret 挂载，不写入 chart 管理的 Secret。
- 当 `stateStores.enabled=true` 时渲染 in-cluster PostgreSQL StatefulSet 与 Redis Deployment，并提供 NetworkPolicy 限制入站与出站。
- 当启用迁移 Job 时，会执行一次 schema 迁移，依赖 config-service 已启用。

**章节来源**
- [service.yaml:13-66](file://deploy/helm/templates/service.yaml#L13-L66)
- [configmap.yaml:13-89](file://deploy/helm/templates/configmap.yaml#L13-L89)
- [secret.yaml:13-68](file://deploy/helm/templates/secret.yaml#L13-L68)
- [state-postgres.yaml:13-136](file://deploy/helm/templates/state-postgres.yaml#L13-L136)
- [state-redis.yaml:13-67](file://deploy/helm/templates/state-redis.yaml#L13-L67)
- [state-networkpolicy.yaml:13-156](file://deploy/helm/templates/state-networkpolicy.yaml#L13-L156)
- [state-migrate-job.yaml:13-90](file://deploy/helm/templates/state-migrate-job.yaml#L13-L90)

## 健康探针与启动顺序
AS 暴露 HTTP 健康端口，默认由 `health.port` 控制；liveness 与 readiness 分别探测 `/health/live` 与 `/health/ready`。startupProbe 在成功前禁用 liveness，避免慢启动时被误杀。

```mermaid
sequenceDiagram
participant Kube as "Kubernetes"
participant Pod as "AS Pod"
participant Health as "健康服务"
participant Redis as "Redis"
participant PG as "PostgreSQL"
Kube->>Pod : 启动容器
Kube->>Health : startupProbe /health/live
Health-->>Kube : 失败直到进程就绪
Kube->>Health : livenessProbe /health/live
Kube->>Health : readinessProbe /health/ready
Health->>Redis : 检查运行时状态
Health->>PG : 检查治理状态
Health-->>Kube : ready=true 后加入 Endpoint
```

**图表来源**
- [deployment.yaml:171-201](file://deploy/helm/templates/deployment.yaml#L171-L201)
- [configmap.yaml:69-70](file://deploy/helm/templates/configmap.yaml#L69-L70)
- [values.yaml:368-412](file://deploy/helm/values.yaml#L368-L412)

关键点：
- startupProbe 默认启用，探测 `/health/live`，初始延迟 10s，周期 10s，失败阈值 30，构成约 300s 启动预算。
- livenessProbe 默认启用，探测 `/health/live`，初始延迟 5s，周期 15s，失败阈值 5。
- readinessProbe 默认启用，探测 `/health/ready`，初始延迟 3s，周期 10s，失败阈值 3，成功阈值 1。
- 排空期间 readiness 应失败，避免新流量进入正在退出的 Pod。
- 如果 `AS_SIP_BIND_ADDRESS=0.0.0.0` 但没有设置 `AS_SIP_ADVERTISED_ADDRESS`，进程会在启动时 fail-closed；chart 通过 `advertisePodIp` 或 `advertisedAddress` 避免这种情况。

**章节来源**
- [deployment.yaml:120-143](file://deploy/helm/templates/deployment.yaml#L120-L143)
- [deployment.yaml:171-201](file://deploy/helm/templates/deployment.yaml#L171-L201)
- [values.yaml:368-412](file://deploy/helm/values.yaml#L368-L412)

## 指标、告警与可观测性接线
可观测性遵循 ADR-0005：导出不能阻塞信令路径。默认 `telemetry.otlpEndpoint=null`，表示 OTLP 导出器处于 NoOp 状态；这不会阻塞调用路径，但意味着没有指标、也没有告警。

```mermaid
flowchart TD
Start["AS 进程启动"] --> CheckOTLP{"OTLP 端点是否配置?"}
CheckOTLP --> |否| Noop["NoOp 导出器<br/>无阻塞、无可观测"]
CheckOTLP --> |是| Export["异步导出到 OTLP 收集器"]
Export --> Collector["外部 OTLP 收集器"]
Noop --> End["正常处理信令"]
Collector --> End
```

**图表来源**
- [values.yaml:420-428](file://deploy/helm/values.yaml#L420-L428)
- [configmap.yaml:72-77](file://deploy/helm/templates/configmap.yaml#L72-L77)
- [NOTES.txt:43-47](file://deploy/helm/templates/NOTES.txt#L43-L47)

需要注意的能力边界：
- OTLP 导出接口存在不代表端到端可用；只有配置了 `otlpEndpoint` 才可能产生指标。
- 仓库中 `deploy/alerts/as-alerts.yaml` 与 `docs/operations/alerting.md` 表明告警体系围绕配置漂移、版本漂移等运维主题设计，但不能据此推断 Prometheus scrape、SIP 响应计数或真实集群验收已经全部接线。
- payloadLogsEnabled 默认关闭，符合安全与隐私策略；开启会增加日志体积与潜在敏感信息风险。
- call trace 功能默认关闭，启用后会使用已有的 CONFIG_DB_URL 写入 trace 数据，但这是 per-Pod capture 开关，不等于外部查询链路一定可用。

**章节来源**
- [values.yaml:420-454](file://deploy/helm/values.yaml#L420-L454)
- [configmap.yaml:72-83](file://deploy/helm/templates/configmap.yaml#L72-L83)
- [NOTES.txt:43-54](file://deploy/helm/templates/NOTES.txt#L43-L54)

## 缩容保护与 HPA 边界
HPA 与 downscale guard 共同负责扩缩容安全：HPA 决定是否需要扩缩容，downscale guard 确保不会删除仍在承载呼叫的 Pod。

```mermaid
flowchart TD
Metric["CPU / 内存 / 自定义指标"] --> HPA["HPA 计算期望副本"]
HPA --> Downscale{"需要缩容?"}
Downscale --> |否| Keep["保持当前副本"]
Downscale --> |是| Guard["downscaleGuard 检查 active_calls"]
Guard --> HasCall{"active_calls > protectWhenActiveCallsAbove ?"}
HasCall --> |是| Block["阻止删除该 Pod"]
HasCall --> |否| Allow["允许缩容并触发排空"]
```

**图表来源**
- [hpa.yaml:13-89](file://deploy/helm/templates/hpa.yaml#L13-L89)
- [values.yaml:342-367](file://deploy/helm/values.yaml#L342-L367)
- [configmap.yaml:79-83](file://deploy/helm/templates/configmap.yaml#L79-L83)

关键规则：
- `autoscaling.enabled=false` 时不渲染 HPA。
- `autoscaling.enabled=true` 时必须提供 `minReplicas`、`maxReplicas`，并且至少提供一个扩缩容目标；否则 render 失败。
- 自定义指标（例如 `as_active_calls`）按 Pod 平均负载评估，不是系统级容量承诺。
- `downscaleGuard.enabled=true`，`protectWhenActiveCallsAbove=0`，表示只要还有在途呼叫就保护该 Pod。
- 缩容保护是状态条件，不是容量数字；任何非零阈值都会留下可能被丢弃的呼叫空间，因此默认采用 0。

**章节来源**
- [hpa.yaml:13-89](file://deploy/helm/templates/hpa.yaml#L13-L89)
- [values.yaml:342-367](file://deploy/helm/values.yaml#L342-L367)
- [configmap.yaml:79-83](file://deploy/helm/templates/configmap.yaml#L79-L83)

## ISSU 排空与滚动升级
ADR-0009 明确 ISSU 是 draining，不是 in-flight state migration。因为当前 SIP 栈的会话、对话与事务状态主要在进程内存中，无法序列化迁移；即使可恢复事实保存在 Redis，也不代表“没有在途呼叫”。

```mermaid
sequenceDiagram
participant Kube as "Kubernetes"
participant Pod as "旧版 AS Pod"
participant Shell as "ProcessShell"
participant Redis as "Redis"
Kube->>Pod : 开始滚动升级
Kube->>Pod : preStop sleep 5s
Note over Pod : Endpoint 移除传播，不再接收新请求
Pod->>Shell : request_terminate()
Shell->>Redis : 轮询 active_calls
alt active_calls 归零
Shell-->>Pod : 正常退出
else 超过 terminationGracePeriodSeconds
Kube->>Pod : SIGKILL
Note over Pod : 强制释放，可能丢呼叫
end
```

**图表来源**
- [deployment.yaml:61-65](file://deploy/helm/templates/deployment.yaml#L61-L65)
- [deployment.yaml:202-211](file://deploy/helm/templates/deployment.yaml#L202-L211)
- [values.yaml:326-340](file://deploy/helm/values.yaml#L326-L340)
- [0009-issu-draining.md:15-44](file://docs/architecture/adr/0009-issu-draining.md#L15-L44)

排空机制分为两层：
- 编排层：`preStop` 先等待 Endpoint 移除传播，再让进程停止接受新请求；`terminationGracePeriodSeconds` 设定最大等待时间，超时后由 Kubernetes 发送 SIGKILL。
- 进程层：`ProcessShell` 拒绝新请求并轮询 `active_calls`，直到归零或超时。

重要约束：
- 排空超时不是优雅降级，而是放弃等待并接受丢呼叫；因此必须告警，不能只记录日志。
- 长通话会拉长滚动升级窗口；扩容保护与排空结合，确保不会主动删除仍在承载呼叫的实例。
- 缩容与 ISSU 共用同一排空语义：缩容选择候选实例时只看“是否有在途呼叫”，实际删除动作仍是 draining。

**章节来源**
- [0009-issu-draining.md:15-87](file://docs/architecture/adr/0009-issu-draining.md#L15-L87)
- [deployment.yaml:61-65](file://deploy/helm/templates/deployment.yaml#L61-L65)
- [deployment.yaml:202-211](file://deploy/helm/templates/deployment.yaml#L202-L211)
- [values.yaml:326-340](file://deploy/helm/values.yaml#L326-L340)

## 部署检查清单与故障排查
### 安装前必查
- 确认生产交付形式是 Helm，而不是 compose、kind 或 testbed。
- 确认 `image.repository` 指向客户内部镜像仓库。
- 确认 `tls.enabled=true` 时已提供 `tls.secretName`。
- 确认 `sip.peerAllowlist` 已设置为 S-SBC 的 IP/CIDR，避免任何人能伪装 S-SBC 注入呼叫。
- 如果使用 in-cluster 状态存储，确认 `stateStores.bootstrapDevCredentials` 或 `postgres.secretName` 已正确配置。
- 如果启用 HPA，确认 `minReplicas`、`maxReplicas` 与至少一个扩缩容目标来自 M6/O1 测量，而不是猜测。
- 如果需要自愿中断保护，显式设置 `podDisruptionBudget.minAvailable`。

### 常见问题
| 现象 | 可能原因 | 处理建议 |
|---|---|---|
| Pod CrashLoopBackOff | `AS_SIP_BIND_ADDRESS=0.0.0.0` 但没有 `AS_SIP_ADVERTISED_ADDRESS` | 设置 `sip.advertisedAddress` 或保留 `sip.advertisePodIp=true` |
| 无指标、无告警 | `telemetry.otlpEndpoint` 为空 | 配置 OTLP 收集器端点，并验证收集链路 |
| HPA 不生效 | `autoscaling.enabled=false` 或未提供阈值 | 启用 HPA 并填写 min/max 与目标指标 |
| 滚动升级卡住 | 长通话导致排空未完成 | 检查 `terminationGracePeriodSeconds` 与业务通话时长分布，必要时调整操作策略 |
| 缩容时丢呼叫 | downscale guard 未启用或阈值配置错误 | 保持 `downscaleGuard.enabled=true` 且 `protectWhenActiveCallsAbove=0` |
| 首次安装报错 | 缺少 TLS Secret、peerAllowlist 或状态存储凭据 | 根据 validate-install 与 NOTES 提示补齐 |

**章节来源**
- [NOTES.txt:25-91](file://deploy/helm/templates/NOTES.txt#L25-L91)
- [deployment.yaml:120-143](file://deploy/helm/templates/deployment.yaml#L120-L143)
- [validate-install.yaml:13-25](file://deploy/helm/templates/validate-install.yaml#L13-L25)
- [values.yaml:314-340](file://deploy/helm/values.yaml#L314-L340)
- [values.yaml:342-367](file://deploy/helm/values.yaml#L342-L367)

## 结论
本项目的生产交付形式是 Helm chart；compose、kind 与 testbed 属于开发与验证环境。chart 以 `useCases` 驱动渲染，每个 enabled 用例对应一个 Deployment 与 Service，并在满足条件时生成 HPA、PDB 与可选 in-cluster 状态存储。运行时状态依赖 Redis，治理状态依赖 PostgreSQL；TLS、S-SBC 白名单与凭据管理是生产安全边界。

可观测性默认关闭 OTLP 导出，避免阻塞信令路径，但也意味着默认没有指标与告警；能力存在不等于端到端可用。缩容保护与 ISSU 排空都围绕“不在有在途呼叫时丢失调用”展开：HPA 决定扩缩容方向，downscale guard 过滤危险候选，排空机制保证旧实例完成既有呼叫后再退出。

最后提醒：仓库是 `as-agent-loop` 独立实验仓，产品基线源自 3rdparty-as 的 R2612 文件快照；不要把 harness 编排与本轮实验范围混同于产品品牌，也不要在没有 O1/M6 测量的情况下发布容量结论。