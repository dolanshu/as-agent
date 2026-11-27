# platform 内核、进程壳与可替换决策接口

<cite>
**本文引用的文件**   
- [README.md](file://README.md)
- [src/platform/pyproject.toml](file://src/platform/pyproject.toml)
- [src/platform/src/as_platform/__main__.py](file://src/platform/src/as_platform/__main__.py)
- [src/platform/src/as_platform/shell.py](file://src/platform/src/as_platform/shell.py)
- [src/platform/src/as_platform/decision/decide.py](file://src/platform/src/as_platform/decision/decide.py)
- [src/platform/src/as_platform/decision/rules.py](file://src/platform/src/as_platform/decision/rules.py)
- [src/platform/src/as_platform/runtime/sip_stack_service.py](file://src/platform/src/as_platform/runtime/sip_stack_service.py)
- [src/platform/src/as_platform/runtime/health.py](file://src/platform/src/as_platform/runtime/health.py)
- [src/platform/src/as_platform/state/store.py](file://src/platform/src/as_platform/state/store.py)
- [src/platform/src/as_platform/sip/transport.py](file://src/platform/src/as_platform/sip/transport.py)
- [src/platform/src/as_platform/telemetry/metrics.py](file://src/platform/src/as_platform/telemetry/metrics.py)
- [src/platform/src/as_platform/trace/env.py](file://src/platform/src/as_platform/trace/env.py)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考虑](#性能考虑)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)

## 引言
本文聚焦共享 AS 进程如何启动、加载用例、执行纯决策并接入传输、状态、健康与遥测。平台内核位于 `src/platform`，对外暴露三类关键能力：
- 进程壳：负责信号、优雅退出和 draining。
- 决策接口：`decide()` 是纯函数决策接缝，不接触网络、时钟或全局状态。
- 运行时装配：SIP 监听、Transport 准入、StateStore 抽象、健康 HTTP 端点与指标导出。

需要特别注意：当前 Helm 渲染单个 AS Deployment，而“每个用例独立 Deployment”是 ADR-0002 的目标形态；文档必须区分目标与已落地事实。同时，本仓是 as-agent-loop 独立实验仓，基线来自 3rdparty-as R2612 快照，不应把实验仓身份混同于产品品牌。

**章节来源**
- [README.md:25-26](file://README.md#L25-L26)
- [README.md:52-102](file://README.md#L52-L102)
- [README.md:360-379](file://README.md#L360-L379)
- [README.md:412-424](file://README.md#L412-L424)

## 项目结构
platform 包以 Python 库形式发布，版本由 `src/platform/pyproject.toml` 管理，Python 基线为 3.10。其职责包括进程壳、B2BUA 状态机外壳、`decide()` 决策接缝以及可替换的 Transport 与 StateStore 接缝。生产 SIP 栈选择 reSIProcate（ADR-0019），但 platform 本身只定义语言无关接缝，不把具体栈直接写死在顶层契约中。

```mermaid
graph TB
subgraph "platform 内核"
MAIN["__main__.py<br/>进程入口"]
SHELL["shell.py<br/>ProcessShell"]
DECIDE["decision/decide.py<br/>decide() 纯决策"]
RULES["decision/rules.py<br/>RuleSet / Rule"]
SIP_SVC["runtime/sip_stack_service.py<br/>SipStackService"]
HEALTH["runtime/health.py<br/>HealthServer"]
STATE_IF["state/store.py<br/>StateStore 协议"]
TRANS_IF["sip/transport.py<br/>TransportSeam"]
METRICS["telemetry/metrics.py<br/>MetricsRegistry / CallMetrics"]
TRACE_ENV["trace/env.py<br/>TraceEnv 配置"]
end
MAIN --> SHELL
MAIN --> SIP_SVC
MAIN --> HEALTH
MAIN --> METRICS
SIP_SVC --> DECIDE
SIP_SVC --> RULES
SIP_SVC --> STATE_IF
SIP_SVC --> TRANS_IF
SIP_SVC --> METRICS
SIP_SVC --> TRACE_ENV
```

**图表来源**
- [src/platform/src/as_platform/__main__.py:241-399](file://src/platform/src/as_platform/__main__.py#L241-L399)
- [src/platform/src/as_platform/shell.py:46-103](file://src/platform/src/as_platform/shell.py#L46-L103)
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/platform/src/as_platform/decision/rules.py:113-156](file://src/platform/src/as_platform/decision/rules.py#L113-L156)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:121-214](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L121-L214)
- [src/platform/src/as_platform/runtime/health.py:39-101](file://src/platform/src/as_platform/runtime/health.py#L39-L101)
- [src/platform/src/as_platform/state/store.py:44-84](file://src/platform/src/as_platform/state/store.py#L44-L84)
- [src/platform/src/as_platform/sip/transport.py:108-155](file://src/platform/src/as_platform/sip/transport.py#L108-L155)
- [src/platform/src/as_platform/telemetry/metrics.py:112-181](file://src/platform/src/as_platform/telemetry/metrics.py#L112-L181)
- [src/platform/src/as_platform/trace/env.py:91-127](file://src/platform/src/as_platform/trace/env.py#L91-L127)

**章节来源**
- [src/platform/pyproject.toml:13-43](file://src/platform/pyproject.toml#L13-L43)
- [README.md:52-102](file://README.md#L52-L102)

## 核心组件
- **进程入口与装配**：`__main__.py` 解析命令行参数、加载降级保护配置、创建活跃调用源、构建 ProcessShell、初始化指标注册表、可选启动健康服务器、可选启动 SIP 运行时监听器，并在终止时执行 draining。
- **进程壳**：`ProcessShell` 封装接受新请求、拒绝新请求和 draining 生命周期；draining 有超时边界，避免 Pod 永远无法退出。
- **纯决策接口**：`decide(request, rules)` 根据规则集返回 `FORWARD`、`TRANSLATE`、`DECLINE` 或 `NOT_FOUND`；时间戳作为参数注入，模块内部不读时钟。
- **规则系统**：`RuleSet.match` 支持前缀与正则匹配，按动作优先级、匹配特异性和 rule_id 排序，BLOCK 始终优先于 TRANSLATE。
- **SIP 运行时服务**：`SipStackService.from_env` 根据环境变量决定是否启用 reSIProcate 监听，装配 TransportIngressGate、RuleSet、CallController、检查点仓库与恢复协调器。
- **状态存储抽象**：`StateStore` 是 Protocol，键空间统一为 `as:{case}:{kind}:{id}`，读写删除幂等，要求 TTL。
- **传输准入抽象**：`TransportSeam` 提供 peer 准入判断与 TLS 配置模型，默认 fail-closed，reload 返回新实例实现热更新语义。
- **健康与指标**：`HealthServer` 提供 `/health/live`、`/health/ready` 与 `/metrics`；`MetricsRegistry` 保存线程安全的指标快照，`CallMetrics` 面向业务语义写入。
- **调用追踪配置**：`load_trace_config` 默认关闭，开启时需要 PostgreSQL DSN，保留策略校验失败会阻止启动。

**章节来源**
- [src/platform/src/as_platform/__main__.py:56-101](file://src/platform/src/as_platform/__main__.py#L56-L101)
- [src/platform/src/as_platform/shell.py:31-103](file://src/platform/src/as_platform/shell.py#L31-L103)
- [src/platform/src/as_platform/decision/decide.py:33-81](file://src/platform/src/as_platform/decision/decide.py#L33-L81)
- [src/platform/src/as_platform/decision/rules.py:48-61](file://src/platform/src/as_platform/decision/rules.py#L48-L61)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:121-214](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L121-L214)
- [src/platform/src/as_platform/state/store.py:13-41](file://src/platform/src/as_platform/state/store.py#L13-L41)
- [src/platform/src/as_platform/sip/transport.py:108-155](file://src/platform/src/as_platform/sip/transport.py#L108-L155)
- [src/platform/src/as_platform/runtime/health.py:39-101](file://src/platform/src/as_platform/runtime/health.py#L39-L101)
- [src/platform/src/as_platform/telemetry/metrics.py:112-181](file://src/platform/src/as_platform/telemetry/metrics.py#L112-L181)
- [src/platform/src/as_platform/trace/env.py:91-127](file://src/platform/src/as_platform/trace/env.py#L91-L127)

## 架构总览
共享 AS 进程的启动流程可以理解为一条装配链：入口先准备生命周期与观测能力，再按需启动 SIP 监听；SIP 层通过 Transport 准入、规则匹配得到决策，再由适配层写出状态、发送响应并上报遥测。

```mermaid
sequenceDiagram
participant K8s as "Kubernetes"
participant Main as "__main__.py"
participant Shell as "ProcessShell"
participant Health as "HealthServer"
participant Metrics as "MetricsRegistry"
participant SipSvc as "SipStackService"
participant Transport as "TransportSeam"
participant Rules as "RuleSet"
participant Decide as "decide()"
participant State as "StateStore"
K8s->>Main : 启动进程
Main->>Main : 解析参数与降级保护配置
Main->>Shell : 构建进程壳
Main->>Metrics : 创建指标注册表
alt 配置了健康端口
Main->>Health : 启动 /health 与 /metrics
end
opt 启用 SIP 运行时
Main->>SipSvc : from_env()
SipSvc->>Transport : 加载传输准入
SipSvc->>Rules : 加载规则集
SipSvc->>State : 加载 Redis 或内存状态存储
Main->>SipSvc : start()
end
Note over Main,SipSvc : 进入信号等待循环
K8s->>Main : SIGTERM/SIGINT
Main->>Shell : request_terminate()
Main->>SipSvc : stop()
Main->>Shell : run_until_drained()
Main-->>K8s : 退出码 0 / 1 / 2
```

**图表来源**
- [src/platform/src/as_platform/__main__.py:241-399](file://src/platform/src/as_platform/__main__.py#L241-L399)
- [src/platform/src/as_platform/shell.py:74-103](file://src/platform/src/as_platform/shell.py#L74-L103)
- [src/platform/src/as_platform/runtime/health.py:56-101](file://src/platform/src/as_platform/runtime/health.py#L56-L101)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:164-214](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L164-L214)
- [src/platform/src/as_platform/sip/transport.py:108-155](file://src/platform/src/as_platform/sip/transport.py#L108-L155)
- [src/platform/src/as_platform/decision/rules.py:113-156](file://src/platform/src/as_platform/decision/rules.py#L113-L156)
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/platform/src/as_platform/state/store.py:44-84](file://src/platform/src/as_platform/state/store.py#L44-L84)

## 详细组件分析

### 进程壳与优雅退出
`ProcessShell` 是共享 AS 进程的生命周期控制器。它不持有业务状态，只维护是否终止、活跃调用计数、轮询间隔和截止时间。收到终止信号后，进程停止接受新请求，然后周期性检查活跃调用数；如果超过 draining 超时仍未归零，则强制退出，保证 Pod 不会永久挂起。

```mermaid
flowchart TD
Start(["进程启动"]) --> Accept["接受新请求"]
Accept --> Signal{"收到 SIGTERM/SIGINT?"}
Signal --> |否| Accept
Signal --> |是| StopAccept["拒绝新请求"]
StopAccept --> Loop{"活跃调用 > 0 ?"}
Loop --> |是| Wait["轮询等待 poll_interval_seconds"]
Wait --> Deadline{"到达 draining 截止时间?"}
Deadline --> |是| ForceExit["强制退出"]
Deadline --> |否| Loop
Loop --> |否| NormalExit["正常退出"]
```

**图表来源**
- [src/platform/src/as_platform/shell.py:46-103](file://src/platform/src/as_platform/shell.py#L46-L103)
- [src/platform/src/as_platform/__main__.py:347-374](file://src/platform/src/as_platform/__main__.py#L347-L374)

**章节来源**
- [src/platform/src/as_platform/shell.py:13-23](file://src/platform/src/as_platform/shell.py#L13-L23)
- [src/platform/src/as_platform/shell.py:46-103](file://src/platform/src/as_platform/shell.py#L46-L103)
- [src/platform/src/as_platform/__main__.py:347-374](file://src/platform/src/as_platform/__main__.py#L347-L374)

### 纯决策接口与规则匹配
`decide()` 是内核路由策略的核心，也是测试驱动开发的关键接缝。它接收一个仅包含 Call-ID、主被叫号码和到达时间的请求对象，以及一个不可变的规则集，返回决策结果。规则匹配遵循以下顺序：
1. 对主被叫号码进行标准化。
2. 遍历规则，按 match_field 选择比较字段。
3. 支持 prefix 与 regex 两种模式。
4. 按动作优先级 BLOCK > TRANSLATE > FORWARD。
5. 同一动作下，更长前缀更具体；正则特异性为 0。
6. 平局时按 rule_id 升序确定最终规则。

```mermaid
flowchart TD
Enter(["decide(request, rules)"]) --> Normalize["标准化 called_number 与 calling_number"]
Normalize --> Match["rules.match(calling, called)"]
Match --> NoMatch{"未命中任何规则?"}
NoMatch --> |是| NotFound["返回 NOT_FOUND"]
NoMatch --> |否| BlockCheck{"命中规则是否为 BLOCK?"}
BlockCheck --> |是| Decline["返回 DECLINE"]
BlockCheck --> |否| TranslateCheck{"命中规则是否为 TRANSLATE?"}
TranslateCheck --> |是| Translate["返回 TRANSLATE + target"]
TranslateCheck --> |否| Forward["返回 FORWARD + target 或 called"]
```

**图表来源**
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/platform/src/as_platform/decision/rules.py:113-156](file://src/platform/src/as_platform/decision/rules.py#L113-L156)

**章节来源**
- [src/platform/src/as_platform/decision/decide.py:13-23](file://src/platform/src/as_platform/decision/decide.py#L13-L23)
- [src/platform/src/as_platform/decision/decide.py:33-81](file://src/platform/src/as_platform/decision/decide.py#L33-L81)
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/platform/src/as_platform/decision/rules.py:13-35](file://src/platform/src/as_platform/decision/rules.py#L13-L35)
- [src/platform/src/as_platform/decision/rules.py:48-61](file://src/platform/src/as_platform/decision/rules.py#L48-L61)
- [src/platform/src/as_platform/decision/rules.py:113-156](file://src/platform/src/as_platform/decision/rules.py#L113-L156)

### SIP 运行时服务与用例装配
`SipStackService` 是共享 AS 进程中承载 SIP 监听、跨 leg 控制器、检查点与恢复能力的运行时服务。它从环境变量决定：
- 是否启用 reSIProcate 监听。
- 是否使用 Redis 状态存储，否则回退到内存存储。
- 是否加载规则集。
- UDP/TCP/TLS 端口与传输开关。
- 恢复用例名称、恢复 Call-Key 列表、是否在启动时尝试原生恢复。

当对话建立时，服务将检查点持久化、恢复跨 leg 控制器、增加活跃调用计数；对话结束时减少活跃调用计数。draining 期间，SIP 监听先停止接受新连接，随后 shell 等待活跃调用归零。

```mermaid
classDiagram
class SipStackService {
-ActiveCallSource _active_calls
-CallStateCheckpointRepository _repository
-SipStackServiceConfig _config
-TransportIngressGate _gate
-RuleSet _rules
-CallController _call_controller
-TraceSink _trace_sink
+from_env(active_calls, trace_sink) SipStackService | None
+start() void
+stop() void
+call_controller CallController
+listen_port int
}
class ResipRuntimeListener {
+start() void
+stop() void
+port int
+call_controller CallController
}
class CallStateRecovery {
+schedule_restore(case, keys, callback) void
+stop_native_recovery_sessions() void
}
class RecoveryCoordinator {
+schedule_restore(case, keys, callback) void
+shutdown(wait) void
}
SipStackService --> ResipRuntimeListener : "创建并启动"
SipStackService --> CallStateRecovery : "使用"
SipStackService --> RecoveryCoordinator : "调度恢复"
```

**图表来源**
- [src/platform/src/as_platform/runtime/sip_stack_service.py:121-214](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L121-L214)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:338-379](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L338-L379)

**章节来源**
- [src/platform/src/as_platform/runtime/sip_stack_service.py:121-214](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L121-L214)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:276-325](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L276-L325)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:338-379](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L338-L379)

### 传输准入与健康端点
Transport 层回答“是否接受该对端流量”，默认 fail-closed：空白名单不授权任何人。准入维度包括地址、端点 token、CIDR 和证书指纹；mTLS 场景下证书维度更强。`TransportSeam.reload` 返回新实例，使新旧策略可以在进程内共存，但实际安装证书和旋转连接属于后续栈绑定责任。

健康服务器提供三个路径：
- `/health/live`：简单存活探测。
- `/health/ready`：基于进程壳是否仍接受新请求。
- `/metrics`：Prometheus 文本格式指标快照。

```mermaid
flowchart TD
Peer["对端连接"] --> Identity["构造 PeerIdentity"]
Identity --> Policy["读取 TransportSeam.peer_policy"]
Policy --> Check{"允许地址/端点/CIDR 或证书指纹?"}
Check --> |是| Allow["允许接入"]
Check --> |否| Deny["拒绝接入"]
```

**图表来源**
- [src/platform/src/as_platform/sip/transport.py:146-155](file://src/platform/src/as_platform/sip/transport.py#L146-L155)
- [src/platform/src/as_platform/sip/transport.py:261-310](file://src/platform/src/as_platform/sip/transport.py#L261-L310)
- [src/platform/src/as_platform/runtime/health.py:64-86](file://src/platform/src/as_platform/runtime/health.py#L64-L86)

**章节来源**
- [src/platform/src/as_platform/sip/transport.py:13-34](file://src/platform/src/as_platform/sip/transport.py#L13-L34)
- [src/platform/src/as_platform/sip/transport.py:108-155](file://src/platform/src/as_platform/sip/transport.py#L108-L155)
- [src/platform/src/as_platform/sip/transport.py:261-310](file://src/platform/src/as_platform/sip/transport.py#L261-L310)
- [src/platform/src/as_platform/runtime/health.py:39-101](file://src/platform/src/as_platform/runtime/health.py#L39-L101)

### 状态存储抽象
`StateStore` 是运行时状态的替换接口。所有运行时键都带命名空间 `as`，并通过 `build_key(case, kind, entity_id)` 生成。实现必须满足：
- get/set/delete/expire 四个操作。
- set 与 delete 幂等，便于 Redis 脑裂窗口重放。
- 运行时键必须有 TTL，无 TTL 的键应视为治理数据而非运行时数据。

当前装配路径中，SipStackService 优先使用 Redis 实现，若不可用则回退到内存实现。

**章节来源**
- [src/platform/src/as_platform/state/store.py:13-41](file://src/platform/src/as_platform/state/store.py#L13-L41)
- [src/platform/src/as_platform/state/store.py:44-84](file://src/platform/src/as_platform/state/store.py#L44-L84)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:182-187](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L182-L187)

### 健康、指标与遥测
`__main__.py` 启动一个后台指标循环，每 15 秒读取活跃调用数、计算是否可缩容、探测 Redis 可用性，并把指标快照交给遥测 sink。健康服务器通过 `is_ready=shell.accepts_new_requests` 反映 draining 状态。

指标体系目前只有 counter 与 gauge，没有 histogram，因此不能据此得出延迟或吞吐结论。当前 OTLP 导出队列存在，但 exporter 仍是 NoOpExporter，真实 OTLP 后端接线尚未完成。

```mermaid
flowchart TD
Tick["每 15 秒"] --> Active["读取活跃调用数"]
Active --> Downscale["计算可缩容标志"]
Downscale --> RedisProbe{"REDIS_URL 非空?"}
RedisProbe --> |是| ProbeRedis["探测 Redis 可用性"]
RedisProbe --> |否| SkipRedis["跳过 state_store_available"]
ProbeRedis --> Snapshot["生成指标快照"]
SkipRedis --> Snapshot
Snapshot --> Export["发送到 BoundedQueueSink"]
```

**图表来源**
- [src/platform/src/as_platform/__main__.py:123-179](file://src/platform/src/as_platform/__main__.py#L123-L179)
- [src/platform/src/as_platform/telemetry/metrics.py:313-338](file://src/platform/src/as_platform/telemetry/metrics.py#L313-L338)
- [src/platform/src/as_platform/runtime/health.py:64-86](file://src/platform/src/as_platform/runtime/health.py#L64-L86)

**章节来源**
- [src/platform/src/as_platform/__main__.py:123-179](file://src/platform/src/as_platform/__main__.py#L123-L179)
- [src/platform/src/as_platform/__main__.py:287-300](file://src/platform/src/as_platform/__main__.py#L287-L300)
- [src/platform/src/as_platform/telemetry/metrics.py:13-42](file://src/platform/src/as_platform/telemetry/metrics.py#L13-L42)
- [src/platform/src/as_platform/telemetry/metrics.py:112-181](file://src/platform/src/as_platform/telemetry/metrics.py#L112-L181)
- [src/platform/src/as_platform/telemetry/metrics.py:313-338](file://src/platform/src/as_platform/telemetry/metrics.py#L313-L338)

### 调用追踪配置
调用追踪默认关闭，开启时需要 PostgreSQL DSN。配置加载阶段会对保留天数、清理间隔和废弃超时做边界校验；校验失败会抛出异常，阻止进程启动，而不是静默采用错误策略。开启后，捕获路径使用缓冲 sink，写入与清理分别运行在独立的守护线程上，各自拥有数据库连接实例以避免并发问题。

**章节来源**
- [src/platform/src/as_platform/trace/env.py:13-24](file://src/platform/src/as_platform/trace/env.py#L13-L24)
- [src/platform/src/as_platform/trace/env.py:91-127](file://src/platform/src/as_platform/trace/env.py#L91-L127)
- [src/platform/src/as_platform/__main__.py:182-238](file://src/platform/src/as_platform/__main__.py#L182-L238)

## 依赖关系分析
platform 内核的依赖方向是单向且有意收敛的：
- 进程入口依赖 shell、SIP 服务、健康服务、指标与追踪配置。
- SIP 服务依赖 decision、transport、state、metrics 与 trace。
- decision 只依赖 rules，不依赖网络、时钟或全局状态。
- transport 只提供准入判断与 TLS 配置模型，不实现握手。
- state 只定义 Protocol 与键命名空间。
- metrics 只定义指标名称、注册表与 Prometheus 渲染。

```mermaid
graph LR
__main__["__main__.py"] --> shell["shell.py"]
__main__ --> sip["sip_stack_service.py"]
__main__ --> health["health.py"]
__main__ --> metrics["telemetry/metrics.py"]
__main__ --> trace_env["trace/env.py"]
sip --> decide["decision/decide.py"]
sip --> rules["decision/rules.py"]
sip --> transport["sip/transport.py"]
sip --> state_if["state/store.py"]
sip --> metrics
decide --> rules
```

**图表来源**
- [src/platform/src/as_platform/__main__.py:241-399](file://src/platform/src/as_platform/__main__.py#L241-L399)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:121-214](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L121-L214)
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/platform/src/as_platform/decision/rules.py:113-156](file://src/platform/src/as_platform/decision/rules.py#L113-L156)
- [src/platform/src/as_platform/sip/transport.py:108-155](file://src/platform/src/as_platform/sip/transport.py#L108-L155)
- [src/platform/src/as_platform/state/store.py:44-84](file://src/platform/src/as_platform/state/store.py#L44-L84)
- [src/platform/src/as_platform/telemetry/metrics.py:112-181](file://src/platform/src/as_platform/telemetry/metrics.py#L112-L181)
- [src/platform/src/as_platform/trace/env.py:91-127](file://src/platform/src/as_platform/trace/env.py#L91-L127)

**章节来源**
- [README.md:360-379](file://README.md#L360-L379)
- [src/platform/pyproject.toml:30-43](file://src/platform/pyproject.toml#L30-L43)

## 性能考虑
当前代码明确不提供容量、CPS、CAPS、BHCA、并发度、吞吐或延迟结论。指标类型只有 counter 与 gauge，没有 histogram；`/metrics` 端点存在，但标准部署缺少 Prometheus scrape 注解与 ServiceMonitor/PodMonitor 模板，因此不能断言外部监控系统已经能采集这些系列。O1 容量目标仍处于未解决状态。

此外，指标导出走有界队列，队列溢出时会记录丢弃计数；但当前 OTLP exporter 是 NoOpExporter，真实远端导出尚未完成。调用追踪开启后会引入缓冲、写入线程与清理线程，但这些能力默认关闭，不应被视为生产默认负载。

[本节为通用性能说明，不直接分析具体文件]

## 故障排查指南
- **进程无法启动**：检查 `AS_HEALTH_PORT`、`AS_ENABLE_SIP_RUNTIME`、`OTEL_EXPORTER_OTLP_ENDPOINT`、`AS_CALL_TRACE_ENABLED` 等环境变量；SIP 运行时启用但 native 扩展缺失会映射为退出码 2。
- **draining 超时**：确认活跃调用是否正确递增和递减；检查 SIP 对话建立与终止回调是否触发；查看 `as_active_calls` 是否随会话变化。
- **健康端点不可用**：确认 `AS_HEALTH_PORT` 已设置且未被 `--no-health-server` 禁用；`/health/ready` 在 draining 期间返回 503。
- **Redis 状态不可用**：当 `REDIS_URL` 为空时，`as_state_store_available` 系列不存在而不是 0；启用 Redis 后需检查 DSN、Sentinel 变量拼写与连通性。
- **传输准入全部拒绝**：检查 peer allowlist、证书指纹、CIDR 与 mTLS 配置；空策略默认拒绝所有对端。
- **指标未上报**：确认指标循环已启动、sink 未持续丢弃事件；注意当前 OTLP 导出为 NoOpExporter，Prometheus scrape 仍需补充。
- **调用追踪未生效**：确认 `AS_CALL_TRACE_ENABLED` 显式开启，且提供了 `AS_TRACE_PG_DSN` 或 `CONFIG_DB_URL`；保留策略配置错误会阻止启动。

**章节来源**
- [src/platform/src/as_platform/__main__.py:241-399](file://src/platform/src/as_platform/__main__.py#L241-L399)
- [src/platform/src/as_platform/runtime/health.py:64-86](file://src/platform/src/as_platform/runtime/health.py#L64-L86)
- [src/platform/src/as_platform/runtime/sip_stack_service.py:164-180](file://src/platform/src/as_platform/runtime/sip_stack_service.py#L164-L180)
- [src/platform/src/as_platform/sip/transport.py:261-310](file://src/platform/src/as_platform/sip/transport.py#L261-L310)
- [src/platform/src/as_platform/telemetry/metrics.py:313-338](file://src/platform/src/as_platform/telemetry/metrics.py#L313-L338)
- [src/platform/src/as_platform/trace/env.py:91-127](file://src/platform/src/as_platform/trace/env.py#L91-L127)

## 结论
共享 AS 进程以 `__main__.py` 为装配中心，通过 `ProcessShell` 控制生命周期，通过 `SipStackService` 装配 SIP 监听、规则、传输准入、状态存储与恢复能力，通过 `decide()` 提供可测试的纯决策接口，并通过 `HealthServer`、`MetricsRegistry` 与追踪配置暴露健康、指标与遥测能力。

设计上的关键约束是：
- 决策必须是纯函数，禁止反向依赖 apps/services/testbed。
- Transport 与 StateStore 是可替换接缝，不是硬编码实现。
- 默认 fail-closed：空策略、未启用能力或未配置后端不应成为安全或稳定性漏洞。
- 当前 Helm 仍渲染单个 AS Deployment，“每个用例独立 Deployment”是目标形态。
- 指标与遥测接口存在不等于端到端可用；capacity 目标尚未解决。

理解这些边界，有助于在不改动内核契约的前提下，替换 SIP 栈绑定、状态后端、传输策略和业务用例，同时保持进程生命周期、draining 与可观测性的稳定行为。

[本节为总结性内容，不直接分析具体文件]