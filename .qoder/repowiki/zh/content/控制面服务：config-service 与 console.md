# 控制面服务：config-service 与 console

<cite>
**本文引用的文件**   
- [0006-config-governance.md](file://docs/architecture/adr/0006-config-governance.md)
- [0024-console-password-sessions.md](file://docs/architecture/adr/0024-console-password-sessions.md)
- [api.py](file://src/services/config-service/src/as_config_service/api.py)
- [auth.py](file://src/services/config-service/src/as_config_service/auth.py)
- [audit_store.py](file://src/services/config-service/src/as_config_service/audit_store.py)
- [change_order.py](file://src/services/config-service/src/as_config_service/change_order.py)
- [distributor.py](file://src/services/config-service/src/as_config_service/distributor.py)
- [access.py](file://src/services/console/src/as_console/access.py)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与可靠性考虑](#性能与可靠性考虑)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)

## 引言
本文说明控制面中 config-service 与 console 的职责边界、接口契约和关键流程，重点覆盖以下能力：
- 规则版本治理：PostgreSQL 不可变版本行 + 变更单状态机。
- 变更单审批：提交、拒绝、批准、灰度分发、应用与回滚。
- 灰度分发：按批次通知 AS 实例、健康检查、自动回滚。
- 认证会话：角色、密码、可撤销会话、CSRF、审计。
- 审计：请求级 append-only 审计事件，带敏感值防护。
- 运营界面：FastAPI 内部 API 与静态 console 前端挂载。

需要特别注意：
- 本仓是 as-agent-loop 独立实验仓；产品基线源自 3rdparty-as 的 R2612 文件快照，同时重点说明 harness/ 编排与本轮实验范围，不把实验仓身份混同于产品品牌。
- 代码与守护测试是判断当前行为的首要证据；README、ADR 与设计文档用于解释意图。
- ADR 仅在文件头状态为 accepted 时作为约束依据；draft 与 skeleton 必须显式标注。
- 控制面服务保持无进程内持久状态；配置治理不是 GitOps。
- 生产 SIP 栈为 reSIProcate；sippy 仅是 testbed/ 下行为基线参考，不是生产依赖。
- 对未接线、条件启用、仅探针或证据用途的能力保持诚实标注，不得由接口存在推断端到端可用。

## 项目结构
围绕本次目标，相关代码集中在两个 Python 包：
- `src/services/config-service/src/as_config_service`：控制面 FastAPI 应用、变更单、灰度分发、认证与会话、审计存储、运行时规则与版本管理。
- `src/services/console/src/as_console`：控制台权限模型、角色、审计记录构造等纯逻辑模块。

```mermaid
graph TB
subgraph "控制面"
API["FastAPI 应用<br/>internal/v1 与 /api/v1"]
Auth["认证与会话<br/>PostgresConsoleAuthStore"]
Audit["审计存储<br/>PostgresAuditStore"]
ChangeOrder["变更单状态机<br/>ChangeOrder"]
Distributor["灰度分发状态机<br/>Distribution"]
ConsoleAccess["控制台权限与审计<br/>as_console.access"]
end
subgraph "外部依赖"
PG["PostgreSQL<br/>治理状态与审计"]
Instances["AS 实例<br/>通知与健康回调"]
end
API --> Auth
API --> Audit
API --> ChangeOrder
API --> Distributor
API --> ConsoleAccess
Auth --> PG
Audit --> PG
API --> Instances
```

**图示来源**
- [api.py:466-748](file://src/services/config-service/src/as_config_service/api.py#L466-L748)
- [auth.py:303-780](file://src/services/config-service/src/as_config_service/auth.py#L303-L780)
- [audit_store.py:496-1264](file://src/services/config-service/src/as_config_service/audit_store.py#L496-L1264)
- [change_order.py:13-40](file://src/services/config-service/src/as_config_service/change_order.py#L13-L40)
- [distributor.py:13-52](file://src/services/config-service/src/as_config_service/distributor.py#L13-L52)
- [access.py:13-29](file://src/services/console/src/as_console/access.py#L13-L29)

**章节来源**
- [0006-config-governance.md:15-45](file://docs/architecture/adr/0006-config-governance.md#L15-L45)
- [0024-console-password-sessions.md:15-48](file://docs/architecture/adr/0024-console-password-sessions.md#L15-L48)

## 核心组件
- **FastAPI 应用入口**：`create_app` 组装路由、身份解析、权限校验、CSRF、审计中间件、数据库连接串行化、console 静态页面挂载。
- **认证与会话**：基于 PostgreSQL 的角色、密码验证器、可撤销会话、CSRF 双提交保护、首次管理员引导。
- **审计存储**：专用 schema、只增序列、列级 INSERT 授权、触发器与约束保护 append-only。
- **变更单状态机**：DRAFT → SUBMITTED → APPROVED → DISTRIBUTING → APPLIED，并支持 REJECTED 与 ROLLED_BACK。
- **灰度分发状态机**：PENDING → IN_PROGRESS → COMPLETED 或 ROLLED_BACK，按批次收集健康报告，失败自动回滚。
- **控制台权限模型**：VIEWER、OPERATOR、APPROVER、ADMIN 四角色，READ_CONFIG、SUBMIT_CHANGE、APPROVE_CHANGE、ROLLBACK_CHANGE、MANAGE_USERS 五权限。

**章节来源**
- [api.py:466-748](file://src/services/config-service/src/as_config_service/api.py#L466-L748)
- [auth.py:303-780](file://src/services/config-service/src/as_config_service/auth.py#L303-L780)
- [audit_store.py:496-1264](file://src/services/config-service/src/as_config_service/audit_store.py#L496-L1264)
- [change_order.py:59-138](file://src/services/config-service/src/as_config_service/change_order.py#L59-L138)
- [distributor.py:61-76](file://src/services/config-service/src/as_config_service/distributor.py#L61-L76)
- [access.py:38-87](file://src/services/console/src/as_console/access.py#L38-L87)

## 架构总览
控制面的核心思想是“所有配置变更都经过变更单，而不是直接写数据库”。变更单承载 ConfigBundle，包括规则与功能开关；灰度分发把新版本按批次推送到 AS 实例，并通过健康检查决定是否继续推进或回滚。认证与会话负责“谁在操作”，审计负责“发生了什么”。

```mermaid
sequenceDiagram
participant Operator as "操作员"
participant Console as "控制台前端"
participant API as "config-service API"
participant Auth as "认证与会话"
participant Audit as "审计存储"
participant Store as "变更单与版本存储"
participant Fleet as "AS 实例集群"
Operator->>Console : "登录"
Console->>API : "POST /internal/v1/auth/login"
API->>Auth : "校验密码并创建会话"
Auth-->>API : "Principal 与会元数据"
API-->>Console : "设置会话 Cookie"
Operator->>Console : "提交变更单"
Console->>API : "POST /internal/v1/change-orders"
API->>Store : "写入 DRAFT 变更单"
API->>Audit : "记录 ALLOWED/DENIED"
Operator->>Console : "审批变更单"
Console->>API : "POST /internal/v1/change-orders/{id}/approve"
API->>Store : "SUBMITTED → APPROVED"
API->>Audit : "记录审批动作"
Operator->>Console : "开始灰度分发"
Console->>API : "POST /internal/v1/change-orders/{id}/distribution"
API->>Fleet : "通知第一批实例加载版本"
Fleet-->>API : "上报健康结果"
API->>Store : "更新分发状态"
API->>Audit : "记录分发过程"
API->>Store : "全部批次完成 → APPLIED"
API->>Audit : "记录最终应用"
```

**图示来源**
- [api.py:1325-1452](file://src/services/config-service/src/as_config_service/api.py#L1325-L1452)
- [api.py:1798-1854](file://src/services/config-service/src/as_config_service/api.py#L1798-L1854)
- [api.py:1856-1902](file://src/services/config-service/src/as_config_service/api.py#L1856-L1902)
- [change_order.py:268-363](file://src/services/config-service/src/as_config_service/change_order.py#L268-L363)
- [distributor.py:187-270](file://src/services/config-service/src/as_config_service/distributor.py#L187-L270)

## 详细组件分析

### 规则版本治理与变更单审批
变更单是配置的唯一写入路径。每个配置版本是不可变行，旧版本不覆盖、不删除；“当前生效版本”只是版本存储上的标记。变更单状态机保证提交者、审批者、时间都可追溯。

```mermaid
stateDiagram-v2
[*] --> 草稿
草稿 --> 已提交 : "提交"
已提交 --> 已批准 : "批准"
已提交 --> 已拒绝 : "拒绝"
已批准 --> 分发中 : "开始分发"
分发中 --> 已应用 : "标记已应用"
分发中 --> 已回滚 : "回滚"
已应用 --> 已回滚 : "回滚"
已拒绝 --> [*]
已应用 --> [*]
已回滚 --> [*]
```

**图示来源**
- [change_order.py:26-40](file://src/services/config-service/src/as_config_service/change_order.py#L26-L40)
- [change_order.py:119-138](file://src/services/config-service/src/as_config_service/change_order.py#L119-L138)

关键职责与接口要点：
- 提交变更单：需要提交权限；变更单包含 ConfigBundle，含 version、rules、toggles。
- 批准变更单：不能由提交者本人批准；批准后进入分发阶段。
- 拒绝变更单：必须提供拒绝原因。
- 开始分发：需要批准权限；传入版本号与分批实例列表。
- 应用完成：所有批次健康通过后，将变更单推进到已应用。
- 回滚：从分发中或已应用回到已回滚，原因需记录。

**章节来源**
- [0006-config-governance.md:38-45](file://docs/architecture/adr/0006-config-governance.md#L38-L45)
- [change_order.py:161-202](file://src/services/config-service/src/as_config_service/change_order.py#L161-L202)
- [api.py:1325-1452](file://src/services/config-service/src/as_config_service/api.py#L1325-L1452)
- [api.py:1798-1854](file://src/services/config-service/src/as_config_service/api.py#L1798-L1854)
- [api.py:1721-1796](file://src/services/config-service/src/as_config_service/api.py#L1721-L1796)

### 灰度分发与自动回滚
灰度分发的单位是“批次”。每批实例加载后上报健康结果；只要一批中有一个实例不健康，就自动回滚到上一个版本，而不是继续扩散坏变更。

```mermaid
flowchart TD
Start["开始分发"] --> Batch["处理当前批次"]
Batch --> HealthCheck{"该批次全部健康？"}
HealthCheck --> |否| AutoRollback["自动回滚到上一版本"]
HealthCheck --> |是| NextBatch{"是否还有下一批？"}
NextBatch --> |是| Batch
NextBatch --> |否| Complete["分发完成"]
AutoRollback --> End["结束"]
Complete --> End
```

**图示来源**
- [distributor.py:41-52](file://src/services/config-service/src/as_config_service/distributor.py#L41-L52)
- [distributor.py:203-270](file://src/services/config-service/src/as_config_service/distributor.py#L203-L270)
- [api.py:1473-1631](file://src/services/config-service/src/as_config_service/api.py#L1473-L1631)

关键职责与接口要点：
- 分发计划：包含 change_id、version、batches。
- 批次报告：必须包含当前批次中每个实例的健康结果；缺失报告会报错。
- 自动回滚：健康检查失败时，自动计算回滚目标版本并记录原因。
- 手动回滚：操作者可主动回滚，同样需要批准权限并记录原因。
- 实例清单：分发前会校验实例是否在库存且启用。

**章节来源**
- [distributor.py:123-164](file://src/services/config-service/src/as_config_service/distributor.py#L123-L164)
- [distributor.py:167-184](file://src/services/config-service/src/as_config_service/distributor.py#L167-L184)
- [api.py:875-947](file://src/services/config-service/src/as_config_service/api.py#L875-L947)
- [api.py:1473-1631](file://src/services/config-service/src/as_config_service/api.py#L1473-L1631)
- [api.py:1721-1796](file://src/services/config-service/src/as_config_service/api.py#L1721-L1796)

### 认证与会话
控制台采用本地密码认证、角色授权、可撤销会话与 CSRF 双提交保护。会话令牌本身不持久化明文，只存摘要；每次请求重新解析用户角色，确保角色变更、禁用、密码变更后立即失效。

```mermaid
classDiagram
class Principal {
+string user_id
+set~Role~ roles
}
class PostgresConsoleAuthStore {
+authenticate(user_id, password) Principal?
+create_session(user_id, now) IssuedSession
+resolve_session(token, now) Principal?
+verify_csrf(token, csrf_cookie, header, now) bool
+revoke_session(token, now) RevokedSession?
+update_user(user_id, now, roles?, password?, enabled?) ConsoleUser
}
class ConsoleUser {
+string user_id
+set~Role~ roles
+bool enabled
+float created_at
+float updated_at
}
Principal <.. PostgresConsoleAuthStore : "返回"
ConsoleUser <.. PostgresConsoleAuthStore : "读取/更新"
```

**图示来源**
- [auth.py:118-146](file://src/services/config-service/src/as_config_service/auth.py#L118-L146)
- [auth.py:303-780](file://src/services/config-service/src/as_config_service/auth.py#L303-L780)

关键职责与接口要点：
- 登录：仅 HTTPS；成功后设置 `__Host-as_console_session` 与 `__Host-as_console_csrf`。
- 会话：8 小时绝对过期；每次请求从数据库解析当前角色。
- CSRF：状态变更请求必须携带 X-CSRF-Token，并与 Cookie 中的 CSRF 一致。
- 用户管理：需要 MANAGE_USERS；首次管理员通过一次性 CLI 引导创建。
- 密码：PBKDF2-HMAC-SHA256，最小长度 12，最大 UTF-8 字节 1024；升级迭代次数时原子替换。

**章节来源**
- [0024-console-password-sessions.md:30-50](file://docs/architecture/adr/0024-console-password-sessions.md#L30-L50)
- [auth.py:178-244](file://src/services/config-service/src/as_config_service/auth.py#L178-L244)
- [auth.py:580-721](file://src/services/config-service/src/as_config_service/auth.py#L580-L721)
- [api.py:1856-1959](file://src/services/config-service/src/as_config_service/api.py#L1856-L1959)

### 审计与权限
审计分为两层：
- 业务层：变更单、分发、规则、实例、用户管理等操作产生审计上下文。
- 系统层：FastAPI 中间件为每个请求追加 ALLOWED 或 DENIED 审计事件，并持久化到 PostgreSQL。

```mermaid
flowchart TD
Request["HTTP 请求进入"] --> Identity["解析身份"]
Identity --> Permission["权限判断"]
Permission --> Handler["执行业务处理器"]
Handler --> AuditAppend["追加审计事件"]
AuditAppend --> Response["返回响应"]
Permission --> |拒绝| DenyAudit["记录拒绝审计"]
DenyAudit --> Response
```

**图示来源**
- [api.py:548-648](file://src/services/config-service/src/as_config_service/api.py#L548-L648)
- [audit_store.py:496-1264](file://src/services/config-service/src/as_config_service/audit_store.py#L496-L1264)
- [access.py:147-178](file://src/services/console/src/as_console/access.py#L147-L178)

关键职责与接口要点：
- 资源标识：可选 HMAC 伪匿名化路径参数，避免原始 ID 泄露。
- 快照字段：before_value、after_value 必须是可规范化的领域对象，禁止原始 HTTP body。
- 敏感值防护：键名包含 secret、password、token 等模式会被拒绝；JSON 值也做模式检测。
- 数据库权限：runtime role 只能 SELECT 和列级 INSERT，不能 UPDATE、DELETE、TRUNCATE。
- 不可变性：触发器阻止 UPDATE/DELETE/TRUNCATE；序列 ID 单调递增但不保证连续。

**章节来源**
- [audit_store.py:28-68](file://src/services/config-service/src/as_config_service/audit_store.py#L28-L68)
- [audit_store.py:384-477](file://src/services/config-service/src/as_config_service/audit_store.py#L384-L477)
- [audit_store.py:542-681](file://src/services/config-service/src/as_config_service/audit_store.py#L542-L681)
- [audit_store.py:1219-1264](file://src/services/config-service/src/as_config_service/audit_store.py#L1219-L1264)
- [access.py:102-145](file://src/services/console/src/as_console/access.py#L102-L145)
- [access.py:200-280](file://src/services/console/src/as_console/access.py#L200-L280)

### 运营界面与内部 API
config-service 同时提供两类对外暴露点：
- `/internal/v1`：控制面内部 API，受身份、权限、CSRF 与审计保护。
- `/api/v1`：通话追踪查询接口，遵循测试契约路径。
- `/`：静态 console 前端，由 FastAPI StaticFiles 挂载。
- `/health`：Kubernetes liveness/readiness 探针，无身份与审计依赖。

```mermaid
graph LR
Root["/"] --> ConsoleWeb["console 静态前端"]
Internal["/internal/v1"] --> AuthRoutes["认证与会话"]
Internal --> ChangeRoutes["变更单与分发"]
Internal --> RuleRoutes["规则与实例"]
ApiV1["/api/v1"] --> Trace["通话追踪查询"]
Health["/health"] --> Probe["健康探针"]
```

**图示来源**
- [api.py:717-764](file://src/services/config-service/src/as_config_service/api.py#L717-L764)
- [api.py:2119-2141](file://src/services/config-service/src/as_config_service/api.py#L2119-L2141)

关键职责与接口要点：
- 内部 API 路由分组：read、write、session、login、trace、unmatched。
- 健康探针：不依赖认证、CSRF、审计，供 kubelet 调用。
- 控制台前端：若包内 web 目录不存在，回退到仓库中 console/web 目录。
- 通话追踪：审计资源固定为 `call_trace:{call_id}`，即使鉴权失败也要保留资源语义。

**章节来源**
- [api.py:717-764](file://src/services/config-service/src/as_config_service/api.py#L717-L764)
- [api.py:2066-2098](file://src/services/config-service/src/as_config_service/api.py#L2066-L2098)
- [api.py:2119-2141](file://src/services/config-service/src/as_config_service/api.py#L2119-L2141)

## 依赖关系分析
config-service 对 console 是显式单向依赖：API 使用 `as_console.access` 中的角色、权限、Principal、AuditRecord 与 authorize 函数，但 console 包不包含 HTTP、登录表单或会话实现。

```mermaid
graph TB
ConfigService["config-service<br/>api.py"] --> ConsoleAccess["console<br/>access.py"]
ConfigService --> AuthModule["认证模块<br/>auth.py"]
ConfigService --> AuditModule["审计模块<br/>audit_store.py"]
ConfigService --> ChangeOrderModule["变更单模块<br/>change_order.py"]
ConfigService --> DistributorModule["分发模块<br/>distributor.py"]
```

**图示来源**
- [api.py:112-114](file://src/services/config-service/src/as_config_service/api.py#L112-L114)
- [access.py:13-29](file://src/services/console/src/as_console/access.py#L13-L29)

耦合与内聚特征：
- 高内聚：变更单状态机、分发状态机、认证与会话、审计存储各自职责清晰。
- 低耦合：console access 是纯函数决策层，不依赖 FastAPI、数据库或网络。
- 外部依赖：PostgreSQL 是治理状态与审计的核心；AS 实例通过 notify_url 与 health_url 参与灰度流程。
- 潜在风险：PostgreSQL 成为治理状态单点；ADR 明确其可用性直接影响“能否变更配置”。

**章节来源**
- [0006-config-governance.md:47-62](file://docs/architecture/adr/0006-config-governance.md#L47-L62)
- [access.py:13-29](file://src/services/console/src/as_console/access.py#L13-L29)

## 性能与可靠性考虑
- 控制面服务无进程内持久状态；事务与数据库连接串行化由中间件与 store 协作保障。
- 灰度分发限制影响范围：坏变更只影响第一批，不会广播给全量实例。
- 审计存储使用专用 schema、序列与触发器，防止误删改，但会增加部署与维护复杂度。
- 认证与会话每次请求查库解析角色，避免会话缓存角色导致权限延迟失效。
- 不应据此发布 CPS、并发、吞吐、延迟等容量结论；O1 未解决，testbed 的真实 socket 性能结果也不是运营商现网证据。

[本节为通用指导，不直接分析具体文件]

## 故障排查指南
常见定位方向：
- 登录失败：确认 HTTPS、用户名、密码、账户是否启用；检查会话 Cookie 是否被浏览器或代理丢弃。
- 权限不足：确认角色是否包含对应 Permission；注意提交者与批准者不能是同一个人。
- 变更单冲突：revision 不匹配、状态非法转移、重复分发或重复应用。
- 灰度失败：实例不在库存、实例被禁用、健康探测失败、报告与期望不一致。
- 审计不可用：审计服务不可用时，API 可能返回统一错误；审计 schema 权限不正确会导致启动或写入失败。
- 会话被吊销：修改密码、角色或禁用账户会原子吊销该用户所有活跃会话。

**章节来源**
- [api.py:650-715](file://src/services/config-service/src/as_config_service/api.py#L650-L715)
- [api.py:1371-1391](file://src/services/config-service/src/as_config_service/api.py#L1371-L1391)
- [api.py:1473-1631](file://src/services/config-service/src/as_config_service/api.py#L1473-L1631)
- [api.py:1856-1959](file://src/services/config-service/src/as_config_service/api.py#L1856-L1959)
- [audit_store.py:542-681](file://src/services/config-service/src/as_config_service/audit_store.py#L542-L681)

## 结论
config-service 与 console 共同构成一个以 PostgreSQL 为中心的控制面：
- 规则版本治理通过不可变版本行与变更单状态机实现，不是 GitOps。
- 变更单审批强制分离提交者与批准者，并记录审批人与时间。
- 灰度分发按批次推进，健康检查失败自动回滚，回滚本身也可审计。
- 认证与会话提供本地密码、角色、可撤销会话与 CSRF，每次请求解析最新权限。
- 审计贯穿认证、权限、变更单、分发、规则与用户管理，并以 PostgreSQL 专用 schema 与触发器保障 append-only。
- 运营界面由 FastAPI 内部 API 与静态 console 前端组成，健康探针独立于控制面业务。

这些能力在当前实现中是工程切片与机制骨架，不等于 REQ-S-4 或 M4b 的最终验收；生产 HTTPS、可信代理、速率限制、审计保留策略等仍需部署与后续工作补齐。