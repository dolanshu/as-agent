# 决策点预审摘要 — as-agent-loop 双试点收尾（2026-11-25）

> **修订注记（2026-11-26，经维护者反馈修订）**
> 1. 初版 D7 只列文件名、未写材料所在分支与查看方式，维护者需另派 agent 重新盘点——本次修订补齐（见重写后的 D7「本次人工 review 范围与材料位置总表」）。
> 2. 初版把 AI 审计记录（pilot-a-review/-round2、critic-review 正文）错标为"需要人工 review"；实际人工 review 的对象是其绑定的裁决/签字/复核动作，不是复读 AI 审计正文——本次修订新增「人工 review 判定规则」节予以澄清。
> 本次修订仅改本文档：新增判定规则节、重写 D7、D6 追加范围外指针；D1–D5 结论内容不改写。

**性质与定位**：本文档是 AI 生成的决策点预审摘要（review prebrief），仅供维护者人工 review 提效使用，不构成任何签字、裁决、合并或回写授权；覆盖 as-agent-loop 双试点收尾后全部待维护者决策项，每条给出 现状（引用文件与关键行）/ 可选项 / 预审建议（含理由）/ 依据路径。

**素材与读取方式**：main 侧素材直接读取（FEAT-001 两份 review、FEAT-001 round001 retro、Pilot A handoff、ADR-0032、next-batches、features.md）；feat 分支侧素材一律以 `git show feat/feat-002-whitelist-and:<路径>` 只读查看（FEAT-002 round001 retro、critic-review、Pilot B handoff、self_critic、ADR-0033；0033 精确文件名经 `git ls-tree` 确认为 `docs/architecture/adr/0033-peer-allowlist-and-match.md`），全程未 checkout/restore 改动工作树；源仓 3rdparty-as 与 ntas-ml 全程零触碰。

## 一、决策点总览

| 编号 | 决策项 | 预审建议（一句话） |
|---|---|---|
| D1 | ADR-0032（FEAT-001/REQ-NF-19）draft→定稿，含边界值 300 s 提案与 toggle 四问 | 按"逐条评审后定稿"推进，采信 300 s per-deployment-configurable 与 default off 提案，解锁 FEAT-001 实现批 |
| D2 | ADR-0033（REQ-S-1 whitelist OR→AND）draft→定稿 + 三项语义 Open items (a)(b)(c) | 倾向三项保守读法全部采信定稿；改判任一项须与 D3 同批考虑 |
| D3 | Pilot B 分支 feat/feat-002-whitelist-and 合并裁决（20 commits，gate 1470/1） | 建议合并前置先补包复跑 m2-native 全绿再合并；无论合并与否均留裁决记录 |
| D4 | m2-native 环境补包复跑（apt 装 libpopt-dev/libc-ares-dev，D3 合并前置） | 尽早补包复跑（维护者执行或显式授权），复跑结果直接决定 D3 路径 |
| D5 | 待回写清单合并索引（features.md / REQ-NF-19 头部 / PRD / matrix / test-plan / VERSION） | 按 FEAT-001/FEAT-002 侧分批回写，随各自裁决同批落盘，VERSION 单独按发布节奏定 |
| D6 | 既有维护者签字/独立复核项（critic-review §5/§6、E16 三份等） | critic-review §5 独立复核优先处置（合并裁决直接输入）；其余维持 next-batches §3.3 指针不重复展开 |
| D7 | 本次人工 review 范围与材料位置总表（最小人工范围 4 项 + 5 份核心材料位置 + 配套材料） | 范围按「人工 review 判定规则」四条划定；材料位置含所在分支与 git show 只读命令，与 D1–D6 依赖对应 |

## 二、决策点明细

### D1 — ADR-0032（FEAT-001 / REQ-NF-19）draft→定稿

- 决策项：ADR-0032 Status 行 draft→accepted（评审 Decision 1–6 全部 proposal），连同其边界值提案（300 s per-deployment-configurable）与 toggle 四问的裁决，及定稿后的登记同步（adr/README Register、system-architecture §0/§6.2 ledger）。
- 现状：docs/architecture/adr/0032-zero-loss-rolling-upgrade.md L17 Status 为 "draft — pending maintainer review"，全部 Decision 项为 proposal；机制方向（候选 ① process-level drain + ③ instance stickiness，纳入 ADR-0009 框架）系维护者 2026-11-03 已裁决方向、draft 不重开；Decision 4（L92–105）提案边界值 300 s（对齐现网 terminationGracePeriodSeconds=300）、per-deployment-configurable、经 ADR-0006 版本化配置管线交付（配置面仅提案键、HLD/LLD 定），原文明确 "the maintainer adjudicates them before implementation"；Decision 6（L111–126）toggle 四问为 draft 提案（switch needed=yes、default off、canary 走 ADR-0006 变更管线、移除条件=零损失 drain+stickiness 成唯一支持路径的 release）；L128 判据映射表自注 "criteria are draft until this ADR is finalised"（REQ-NF-19 判据 1–7 映射 7/7）。
- 可选项：(i) 逐条评审 Decision 1–6 后定稿 draft→accepted（可先对边界值/toggle 提出修订再定稿）；(ii) 整体要求修订再审；(iii) 重开机制方向（与 2026-11-03 裁决冲突，代价最大）。
- 预审建议：按 (i) 推进，聚焦两处显式待裁决项——边界值 300 s 建议采信（与现网 grace period 对齐、per-deployment-configurable 属性已补齐判据 4 三要素）与 toggle 四问建议采信（default off 与移除条件措辞符合 ADR-0020 新开关纪律）；理由：机制完全落在已接受的 ADR-0009 框架内、候选 ②/④ 已被裁决排除并经 Alternatives 复核、证据边界（UDP-only/kind 单节点/test CA/模拟 S-SBC，运营商 S-SBC 亲和为外部未知 X1/D-1）已专节声明，未决项均为参数与命名级而非机制级；定稿后 REQ-NF-19 判据固化，解锁 FEAT-001 实现批（next-batches §1 序 4 的显式前置即本项）。
- 依据路径：docs/architecture/adr/0032-zero-loss-rolling-upgrade.md（L17、L92–105、L111–126、L128–138、L165–175）；docs/handoff/2026-11-24-feat-001-adr-0032-pilot-a.md §8（L108–118）；docs/handoff/2026-11-24-as-agent-loop-next-batches.md §1 序 4（L18）、§3.1；docs/requirements/features.md L29（FEAT-001 行现状）。

### D2 — ADR-0033（REQ-S-1 whitelist OR→AND）draft→定稿 + 三项语义 Open items

- 决策项：ADR-0033 Status draft→accepted + D1–D5 评审 + 三项语义 Open items 裁决：(a) 默认态最终翻转时机、(b) AND 下单维配置语义、(c) toggle 命名/粒度。
- 现状：feat 分支 docs/architecture/adr/0033-peer-allowlist-and-match.md Status 为 draft；收紧方向 OR→AND 系维护者 2026-10-31 D4-02 裁决（"accept tightening, all at suggested values"），draft 不重开方向；D1 `PeerPolicy.require_both_dimensions: bool = False`（默认 off，现网行为逐位不变）、D2 AND 语义（严格读法：AND-on 下空 address 维或空 cert 维 deny-all）、D3 env `AS_PEER_WHITELIST_MATCH_AND`（单一规范名、truthy {1,true,yes,on}、无别名）、D4 empty-policy fail-closed 保留、D5 仅在 toggle on 时部分推翻 ADR-0016 "and/or" 匹配规则；Open items 三项均"最保守读法已采、未静默决定"：(a) 默认态维持 off、翻转留 canary 证据后裁决，(b) 单维配置采严格 deny-all（拒绝宽松回退读法），(c) 采进程级 env 命名、不提案 per-peer 粒度。
- 可选项：(i) 三项 Open items 全部采信保守读法并定稿；(ii) 对 (a)/(b)/(c) 单项改判（如宽松单维回退、per-peer 粒度、立即翻转默认态）；(iii) 整体要求修订再审。
- 预审建议：倾向 (i)——三项保守读法与 D4-02 "收紧"方向一致、均显式上报且分支代码严格按 draft 语义落地（含 falsy 边界 pin）；裁决 (b) 时注意已声明的副作用：loopback fallback 仅配 addresses，AND-on 下 deny-all 属保守意图而非疏漏（ADR-0033 Negative/accepted 节原文）；裁决 (a) 建议以 env 级 canary 证据（403 合法对端拒绝率 / `as_sip_responses_total`）为前置；(c) 与 ADR-0006 后续版本化配置管线兼容；若任一项改判，须与 D3 合并裁决同批考虑，避免定稿语义与分支代码二次冲突（next-batches §1 序 5 亦因此建议 D4-01 排在序 2 之后）。
- 依据路径：feat 分支 docs/architecture/adr/0033-peer-allowlist-and-match.md（Decision D1–D5、Toggle adjudication 四问、Open adjudication items 表、Negative/accepted 节）；feat 分支 docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md §1（三点保守解释显式上报）、§5-4/§5-6；docs/handoff/2026-11-24-as-agent-loop-next-batches.md §1 序 2（L16）、序 5（L19）、§3.2-4/§3.2-6。

### D3 — Pilot B 分支 feat/feat-002-whitelist-and 合并裁决

- 决策项：分支合并 / 继续保留 / 要求修订，三选一并留裁决记录（next-batches §3.2-1 要求）。
- 现状：分支自 main@93aa5ec 切出，累计 20 commits（next-batches §3.2-1 口径；归档时点 diff 区间 93aa5ec..6a84766 为 14 commits，其后落 critic closeout/retro 等收尾 commits，见 Pilot B handoff §4 commit 链）；验证链：make gate 1470 passed / 1 skipped / 271 deselected（PASS-gate-closeout-2026-11-24.txt，第 8 个证据文件自身 +2 参数化守护、tally 机理在文件内）、gate-strict / chart-check / alert-check / requirements-registry 全 PASS、test-e2e 12 passed 无 skip；唯一 FAIL 为 m2-native，归因环境缺 libpopt-dev/libc-ares-dev（pkg-config 实测），非本变更引入（本变更纯 Python），FAIL 证据在案并标 "Not pass evidence"；默认 off 现网行为不变（ADR-0033 D1/D5）；critic 审计唯一 gap G-P1-1（handoff §3 "1468 复跑"结论缺证据三元组的循环指向）已闭环：append_task 提单（682e6bc）→ fixer 落盘 closeout 证据 + handoff 带日期补记 + 索引行（a0ba9c4）→ reviewer 复核轮独立复跑 gate 1470/1 可复现，0 悬空。
- 可选项：(i) 直接合并（以 1470/1 + e2e 12 为据，m2-native 作为合并后补充验证）；(ii) 合并前置先补包复跑 m2-native 全绿再合并（next-batches §1 序 2 前置条件原文口径）；(iii) 继续保留分支，待 ADR-0033 定稿后一并处置；(iv) 要求修订后再议。
- 预审建议：选 (ii)——按 next-batches 序 2 原文，以"维护者评审 ADR-0033 D1–D5 与 Open items + m2-native 环境补包后复跑"为合并前置，使合并基线上不留 "Not pass evidence" 悬项；理由：代码/文档/测试链证据已齐且默认态零行为变化，剩余风险集中于环境前提缺口，补包为一次 apt 安装 + 一轮 make m2-native，成本远低于合并后返工；(i) 虽可辩护（FAIL 非变更引入）但不建议；无论合并与否均须留裁决记录。
- 依据路径：feat 分支 docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md §3 验证链表 + §4 commit 链与分支处置；feat 分支 docs/reviews/2026-11-24-feat-002-critic-review.md §2（gap 清单）/§4（处置记录）；docs/handoff/2026-11-24-as-agent-loop-next-batches.md §1 序 2（L16）、§3.2-1/§3.2-7。

### D4 — m2-native 环境补包复跑（D3 合并前置之一）

- 决策项：apt 安装 libpopt-dev / libc-ares-dev 并复跑 make m2-native 的时机与授权。
- 现状：FAIL-m2-native-2026-11-24.txt（feat 分支 docs/acceptance/artifacts/feat-002/2026-11-24/）：restore=0、build=2，pkg-config 实测缺 libpopt-dev/libc-ares-dev；prebuilt 路径同样先检依赖、无法绕过；smoke 未跑；handoff §3 明示 "apt 安装属系统级变更超 scope"，故 pilot 未代行补包；retro 与 self_critic A4 均登记触发条件 = 环境补包（维护者动作），无静默推迟。
- 可选项：(i) 维护者执行（或显式授权执行）补包后立即复跑，作为 D3 前置；(ii) 暂缓补包，FAIL 证据维持在案（不阻塞纯 Python 路径的评审与合并裁决本身）。
- 预审建议：选 (i) 且安排在本批次 review 早期执行——补包复跑若 PASS 则验证链全绿闭环、D3 的 (ii) 路径即解锁，若仍 FAIL 则归因升级为环境专项另行处置；apt 属系统级变更，须维护者亲自执行或显式授权环境操作，agent 不代行。
- 依据路径：feat 分支 docs/acceptance/artifacts/feat-002/2026-11-24/FAIL-m2-native-2026-11-24.txt + 同目录 README 索引；feat 分支 docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md §3、§5-7；docs/handoff/2026-11-24-as-agent-loop-next-batches.md §3.2-7（L55）；feat 分支 execution/FEAT-002/round001/self_critic.md A4。

### D5 — 待回写清单合并索引（逐项 现状→目标值）

- 决策项：两试点全部待回写项的批量落盘（维护者执行或授权回写批；agent 一律不代改，hard_constraints 块 B）。
- 现状→目标 1：features.md FEAT-001 行状态词——现状 "adjudicated — carried ADR (planned ADR-0032) not yet drafted; implementation not started"（docs/requirements/features.md L29，已过时）→ 目标：反映 ADR-0032 draft 已落盘（如 carried ADR drafted / pending review，措辞维护者定）。
- 现状→目标 2：features.md FEAT-002 行状态词——现状 "in implementation"（该行现仅在 feat 分支，commit 975778d 登记）→ 目标：合并 + 验收裁决后推进到下一状态（landed 或维护者定词）。
- 现状→目标 3：REQ-NF-19 头部 Carried ADR 行——现状 "to be drafted (planned number ADR-0032)"（docs/requirements/req-nf-19-zero-loss-rolling-upgrade.md，已过时）→ 目标：指向 docs/architecture/adr/0032-zero-loss-rolling-upgrade.md（draft；定稿后同步 accepted）；Status 行同步更新。
- 现状→目标 4：prd.md / m8-test-plan-matrix.md——REQ-NF-19 判据现状 draft（随 ADR-0032 裁决固化）→ 目标：判据定稿后在 prd.md 与 m8-test-plan-matrix.md 登记；m8-test-plan-matrix REQ-S-1 行 status/signed_by 现状 open/未签（本轮仅 append evidence 注记）→ 目标：维护者翻转状态词与签字。
- 现状→目标 5：test-plan.md §3 两条 draft checkbox——现状为 pilot 代行标注（feat 分支）→ 目标：维护者勾选与状态词定稿。
- 现状→目标 6：requirements/README.md 索引——现状未登记 REQ-NF-19 进展 → 目标：如需则登记进展条目（Pilot A handoff §8）。
- 现状→目标 7：ADR-0032/0033 Status 行 + adr/README Register + system-architecture ledger——现状均为 draft（0032 的 §0/§6.2 ledger 未 sync、0033 的 §0 未登记而 §9.2 注记已同批落盘）→ 目标：各自定稿后 draft→accepted 并同步 ledger 与 Register。
- 现状→目标 8：VERSION / CHANGELOG——现状未动（两试点均未发版）→ 目标：本试点不发版；发布节奏维护者定（feature 实现批再议）。
- 可选项：全量一次回写批 / 按 D1–D4 裁决进度分批回写。
- 预审建议：分批——FEAT-001 侧（目标 1/3/4 前半/6/7 前半）随 ADR-0032 定稿同批；FEAT-002 侧（目标 2/4 后半/5/7 后半）随合并裁决同批；VERSION 独立按发布节奏定；理由：与 next-batches §3.1/§3.2 分组一致，避免状态词先于裁决事实。
- 依据路径：docs/handoff/2026-11-24-feat-001-adr-0032-pilot-a.md §8（L108–118）；feat 分支 docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md §5（七项清单）；docs/handoff/2026-11-24-as-agent-loop-next-batches.md §3.1/§3.2（L30–57）；docs/requirements/features.md L29。

### D6 — 既有维护者签字/独立复核项（指针汇总，不重复展开）

- 决策项：各既有 review 记录的裁决栏、签字栏与独立复核栏的处置。
- 现状 1：feat 分支 docs/reviews/2026-11-24-feat-002-critic-review.md §5 独立复核栏留白、§6 签字 pending——原文要求维护者自行复核或"另派 agent 回正文逐条实证（不采信本表自述）"，重点复核对象为 G-P1-1 修复是否实质消除循环指向（读 PASS-gate-closeout 证据正文 + handoff §3 补记 + 复跑 gate）与 self_critic.md A1 基线条款"已覆盖"判定是否越出证据范围。
- 现状 2：E16 三份 review record 签字（docs/reviews/2026-11-02-e16-f5-route-set-review.md、2026-11-02-e16-f12-docs-review.md、2026-11-02-e16-f12-impl-review.md，无代签授权，登记见 master-list §1 E16 行）。
- 现状 3：两试点全部 approve 闸门均为 pilot 代行批准标注（Pilot A handoff §5 逐处四条；Pilot B 同口径），不构成维护者签字。
- 现状 4：其余既有项（O-4 PRD/M8-matrix 登记、E14 遗留、环境限制复跑）见 next-batches §3.3 指针，本文档不重复展开。
- 可选项：维护者直接逐项签字 / 授权独立 agent 复核后代呈 / 维持 pending 排期。
- 预审建议：critic-review §5 优先处置——它是 D3 合并裁决的直接输入，建议按其原文口径"另派 agent 回正文逐条实证"或维护者亲自复核后再合入 D3 判断；E16 等既有项维持 next-batches §3.3 既有指针与节奏，不因本批次改变优先级。
- 依据路径：feat 分支 docs/reviews/2026-11-24-feat-002-critic-review.md §5/§6 + feat 分支 execution/FEAT-002/round001/self_critic.md（Header 独立性声明）；docs/reviews/2026-11-02-e16-f5-route-set-review.md、2026-11-02-e16-f12-docs-review.md、2026-11-02-e16-f12-impl-review.md；docs/handoff/2026-11-24-as-agent-loop-next-batches.md §3.3（L59–64）；docs/handoff/2026-11-24-feat-001-adr-0032-pilot-a.md §5。
- 范围外指针（2026-11-26 维护者裁决）：E16 三签字（2026-11-02-e16-f5-route-set-review.md、-f12-docs-review.md、-f12-impl-review.md）等既有遗留项不在本次 review 范围，仅作指针保留。

### 人工 review 判定规则（2026-11-26 新增）

本次人工 review 的对象按以下四条规则判定（D7 范围表据此划定）：

1. **绑定维护者专属闸门的产出 → 必须人工**：产出凡绑定维护者专属闸门——裁决列空、签字位空、状态回写、分支合并——该闸门动作必须由维护者（或其显式授权）完成，agent 不代行。
2. **会被后续流程消费的 AI 结论性文档 → 人工裁决必需**：ADR draft accepted 后即成为实现依据、合并裁决直接改变分支状态，此类结论性文档必须人工裁决；review 对象是其内容（结论是否成立），而非记录本身。
3. **AI 过程记录 → 无需逐字 review**：retro、review 记录、CLI 制品等过程记录仅供追溯与抽查，不要求人工复读；除非其中显式标注"需人接手"的待办（该待办绑定的动作仍须人工完成）。
4. **已裁决事项 → 不重开**：已裁决的方向与结论不因本批次重开；已裁决遗留项按维护者 2026-11-26 范围裁决移至 D6 范围外指针。

**三份 AI 审计记录的明确说明**：pilot-a-review、pilot-a-review-round2、critic-review 的正文属裁决输入材料，不要求人工逐字复读；人工动作只是其绑定的裁决/签字/复核——pilot-a-review 的 Adjudication 裁决列填写（绑定 D1）、critic-review 的 §5 独立复核与 §6 签字（绑定 D6）；round2 无新增人工动作（proceed 为 pilot 代行批准，其收敛结论由 D1 定稿动作消费）。

### D7 — 本次人工 review 范围与材料位置总表（2026-11-26 重写）

- 重写说明：初版 D7 只列文件名、缺所在分支与查看方式（维护者反馈缺陷①），且曾把 AI 审计记录误标为"需要人工 review"（缺陷②）；现按「人工 review 判定规则」重写为范围与位置总表。初版阅读顺序建议保留：按 FEAT-001→FEAT-002、review 记录→retro 复盘排序，与 D1–D6 依赖对应。

**最小人工范围表（4 项）**：

| # | 人工范围项 | 位置（分支） | 人工动作 | 对应决策点 |
|---|---|---|---|---|
| 1 | ADR-0032 定稿（draft→accepted，含 300 s 边界值提案与 toggle 四问裁决） | main | 逐条评审 Decision 1–6 后定稿，并同步 adr/README Register 与 ledger | D1 |
| 2 | ADR-0033 定稿 + 三项语义 Open items (a)(b)(c) 裁决 | feat/feat-002-whitelist-and | 评审 Decision D1–D5 + Open items 三项裁决后定稿；与分支合并同批考虑 | D2 |
| 3 | Pilot B 分支 feat/feat-002-whitelist-and 合并裁决（前置：m2-native 补包复跑全绿） | feat/feat-002-whitelist-and（合并目标 main） | 先完成 m2-native 补包复跑（维护者执行或显式授权）全绿，再三选一裁决并留裁决记录 | D3（前置 D4） |
| 4 | critic-review §5 独立复核 + §6 签字 | feat/feat-002-whitelist-and | 按其原文口径回正文逐条实证（或维护者亲自复核）后填 §5、签 §6 | D6 |

**5 份核心材料位置表**（性质口径：AI 审计记录 = 裁决输入，人工动作是其绑定的裁决/签字/复核而非复读正文；retro = 过程记录，人工可抽查不必复读）：

| # | 文件路径 | 所在分支 | 查看方式 | 性质 |
|---|---|---|---|---|
| 1 | docs/reviews/2026-11-24-feat-001-pilot-a-review.md | main | 直接打开 | AI 审计记录 = 裁决输入（Adjudication 裁决列空待维护者 → 绑定 D1） |
| 2 | docs/reviews/2026-11-24-feat-001-pilot-a-review-round2.md | main | 直接打开 | AI 审计记录 = 裁决输入（proceed 为 pilot 代行批准，非维护者签字） |
| 3 | execution/FEAT-001/round001/retro.md | main | 直接打开 | retro = 过程记录，人工可抽查不必复读 |
| 4 | docs/reviews/2026-11-24-feat-002-critic-review.md | feat/feat-002-whitelist-and | `git show feat/feat-002-whitelist-and:docs/reviews/2026-11-24-feat-002-critic-review.md` | AI 审计记录 = 裁决输入（§5 复核留白 / §6 签字 pending → 绑定 D6） |
| 5 | execution/FEAT-002/round001/retro.md | feat/feat-002-whitelist-and | `git show feat/feat-002-whitelist-and:execution/FEAT-002/round001/retro.md` | retro = 过程记录，人工可抽查不必复读 |

**配套材料**（不占 5 份名额）：

| 材料 | 文件路径（精确文件名） | 所在分支 | 查看方式 |
|---|---|---|---|
| ADR-0032 | docs/architecture/adr/0032-zero-loss-rolling-upgrade.md | main | 直接打开 |
| ADR-0033 | docs/architecture/adr/0033-peer-allowlist-and-match.md | feat/feat-002-whitelist-and | `git show feat/feat-002-whitelist-and:docs/architecture/adr/0033-peer-allowlist-and-match.md` |
| self_critic.md | execution/FEAT-002/round001/self_critic.md | feat/feat-002-whitelist-and | `git show feat/feat-002-whitelist-and:execution/FEAT-002/round001/self_critic.md` |
| Pilot A handoff | docs/handoff/2026-11-24-feat-001-adr-0032-pilot-a.md | main | 直接打开 |
| Pilot B handoff | docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md | feat/feat-002-whitelist-and | `git show feat/feat-002-whitelist-and:docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md` |
| features.md / next-batches | docs/requirements/features.md、docs/handoff/2026-11-24-as-agent-loop-next-batches.md | main | 直接打开 |

- 查看纪律：feat 分支材料一律 `git show feat/feat-002-whitelist-and:<路径>` 只读查看，勿 checkout/restore；源仓 3rdparty-as 与 ntas-ml 全程零触碰。

## 三、AI 辅助边界声明

本文档由 AI 收尾 agent 于 2026-11-25 依上列素材生成，属 AI 预审摘要，可被人工整体或逐条推翻；全部"预审建议"仅供排序与提效参考，不构成裁决、签字、合并或回写授权；裁决权、签字权、合并权与回写执行专属维护者（AGENT.md §3 / hard_constraints 块 B 口径）；若本文档与各素材原文冲突，以素材原文为准。
