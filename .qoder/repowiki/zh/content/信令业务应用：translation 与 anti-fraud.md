# 信令业务应用：translation 与 anti-fraud

<cite>
**本文引用的文件**   
- [README.md](file://README.md)
- [src/apps/translation/README.md](file://src/apps/translation/README.md)
- [src/apps/anti-fraud/README.md](file://src/apps/anti-fraud/README.md)
- [src/apps/translation/src/as_translation/decision.py](file://src/apps/translation/src/as_translation/decision.py)
- [src/apps/translation/src/as_translation/outbound.py](file://src/apps/translation/src/as_translation/outbound.py)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py)
- [src/platform/src/as_platform/decision/decide.py](file://src/platform/src/as_platform/decision/decide.py)
- [src/platform/src/as_platform/decision/rules.py](file://src/platform/src/as_platform/decision/rules.py)
- [src/platform/src/as_platform/sip/call_controller.py](file://src/platform/src/as_platform/sip/call_controller.py)
- [src/platform/src/as_platform/state/redis_store.py](file://src/platform/src/as_platform/state/redis_store.py)
- [deploy/helm/templates/deployment.yaml](file://deploy/helm/templates/deployment.yaml)
- [deploy/helm/values.yaml](file://deploy/helm/values.yaml)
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
本文聚焦两个独立部署的信令业务用例：**号码翻译（translation）**与**反诈（anti-fraud）**。二者共享平台内核的决策接口、SIP 适配与状态存储抽象，但业务语义不同：
- translation 关注“被叫号码翻译 + 两腿 B2BUA 转发”。
- anti-fraud 关注“主叫速率/信誉筛查 + 单腿拒绝”，不发起第二条腿。

需要特别区分目标与现状：ADR-0002 的目标是“每个用例一个进程、一个 Deployment”；当前 Helm 模板确实按 `useCases` 列表渲染多个 Deployment，但 README 仍指出 Helm 在历史阶段曾渲染单个 AS Deployment，因此文档以代码和守护测试为事实依据，同时保留设计意图说明。

**章节来源**
- [README.md:25-102](file://README.md#L25-L102)
- [README.md:138-148](file://README.md#L138-L148)

## 项目结构
仓库以五个产品成员为骨架：platform 内核、translation 与 anti-fraud 信令应用、config-service 与 console 控制面服务。apps 不是 Web 前端，而是 SIP 信令业务引擎所在目录。

```mermaid
graph TB
subgraph "信令层<br/>src/apps/"
T["translation<br/>号码翻译"]
A["anti-fraud<br/>反诈"]
end
subgraph "平台内核<br/>src/platform/"
D["决策接口<br/>decide() / rules"]
C["SIP 调用控制器<br/>CallController"]
R["运行时状态存储<br/>RedisStateStore"]
end
subgraph "控制面<br/>src/services/"
CFG["config-service"]
CON["console"]
end
subgraph "数据面"
REDIS[("Redis")]
PG[("PostgreSQL")]
end
T --> D
A --> D
D --> C
C --> R
T -. "路由钩子" .-> C
A -. "计数注入" .-> D
CFG --> PG
R --> REDIS
```

**图示来源**
- [README.md:52-102](file://README.md#L52-L102)
- [src/platform/src/as_platform/decision/decide.py:13-23](file://src/platform/src/as_platform/decision/decide.py#L13-L23)
- [src/platform/src/as_platform/state/redis_store.py:13-26](file://src/platform/src/as_platform/state/redis_store.py#L13-L26)

**章节来源**
- [README.md:52-102](file://README.md#L52-L102)
- [README.md:360-392](file://README.md#L360-L392)

## 核心组件
| 组件 | 职责 | 是否含状态 | 关键约束 |
|---|---|---|---|
| `as_platform.decision.decide` | 纯函数决策入口，把请求与规则集映射为动作 | 否 | 无 socket、无时钟、无全局状态 |
| `as_platform.decision.rules` | 号码规范化、四维度规则匹配与优先级 | 否 | BLOCK > TRANSLATE > FORWARD；最长前缀优先；rule_id 平局决胜 |
| `as_platform.sip.CallController` | 入出双腿关联、FORWARD/REJECT 映射、出站失败回传 | 内存中临时关联 | 恢复由 checkpoint 单独处理 |
| `RedisStateStore` | Redis 键值持久化、TTL、Sentinel URL 解析 | 外部 Redis | 键名带用例命名空间，写操作幂等 |
| translation 决策模块 | 在内核 TRANSLATE 基础上重写被叫号码 | 否 | 不改 DECLINE/NOT_FOUND |
| anti-fraud 决策模块 | 在放行结果上叠加速率窗口限制 | 否 | 计数来自外部状态，本模块不读时钟 |

**章节来源**
- [src/platform/src/as_platform/decision/decide.py:33-80](file://src/platform/src/as_platform/decision/decide.py#L33-L80)
- [src/platform/src/as_platform/decision/rules.py:48-61](file://src/platform/src/as_platform/decision/rules.py#L48-L61)
- [src/platform/src/as_platform/sip/call_controller.py:119-126](file://src/platform/src/as_platform/sip/call_controller.py#L119-L126)
- [src/platform/src/as_platform/state/redis_store.py:121-147](file://src/platform/src/as_platform/state/redis_store.py#L121-L147)

## 架构总览
两个用例都遵循同一接入路径：SIP 消息进入 platform 内核，内核构造 `DecisionRequest`，调用 `decide()` 得到基础判决，再由用例自己的 `decide_call` 做二次加工，最后由 SIP 适配层决定应答或发起出站腿。

```mermaid
sequenceDiagram
participant SBC as "S-SBC"
participant AS as "AS 进程"
participant Core as "platform.decide()"
participant App as "业务 decide_call"
participant Ctrl as "CallController"
participant Store as "RedisStateStore"
SBC->>AS : "INVITE"
AS->>Core : "DecisionRequest(主叫,被叫)"
Core-->>App : "基础 Decision(FORWARD/TRANSLATE/DECLINE/NOT_FOUND)"
App->>Store : "读取/写入运行态(可选)"
App-->>Ctrl : "最终 Decision"
alt "放行"
Ctrl->>AS : "发起出站 INVITE"
else "拒绝"
Ctrl->>AS : "返回 SIP 拒绝码"
end
```

**图示来源**
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/platform/src/as_platform/sip/call_controller.py:94-107](file://src/platform/src/as_platform/sip/call_controller.py#L94-L107)
- [src/platform/src/as_platform/state/redis_store.py:221-272](file://src/platform/src/as_platform/state/redis_store.py#L221-L272)

**章节来源**
- [README.md:52-102](file://README.md#L52-L102)

## 详细组件分析

### 号码翻译（translation）

#### 决策模型
translation 的决策分为两层：
1. 内核 `decide()` 根据规则集判断是 BLOCK、TRANSLATE、FORWARD 还是 NOT_FOUND。
2. translation 专用 `decide_call` 只改写内核返回的 TRANSLATE 目标号码；DECLINE、NOT_FOUND 原样返回，避免把拒绝变成路由。

翻译规则使用“最长前缀优先”的匹配策略，并支持 strip_prefix 与 add_prefix 组合重写被叫号码。

```mermaid
flowchart TD
Start(["收到 DecisionRequest"]) --> Kernel["内核 decide()<br/>BLOCK/TRANSLATE/FORWARD/NOT_FOUND"]
Kernel --> Check{"action == TRANSLATE ?"}
Check --> |否| ReturnBase["直接返回内核判决"]
Check --> |是| Normalize["规范化被叫号码"]
Normalize --> FindRule["按最长前缀查找翻译规则"]
FindRule --> Rewrite["strip_prefix + add_prefix 重写"]
Rewrite --> ReturnTranslate["返回 TRANSLATE + 新 target"]
```

**图示来源**
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/apps/translation/src/as_translation/decision.py:111-144](file://src/apps/translation/src/as_translation/decision.py#L111-L144)
- [src/apps/translation/src/as_translation/decision.py:59-108](file://src/apps/translation/src/as_translation/decision.py#L59-L108)

#### SIP 行为
- 对 S-SBC 终结 trunk INVITE（UAS）。
- 应用翻译与路由决策后，用新的 Call-ID 经 S-SBC 发起新的 INVITE（UAC），形成两腿 B2BUA。
- outbound 通过 `route_target` 钩子选择下一跳主机与 scheme（udp/tcp 用 `sip:`，tls 用 `sips:`），并在 TRANSLATE 时再次应用翻译规则。

```mermaid
sequenceDiagram
participant SBC as "S-SBC"
participant Translation as "translation 进程"
participant Outbound as "outbound.route_target"
participant NextHop as "下一跳"
SBC->>Translation : "入腿 INVITE"
Translation->>Translation : "decide_call() 翻译被叫"
Translation->>Outbound : "根据 transport 生成 sip : /sips URI"
Outbound-->>Translation : "出站 URI"
Translation->>NextHop : "新 Call-ID 的出站 INVITE"
```

**图示来源**
- [src/apps/translation/README.md:15-23](file://src/apps/translation/README.md#L15-L23)
- [src/apps/translation/src/as_translation/outbound.py:68-100](file://src/apps/translation/src/as_translation/outbound.py#L68-L100)

#### 状态使用
translation 本身是纯函数决策模块，不持有会话计数；其“会话状态”经 platform 的 StateStore seam 落 Redis。翻译规则可来自环境变量中的 JSON，也可由 config-service 交付的规则版本加载。

**章节来源**
- [src/apps/translation/README.md:25-38](file://src/apps/translation/README.md#L25-L38)
- [src/apps/translation/src/as_translation/outbound.py:31-52](file://src/apps/translation/src/as_translation/outbound.py#L31-L52)

#### 配置输入
| 配置项 | 作用 | 说明 |
|---|---|---|
| `AS_TRANSLATION_RULES_JSON` | 内联翻译规则列表 | 每条规则包含 rule_id、prefix、strip_prefix、add_prefix |
| `AS_SIP_NEXT_HOP` | 出站下一跳主机或完整 URI | 可为 `sip:` / `sips:` |
| `AS_SIP_NEXT_HOP_PORT` | 非 TLS 下一跳端口 | 默认 5060 |
| `AS_SIP_NEXT_HOP_TLS_PORT` | TLS 下一跳端口 | 默认 5061 |
| `AS_RULESET_JSON` / `AS_CONFIG_BUNDLE_PATH` | 内核规则集 | 决定 FORWARD/TRANSLATE/DECLINE/NOT_FOUND |

**章节来源**
- [src/apps/translation/src/as_translation/outbound.py:31-65](file://src/apps/translation/src/as_translation/outbound.py#L31-L65)
- [README.md:274-287](file://README.md#L274-L287)

#### 独立部署单元
Helm 的 `useCases` 列表包含 `translation`，模板对其迭代渲染独立 Deployment；容器名、标签、资源、健康探针、draining 生命周期均按 use case 隔离。

**章节来源**
- [deploy/helm/values.yaml:96-133](file://deploy/helm/values.yaml#L96-L133)
- [deploy/helm/templates/deployment.yaml:13-22](file://deploy/helm/templates/deployment.yaml#L13-L22)
- [deploy/helm/templates/deployment.yaml:29-48](file://deploy/helm/templates/deployment.yaml#L29-L48)

### 反诈（anti-fraud）

#### 决策模型
anti-fraud 同样调用内核 `decide()`，但在内核放行结果上增加一层“速率窗口筛查”：
- 如果内核返回 BLOCK 或 NOT_FOUND，直接透传，不被速率限制覆盖。
- 如果内核返回 FORWARD 或 TRANSLATE，则根据主叫或被叫号段/正则匹配找到对应 RateLimit，再比较 Redis 注入的计数器。
- 超过窗口上限时，返回 DECLINE，reason_code 为 RATE_LIMIT，且不携带 target。

```mermaid
flowchart TD
Start(["收到 DecisionRequest"]) --> Kernel["内核 decide()"]
Kernel --> PassCheck{"action ∈ {FORWARD, TRANSLATE} ?"}
PassCheck --> |否| ReturnKernel["直接返回内核拒绝或未命中"]
PassCheck --> |是| MatchLimit["按 match_field/match_mode 匹配速率窗口"]
MatchLimit --> NoLimit{"未匹配到窗口？"}
NoLimit --> |是| ReturnKernel
NoLimit --> |否| CountCheck["counters >= max_calls ?"]
CountCheck --> |否| ReturnKernel
CountCheck --> |是| Decline["返回 DECLINE + RATE_LIMIT"]
```

**图示来源**
- [src/platform/src/as_platform/decision/decide.py:83-131](file://src/platform/src/as_platform/decision/decide.py#L83-L131)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:145-193](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L145-L193)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:87-124](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L87-L124)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:127-142](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L127-L142)

#### SIP 行为
- 单腿：甄别主叫后要么放通，要么自己应答 `608 Rejected`。
- 绝不发起第二条腿；反欺诈模块不重写号码，也不承担翻译目标。
- 具体应答码由适配层决定；模块自身只输出 DECLINE，不绑定 603 或 608。

**章节来源**
- [src/apps/anti-fraud/README.md:15-22](file://src/apps/anti-fraud/README.md#L15-L22)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:30-37](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L30-L37)

#### 状态使用
速率窗口计数不在进程内存中，而放在 Redis；这样任意副本被杀死时不会持有某主叫的窗口。模块只接收已计算好的 `counters` 映射，从不读取系统时钟。

```mermaid
classDiagram
class RateLimit {
+string rule_id
+string prefix
+int window_seconds
+int max_calls
+string match_field
+string match_mode
}
class AntiFraudDecision {
+decide_call(request, rules, counters, limits) Decision
+find_rate_limit(calling, called, limits) RateLimit?
+exceeds_limit(counts, limit) bool
}
AntiFraudDecision --> RateLimit : "匹配与阈值比较"
```

**图示来源**
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:60-85](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L60-L85)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:87-193](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L87-L193)

**章节来源**
- [src/apps/anti-fraud/README.md:20-34](file://src/apps/anti-fraud/README.md#L20-L34)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:13-38](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L13-L38)

#### 配置输入
| 配置项 | 作用 | 说明 |
|---|---|---|
| 内核规则集 | 决定 BLOCK/TRANSLATE/FORWARD/NOT_FOUND | 通过 `AS_RULESET_JSON` 或 bundle 注入 |
| 速率窗口规则 | 定义按主叫或被叫限流的窗口 | 由业务侧提供，module 内部以 `RateLimit` 数据结构表达 |
| `counters` | 每 rule_id 的已用次数 | 由上层从 Redis 读取后注入，模块只读 |
| `window_seconds` | 窗口长度 | 由规则提供，模块不读时钟 |

**章节来源**
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:60-85](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L60-L85)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:145-193](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L145-L193)

#### 独立部署单元
Helm values 中 `useCases` 同时声明了 `translation` 与 `anti-fraud`，两者都启用；模板对列表逐项渲染 Deployment，因此它们属于独立进程、独立 Pod、独立故障域。

**章节来源**
- [deploy/helm/values.yaml:96-149](file://deploy/helm/values.yaml#L96-L149)
- [deploy/helm/templates/deployment.yaml:13-22](file://deploy/helm/templates/deployment.yaml#L13-L22)

### 平台内核与 SIP 行为衔接

#### 决策到 SIP 状态的映射
内核返回的四种动作由 `CallController` 映射为：
- FORWARD / TRANSLATE → 出站继续。
- DECLINE / NOT_FOUND → 入站拒绝。
- 出站最终非 2xx 响应会映射回入站响应码，部分状态直通，其他统一回退为 502。

```mermaid
flowchart TD
Dec["Decision(action, target)"] --> Map["mapping_from_decision()"]
Map --> Continue{"STATUS_CONTINUE ?"}
Continue --> |否| Reject["RejectInboundLeg(sip_status)"]
Continue --> |是| HasTarget{"有 route_target ?"}
HasTarget --> |否| Error["抛出参数错误"]
HasTarget --> |是| StartOut["StartOutboundInvite(route_target)"]
```

**图示来源**
- [src/platform/src/as_platform/sip/call_controller.py:94-107](file://src/platform/src/as_platform/sip/call_controller.py#L94-L107)
- [src/platform/src/as_platform/sip/call_controller.py:119-168](file://src/platform/src/as_platform/sip/call_controller.py#L119-L168)
- [src/platform/src/as_platform/sip/call_controller.py:182-223](file://src/platform/src/as_platform/sip/call_controller.py#L182-L223)

**章节来源**
- [src/platform/src/as_platform/sip/call_controller.py:13-17](file://src/platform/src/as_platform/sip/call_controller.py#L13-L17)
- [src/platform/src/as_platform/sip/call_controller.py:94-223](file://src/platform/src/as_platform/sip/call_controller.py#L94-L223)

### 概念性总览
下图展示两个用例在整体系统中的位置，但不绑定具体源码行：

```mermaid
graph LR
ISC["IMS ISC 触发"] --> AS["第三方 AS"]
AS --> Translation["translation<br/>两腿 B2BUA"]
AS --> AntiFraud["anti-fraud<br/>单腿筛查拒绝"]
Translation --> Redis["Redis 运行态"]
AntiFraud --> Redis
Translation --> Rules["规则集"]
AntiFraud --> Rules
```

[本节为概念性说明，无需图示来源]

## 依赖关系分析
- 业务应用仅依赖 platform 的决策接口与规则模型，禁止反向导入；translation 还通过 `AS_SIP_ROUTE_HOOK` 暴露 `route_target` 给内核，而不是让内核导入业务包。
- anti-fraud 通过外部注入的 `counters` 与 `limits` 完成速率判断，不直接访问 Redis。
- RedisStateStore 通过协议抽象 `RedisClient`，生产实现 lazy 引入 redis 客户端，避免内核硬依赖网络库。

```mermaid
graph TB
TF["translation.decision"] --> PD["platform.decide"]
TF --> PR["platform.rules"]
OF["translation.outbound"] --> PD
AF["anti-fraud.decision"] --> PD
AF --> PR
CC["platform.CallController"] --> PD
RS["platform.RedisStateStore"] --> |"get/set/expire"| Redis["Redis"]
```

**图示来源**
- [src/apps/translation/src/as_translation/decision.py:32-39](file://src/apps/translation/src/as_translation/decision.py#L32-L39)
- [src/apps/translation/src/as_translation/outbound.py:26-28](file://src/apps/translation/src/as_translation/outbound.py#L26-L28)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:46-52](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L46-L52)
- [src/platform/src/as_platform/state/redis_store.py:40-70](file://src/platform/src/as_platform/state/redis_store.py#L40-L70)

**章节来源**
- [README.md:360-379](file://README.md#L360-L379)
- [src/platform/src/as_platform/state/redis_store.py:13-26](file://src/platform/src/as_platform/state/redis_store.py#L13-L26)

## 性能考虑
当前仓库明确不发布 CPS、并发、吞吐、延迟等容量结论；O1 仍未解决。Helm values 中的 CPU/Memory 数值标注为 kind 工程测量参考，不得当作外部承诺。观测指标仅有 counter 与 gauge，没有 histogram，也没有标准 Prometheus scrape 接线。

**章节来源**
- [README.md:104-121](file://README.md#L104-L121)
- [deploy/helm/values.yaml:73-78](file://deploy/helm/values.yaml#L73-L78)
- [deploy/helm/values.yaml:111-149](file://deploy/helm/values.yaml#L111-L149)

## 故障排查指南
| 现象 | 可能原因 | 排查要点 |
|---|---|---|
| 启动时报缺少 `AS_SIP_ADVERTISED_ADDRESS` | 绑定地址为 `0.0.0.0` 但未提供对外可达地址 | 检查 chart 的 `sip.advertisedAddress` 或 `sip.advertisePodIp` |
| peerAllowlist 为空导致安装失败 | ADR-0016 fail-closed 安全守卫 | 设置 S-SBC 的 IP/CIDR 白名单 |
| Redis 连接异常 | Sentinel hosts/master 未成对设置或 URL 格式错误 | 检查 `AS_REDIS_SENTINEL_HOSTS` / `AS_REDIS_SENTINEL_MASTER` 或 chart 别名 |
| anti-fraud 无法限速 | counters 未注入或 Redis 不可用 | 确认上层已读取 Redis 计数并传入 `decide_call` |
| translation 未改写号码 | 未配置 `AS_TRANSLATION_RULES_JSON` 或规则前缀不匹配 | 检查规则 rule_id、prefix、strip/add_prefix |
| 出站失败全部变 502 | 非直通失败码被回退 | 查看 `map_outbound_failure_to_inbound_status` 的直通集合 |

**章节来源**
- [deploy/helm/templates/deployment.yaml:23-28](file://deploy/helm/templates/deployment.yaml#L23-L28)
- [deploy/helm/templates/deployment.yaml:120-143](file://deploy/helm/templates/deployment.yaml#L120-L143)
- [src/platform/src/as_platform/state/redis_store.py:275-307](file://src/platform/src/as_platform/state/redis_store.py#L275-L307)
- [src/platform/src/as_platform/sip/call_controller.py:110-116](file://src/platform/src/as_platform/sip/call_controller.py#L110-L116)
- [src/apps/translation/src/as_translation/outbound.py:31-52](file://src/apps/translation/src/as_translation/outbound.py#L31-L52)
- [src/apps/anti-fraud/src/as_anti_fraud/decision.py:145-193](file://src/apps/anti-fraud/src/as_anti_fraud/decision.py#L145-L193)

## 结论
- translation 与 anti-fraud 共享 platform 内核的纯函数决策接口、规则匹配与 SIP 适配抽象，但业务语义严格分离。
- translation 的核心是“内核判决 + 被叫号码重写 + 两腿转发”，anti-fraud 的核心是“内核判决 + 速率窗口筛查 + 单腿拒绝”。
- 两个用例都通过 Helm 的 `useCases` 列表成为独立 Deployment，符合 ADR-0002 的设计目标；当前模板确实按用例渲染多实例，但 README 保留了历史形态差异，应以代码为准。
- 状态外置到 Redis、决策模块保持无时钟无 IO，使两个用例都可测试、可替换、可独立扩缩容；但 O1 容量目标、标准监控 scrape 与部分生产证据仍需后续工作补齐。