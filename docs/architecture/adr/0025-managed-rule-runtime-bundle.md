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

# ADR-0025 — Managed Rule Runtime Bundle Contract

- **Status**: draft · pending maintainer review
- **Date**: 2026-10-03
- **Decides**: M4b-7.3b lossless mapping from management-plane `ManagedRule` rows to internal API `ConfigBundle` / `RuleDTO` (REQ-F-12 → runtime kernel)
- **Responds to REQ**: REQ-F-12, REQ-F-14, REQ-NF-10

## Context

- REQ-F-12 stores rules in the control plane with match object (calling/called), match mode (prefix/regex), target business type (translation / anti-fraud / routing / block / default), enablement, and optional routing detail.
- The internal API contract (`RuleDTO` v0.1.0, `INTERNAL_API_VERSION`) carries only `rule_id`, normalized `prefix`, `action` (`forward` | `translate` | `block`), and optional `target`. The kernel `RuleSet` matches **called** numbers only, using **prefix** semantics (`as_platform.decision.rules`, REQ-F-6).
- M4b-7.3b is blocked until this mapping is explicit and test-backed. Placeholder bundles or silently dropped non-compilable rules are forbidden.

## Decision

### Management → `RuleDTO` field mapping

| `ManagedRule` field | `RuleDTO` field | Rule |
|---|---|---|
| `rule_id` | `rule_id` | Copied verbatim (already canonicalized at the management boundary). |
| `match_value` (v1 subset) | `prefix` | `normalize_number(match_value)` from `as_platform.decision.rules`. |
| `target_service` + `target_detail` | `action` + `target` | See table below. |
| `enabled` | — | Disabled rules are **omitted** from the bundle (not an error). |
| `name` | — | Management metadata only; not distributed on the internal API. |
| `match_field` | — | v1: only `CALLED` compiles; see rejections below. |
| `match_mode` | — | v1: only `PREFIX` compiles; see rejections below. |

### v1 compilable subset

A rule compiles only when **all** of the following hold:

- `enabled` is ignored at single-rule compile time; bundle assembly skips `enabled=false`.
- `match_field == CALLED`
- `match_mode == PREFIX`

`match_field == CALLING` and `match_mode == REGEX` are **not representable** in `RuleDTO` v0.1.0 / kernel `RuleSet` today. The compiler **must reject** such rules with a typed error (`rule_id` + reason); it must not silently drop them.

### `TargetService` → kernel `action` / `target`

Kernel `Action` strings on the wire match `as_platform.decision.rules.Action` values.

| `TargetService` | `action` | `target` |
|---|---|---|
| `TRANSLATION` | `translate` | `target_detail` (required non-empty after management validation) |
| `ROUTING` | `forward` | `target_detail` if set, else `None` |
| `DEFAULT` | `forward` | `target_detail` if set, else `None` |
| `ANTI_FRAUD` | `forward` | `target_detail` if set, else `None` (anti-fraud use case applies screening on forward hits) |
| `BLOCK` | `block` | `None` (`target_detail` is ignored) |

`target_detail` is passed through unchanged when present; it is not re-normalized as a phone number.

### Bundle assembly

- Pure functions live in `as_config_service.runtime_bundle` (`compile_managed_rule`, `compile_bundle`). See ADR-0025 in code for non-obvious branches.
- `compile_bundle(version, rules)` produces `ConfigBundle(version=version, rules=..., toggles=())`.
- **Ordering**: compiled rules are sorted by `rule_id` ascending (Unicode code point order) for stable, diff-friendly bundles.
- If any **enabled** rule fails compilation, the whole bundle compile fails with **all** per-rule errors (no partial bundle).
- **Empty rules**: `rules=()` is valid when the caller supplies an explicit `version` (unit tests, dry-run compile). Distribution / activation paths that publish a version to the fleet must not ship an empty rule set without an explicit product decision elsewhere; this ADR does not authorize placeholder fleet publish.

### Prefix normalization

Use `normalize_number` on `match_value` so management prefixes align with runtime longest-prefix matching (separators dropped, leading `+` ensured when digits remain).

## Consequences

### Positive

- Management and runtime share one tested mapping; blocked features fail loudly instead of publishing lossy bundles.
- Disabled rules stay in PostgreSQL but never reach AS instances.

### Negative / accepted

- **Calling-party rules** need a future internal API / `RuleSet` contract bump; v1 rejects them.
- **Regex rules** need executable semantics and wire fields; v1 rejects them.
- **Per-use-case bundles** (translation vs anti-fraud filtering) are not split here; one compiled bundle is shared. Fleet filtering by process remains a follow-up if needed.
- Anti-fraud “hard block” vs “screen forward” is expressed only via `TargetService` (`BLOCK` vs `ANTI_FRAUD`); rate-limit policy stays in the anti-fraud app layer.

## Evidence

- Unit tests: `services/config-service/tests/test_runtime_bundle.py` (marker `unit`).
- Implementation: `services/config-service/src/as_config_service/runtime_bundle.py`.

### Activation and version repository (M4b-7.3b slice 2)

- After a managed-rule mutation in `apply_distributed_change`, the coordinator calls `compile_active_bundle` on the shared PostgreSQL connection, then appends the result via `VersionStore.append(..., commit=False)` in the same transaction as the rule write and `mark_applied` transition. Only `PostgresVersionStore` on the same connection participates in that atomicity; `InMemoryVersionStore` is test-only and does not share DB transactions.
- `ConfigBundle.version` on fleet publish is the distribution plan’s monotonic integer rendered as a decimal string (e.g. plan version `12` → bundle version `"12"`), not the internal `ConfigVersion.version` row counter.
- Production activation with `version_store` set **rejects** an empty compiled `rules` tuple (`EmptyActiveBundleError`); unit-test `compile_bundle` may still emit `rules=()` when explicitly requested.

## v0.2.0 扩维章节 — 主叫匹配与正则模式（REQ-F-12 扩展，E16）

> **本章节状态**：2026-11-02 追加（E16 F-12 文档链前半）。它**扩展**上方 v0.1.0 契约而非推翻——上方原文逐字保留，仍是 v0.1.0 的决策记录；`- **Status**` 行不动（签收状态由维护者掌握）。下方字段与语义均为 **提案，待维护者裁决**（裁决落点：[`../../../docs/reviews/2026-11-02-e16-f12-docs-review.md`](../../../docs/reviews/2026-11-02-e16-f12-docs-review.md)）；今日代码（`contract.py` / `runtime_bundle.py` / `rules.py` / `decide.py`）仍实现 v0.1.0。需求正文：[`../../../docs/requirements/req-f-12-caller-regex-extension.md`](../../../docs/requirements/req-f-12-caller-regex-extension.md)。

### Context（v0.2.0）

- v0.1.0 只放行 CALLED+PREFIX 一维（上方"v1 compilable subset"）；管理面四维模型（`MatchField` × `MatchMode`）自 M4 起已存在并可入库（`managed_rule.py`），缺口只在 wire 契约与运行时匹配。
- **版本闸门现状（2026-11-02 核实的事实）**：`INTERNAL_API_VERSION` 在 `src/` 下除声明处（`contract.py:31`）外零引用——无任何消费端校验；bundle wire 上不携带 API 版本字段。bump 版本号不会有运行时机制强制，兼容性必须由缺省字段值与回归测试承担。
- 存量读回面已核实：版本行 JSON 经 `postgres_store._decode` 的 `RuleDTO(**rule)` 重建（旧行无新键 → dataclass 缺省，`toggles` 已开同法先例，ADR-0020）；但 `ruleset_loader._rule_dto_from_mapping` 显式逐字段构造、**不透传新键**，代码批必须同步扩展。

### Decision（v0.2.0，提案）

1. **Wire 契约**：`RuleDTO` 新增三个可选字段——`match_field`（`"called"` 缺省 / `"calling"`）、`match_mode`（`"prefix"` 缺省 / `"regex"`）、`pattern`（`match_mode="regex"` 时必填；prefix 值仍走 `prefix` 字段，此时 `pattern` 须为 `None`）；`INTERNAL_API_VERSION` → `"0.2.0"`。缺省值保证 v0.1.0 形态载荷读入后行为不变（向后兼容，见上 Context）。
2. **编译规则**：`compile_managed_rule` 放通四维并透传新字段；`match_mode=REGEX` 时编译期 `re.compile(pattern)` 校验，非法正则 → 带 `rule_id` 的类型化 `RuleCompileError`；沿用上方「无部分 bundle」原则，任一启用规则失败则整包失败（`BundleCompileError` 聚合）。CALLED+PREFIX 规则编译产物新字段取缺省，与 v0.1.0 产物同形。
3. **匹配语义**：候选集 = 被叫 subject 上的 CALLED 规则命中 ∪ 主叫 subject 上的 CALLING 规则命中，扁平并入一个胜者池；subject = `normalize_number(号码)`（分隔符剥离、补 `+`），**pattern 原样使用、不归一化**（`normalize_number` 会剥 `.` `(` `)` `-` 等正则元字符，故只归一化 subject）；比较方式 = 前缀 `startswith` / 正则 `re.fullmatch`（全锚定）。胜者排序仍 `(action_rank, specificity)` 降序，并列按 `rule_id` 升序显式钉死：前缀 specificity = `len(normalize_number(prefix))`，**正则 specificity = 0**（同一 action 内前缀优先于正则；跨 action 仍 `BLOCK > TRANSLATE > FORWARD`，REQ-F-7 不变）。正则是运营显式管控手段（如全号段 BLOCK 兜底），靠 `action_rank` 压前缀。`decide()` 把 `request.calling_number` 传入匹配（字段已在 `DecisionRequest` 上、`to_decision_request()` 已填充，无 `DecisionRequest` 改动）。
4. **开关裁决（AGENT.md §3.4 / ADR-0020）**：不引入运行时 toggle——能力是数据驱动的：既有全 CALLED+PREFIX 数据集行为零变化（等效 off 态）；新维度只在维护者经 ADR-0006 变更单逐条新增此类规则时生效（天然灰度）；回滚 = 变更单停用/删除规则 + 下一次 publish 重编译。若裁决需 toggle，须补齐 ADR-0020 三要素。
5. **迁移**：无需数据迁移（旧行 schema 缺省即 CALLED+PREFIX）；下一次 publish 触发重编译；版本闸门现状（本章节 Context 第一条）如实登记，消费端版本校验如需另开项。

### 受影响面（v0.2.0，提案）

| 面 | 变更 |
|---|---|
| `as_platform.api.contract` | `RuleDTO` 三可选字段；`INTERNAL_API_VERSION = "0.2.0"` |
| `as_config_service.runtime_bundle` | 撤销 CALLING/REGEX 拒绝分支，改为透传 + `re.compile` 校验（typed error 保留） |
| `as_platform.runtime.ruleset_loader` | `_rule_dto_from_mapping` 显式读新键、旧 JSON 缺键给缺省（现状不透传，须扩） |
| `as_platform.decision.rules` / `decide` | 候选集与胜者函数按 Decision 3 四维化 |
| `apps` anti-fraud `find_rate_limit` | 同步四维化（`RateLimit` 扩可选 `match_field`/`match_mode`，缺省 called/prefix）；否则 CALLING 限流窗口在该 app 语义下不生效 |
| console | live 表单放开两选项（现状 hidden）+ 保存时管理面 `re.compile` 预校验（HTTP 422）；审批流/审计不变 |
| 输入边界 | `match_value` 沿用 `_normalized_text` 文本校验；**提案补长度上限 ≤ 256 字符**（现无上限；console `maxlength=160` 更严不动），防 ReDoS 放大面 |

### Consequences（v0.2.0）

#### Positive

- 管理面四维模型首次贯通到运行时，编译失败仍 fail-loud（无部分 bundle 原则原样保留）。
- 无 toggle、无数据迁移、无 `DecisionRequest` 改动；旧数据行为不变由缺省值机制保证并有判据背书。

#### Negative / accepted（待裁决）

- **无正则执行期防护**：Python `re` 回溯放大（ReDoS）风险以「编译期校验 + 长度上限 + 管理面审批 + fullmatch 锚定」缓解，不加超时/步数上限——accepted negative。
- **正则 specificity = 0**：同一 action 内语义上更"细"的正则会被更长的前缀压过；运营表达精细意图应改用前缀规则——accepted，待裁决。
- **跨字段并列竞争**：CALLING 与 CALLED 规则可在同 rank 同 specificity 并列（两个 subject 独立命中），由 `rule_id` 升序定胜负；不做跨规则冲突检测——accepted，待裁决。
- **版本闸门未接线**：`INTERNAL_API_VERSION` 无消费端校验为现状事实，bump 本身无强制力——accepted，另开项待裁决。

### Evidence（v0.2.0）

- 代码事实核对（F1–F11，file:line 可复核）：[`../../../docs/requirements/req-f-12-caller-regex-extension.md`](../../../docs/requirements/req-f-12-caller-regex-extension.md) §「已核实的代码事实」。
- 评审与裁决：[`../../../docs/reviews/2026-11-02-e16-f12-docs-review.md`](../../../docs/reviews/2026-11-02-e16-f12-docs-review.md)（提案待裁决，未签）。
- 设计落点：[`../lld.md`](../lld.md) §2.1 四维匹配段。

## Related

- [ADR-0006 — Configuration Governance](0006-config-governance.md)
- [ADR-0002 — Per-use-case process](0002-per-usecase-process-state-redis.md)
- [`as_platform.api.contract`](../../../platform/src/as_platform/api/contract.py)
- [`as_platform.decision.rules`](../../../platform/src/as_platform/decision/rules.py)
