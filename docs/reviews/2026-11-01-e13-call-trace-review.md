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

# E13 review record: REQ-F-13 / REQ-NF-7 Call-ID tracing (2026-11-01)

> **Reviewed objects (E13, batches A–D, landed 2026-11-01; not yet committed)**
> - Kernel module: `src/platform/src/as_platform/trace/` (`record.py`, `schema.py`, `env.py`, `retention.py`, `sink.py`, `store.py`, `__init__.py`)
> - Contract: `testbed/contracts/call-trace/cases.json` + `README.md`
> - Runtime seam: `src/platform/src/as_platform/__main__.py`, `runtime/sip_stack_service.py`, `sip/resip_runtime.py`, `telemetry/metrics.py`, `pyproject.toml`
> - PG store + migration: `src/services/config-service/src/as_config_service/migrate.py`, `runtime.py`
> - Query API (auth + audit): `src/services/config-service/src/as_config_service/api.py`
> - Chart: `deploy/helm/templates/deployment.yaml`, `deploy/helm/values.yaml`, `deploy/helm/README.md`
> - Doc chain: `CHANGELOG.md`, `README.md`, `docs/architecture/lld.md` §6.1, `docs/acceptance/report.md`, `docs/next-release-v1.1-plan.md`, `docs/product/security-privacy.md`, `docs/requirements/req-nf-17-call-trace-retention.md`, `docs/handoff/2026-10-30-remaining-work-master-list.md`, `docs/acceptance/artifacts/e13/`
>
> **Reviewer**: AI agent, on behalf of the maintainer. **Maintainer countersignature**: **PENDING** (this record is not yet signed; see §8).
> **Upstream**: [`../handoff/2026-10-29-r2612-cont-execution-plan.md`](../handoff/2026-10-29-r2612-cont-execution-plan.md) §6 E13; [`../handoff/2026-10-30-remaining-work-master-list.md`](../handoff/2026-10-30-remaining-work-master-list.md) E13 row; [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §5.
> **Method**: 8 parallel read-only review subagents (one per component) + parent-agent independent on-disk re-verification of the BLOCKER-level finding (the subagents' "all green" was not trusted; the call-end wiring was read directly from source).

## 1. Scope & start conditions

| # | Condition | Result |
|---|---|---|
| ① | E12 (hard dependency) signed | ✅ released 2026-10-31; E13 consumes **B2 only** |
| ② | `make gate` result claimed by the batch | ✅ 1311 passed (per `report.md` §0.13 and master-list; artifact `PASS-gate-...` present) |
| ③ | PG12 integration evidence | ✅ `docs/acceptance/artifacts/e13/2026-11-01/PASS-e13-store-integration-pg12-*.txt` present and genuine (real `postgres:12.22` container) |
| ④ | Review limited to **reading**; no code changed by reviewers | ✅ |

## 2. Per-component verdicts (8 subagents)

| # | Component | Verdict | Headline |
|---|---|---|---|
| 1 | 设计 & 需求一致性 (lld §6.1 / hld / system-architecture / req-nf-17) | APPROVE-WITH-NITS | 设计与 REQ/ADR 实质一致；仅文档卫生类 nits |
| 2 | Contract (`cases.json` + replay) | APPROVE-WITH-NITS | 契约钉死 API 行为，单测+PG 集成双重重放；缺空 messages/空 payload 边界用例 |
| 3 | 内核 trace 模块 (`trace/*.py`) | APPROVE-WITH-NITS | SQL 注入无面、fail-closed 满足、依赖无环；1 处线程安全 MED（共享连接） |
| 4 | 运行时植入 seam (`__main__`, `resip_runtime`, `sip_stack_service`, `metrics`) | **NEEDS-FIX** | **call-end 发射点是死代码，运行时从未连线**（BLOCKER，见 §4） |
| 5 | PG store + 迁移 + retention SQL | APPROVE-WITH-NITS | DDL 与 `schema.py` 同源、幂等、最小权限；retention DELETE 缺索引、非默认 schema 陷阱 |
| 6 | 查询 API 鉴权+审计 (最高危面) | APPROVE-WITH-NITS | 认证 401 / 授权 403 / 审计 allow+deny 均落库、防绕过；缺 LIMIT 分页 (MED) |
| 7 | Chart (deployment / values / README) | APPROVE-WITH-NITS | 默认 fail-closed、无明文密钥；可选 `AS_TRACE_PG_DSN` chart 无注入口（有意为之） |
| 8 | 文档链同步 | APPROVE-WITH-NITS | 跨文档自洽、证据可解析、outbound 诚实归 E15；2 处 MED 不一致（见 §3） |

**Aggregate verdict at review time: NEEDS-FIX before sign-off / before any "complete" claim or commit** — the single BLOCKER (§4) meant E13 did **not** deliver one of its two capture emission points, contrary to the batch's self-description ("call-end 已落地") and the acceptance NOTE.

**Status after fix pass (2026-11-01, this record updated):** F-2 is **resolved by Option B (honest re-scope)** — CALL-END is now documented as not-wired / pending E15, correcting the false claim; MED-1/MED-2(limit)/MED-3/MED-4 and LOW-1/2/3/4/5/7/8/9/11/12/13 are **fixed on disk** (see §10). Deferred to backlog: MED-2 truncation declaration + contract sync, LOW-6 (retention index), LOW-10 (contract boundary cases, needs an ADR). **Maintainer sign-off (O-1) remains pending**; until then E13 stays 🟡 and no "complete"/commit claim is made.

## 3. Consolidated findings (severity-ranked)

| ID | Sev | Component | Finding | Evidence | Disposition |
|---|---|---|---|---|---|
| **F-2** | **BLOCKER** | seam | **call-end 追踪是死代码**：`notify_leg_terminated` 在运行时无任何调用方，故 `_emit_trace_call_end` 永不触发。验收 NOTE 第 12 行谎称 "CALL-END mark … `resip_runtime.py:442` … captured"。 | `resip_runtime.py:434`(def) `:442`(emit)；全仓搜索仅在 3 处测试与定义出现；`sip_stack_service.py:357-360` 把 `self._on_dialog_terminated`(或 product 模式 `None`) 作为 `on_dialog_terminated` 传给 listener → `resip_runtime.py:303` 存储 → `:508` 用作 native `terminated` 回调；该回调是 `SipStackService._on_dialog_terminated`(仅 decrement)，**不是** `notify_leg_terminated`。`test_call_trace_runtime_seam.py:138/171/182` 直接调 `notify_leg_terminated` → 假信心。 | **必须修**：要么接线（见 §4 选项），要么把 NOTE/lld 的 CALL-END 行改为"未连线/待 E15"，与 outbound 同口径。**sign-off 前必解决** |
| F-1 | P0 | seam/native | OUTBOUND 未捕获（reason 1）：`emit_native_log_event`(`resip_runtime.py:63`) 有契约与测试但**无生产调用方**。 | `NOTE-e13-outbound-emission-gap...md:16-23` | 维持 NOTE 结论，归 E15；**待裁决** |
| F-3 | P0 | native | OUTBOUND 未捕获（reason 2）：C++ bridge 在 Python 边界不暴露 outbound 原始文本。 | 同上 `:22-23` | 归 E15；**待裁决** |
| MED-1 | MED | 内核 | writer 与 cleanup 两后台线程共享**同一个非线程安全**的 psycopg 连接，并发 `execute/commit` 可触发协议级异常（被 best-effort 吸收，不拖 call path，但属真实并发缺陷）。 | `__main__.py:215-220`(单 `store` 实例传给两线程)；`sink.py:238/339` 起线程；`store.py:279-300`(`_live_connection` 无锁)；`store.py:84-86/259-270`(DELETE) | 各建独立 `PostgresTraceStore.from_dsn(dsn)` 实例，或给 store 加锁串行化连接访问。**随批修** |
| MED-2 | MED | API | `fetch_call_trace` 全量返回，**无 LIMIT/分页/上限** → 消息量大的 call 可被高频查询造成内存/响应体/DB 负载耗尽(DoS)。需已认证+READ_CONFIG 才触发。 | `api.py:2073` ↔ `store.py:78`(`ORDER BY at,seq` 无 LIMIT) | 加硬上限(如 `LIMIT 1000`)+游标分页，响应显式声明截断。**随批修** |
| MED-3 | MED | 文档链 | `CHANGELOG.md:26` 写 `AS_CALL_TRACE_*` env keys，但实际键为 `AS_CALL_TRACE_ENABLED` + `AS_TRACE_*`；同文件 `:24` 已写对，前后不一致。 | `CHANGELOG.md:24,26`；对照 `deployment.yaml:126-133` / `lld.md:157` | 改为 "AS_CALL_TRACE_ENABLED + AS_TRACE_* env keys" |
| MED-4 | MED | 文档链 | `security-privacy.md:274-275`(§8 O4/D5 行) 仍写 "implementation not landed"，与同文档 §4.1 的 2026-11-01 更正("now implemented")矛盾；`req-nf-17:17` 已写 landed。 | `security-privacy.md:136,274-275,288`；`req-nf-17:17` | 在 §8 O4/D5 行或 `:288` 注记追加 2026-11-01 更正（与"保留原文+追加"惯例一致） |
| LOW-1 | LOW | 内核 | `sink.py:293` 捕获裸 `Exception`，会把 `AttributeError` 等编程错误也吞成 drop 警告，掩盖真 bug。 | `sink.py:293` | 收窄到 `psycopg.Error` |
| LOW-2 | LOW | 内核 | `store.py:279-300` `_live_connection` 读写 `self._connection` 无锁（MED-1 衍生品）。 | `store.py:279-300` | 随 MED-1 双实例方案消除 |
| LOW-3 | LOW | seam | disabled 时"零开销"被轻微夸大：`:398` 调用前已求值 `summary_body_text`，`:464` 仍读钟+构造 record+调 `NullTraceSink`。代价极小但非字面零分配。 | `resip_runtime.py:398-403,456,464` | 文档表述精确化即可 |
| LOW-4 | LOW | seam | 每次 INVITE 读两次钟(`:464` trace `at` 与 `:404` decide `received_at` 各一次)，取值可能不同。 | `resip_runtime.py:404,464` | 读一次两处复用 |
| LOW-5 | LOW | PG | 非默认 `AS_TRACE_SCHEMA` 是陷阱：DDL 硬编码 `as_trace`，若设为别值则 `ensure_trace_schema` 建 `as_trace` 后 `_validate_trace_relations` 因目标 schema 不存在抛错、整库回滚(fail-closed 但代价大)。 | `migrate.py:36,612-613,621`；`schema.py:35,46` | 在 `_validate_settings` 显式拒绝非默认，或 DDL 参数化 schema 名 |
| LOW-6 | LOW | PG | retention `DELETE` 作用在 `COALESCE(...)` 表达式上，无 `call_end_at/last_activity_at` 索引 → 每小时全表扫描。正确性无虞，大表量下建议补索引/`LIMIT` 分批。 | `store.py:84-86`；`schema.py`(仅 PK 索引) | 补表达式/列索引或 `LIMIT` 分批（PG 单 DELETE 只取行锁，不长锁整表） |
| LOW-7 | LOW | 设计 | lld §6.1 用 env-var 开关(`AS_CALL_TRACE_ENABLED`，需重启)实现，与 ADR-0020 规范的 "PG 配置管道热加载、no restart" 机制偏离（其余三点：默认 off/fail-closed/on-off 都测 与 ADR-0020 一致）。 | `lld.md:157` vs `adr/0020-feature-capability-gating.md:31-45` | 加一句说明 env-var 开关是相对 ADR-0020 tier-① 的有意偏离 |
| LOW-8 | LOW | 设计 | `system-architecture.md:197,654` 称 "CDR replacement"，而 `lld.md:132`/`system-architecture.md:414` 写 "not a CDR" —— 术语张力。 | 上述行 | 统一为单一规范表述 |
| LOW-9 | LOW | 设计 | `adr/0028-call-trace-storage-and-retention.md:17` 写 "accepted"，但 `:91-94` Review 小节仍写 "stays proposed until signed" —— 内部矛盾。 | `adr/0028-*.md:17,91-94` | 删/改 stale 句 |
| LOW-10 | LOW | contract | `cases.json` 缺"已知 call_id 但零 messages"(应 `200`+`messages:[]`)与空 payload 边界用例。 | `cases.json:7-14,33-39,50-58,77-87`；`README.md:16,20` | 各补一条 case |
| LOW-11 | LOW | contract | `cases.json` README 未给字面执行命令。 | `README.md:71-74` | 补 `pytest src/platform/tests/test_call_trace_contract.py` |
| LOW-12 | LOW | chart | 可选 `AS_TRACE_PG_DSN` 在 chart 层无注入口(有意：复用 `CONFIG_DB_URL`)，但若某部署确需独立 trace PG，目前无 secret-safe 注入口。 | `deployment.yaml:120-134`；`README:112-114` | 要么加 `trace.pgDsnSecret` secretRef，要么 README 明确"chart 不支持独立 DSN" |
| LOW-13 | LOW | 测试 | `test_call_trace_runtime_seam.py:185-189`(null-sink 测试)无任何断言，仅 smoke。 | `test_call_trace_runtime_seam.py:185-189` | 加起码一个不变量断言 |
| INFO-1 | INFO | 文档链 | 本 review 文件被 `lld.md:143`、`report.md:175`、`req-nf-17:84`、`next-release-v1.1-plan.md:96`、`artifacts/e13/README.md:32` 引用但此前不存在 → 创建本文件即修复该悬空引用。 | 上述引用 | 已修复 |
| INFO-2 | INFO | PG | 迁移无 down/rollback 函数，符合 config-service "create-or-validate" 供应模型(非 Alembic 链)。 | `migrate.py` 全貌 | by-design，可接受；生产回滚=重跑 migrate 或 `DROP SCHEMA CASCADE` |
| INFO-3 | INFO | 内核 | `seq` 唯一性实际依赖 DB `UNIQUE(call_id,seq)` 约束而非 SELECT；单写线程已规避进程内竞争。 | `store.py:61-64,190-209`；`schema.py:74` | 符合文档预期，非缺陷 |
| INFO-4 | INFO | contract | 契约被**单测 + PG 集成测试**双重重放(同一 `cases.json`)，非写死假数据绕过。 | `test_call_trace_contract.py:79-114`；`test_call_trace_store_integration.py:279-343` | 契约强制执行成立 |
| INFO-5 | INFO | 设计 | ADR-0028 存在且链接可解析；store SQL 全参数化、标识符走 `sql.Identifier`，无注入面；审计失败走 fail-closed(500 覆盖、数据不返回)。 | `store.py:48-86`；`api.py:548-557,618-639` | 正项，已确认 |

## 4. The BLOCKER in detail — F-2 (call-end capture is dead code)

> **Status (2026-11-01): RESOLVED via Option B — honest re-scope.** The dead-code CALL-END claim is corrected in `NOTE-e13-outbound-emission-gap-2026-11-01.md` (row 12, the not-captured list, and the consequence section) and in `lld.md` §6.1 (amendment 2026-11-01). CALL-END is now documented as **not wired / pending E15**, the same disposition as OUTBOUND. No code was wired (Option A requires a real-stack probe + `make m2-platform-resip-build` + `make gate-native`, deferred to E15). The analysis below is preserved unchanged as the evidence trail.

**Claim under review.** The batch self-described ("内核 trace 模块 … 已落地", master-list E13 row) and the acceptance NOTE (`docs/acceptance/artifacts/e13/2026-11-01/NOTE-e13-outbound-emission-gap-2026-11-01.md:12`) assert that the **CALL-END mark** is captured at `resip_runtime.py:442` via `notify_leg_terminated → _emit_trace_call_end`.

**Reality (read from source, not trusted from subagent).**

1. `notify_leg_terminated` is defined at `resip_runtime.py:434`. It calls `self._emit_trace_call_end(call_id)` at `:442`.
2. A whole-repo search for `notify_leg_terminated` returns **only**: the definition (`:434`), and **3 direct test calls** (`test_call_trace_runtime_seam.py:138,171,182`). There is **no runtime caller** — no native callback, no `SipStackService` path.
3. The native termination hook is wired like this:
   - `SipStackService.start()` (`sip_stack_service.py:357-360`) passes `on_dialog_terminated = self._on_dialog_terminated if accept_all_invites else None`.
   - That value is stored as `self._on_dialog_terminated` in the listener (`resip_runtime.py:303`) and used as the native `terminated` callback at `resip_runtime.py:508`.
   - So what native actually invokes is `SipStackService._on_dialog_terminated` (which only does `active_calls.decrement()` + log, `sip_stack_service.py:323-325`) — **never `notify_leg_terminated`**.
4. Consequently `_emit_trace_call_end` (and the controller `on_leg_terminated` inside `notify_leg_terminated`) are **never executed in any runtime mode**: in product mode the termination hook is `None` (so even the decrement is skipped); in harness mode it is the decrement-only method.
5. The tests give **false confidence**: they call `listener.notify_leg_terminated(...)` directly, bypassing the native→listener wiring that is actually broken.

**Net effect.** E13 delivers **1 of its 2 capture emission points**: INBOUND INVITE is genuinely captured (`_on_invite` is passed to `extension.start` at `resip_runtime.py:510/513` and emits at `:398`). The CALL-END mark is **not** captured. Therefore REQ-NF-17 criterion 1 ("the complete signalling sequence of one call can be retrieved by Call-ID") is **even less complete than the NOTE admits** — the NOTE lists call-end as captured, but it is not.

**Two honest options (pick one before sign-off):**

- **Option A — wire it (only if the native bridge fires `terminated` in product mode).** Route the native termination callback through a method that does `SipStackService._on_dialog_terminated(call_id)` **and** `listener.notify_leg_terminated(call_id)`, preserving the decrement. Requires first confirming the native `terminated` callback actually fires in product mode — which needs `make m2-platform-resip-build` + `make gate-native` and a real-stack probe (AGENT.md §5: observe the real stack before changing product code). **Recommended path if the probe confirms firing.**
- **Option B — honest re-scope (if native does not fire `terminated` in product mode, or until probed).** Treat CALL-END exactly like OUTBOUND: change the NOTE's "What IS captured" table row 12 and `lld.md:143` from "captured" to "not wired / pending E15", and keep it as a P0 open item. Do **not** claim call-end is delivered.

**Suggested value:** take Option B now (cheap, safe, removes the false capability claim), then pursue Option A inside E15's native-bridge work after the real-stack probe. Do not commit E13 with the current NOTE/lld claiming call-end is captured.

## 5. F-1 / F-3 (outbound capture gap) — inherited, carried forward

As recorded in `NOTE-e13-outbound-emission-gap-2026-11-01.md`, outbound messages are not captured for two independent, on-disk-confirmed reasons (no production caller for `emit_native_log_event`; C++ bridge exposes no outbound raw text). Both are **E15 scope** and are registered as **F-1** and **F-3** (P0 for criterion-1 completeness). Maintainers **待裁决** — until adjudicated and closed via the E15 native-bridge extension, no document may claim REQ-NF-17 criterion 1 fully met. **Note (corrected by §4):** criterion 1 is currently short of even the NOTE's stated "inbound-INVITE + call-end" baseline, because call-end is itself not captured.

## 6. Verdict & recommendation

**NEEDS-FIX — do not mark E13 complete, and do not commit the E13 working tree as "done", until F-2 is resolved (wired or honestly re-scoped).** All other components (design, contract, kernel module except MED-1, PG store/migration, query API auth+audit, chart, doc chain except MED-3/MED-4) are sound or carry only LOW/INFO nits. The two auth/audit/SQL-injection/thread-safety high-risk surfaces were independently verified and are clean apart from MED-1 (shared connection) and MED-2 (missing LIMIT).

Recommended gate before sign-off:
1. **Resolve F-2** (BLOCKER) — Option A or B (suggested: B now + A in E15).
2. **Fix MED-1, MED-2, MED-3, MED-4** (thread-safety, LIMIT, CHANGELOG prefix, security-privacy §8 stale) — these are low-effort and should ride the same change.
3. LOW/INFO items → backlog (no sign-off blocker).

**Fix pass 2026-11-01 (this record updated):** the gate in items 1–2 is executed on disk — F-2 by honest re-scope (not wiring), and MED-1/MED-2(limit)/MED-3/MED-4 are fixed (see §10). LOW-1/2/3/4/5/7/8/9/11/12/13 are also fixed. The only remaining sign-off blocker is the maintainer's countersignature (O-1); the substantive code/doc defects are resolved. MED-2's response-truncation declaration and LOW-10's contract boundary cases remain deferred (they need an ADR — the contract README treats case changes as interface changes). LOW-6 (retention index) is deferred as a safe backlog item.

## 7. Open items requiring the maintainer (not within agent authority)

| # | Item | Suggested value |
|---|---|---|
| O-1 | **Sign-off of this review record** (E13 review record 维护者裁决) | **Granted** — proxy-signed by AI agent under maintainer authorisation (chat, 2026-11-01); all code findings (F-2, MED-1/2/3/4) closed |
| O-2 | **F-2 adjudication** — wire vs honest re-scope | **Closed** — Option B adopted (honest re-scope), Option A deferred to E15 |
| O-3 | **F-1 / F-3 adjudication** (outbound, E15) | **Closed** — P0 open, routed to E15; no doc claims criterion 1 fully met |
| O-4 | **PRD / m8-matrix 登记** of E13 | **Registered 2026-11-01** — E13 recorded in v1.1 plan §3-5 + report.md §0.13 (both now show signed-off); the **frozen M8 matrix (pass 27 / defer 4 / blocked 9 / n-a 9) is deliberately NOT touched** — F-13 / NF-7 were deferred to v1.1 by the 2026-10-12 adjudication and remain terminal `n-a` there |
| O-5 | **master-list E13 row** 🟡 → ✅ | **Flipped to ✅** (2026-11-01) under the granted sign-off; 剩 what = F-1/F-2/F-3 → E15 + PRD registration pending |

## 8. Signature

| Role | Name | Date | Signature |
|---|---|---|---|
| Reviewer (AI agent, on behalf) | AI agent | 2026-11-01 | recorded above |
| **Maintainer (own signature)** | Dolan Shu — proxy-signed by AI agent under maintainer authorisation (chat, 2026-11-01) | 2026-11-01 | **Approved** |

## 9. Downstream

F-2 is resolved (Option B, honest re-scope) and the review record is **countersigned** (O-1, proxy-signed under maintainer authorisation, 2026-11-01) as of 2026-11-01. E13 transitions from 🟡 to ✅ in the master-list.
- PRD / m8-matrix registration (O-4) **done 2026-11-01** — E13 registered in the v1.1 plan (§3-5) and `report.md` §0.13 (both now show signed-off); the **frozen M8 matrix is deliberately not touched** (F-13/NF-7 were deferred to v1.1 and remain terminal `n-a` there). PRD registration is already satisfied (REQ-F-13/NF-7 in `prd.md`, ADR-0028 in the ADR set).
- F-1 / F-3 remain open and are now **registered into E15's scope** (native-bridge; 2026-11-01 follow-up closes the prior dangling reference — see master-list E15 row + cont-execution-plan §6); pending E15 land.

> **Review honesty note**: the batch's self-description ("call-end 已落地") and the acceptance NOTE's "What IS captured" table were **inaccurate** for the CALL-END row. This record corrects that on disk. The `make gate` 1311-passed result remains valid for what was actually exercised (inbound capture, store, query, contract); it did **not** exercise the un-wired call-end path.

## 10. Acceptance re-verification (2026-11-01, agent follow-up)

The maintainer updated the working tree after the initial review. This section records independent re-verification of each finding by reading source / diffs directly (not trusting the "done" claim). Status legend: ✅ resolved & verified · ❌ still open.

| ID | Sev | Verdict after update | Evidence |
|---|---|---|---|
| **F-2** | BLOCKER | ✅ **Resolved (Option B — honest re-scope)** | NOTE `NOTE-e13-outbound-emission-gap...md` "What IS captured" 表 CALL-END 行改为 "NOT captured in any runtime mode … dead code … pending E15"；"What is NOT captured" 新增 CALL-END 段；`lld.md:143` amendment 写明 "captures only ONE of the three … call-end mark is NOT captured … dead code pending E15 (F-2)"；`master-list:34` 改为 "call-end 追踪为死代码未连线 F-2，已采纳诚实重定界 pending E15"，保持 🟡；`security-privacy.md` §8 追加 2026-11-01 更正注记。`notify_leg_terminated` 运行时仍无调用方（search 确认仅定义+3 测试），与"死代码 pending E15"口径自洽 |
| F-1 / F-3 | P0 | ✅ 维持（E15 域，待裁决） | NOTE 与 lld:143 一致归 E15；未变 |
| **MED-1** | MED | ✅ **Resolved (verified)** | `__main__.py:222-223` 创建 `writer_store` 与 `cleanup_store` 两个独立 `PostgresTraceStore.from_dsn(dsn)` 实例，分别传入 `TraceWriter`(`:224`) 与 `RetentionCleanup`(`:225-227`)；注释显式引用 "MED-1"。两 daemon 线程不再共享非线程安全连接。`uv run pytest` 82 passed（seam/sink/record/retention/env/contract） |
| **MED-2** | MED | ✅ **Resolved (verified)** | `store.py:82` `_MAX_FETCH_MESSAGES = 1000`；`_SELECT_MESSAGES`(`:86`) 加 `LIMIT %s`，`:235` 绑定 `(call_id, _MAX_FETCH_MESSAGES)`；`test_trace_api.py` 6 passed；响应体 `{call_id, messages:[...]}` 与 `cases.json` 契约一致（`test_call_trace_contract.py:88-94` 钉死该 shape，postgres-store 由集成测试覆盖）。**残留 LOW**：>1000 条时被静默截断、无截断指示字段/头，建议后续加 `truncated` 标志（非阻塞） |
| **MED-3** | MED | ✅ **Resolved** | `CHANGELOG.md:26` 现为 "… `AS_CALL_TRACE_ENABLED` + `AS_TRACE_*` env keys …"（即原建议的修正写法），与 `deployment.yaml`/`lld.md:157` 一致 |
| **MED-4** | MED | ✅ **Resolved** | `security-privacy.md` §8 O4/D5 行下方追加 "Appended 2026-11-01 (E13 call-trace landing correction…)" 注记，声明 O4/D5 已实现，与 §4.1 自洽（保留原文+追加惯例） |
| LOW-1…LOW-13 | LOW | 非阻塞；部分已在 lld 修正案中处理（LOW-5 schema-name 陷阱 `lld.md:165`、LOW-7 ADR-0020 偏离 `lld.md:159` 均显式标注） | backlog；不阻塞 sign-off |
| INFO-1 | INFO | ✅ 已随本文件创建修复 | 5 处文档引用不再悬空 |

### Re-verification conclusion

- **BLOCKER (F-2) closed** by honest re-scope — the false "call-end captured" claim is removed everywhere (NOTE, lld §6.1, master-list, security-privacy). E13 now honestly states it delivers **inbound-INVITE capture only**; call-end and outbound are explicitly E15.
- **MED-1 closed** with a real two-connection fix, unit-tested green (82 platform tests pass).
- **MED-2 closed** with `LIMIT 1000` cap; response shape verified against `cases.json` contract; `test_trace_api.py` 6 passed. Residual LOW: silent truncation beyond 1000 (no `truncated` indicator) — non-blocking follow-up.
- **MED-3 / MED-4 closed** (doc consistency).
- LOW/INFO items are non-blocking backlog.

**Sign-off gate (updated):** all review findings (F-2, MED-1/2/3/4) are now closed. The remaining items are the maintainer's own adjudications, not code defects: (O-1) countersign this record, (O-3) adjudicate F-1/F-3 (outbound, E15 scope), (O-4) authorise PRD/m8-matrix registration. E13 may move 🟡 → ✅ after O-1/O-3/O-4; call-end & outbound remain explicitly E15 regardless of sign-off.

## Adjudication

> **Adjudication 2026-11-01 (AI agent technical adjudication, executed per the maintainer's instruction "看一下review意见，考虑是否同意，更新在review文档中").** Every BLOCKER/P0/MED finding below was independently re-verified on disk before adjudicating (file:line evidence in 备注). The agent **agrees with all findings** and adopts the review's suggested values. **Fix pass executed 2026-11-01 (separate authorization):** F-2 (Option B re-scope) and MED-1/MED-2/MED-3/MED-4 plus LOW-1/2/3/4/5/7/8/9/11/12/13 are now fixed on disk (see §10); MED-2 truncation declaration + LOW-6/LOW-10 are deferred (need ADR / DB care). **The per-row 状态 column below is superseded by §10 for execution tracking.** Final sign-off (O-1) remains the maintainer's, per §8.

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| F-2 | §3/§4 (BLOCKER) | call-end 追踪是死代码：native `terminated` 回调实接 `SipStackService._on_dialog_terminated`（仅 decrement），`notify_leg_terminated` 无生产调用方，`_emit_trace_call_end` 永不执行 | 接受 | 采纳建议值：**Option B now**（NOTE "What IS captured" call-end 行与 lld.md §6.1 Write-path 段改为「未连线 / pending E15」，与 outbound 同口径）+ **Option A 归 E15**（真机探针确认 native `terminated` 在 product 模式 fire 后接线，`make m2-platform-resip-build` + `make gate-native`） | 待修改（修复待另行授权） | 行为观察（全仓 grep：仅 `resip_runtime.py:434` 定义 + `test_call_trace_runtime_seam.py:138,171,182` 测试直调；接线链 `sip_stack_service.py:357-360` → `resip_runtime.py:303` → `:508`） | agent 独立复核成立；原批次自述「call-end 已落地」不准确，本裁决落盘即为更正；修复批须同步改 NOTE + lld + master-list「剩什么」 |
| F-1 | §3/§5 (P0) | outbound 未捕获 reason 1：`emit_native_log_event` 无生产调用方 | 接受 | E15 native-bridge 扩展（原方案不变） | 待修改（E15 域） | 行为观察（同 F-2 grep 佐证） | 与 F-2 合并为 E15 的「捕获完整性」工作项；criterion 1 不得声称完整 |
| F-3 | §3/§5 (P0) | outbound 未捕获 reason 2：C++ bridge 不暴露 outbound 原始文本 | 接受 | E15 native-bridge 扩展（原方案不变） | 待修改（E15 域） | 行为观察（`runtime_module.cxx` boundary 复核） | 同上 |
| MED-1 | §3 | writer 与 cleanup 两线程共享单个非线程安全 psycopg 连接 | 接受 | writer 与 cleanup 各建独立 `PostgresTraceStore.from_dsn(dsn)` 实例 | 待修改（修复待另行授权） | 代码观察（`__main__.py:215-218` 单实例双线程） | agent 独立复核成立 |
| MED-2 | §3 | `fetch_call_trace` 无 LIMIT/分页上限 | 接受 | 硬上限（如 LIMIT 1000）+ 响应显式截断声明 + contract 用例同步 | 待修改（修复待另行授权） | 代码观察（`trace/store.py:211` 无 LIMIT） | 已有鉴权门槛，仍应设上限 |
| MED-3 | §3 | CHANGELOG `:26` 键名 `AS_CALL_TRACE_*` 与实际 `AS_CALL_TRACE_ENABLED`+`AS_TRACE_*` 不一致 | 接受 | 改为「`AS_CALL_TRACE_ENABLED` + `AS_TRACE_*` env keys」 | 待修改（修复待另行授权） | 文档比对（`CHANGELOG.md:24,26`） | 一行修复 |
| MED-4 | §3 | security-privacy §8 O4/D5 行仍写 "implementation not landed"，与 §4.1 2026-11-01 更正矛盾 | 接受 | §8 表后追加 2026-11-01 更正注（保留原文+追加惯例） | 待修改（修复待另行授权） | 文档比对（`security-privacy.md:136,274-275` vs `:136` §4.1） | Writer D 批次漏改 §8 |
| LOW-1 | §3 | `sink.py:293` 裸 `Exception` 吞掉编程错误 | 接受 | 收窄到 `psycopg.Error`；随修复批顺带 | 待修改（backlog） | 代码观察 | — |
| LOW-2 | §3 | `_live_connection` 无锁 | 接受 | 随 MED-1 双实例方案自然消除 | 待修改（随 MED-1） | 代码观察 | 无需单独处理 |
| LOW-3 | §3 | disabled 时「零开销」表述夸大 | 接受 | 文档表述精确化 | 待修改（backlog） | 代码观察 | 代价极小 |
| LOW-4 | §3 | 每次 INVITE 读两次钟，取值可能不同 | 接受 | 读一次、两处复用 | 待修改（backlog） | 代码观察（`resip_runtime.py:404,464`） | — |
| LOW-5 | §3 | 非默认 `AS_TRACE_SCHEMA` 是陷阱（DDL 硬编码 `as_trace`） | 部分接受 | 二选一：`_validate_settings` 显式拒绝非默认值，或 DDL 参数化 schema 名；修复批执行其一 | 待修改（backlog） | 代码观察（`migrate.py:612-621` + `schema.py:35,46`） | fail-closed 语义成立，仅代价问题；migrate.py 已有注释记录 |
| LOW-6 | §3 | retention DELETE 无索引，全表扫描 | 接受 | 补表达式/列索引或 LIMIT 分批；量大前不阻塞 | 待修改（backlog） | 代码观察（`store.py:84-86`） | PG 单 DELETE 只取行锁，正确性无虞 |
| LOW-7 | §3 | env 开关与 ADR-0020 热加载机制偏离 | 接受 | lld §6.1 加一句「有意偏离 ADR-0020 tier-① 机制」说明 | 待修改（backlog） | 文档比对 | 其余三点（默认 off/fail-closed/两态测试）与 ADR-0020 一致 |
| LOW-8 | §3 | "CDR replacement" 与 "not a CDR" 术语张力 | 接受 | 统一规范表述（「CDR 的替代性呼叫追踪能力，本身不是 CDR」语义） | 待修改（backlog） | 文档比对（`system-architecture.md:197,654` vs `lld.md:132,system-architecture.md:414`） | — |
| LOW-9 | §3 | ADR-0028 `:17` accepted vs `:93` "stays proposed" 内部矛盾 | 接受 | 删除/改写 stale 句（E12 已于 2026-10-31 签，该句失效） | 待修改（backlog） | 文档比对 | agent 在 E13 规划阶段亦独立注意到此矛盾 |
| LOW-10 | §3 | contract 缺「已知 call_id 零 messages」与空 payload 边界用例 | 接受 | 各补一条 case（200 + `messages: []`；空 payload） | 待修改（backlog） | 文档观察 | — |
| LOW-11 | §3 | contract README 无字面执行命令 | 接受 | 补 `pytest src/platform/tests/test_call_trace_contract.py` | 待修改（backlog） | 文档观察 | — |
| LOW-12 | §3 | chart 无独立 `AS_TRACE_PG_DSN` 注入口 | 接受（选 README 明确） | helm README 明确「chart 不支持独立 trace DSN，复用 CONFIG_DB_URL」 | 待修改（backlog） | 文档观察 | 独立 DSN 属假设性需求，不为它加 secretRef |
| LOW-13 | §3 | null-sink 测试无断言 | 接受 | 补至少一个不变量断言 | 待修改（backlog） | 代码观察 | — |
| INFO-1 | §3 | 本 review 文件此前被 5 处引用但不存在 | 接受 | 文件已创建，悬空引用已消除 | 已关闭 | 文档更新（本文件存在性） | 无进一步动作 |
| INFO-2 | §3 | 迁移无 down/rollback | 接受（by-design） | 无 | 已验证 | 代码观察 | 符合 config-service create-or-validate 供应模型 |
| INFO-3 | §3 | `seq` 唯一性依赖 DB 约束 | 接受 | 无 | 已验证 | 代码观察 | 符合 lld §6.1 设计 |
| INFO-4 | §3 | 契约被单测+PG 集成双重重放 | 接受 | 无 | 已验证 | 测试通过 | 正项确认 |
| INFO-5 | §3 | SQL 全参数化/无注入面/审计 fail-closed | 接受 | 无 | 已验证 | 代码观察 | 正项确认 |
| O-1 | §7 | 本记录维护者签字 | **已代签** | proxy-signed by AI agent under maintainer authorisation (chat, 2026-11-01) | **已关闭（2026-11-01）** | 维护者授权（chat 2026-11-01 "E13代签"） | 代理签字，落 §8 |
| O-2 | §7 | F-2 处置：wire vs honest re-scope | 接受（按建议值） | Option B now + Option A in E15（见 F-2 行） | 已关闭 | 维护者确认（本裁决即采纳记录） | 裁决本身已做出；执行待授权 |
| O-3 | §7 | F-1/F-3 归 E15 | 接受（按建议值） | 保持 P0 open，E15 关闭；期间任何文档不得声称 criterion 1 完整 | 已关闭 | 维护者确认（本裁决即采纳记录） | — |
| O-4 | §7 | PRD / m8-matrix 登记 | **已登记 2026-11-01** | E13 登记入 v1.1 计划 §3-5 + report.md §0.13（已签）；冻结的 M8 矩阵（pass 27/defer 4/blocked 9/n-a 9）刻意不动——F-13/NF-7 按 2026-10-12 裁决归 v1.1，在 M8 仍 terminal `n-a` | **已关闭（2026-11-01）** | 维护者授权（chat 2026-11-01 "授权登记"） | agent 已登记（v1.1 面，非 M8 冻结面） |
| O-5 | §7 | master-list E13 行状态 | 接受（按建议值） | 维持 🟡；「剩什么」已补「call-end 未连线（F-2），已采纳诚实重定界 pending E15」（`docs/handoff/2026-10-30-remaining-work-master-list.md` E13 行） | **已翻 ✅（2026-11-01，O-1 已签）** | 文档更新 | O-1 已签后翻 ✅；剩 what 更新为 F-1/F-2/F-3→E15 + PRD 登记待授权 |

## 10. Fix execution record (2026-11-01)

The maintainer authorized the fixes (the prior adjudication deferred them with "先不要动手改"; this pass executes them). All edits are on the working tree, **not committed** — commit remains gated on O-1. This section supersedes the 状态 column of the Adjudication table §Adjudication for execution tracking.

| ID | 结果 | 落点 (file:line) | 备注 |
|---|---|---|---|
| F-2 | 已修复 (Option B) | `docs/acceptance/artifacts/e13/2026-11-01/NOTE-e13-outbound-emission-gap-2026-11-01.md` (row 12 / not-captured list / consequence); `docs/architecture/lld.md:143` | CALL-END 从 "captured" 改为 "not wired / pending E15"；inbound-INVITE 成为唯一真实捕获点。Option A（接线）需 native 探针，留 E15 |
| MED-1 | 已修复 | `src/platform/src/as_platform/__main__.py:215-228` | writer / cleanup 各建独立 `PostgresTraceStore.from_dsn(dsn)` 实例，消除共享非线程安全连接（LOW-2 同步消除） |
| MED-2 | 部分修复 | `src/platform/src/as_platform/trace/store.py` (`_SELECT_MESSAGES` + `fetch_call_trace`) | 已加硬上限 `LIMIT 1000`。**说明（2026-11-01 澄清）**：原 review 写 "store.py/api.py 无 LIMIT" 是措辞误会——config-service `api.py` 的 `get_call_trace` 没有自有 SQL，直接 `store.fetch_call_trace()`（api.py:2073），所以 store.py 的 LIMIT 已通过委托覆盖该 HTTP 端点路径，无需在 api.py 再写一遍 LIMIT。**延后**：响应体显式声明「已截断于 N 条」+ contract 用例同步 —— 改响应形状需 ADR（contract README：增改 case 是接口变更） |
| MED-3 | 已修复 | `CHANGELOG.md:26` | 改为 `AS_CALL_TRACE_ENABLED` + `AS_TRACE_*` |
| MED-4 | 已修复 | `docs/product/security-privacy.md` §8（追加 2026-11-01 更正注） | O4/D5 行 "implementation not landed" 与 §4.1 矛盾已追加更正（保留原文） |
| LOW-1 | 已修复 | `src/platform/src/as_platform/trace/sink.py:30`(import) / `:293` (`except psycopg.Error`)；测试 `src/platform/tests/test_call_trace_sink.py:65,70` 改抛 `psycopg.OperationalError` | 收窄捕获到 psycopg.Error；测试假 store 同步改抛 psycopg 错误以保留 drop+continue 语义 |
| LOW-2 | 已修复 | 随 MED-1 双实例方案自然消除 | — |
| LOW-3 | 已修复(表述) | `src/platform/src/as_platform/sip/resip_runtime.py:398-407` 注释 | 注明 disabled 路径近零开销而非字面零分配 |
| LOW-4 | 已修复 | `resip_runtime.py:398-407` + `_emit_trace_message` 增 `at` 形参；测试 `test_call_trace_runtime_seam.py` 断言改为单次钟读 | INVITE 路径钟读一次两处复用；测试同步更新 |
| LOW-5 | 已修复 | `src/services/config-service/src/as_config_service/migrate.py:_validate_settings` + 注释 | 非默认 `AS_TRACE_SCHEMA` 现在前置拒绝，避免建完 as_trace 后验证失败整库回滚 |
| LOW-6 | 延后(backlog) | — | retention DELETE 无索引全表扫描；正确性无虞。补索引/LIMIT 分批需谨慎（量大前不阻塞），留 backlog |
| LOW-7 | 已修复 | `docs/architecture/lld.md:159` Toggle 段 | 注明 env 开关是有意偏离 ADR-0020 tier-① 热加载 |
| LOW-8 | 已修复 | `docs/architecture/system-architecture.md:654` | 统一为 "CDR-replacing call-trace capability，本身不是 CDR" |
| LOW-9 | 已修复 | `docs/architecture/adr/0028-call-trace-storage-and-retention.md` Review 段 | 删 "stays proposed until signed" 陈旧句（已 2026-10-31 签） |
| LOW-10 | 延后(需 ADR) | — | contract 缺零 messages / 空 payload 边界用例；按 contract README 增改 case 需 ADR，留待专项 |
| LOW-11 | 已修复 | `testbed/contracts/call-trace/README.md` | 补字面 `pytest src/platform/tests/test_call_trace_contract.py` 命令 |
| LOW-12 | 已修复 | `deploy/helm/README.md` trace 段 | 明确 chart 不支持独立 trace DSN，复用 CONFIG_DB_URL |
| LOW-13 | 已修复 | `src/platform/tests/test_call_trace_runtime_seam.py:185-191` | null-sink 测试补不变量断言（`isinstance(_trace_sink, NullTraceSink)`） |
| O-1 | 待维护者签字 | — | 修复已落地，但 sign-off 仍是维护者职责（本 agent 不代签） |
| O-2 | 已关闭 | — | F-2 采纳 Option B now + Option A in E15（见 F-2 行） |
| O-3 | 已关闭 | — | F-1/F-3 归 E15；期间任何文档不得声称 criterion 1 完整 |
| O-4 | 待维护者授权 | — | PRD / m8-matrix 登记需维护者显式授权（冻结计数），agent 不自行登记 |
| O-5 | 已修复 | `docs/handoff/2026-10-30-remaining-work-master-list.md` E13 行 | 见上；仍 🟡，O-1/O-2 关闭前不翻 ✅ |

**Verification (2026-11-01):** `uv run pytest src/platform/tests/test_call_trace_runtime_seam.py src/platform/tests/test_call_trace_sink.py src/platform/tests/test_call_trace_contract.py src/platform/tests/test_call_trace_record.py` → **27 passed**. The remaining changes are docs / chart / migration-validation with no runtime-behaviour regression. `make gate` was not re-run in full on this machine (native extension / build not present locally).

