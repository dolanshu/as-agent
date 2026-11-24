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

# REQ-F-12 扩展：主叫匹配与正则模式（四维规则匹配）

> **Status:** drafted 2026-11-02（E16 批次，文档链前半：requirement → ADR 修订 → 设计）。**代码未落地**——本批只定契约与语义；`contract.py` / `runtime_bundle.py` / `ruleset_loader.py` / `rules.py` / `decide.py` / console / anti-fraud 的代码改动属下一批。
> **Carried ADR:** [ADR-0025](../architecture/adr/0025-managed-rule-runtime-bundle.md)（文末追加 **v0.2.0 扩维章节**；v0.1.0 正文原样保留，Status 行不动）
> **Registration:** [`prd.md`](prd.md) §2.6「REQ-F-12 (extension)」行（v1.1；2026-11-02 E16 开工注记已加）；[`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3-6；验收判据落点 [`../acceptance/test-plan.md`](../acceptance/test-plan.md) §1.4 REQ-F-12（v1.1 判据随代码批补入，本批不改 test-plan）
> **证据基础:** 2026-11-02 逐文件核实的代码事实（下表 file:line 可复核），非推测。本文凡标注 **「提案，待维护者裁决」** 的设计点，以 review record（[`../reviews/2026-11-02-e16-f12-docs-review.md`](../reviews/2026-11-02-e16-f12-docs-review.md)）的 Adjudication 结果为准。

## 背景与范围

### 需求背景

REQ-F-12 的**管理面数据模型自 M4 起就是四维的**：`match_field`（CALLING / CALLED）× `match_mode`（PREFIX / REGEX）× 目标业务类型 × 启用态。但内部 API 与内核只实现了「被叫 + 前缀」一维：主叫规则与正则规则无法表达在 `RuleDTO` 上，编译器显式拒绝，内核与 anti-fraud 只做被叫前缀匹配。这是登记在案的长期缺口（prd.md §2.6、next-release §3-6、plan.md §5.4），v1.1 批次（E16）收口。

本扩展把这一维从管理面**贯通到运行时**：wire 契约扩字段 → 编译放通 + 正则编译期校验 → 内核四维匹配 → console 放开 → anti-fraud 限流窗口同步。**终态语义：一条规则检查一个号码字段（主叫或被叫），用一种比较方式（前缀或正则），四维全部可配置、可审批、可分发、可匹配、可回滚。**

### 已核实的代码事实（2026-11-02）

| # | 事实 | 位置 |
|---|---|---|
| F1 | `INTERNAL_API_VERSION = "0.1.0"`；`RuleDTO(rule_id, prefix, action, target=None)` | `src/platform/src/as_platform/api/contract.py:31,34-48` |
| F2 | `INTERNAL_API_VERSION` 在 `src/` 下除声明处外**零引用**——无任何消费端校验；bundle wire 上不携带 API 版本字段（`ConfigBundle.version` 是分发版本号，非 API 版本） | 全仓检索 `INTERNAL_API_VERSION` 仅命中 `contract.py:31` |
| F3 | 管理面四维数据模型已存在：`MatchField(CALLING/CALLED)` × `MatchMode(PREFIX/REGEX)`；文本校验 `_normalized_text`（去首尾空白、禁控制/格式/代理对/行分隔字符、非空）**无长度上限** | `src/services/config-service/src/as_config_service/managed_rule.py:26-64` |
| F4 | 编译器拒绝 CALLING/REGEX：typed `RuleCompileError(rule_id, "not representable in RuleDTO v0.1.0")`；任一启用规则失败 → `BundleCompileError` 聚合**全部** per-rule 错误，无部分 bundle | `src/services/config-service/src/as_config_service/runtime_bundle.py:65-77,108-128` |
| F5 | 管理面写路径已能四维入库：console API 模型接受 `match_field: Literal["calling","called"]`、`match_mode: Literal["prefix","regex"]`；**无正则预校验**（不 re.compile） | `src/services/config-service/src/as_config_service/api.py:127-128` |
| F6 | console live 表单把 Calling party / Regular expression 两个选项 **hidden**（preview 模式可见）；存量 legacy 规则只读展示并锁提交 | `src/services/console/web/console.js:1351-1385`；`index.html:440-450,456`（match-value 输入 `maxlength="160"`） |
| F7 | 内核只对被叫前缀匹配：`RuleSet.match(number)` 候选 = `startswith` 命中，胜者 = `max((action_rank, prefix_length))`；并列时 Python `max` 保留先见者（bundle 已按 rule_id 升序编译，实际并列语义 = rule_id 升序，但**匹配层未显式钉死**） | `src/platform/src/as_platform/decision/rules.py:99-121` |
| F8 | `DecisionRequest` 已含 `calling_number`，`to_decision_request()` 已填充；`decide()` 只把被叫传给 `rules.match()` | `decide.py:61,94-95`；`src/platform/src/as_platform/sip/adapter.py:117-137` |
| F9 | anti-fraud `find_rate_limit()` 只按被叫最长前缀选限流窗口；`decide_call` 只传 `request.called_number`；`RateLimit` 数据模型仅有 `prefix`（窗口数据现状来自测试/契约语料，无生产分发渠道——ADR-0025 已接受「rate-limit policy stays in the anti-fraud app layer」） | `src/apps/anti-fraud/src/as_anti_fraud/decision.py:59-102,160` |
| F10 | 存量兼容读回面：版本行 JSON 经 `RuleDTO(**rule)` 重建（旧行无新键 → dataclass 缺省，与 `toggles` 先例同法，ADR-0020）；bundle→RuleSet 加载点 `ruleset_loader._rule_dto_from_mapping` **显式逐字段构造、不透传新键**——代码批必须扩，否则新字段静默丢失 | `src/services/config-service/src/as_config_service/postgres_store.py:309-347`；`src/platform/src/as_platform/runtime/ruleset_loader.py:56-62` |
| F11 | 激活原子性：`compile_active_bundle` → `VersionStore.append(commit=False)` 与规则写、`mark_applied` 同事务；编译失败即整体回滚，不产生部分发布 | ADR-0025「Activation and version repository (M4b-7.3b slice 2)」 |

### 契约正文位置

内部 API 契约**没有独立的 md 文档**：契约正文就是 `src/platform/src/as_platform/api/contract.py` 的 docstring 与模型定义（docs/ 全域检索 `RuleDTO` / `INTERNAL_API_VERSION`，仅命中 ADR-0025、lld §1/§2、ADR 表、handoff/review 等转述处）。本批不改 .py，v0.2.0 契约变更点在此定稿如下（与 ADR-0025 v0.2.0 扩维章节一致，**提案，待维护者裁决**）：

| `RuleDTO` 新增字段 | 类型 | v0.2.0 缺省 | 语义 |
|---|---|---|---|
| `match_field` | `str` | `"called"` | `"called"` / `"calling"`：该规则检查被叫或主叫号码 |
| `match_mode` | `str` | `"prefix"` | `"prefix"` / `"regex"`：前缀 `startswith` 或正则 `fullmatch` |
| `pattern` | `str \| None` | `None` | `match_mode="regex"` 时**必填**的正则文本（原样使用，不归一化）；`match_mode="prefix"` 时必须为 `None`，比较值仍走 `prefix` 字段 |

- `INTERNAL_API_VERSION` → `"0.2.0"`（提案）。
- **向后兼容**：三个新字段全部带缺省值，v0.1.0 形态载荷读入后行为不变。兼容面有两处（F10）：① 存量版本行 JSON 经 `postgres_store._decode` 的 `RuleDTO(**rule)` 重建——旧行无新键，缺省生效（`toggles` 已开此先例）；② 分发/加载面 `ruleset_loader` 现为显式逐字段构造，代码批扩为「显式读新键、旧 JSON 缺键给缺省」。
- **版本闸门现状（事实）**：F2——`INTERNAL_API_VERSION` 今天没有消费端校验，bump 到 `"0.2.0"` 不会被任何运行时机制强制；兼容性由缺省值 + 判据 4 的回归测试承担。若 review record 裁决需要消费端版本闸门（如 fleet 上报/分发通道携带并校验 API 版本），**另开项**，不塞进 F-12。

## 验收判据（逐条可测；判据落点 test-plan §1.4 于代码批补入）

1. **四维命中矩阵**：构造含 CALLED+PREFIX / CALLED+REGEX / CALLING+PREFIX / CALLING+REGEX 各至少一条启用规则的 bundle，经 `ruleset_loader` 装载后 `decide()` 断言：每维规则在各自目标号码上命中且 `matched_rule_id` 正确。匹配 subject：CALLED 维 = `normalize_number(called_number)`，CALLING 维 = `normalize_number(calling_number)`（F8：请求已携带主叫，无需改 `DecisionRequest`）。无一命中 → `NOT_FOUND`（404 语义不变，REQ-F-6）。
2. **胜者选择确定性**：① 同一 action 内**前缀恒胜正则**（specificity：前缀 = `len(normalize_number(prefix))`，正则 = 0）；② 跨 action 仍 `BLOCK > TRANSLATE > FORWARD`（REQ-F-7 / test-plan §1.2 排序不变）；③ `(rank, specificity)` 全并列时按 `rule_id` 升序胜出——匹配层显式钉死（F7 现状只是编译排序的间接效果），测试构造并列场景断言。
3. **非法正则整包失败**：启用规则 `match_mode=REGEX` 且 `pattern` 无法 `re.compile` → `compile_managed_rule` 抛带 `rule_id` 的类型化 `RuleCompileError`；`compile_bundle` / `compile_active_bundle` 聚合为 `BundleCompileError`，不产出部分 bundle、不 append 版本行（激活事务回滚，F4/F11 语义原样沿用）。
4. **旧数据行为不变（两态之「off」态）**：① 纯 CALLED+PREFIX 数据集编译出的 RuleDTO 新字段全部取缺省值（`"called"` / `"prefix"` / `None`）；② v0.1.0 形态存量版本行 JSON（无新键）经 `_decode` 读回成功且决策行为不变；③ 既有决策单测与 contract 用例（`testbed/contracts/decision/cases.json` 14 例）不改断言全绿。
5. **console CRUD**：live 表单放开两个选项（移除 F6 的 hidden 与 legacy 锁）；提交 `match_mode=regex` 时管理面**即时 `re.compile` 预校验**，非法正则拒绝保存（HTTP 422 + 表单可见错误）；四维规则走既有变更单审批流（REQ-F-14），APPLIED 后生效；审计覆盖与 REQ-S-4 不变。
6. **anti-fraud 四维生效**：`RateLimit` 模型扩可选 `match_field` / `match_mode`（缺省 `called` / `prefix`，窗口数据来源渠道不变，F9）；`find_rate_limit` 同步四维化——CALLING 窗口按主叫号筛选、CALLING+REGEX 按 `fullmatch(主叫)` 筛选；窗口选择与内核同序（specificity 降序 + rule_id 并列钉死）；耗尽的 CALLING 窗口对 FORWARD/TRANSLATE 裁决返回 `DECLINE` / `RATE_LIMIT`。
7. **版本闸门**：`INTERNAL_API_VERSION` → `"0.2.0"`；因 F2 为现状事实，兼容性回归由判据 4 承担；消费端校验如需另开项（见「契约正文位置」末条）。

## 开关裁决（AGENT.md §3.4 / ADR-0020）——提案，待维护者裁决

**不引入运行时 toggle。** 理由：本能力是**数据驱动**的，开关的三个职能已被既有机制覆盖——

- **off 态天然存在**：既有库内规则全为 CALLED+PREFIX（F3/F4 现状只放行这一维），扩维落地后该数据集行为零变化（判据 4）；
- **灰度天然存在**：新维度只在维护者经 ADR-0006 变更单**逐条**新增 CALLING/REGEX 规则并审批后生效；分发侧沿用既有 Distributor 分批健康检查；
- **回滚天然存在**：变更单停用/删除该规则 → 下一次 publish 重编译；版本行 append-only，回滚即读前一行（F11）。

ADR-0020 三要素记法：default state = n/a（无开关；等效默认 = 数据不含此类规则）；canary = 逐条规则变更单 + 既有分批分发；removal condition = 四维是**常驻数据语义**，机制不撤，故无 switch debt 面；但每条 CALLING/REGEX 规则本身随时可经变更单停用。若 review record 裁决需 toggle，须按 ADR-0020 补齐三要素后再进代码批。

## 非目标

- **不做正则执行期防护调优**：不引入 RE2、不加匹配超时或回溯步数上限。缓解手段 = 编译期 `re.compile` 校验 + `match_value` 长度上限（**提案：≤ 256 字符**，落点为管理面模型/编译边界；console 现有 `maxlength=160` 更严，不动，F6）+ ADR-0006 管理面审批 + `fullmatch` 全锚定。Python `re` 的回溯放大（ReDoS）风险作为 **accepted negative** 如实记入 ADR-0025 v0.2.0 章节（待裁决）。
- **不做跨规则冲突检测**：规则间竞争（如 CALLING 与 CALLED 规则同 rank 同 specificity 并列）由维护者在变更单评审时人工发现，不建自动检测/告警。
- **不拆分 per-use-case bundle**（ADR-0025 已接受的 negative 维持不变）。
- **本批不改任何代码**；`test-plan.md` §1.4 v1.1 判据补入、`m8-test-plan-matrix.md` REQ-F-12 行登记随代码批 / 维护者授权执行（O-4 同类冻结，不代做）。
- 不改 `DecisionRequest`（`calling_number` 已存在，F8）；不改 REQ-F-6/F-7 的被叫前缀行为基线。

## 证据与关联

- 设计：[ADR-0025](../architecture/adr/0025-managed-rule-runtime-bundle.md) v0.2.0 扩维章节；[`../architecture/lld.md`](../architecture/lld.md) §2.1 四维匹配段
- 评审：[`../reviews/2026-11-02-e16-f12-docs-review.md`](../reviews/2026-11-02-e16-f12-docs-review.md)（提案 1-7 逐条待裁决，未代签）
- 登记：[`prd.md`](prd.md) §2.6 REQ-F-12 (extension) 行；[`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3-6；[`../acceptance/test-plan.md`](../acceptance/test-plan.md) §1.4（代码批补判据）
