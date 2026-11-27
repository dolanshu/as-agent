# SIP/native 适配、B2BUA 控制与呼叫恢复

<cite>
**本文引用的文件**   
- [src/platform/native/README.md](file://src/platform/native/README.md)
- [src/platform/src/as_platform/sip/resip_runtime.py](file://src/platform/src/as_platform/sip/resip_runtime.py)
- [src/platform/src/as_platform/sip/resip_two_leg.py](file://src/platform/src/as_platform/sip/resip_two_leg.py)
- [src/platform/src/as_platform/sip/resip_recovery.py](file://src/platform/src/as_platform/sip/resip_recovery.py)
- [src/platform/src/as_platform/sip/call_controller.py](file://src/platform/src/as_platform/sip/call_controller.py)
- [src/platform/src/as_platform/state/call_checkpoint.py](file://src/platform/src/as_platform/state/call_checkpoint.py)
- [docs/architecture/adr/0022-resiprocate-b2bua-control.md](file://docs/architecture/adr/0022-resiprocate-b2bua-control.md)
- [docs/architecture/adr/0023-redis-call-state-checkpoint.md](file://docs/architecture/adr/0023-redis-call-state-checkpoint.md)
- [docs/architecture/adr/0031-native-structured-event-callback.md](file://docs/architecture/adr/0031-native-structured-event-callback.md)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与可观测性](#性能与可观测性)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)

## 引言
本文追踪 reSIProcate native 扩展、Python SIP 适配器、呼叫控制器、结构化事件和 checkpoint 恢复的端到端路径。仓库以 src/platform 为内核，apps/translation 与 apps/anti-fraud 为信令应用，config-service 与 console 为控制面服务；生产 SIP 栈依据 ADR-0019 选择 reSIProcate C++，Python 负责业务决策与跨腿协调。native 扩展不是 wheel 的一部分，需要单独构建；当前实现仍属于工程推进中的能力，ADR 明确区分“已接受的设计方向”和“尚未通过验收的实现”。

本仓是 as-agent-loop 独立实验仓，产品基线源自 3rdparty-as 的 R2612 文件快照；harness/ 编排与本轮实验范围不应被描述为产品品牌或生产部署事实。

## 项目结构
围绕本次目标，关键代码分布在：
- src/platform/native：reSIProcate 原生扩展（resip_runtime、resip_two_leg、resip_recovery）。
- src/platform/src/as_platform/sip：Python 侧 SIP 适配层、入站网关、呼叫控制器、恢复会话包装器。
- src/platform/src/as_platform/state：checkpoint 数据模型、序列化、TTL 与 owner fencing 边界。
- docs/architecture/adr：B2BUA 控制、Redis checkpoint、结构化事件回调等设计约束。

```mermaid
graph TB
subgraph "原生扩展"
N_RUNTIME["resip_runtime<br/>SIP 栈 + DUM"]
N_TWOLEG["resip_two_leg<br/>最小两腿探针"]
N_RECOVERY["resip_recovery<br/>RecoveryTU 会话"]
end
subgraph "Python 适配层"
P_RUNTIME["ResipRuntimeListener<br/>入站 + 事件回调"]
P_TWOLEG["load_resip_two_leg_extension"]
P_RECOVERY["RecoveryStackSession"]
P_CONTROLLER["CallController<br/>跨腿关联"]
P_CHECKPOINT["CallStateCheckpointRepository<br/>TTL + 版本 + 所有者围栏"]
end
subgraph "外部存储"
REDIS["Redis<br/>调用状态 checkpoint"]
end
N_RUNTIME --> P_RUNTIME
N_TWOLEG --> P_TWOLEG
N_RECOVERY --> P_RECOVERY
P_RUNTIME --> P_CONTROLLER
P_RECOVERY --> P_CHECKPOINT
P_CHECKPOINT --> REDIS
```

**图示来源**
- [src/platform/native/README.md:22-57](file://src/platform/native/README.md#L22-L57)
- [src/platform/src/as_platform/sip/resip_runtime.py:13-55](file://src/platform/src/as_platform/sip/resip_runtime.py#L13-L55)
- [src/platform/src/as_platform/sip/resip_two_leg.py:13-52](file://src/platform/src/as_platform/sip/resip_two_leg.py#L13-L52)
- [src/platform/src/as_platform/sip/resip_recovery.py:13-53](file://src/platform/src/as_platform/sip/resip_recovery.py#L13-L53)
- [src/platform/src/as_platform/sip/call_controller.py:13-27](file://src/platform/src/as_platform/sip/call_controller.py#L13-L27)
- [src/platform/src/as_platform/state/call_checkpoint.py:13-36](file://src/platform/src/as_platform/state/call_checkpoint.py#L13-L36)

**章节来源**
- [src/platform/native/README.md:15-57](file://src/platform/native/README.md#L15-L57)
- [src/platform/src/as_platform/sip/resip_runtime.py:13-55](file://src/platform/src/as_platform/sip/resip_runtime.py#L13-L55)
- [src/platform/src/as_platform/sip/resip_two_leg.py:13-52](file://src/platform/src/as_platform/sip/resip_two_leg.py#L13-L52)
- [src/platform/src/as_platform/sip/resip_recovery.py:13-53](file://src/platform/src/as_platform/sip/resip_recovery.py#L13-L53)
- [src/platform/src/as_platform/sip/call_controller.py:13-27](file://src/platform/src/as_platform/sip/call_controller.py#L13-L27)
- [src/platform/src/as_platform/state/call_checkpoint.py:13-36](file://src/platform/src/as_platform/state/call_checkpoint.py#L13-L36)

## 核心组件
- reSIProcate native 扩展：提供 SipStack/DUM 运行期、UDP/TCP/TLS 监听、DUM 回调入口，以及最小两腿转发和 RecoveryTU 会话能力。
- Python SIP 适配器：ResipRuntimeListener 把 native on_invite 接入 ingress gate、decide() 和 CallController，并承载结构化事件回调。
- 呼叫控制器：纯内存跨腿映射，把决策结果转换为 StartOutboundInvite / RejectInboundLeg / PropagateOutboundFailure。
- Checkpoint 模型：CallStateCheckpoint 保存两条已建立对话腿的必要字段，支持 schema version、owner_generation、committed 标记和 TTL。
- 恢复会话：RecoveryStackSession 从 checkpoint 启动一个独立的 native 恢复栈，用于测试和恢复路径验证。

**章节来源**
- [src/platform/native/README.md:22-57](file://src/platform/native/README.md#L22-L57)
- [src/platform/src/as_platform/sip/resip_runtime.py:260-458](file://src/platform/src/as_platform/sip/resip_runtime.py#L260-L458)
- [src/platform/src/as_platform/sip/call_controller.py:119-275](file://src/platform/src/as_platform/sip/call_controller.py#L119-L275)
- [src/platform/src/as_platform/state/call_checkpoint.py:124-153](file://src/platform/src/as_platform/state/call_checkpoint.py#L124-L153)
- [src/platform/src/as_platform/sip/resip_recovery.py:88-184](file://src/platform/src/as_platform/sip/resip_recovery.py#L88-L184)

## 架构总览
ADR-0022 决定使用 reSIProcate SipStack 作为传输与事务处理层，DUM 作为 UA/dialog/InviteSession 层，并在其上增加产品级 CallController 做跨腿 B2BUA 控制。ADR-0023 决定用 Redis 持久化“必要的应用层呼叫状态”，不序列化整个 SipStack/DUM 对象。ADR-0031 把结构化 native→Python 回调设为产品事件通道，替代仅靠 stdout 的可观测路径。

```mermaid
sequenceDiagram
participant Peer as "对端 SIP 终端"
participant Stack as "reSIProcate SipStack/DUM"
participant Adapter as "ResipRuntimeListener"
participant Gate as "TransportIngressGate"
participant Decision as "decide()"
participant Controller as "CallController"
participant Trace as "TraceSink"
participant Redis as "Redis"
Peer->>Stack : "收到 INVITE"
Stack->>Adapter : "on_invite(peer_dict, sip_summary)"
Adapter->>Gate : "检查明文/TLS/白名单"
alt 入站拒绝
Gate-->>Adapter : "拒绝"
Adapter-->>Peer : "403/策略码"
else 允许进入
Adapter->>Decision : "to_decision_request(view, received_at)"
Decision-->>Adapter : "Decision"
Adapter->>Controller : "on_inbound_invite_from_decision"
Controller-->>Adapter : "StartOutboundInvite / RejectInboundLeg"
Adapter->>Trace : "记录入站消息"
Adapter-->>Stack : "继续或返回状态码"
Note over Adapter,Redis : "后续由恢复路径写入 Redis checkpoint"
end
```

**图示来源**
- [src/platform/src/as_platform/sip/resip_runtime.py:408-458](file://src/platform/src/as_platform/sip/resip_runtime.py#L408-L458)
- [src/platform/src/as_platform/sip/call_controller.py:134-180](file://src/platform/src/as_platform/sip/call_controller.py#L134-L180)
- [docs/architecture/adr/0022-resiprocate-b2bua-control.md:39-47](file://docs/architecture/adr/0022-resiprocate-b2bua-control.md#L39-L47)
- [docs/architecture/adr/0023-redis-call-state-checkpoint.md:36-57](file://docs/architecture/adr/0023-redis-call-state-checkpoint.md#L36-L57)

## 详细组件分析

### reSIProcate native 扩展加载与 SIP 监听
resip_runtime 扩展在运行时按环境变量 AS_RESIP_RUNTIME_BUILD 查找 _resip_runtime 动态库；若未构建则抛出明确错误。ResipRuntimeListener.start 会：
- 加载 extension。
- 绑定 overlap hook 以支持证书重载。
- 根据 TransportSeam 生成 enable_udp/enable_tcp/enable_tls、TLS 客户端证书请求、bind_address、advertised_address、端口等配置。
- 注册 on_invite、established、terminated 和 structured event callback。

```mermaid
flowchart TD
Start(["启动 ResipRuntimeListener"]) --> LoadExt["加载 _resip_runtime 扩展"]
LoadExt --> ExtFound{"扩展是否存在？"}
ExtFound --> |否| RaiseError["抛出扩展未构建错误"]
ExtFound --> |是| BuildConfig["构造 transport_config"]
BuildConfig --> AttachHook["附加证书重载钩子"]
AttachHook --> StartNative["extension.start(on_invite, config, established, terminated, on_event)"]
StartNative --> Ports["读取 UDP/TCP/TLS 端口"]
Ports --> Ready(["监听就绪"])
```

**图示来源**
- [src/platform/src/as_platform/sip/resip_runtime.py:124-145](file://src/platform/src/as_platform/sip/resip_runtime.py#L124-L145)
- [src/platform/src/as_platform/sip/resip_runtime.py:628-666](file://src/platform/src/as_platform/sip/resip_runtime.py#L628-L666)
- [src/platform/native/README.md:22-40](file://src/platform/native/README.md#L22-L40)

**章节来源**
- [src/platform/src/as_platform/sip/resip_runtime.py:124-145](file://src/platform/src/as_platform/sip/resip_runtime.py#L124-L145)
- [src/platform/src/as_platform/sip/resip_runtime.py:378-406](file://src/platform/src/as_platform/sip/resip_runtime.py#L378-L406)
- [src/platform/src/as_platform/sip/resip_runtime.py:628-677](file://src/platform/src/as_platform/sip/resip_runtime.py#L628-L677)
- [src/platform/native/README.md:22-40](file://src/platform/native/README.md#L22-L40)

### 入站 INVITE 到呼叫控制器
ResipRuntimeListener._on_invite 是 native 回调入口：
1. 先执行 TLS-only、明文拒绝、peer 白名单等 ingress gate 检查。
2. 将 native 提供的 sip_summary 转为 SipRequestView。
3. 捕获入站消息到 TraceSink。
4. 调用 decide()，再通过 _hooked_decision 支持 AS_SIP_ROUTE_HOOK 路由覆盖。
5. 交给 CallController.on_inbound_invite_from_decision，得到 StartOutboundInvite 或 RejectInboundLeg。
6. 将 effect 映射回 native 回调返回值：继续转发或返回 SIP 状态码。

```mermaid
flowchart TD
OnInvite["_on_invite(peer_dict, sip_summary)"] --> Ingress["ingress gate 检查"]
Ingress --> Denied{"是否拒绝？"}
Denied --> |是| ReturnDeny["返回 403 或策略状态码"]
Denied --> |否| ToView["sip_summary → SipRequestView"]
ToView --> Capture["记录入站 trace"]
Capture --> Decide["decide(to_decision_request, rules)"]
Decide --> Hook["AS_SIP_ROUTE_HOOK 可选覆盖"]
Hook --> Controller["CallController.on_inbound_invite_from_decision"]
Controller --> Effect{"effect 类型？"}
Effect --> |RejectInboundLeg| ReturnReject["返回拒绝状态码"]
Effect --> |StartOutboundInvite| ReturnForward["返回继续转发"]
```

**图示来源**
- [src/platform/src/as_platform/sip/resip_runtime.py:408-458](file://src/platform/src/as_platform/sip/resip_runtime.py#L408-L458)
- [src/platform/src/as_platform/sip/resip_runtime.py:185-208](file://src/platform/src/as_platform/sip/resip_runtime.py#L185-L208)
- [src/platform/src/as_platform/sip/call_controller.py:134-180](file://src/platform/src/as_platform/sip/call_controller.py#L134-L180)

**章节来源**
- [src/platform/src/as_platform/sip/resip_runtime.py:408-458](file://src/platform/src/as_platform/sip/resip_runtime.py#L408-L458)
- [src/platform/src/as_platform/sip/resip_runtime.py:185-208](file://src/platform/src/as_platform/sip/resip_runtime.py#L185-L208)
- [src/platform/src/as_platform/sip/call_controller.py:134-180](file://src/platform/src/as_platform/sip/call_controller.py#L134-L180)

### 结构化事件回调与出站捕获
ADR-0031 把结构化 native→Python 回调设为产品事件通道。ResipRuntimeListener._on_event：
- 解析 event、direction、method、status、call_id、inbound_call_id、outbound_call_id、raw。
- 输出 REQ-NF-13 形状的结构化日志。
- 当 raw 存在时，通过 _emit_trace_message 写入 call-trace sink。
- 当 event 为 RESIP_RUNTIME_LEG_TERMINATED 时，触发 leg 终止清理、trace call_end 和 controller correlation drop。

```mermaid
sequenceDiagram
participant Native as "native 扩展"
participant Listener as "ResipRuntimeListener._on_event"
participant Log as "NF-13 日志"
participant Trace as "TraceSink"
participant Controller as "CallController"
Native->>Listener : "event dict"
Listener->>Log : "结构化 NF-13 记录"
alt 携带 raw 文本
Listener->>Trace : "record_message(direction, call_id, method, raw)"
end
alt LEG_TERMINATED
Listener->>Trace : "record_call_end(call_id)"
Listener->>Controller : "on_leg_terminated(LegId)"
end
```

**图示来源**
- [docs/architecture/adr/0031-native-structured-event-callback.md:57-84](file://docs/architecture/adr/0031-native-structured-event-callback.md#L57-L84)
- [src/platform/src/as_platform/sip/resip_runtime.py:460-520](file://src/platform/src/as_platform/sip/resip_runtime.py#L460-L520)
- [src/platform/src/as_platform/sip/resip_runtime.py:546-572](file://src/platform/src/as_platform/sip/resip_runtime.py#L546-L572)

**章节来源**
- [docs/architecture/adr/0031-native-structured-event-callback.md:57-106](file://docs/architecture/adr/0031-native-structured-event-callback.md#L57-L106)
- [src/platform/src/as_platform/sip/resip_runtime.py:460-520](file://src/platform/src/as_platform/sip/resip_runtime.py#L460-L520)
- [src/platform/src/as_platform/sip/resip_runtime.py:546-572](file://src/platform/src/as_platform/sip/resip_runtime.py#L546-L572)

### 呼叫控制器与跨腿关联
CallController 维护 inbound/outbound 两个 LegId 的语义映射：
- on_inbound_invite_from_decision：根据 decision 决定 REJECT 或 FORWARD。
- on_outbound_response：首次看到 outbound leg 时建立 inbound↔outbound 关联；最终非 2xx 响应按 REQ-F-10 映射回上游。
- on_leg_terminated：清理 inbound 或 outbound 关联。
- restore_from_checkpoint：从已建立的 two-leg checkpoint 重建内存关联。
- route_in_dialog_bye：为恢复后的 upstream BYE 提供下游 target。

```mermaid
classDiagram
class LegId {
+string call_id
}
class CallCorrelation {
+LegId inbound
+LegId outbound
}
class StartOutboundInvite {
+LegId inbound
+string route_target
}
class RejectInboundLeg {
+LegId inbound
+int sip_status
}
class PropagateOutboundFailure {
+LegId inbound
+LegId outbound
+int sip_status
}
class CallController {
-dict by_inbound
-dict inbound_for_outbound
+on_inbound_invite_from_decision(inbound, decision)
+on_outbound_response(outbound, status_code, is_final, inbound)
+on_leg_terminated(leg)
+restore_from_checkpoint(checkpoint)
+route_in_dialog_bye(inbound_call_id)
}
CallController --> LegId : "使用"
CallController --> CallCorrelation : "产生"
CallController --> StartOutboundInvite : "返回"
CallController --> RejectInboundLeg : "返回"
CallController --> PropagateOutboundFailure : "返回"
```

**图示来源**
- [src/platform/src/as_platform/sip/call_controller.py:43-83](file://src/platform/src/as_platform/sip/call_controller.py#L43-L83)
- [src/platform/src/as_platform/sip/call_controller.py:119-275](file://src/platform/src/as_platform/sip/call_controller.py#L119-L275)

**章节来源**
- [src/platform/src/as_platform/sip/call_controller.py:43-83](file://src/platform/src/as_platform/sip/call_controller.py#L43-L83)
- [src/platform/src/as_platform/sip/call_controller.py:119-275](file://src/platform/src/as_platform/sip/call_controller.py#L119-L275)

### Checkpoint 模型与 Redis 持久化
CallStateCheckpoint 只保存“已建立”的两条对话腿必要信息，不包含完整 SIP 消息、事务状态、媒体或 DUM 句柄。它包含：
- uas_leg、uac_leg：Call-ID、tag、URI、remote_target、route_set、CSeq。
- extensions：命名空间化的单值头字段扩展点。
- owner_generation：所有者代次，用于 takeover fencing。
- committed：表示该 checkpoint 已通过 durable write 确认。
- schema_version：v1/v2 兼容解码。

CallStateCheckpointRepository.save/save_if_generation/load 通过 StateStore 写 TTL key；CallCheckpointCommit 提供 generation bump 和 committed 标记；CallCheckpointLifecycle 提供 TTL renewal 和 terminal delete。

```mermaid
flowchart TD
Build["构建 CallStateCheckpoint"] --> Validate["校验 legs/extensions/size/version"]
Validate --> Encode["JSON 编码"]
Encode --> Save["StateStore.set(key, value, ttl)"]
Save --> Ack{"durable acknowledgement？"}
Ack --> |是| MarkCommitted["mark_committed()"]
Ack --> |否| KeepUncommitted["保持 committed=False"]
MarkCommitted --> SideEffect["允许依赖 checkpoint 的 SIP 副作用"]
KeepUncommitted --> BlockSideEffect["禁止依赖 checkpoint 的 SIP 副作用"]
```

**图示来源**
- [src/platform/src/as_platform/state/call_checkpoint.py:124-153](file://src/platform/src/as_platform/state/call_checkpoint.py#L124-L153)
- [src/platform/src/as_platform/state/call_checkpoint.py:293-312](file://src/platform/src/as_platform/state/call_checkpoint.py#L293-L312)
- [src/platform/src/as_platform/state/call_checkpoint.py:507-566](file://src/platform/src/as_platform/state/call_checkpoint.py#L507-L566)
- [src/platform/src/as_platform/state/call_checkpoint.py:569-641](file://src/platform/src/as_platform/state/call_checkpoint.py#L569-L641)
- [docs/architecture/adr/0023-redis-call-state-checkpoint.md:36-57](file://docs/architecture/adr/0023-redis-call-state-checkpoint.md#L36-L57)

**章节来源**
- [src/platform/src/as_platform/state/call_checkpoint.py:124-153](file://src/platform/src/as_platform/state/call_checkpoint.py#L124-L153)
- [src/platform/src/as_platform/state/call_checkpoint.py:293-312](file://src/platform/src/as_platform/state/call_checkpoint.py#L293-L312)
- [src/platform/src/as_platform/state/call_checkpoint.py:507-566](file://src/platform/src/as_platform/state/call_checkpoint.py#L507-L566)
- [src/platform/src/as_platform/state/call_checkpoint.py:569-641](file://src/platform/src/as_platform/state/call_checkpoint.py#L569-L641)
- [docs/architecture/adr/0023-redis-call-state-checkpoint.md:36-57](file://docs/architecture/adr/0023-redis-call-state-checkpoint.md#L36-L57)

### 两腿 native 探针与最小 B2BUA 行为
resip_two_leg 扩展提供最小两腿路径：入站 INVITE 转发到 loopback peer，下游 486 映射回入站 486。Python 侧 resip_two_leg.py 负责按 AS_RESIP_TWO_LEG_BUILD 加载 _resip_two_leg 模块。这是 D9 研究模块的衍生，不是生产 adapter。

```mermaid
flowchart TD
Inbound["入站 INVITE"] --> TwoLeg["resip_two_leg 扩展"]
TwoLeg --> Outbound["出站 INVITE 到 loopback peer"]
Outbound --> Downstream["下游响应"]
Downstream --> Map486{"是否为 486？"}
Map486 --> |是| Return486["返回入站 486"]
Map486 --> |否| Default["默认处理"]
```

**图示来源**
- [src/platform/native/README.md:42-57](file://src/platform/native/README.md#L42-L57)
- [src/platform/src/as_platform/sip/resip_two_leg.py:25-52](file://src/platform/src/as_platform/sip/resip_two_leg.py#L25-L52)

**章节来源**
- [src/platform/native/README.md:42-57](file://src/platform/native/README.md#L42-L57)
- [src/platform/src/as_platform/sip/resip_two_leg.py:25-52](file://src/platform/src/as_platform/sip/resip_two_leg.py#L25-L52)

### 恢复会话与 D10 恢复边界
RecoveryStackSession 从 CallStateCheckpoint 启动一个独立的 native RecoveryTU 栈，并把 checkpoint 字段写入临时 adapter 文件。它暴露 process/drain/send_upstream_200/status/stop 等方法，主要用于测试和恢复路径验证。

ADR-0022 与 ADR-0023 共同指出：
- SipStack 拥有传输、事务处理和事务定时器。
- DUM 拥有 dialog、InviteSession 和会话级行为。
- 当前证据不能证明 SipStack 事务或 DUM UAS 会话可从 Redis checkpoint 重建。
- D10 当前 acceptance 失败：fresh DUM UAS 对 same-dialog BYE 返回 481，且缺少公共 UAS rehydrate API。

```mermaid
sequenceDiagram
participant Test as "测试/恢复流程"
participant Repo as "CallStateCheckpointRepository"
participant Session as "RecoveryStackSession"
participant Native as "_resip_recovery"
participant Peer as "对端"
Test->>Repo : "load(case, call_key)"
Repo-->>Test : "CallStateCheckpoint"
Test->>Session : "start(checkpoint, listen_port)"
Session->>Native : "start(adapter_path, port)"
Native-->>Session : "handle"
Test->>Peer : "发送 same-dialog BYE"
Peer-->>Native : "BYE"
Native-->>Test : "status()/drain()/send_upstream_200()"
```

**图示来源**
- [src/platform/src/as_platform/sip/resip_recovery.py:88-184](file://src/platform/src/as_platform/sip/resip_recovery.py#L88-L184)
- [docs/architecture/adr/0022-resiprocate-b2bua-control.md:31-35](file://docs/architecture/adr/0022-resiprocate-b2bua-control.md#L31-L35)
- [docs/architecture/adr/0023-redis-call-state-checkpoint.md:22-34](file://docs/architecture/adr/0023-redis-call-state-checkpoint.md#L22-L34)

**章节来源**
- [src/platform/src/as_platform/sip/resip_recovery.py:88-184](file://src/platform/src/as_platform/sip/resip_recovery.py#L88-L184)
- [docs/architecture/adr/0022-resiprocate-b2bua-control.md:31-47](file://docs/architecture/adr/0022-resiprocate-b2bua-control.md#L31-L47)
- [docs/architecture/adr/0023-redis-call-state-checkpoint.md:22-57](file://docs/architecture/adr/0023-redis-call-state-checkpoint.md#L22-L57)

## 依赖关系分析
- native 扩展依赖 reSIProcate 的 libdum、libresip、librutil；Python 侧通过 importlib 动态加载扩展模块。
- ResipRuntimeListener 依赖 ingress gate、decision、CallController、TraceSink。
- CallController 依赖 CallStateCheckpoint 类型，但不直接持有 Redis；checkpoint 持久化由 state 层负责。
- RecoveryStackSession 依赖 CallStateCheckpoint 和 _resip_recovery 扩展。
- ADR-0022/0023/0031 分别约束 B2BUA 控制、checkpoint 方向和事件通道。

```mermaid
graph LR
EXT_RUNTIME["_resip_runtime"] --> RUNTIME_PY["resip_runtime.py"]
EXT_TWOLEG["_resip_two_leg"] --> TWOLEG_PY["resip_two_leg.py"]
EXT_RECOVERY["_resip_recovery"] --> RECOVERY_PY["resip_recovery.py"]
RUNTIME_PY --> CONTROLLER["call_controller.py"]
RUNTIME_PY --> TRACE["trace sink"]
RECOVERY_PY --> CHECKPOINT["state/call_checkpoint.py"]
CHECKPOINT --> REDIS["Redis"]
```

**图示来源**
- [src/platform/native/README.md:22-57](file://src/platform/native/README.md#L22-L57)
- [src/platform/src/as_platform/sip/resip_runtime.py:13-55](file://src/platform/src/as_platform/sip/resip_runtime.py#L13-L55)
- [src/platform/src/as_platform/sip/resip_two_leg.py:25-52](file://src/platform/src/as_platform/sip/resip_two_leg.py#L25-L52)
- [src/platform/src/as_platform/sip/resip_recovery.py:39-53](file://src/platform/src/as_platform/sip/resip_recovery.py#L39-L53)
- [src/platform/src/as_platform/state/call_checkpoint.py:472-566](file://src/platform/src/as_platform/state/call_checkpoint.py#L472-L566)

**章节来源**
- [src/platform/native/README.md:22-57](file://src/platform/native/README.md#L22-L57)
- [src/platform/src/as_platform/sip/resip_runtime.py:13-55](file://src/platform/src/as_platform/sip/resip_runtime.py#L13-L55)
- [src/platform/src/as_platform/sip/resip_two_leg.py:25-52](file://src/platform/src/as_platform/sip/resip_two_leg.py#L25-L52)
- [src/platform/src/as_platform/sip/resip_recovery.py:39-53](file://src/platform/src/as_platform/sip/resip_recovery.py#L39-L53)
- [src/platform/src/as_platform/state/call_checkpoint.py:472-566](file://src/platform/src/as_platform/state/call_checkpoint.py#L472-L566)

## 性能与可观测性
- 结构化事件回调运行在 DUM 回调线程上，必须遵循非阻塞纪律：有限工作、无 socket、通过非阻塞 seam fan-out，不得向 native 调用方抛出异常。
- TraceSink 写入失败不会变成 SIP 错误；broken consumer 或 broken sink 应被记录但隔离。
- NF-13 结构化日志由单一生产者路径输出，避免 stdout 探测与生产路径混用。
- 当前文档不给出吞吐、延迟或并发容量结论；O1 未解决，testbed 真实 socket 性能结果也不是运营商现网证据。

**章节来源**
- [docs/architecture/adr/0031-native-structured-event-callback.md:108-141](file://docs/architecture/adr/0031-native-structured-event-callback.md#L108-L141)
- [src/platform/src/as_platform/sip/resip_runtime.py:460-520](file://src/platform/src/as_platform/sip/resip_runtime.py#L460-L520)
- [src/platform/src/as_platform/sip/resip_runtime.py:574-621](file://src/platform/src/as_platform/sip/resip_runtime.py#L574-L621)

## 故障排查指南
- 扩展未构建：ResipRuntimeListener.start 会抛出 platform resip_runtime extension not built 错误；需先执行对应 make 目标。
- 明文接入被拒：当 tls_only 或 seam.tls.require_client_certificate 为真时，明文 transport 会被 ingress gate 拒绝。
- 路由钩子失败：AS_SIP_ROUTE_HOOK 模块导入或 route_target 返回非法值会记录异常并返回 500。
- 未知 outbound leg：CallController.on_outbound_response 在未关联 inbound 时会抛 ValueError。
- checkpoint 不合法：CallStateCheckpoint 构造、decode、extension namespace、header name、size、schema_version、state 等校验失败都会抛出 ValueError。
- 恢复路径 481：fresh DUM UAS 对 same-dialog BYE 返回 481，说明 UAS dialog rehydrate 尚未可用；D10 当前 acceptance 失败。

**章节来源**
- [src/platform/src/as_platform/sip/resip_runtime.py:628-637](file://src/platform/src/as_platform/sip/resip_runtime.py#L628-L637)
- [src/platform/src/as_platform/sip/resip_runtime.py:374-424](file://src/platform/src/as_platform/sip/resip_runtime.py#L374-L424)
- [src/platform/src/as_platform/sip/resip_runtime.py:447-452](file://src/platform/src/as_platform/sip/resip_runtime.py#L447-L452)
- [src/platform/src/as_platform/sip/call_controller.py:182-208](file://src/platform/src/as_platform/sip/call_controller.py#L182-L208)
- [src/platform/src/as_platform/state/call_checkpoint.py:135-153](file://src/platform/src/as_platform/state/call_checkpoint.py#L135-L153)
- [src/platform/src/as_platform/state/call_checkpoint.py:400-451](file://src/platform/src/as_platform/state/call_checkpoint.py#L400-L451)
- [docs/architecture/adr/0022-resiprocate-b2bua-control.md:31-35](file://docs/architecture/adr/0022-resiprocate-b2bua-control.md#L31-L35)

## 结论
当前仓库实现了 reSIProcate native 扩展与 Python SIP 适配器的可行性桥接，并通过 CallController 定义跨腿 B2BUA 控制边界，通过 CallStateCheckpoint 定义 Redis checkpoint 的数据契约，通过 ADR-0031 定义结构化事件回调。然而，这些能力并不等同于已完成的生产实现：
- SipStack/DUM 的事务与会话运行时不可直接序列化恢复。
- D10 当前 acceptance 失败，UAS rehydrate 和 product CallController two-leg recovery 仍未闭环。
- Redis checkpoint 方向已确定，但两腿原子提交、durable acknowledgement、fencing、failure policy 仍需设计与验收。
- 结构化事件回调是产品事件通道，但 raw text 是 best-effort，per-leg keying 意味着双 Call-ID 视图关联仍是开放问题。

因此，本文描述的端到端路径是当前工程推进中的“已接线接口与边界”，而不是“已验收的运营商生产事实”。