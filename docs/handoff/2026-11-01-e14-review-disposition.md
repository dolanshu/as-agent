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

# E14 四份 Review 的处置记录（2026-11-01）

> **输入**：[`2026-11-01-e14-review.md`](2026-11-01-e14-review.md)（入口汇总）+ [`../reviews/review-e14/`](../reviews/review-e14/) 下四份逐项目 review。
> **维护者指令**：「争议项落盘，其余先不动」——本文只落盘同意/保留记录与待裁决项，本轮**零修复**。
> **状态**：未 commit。所有代码 / README 修复与缺陷登记，等维护者对第 3 节逐条裁决后另批执行。

---

## 1. 审查输入与处置结论（2026-11-01）

- 审查输入为 `docs/reviews/review-e14/` 下四份文档：`S5-S6-S7a-S9.md`、`S10.md`、`S11.md`、`integration-process.md`；入口汇总见 [`2026-11-01-e14-review.md`](2026-11-01-e14-review.md)。
- 主 agent 在同意各子 review 结论前，对关键论断做了**独立核验**（抽查 `src/platform/native/resip_runtime/runtime_module.cxx` L1127 / L1130-L1176 / L1223-1224），非照单全收。
- **总体结论：同意主体，两处保留**（`integration-process.md` #3、#4/#5 的定性，见第 2 节）。
- **执行纪律**：本轮除本文件外零改动；所有代码 / README 修复与缺陷登记等维护者逐条裁决后另批执行。

---

## 2. 主 agent 对四份 review 的同意/保留记录

- **`docs/reviews/review-e14/S11.md`**：同意。出腿泄漏经独立核验为真实产品缺陷：`onTerminated`（`runtime_module.cxx:1130`）仅 `RemoteBye`（:1133）与 `RemoteCancel`+`mForwardActive` 守卫（:1157）两条出腿拆除路径；`onAnswer`（:1223-1224）在 200 转发后 erase 映射并将 `mForwardActive` 置 false → cancel-after-200 两分支均不可达，无定时器兜底。180 不转播 = `onProvisional`（:1127）空实现，独立功能缺口。两者均为 E14 暴露的既有缺陷，不阻塞 E14。
- **`docs/reviews/review-e14/integration-process.md`**：同意 #1（`trace/sink.py` I001 与 `api.py` require_trace_store ADR-0028 标注系主 agent 跑门禁时顺带修复的 E13 遗留，提交时应拆出 E14 单独成提交）；**保留 #3**（「POC 基线覆盖度总结」表的 S9/S10/S11「POC 无现成工具」是关于 POC 的历史事实，不应改写为只剩 S7b；过时的只是行尾「probe 阶段写对拍脚本」动作语，小改即可）；**不同意 #4/#5 的「账目不一致」定性**（16/14 = 测试用例数，17/23 = capture 报文数：S10=3+7+7、S11=12+11，两套口径各自 README 已写明；审查者自陈未读 S10/S11 README）。
- **`docs/reviews/review-e14/S5-S6-S7a-S9.md`**：6 条全部成立。P1（S9 `ok_cseq` 缺非空守卫→IndexError）、P6（S7a 补 Content-Length=230 断言 + answer 侧 SDP lines）、P5-S5（补 `startswith(ingress_call_id + "-b2b_")` 断言）属随手修；P5-S6（规则归因降调为推断）同意；P2（端口断言）部分同意（golden corpus 端口是 capture 事实，抽常量+注明重抓需同步即可）；P3/P4 需决策。
- **`docs/reviews/review-e14/S10.md`**：同意。问题 2 为真 bug（`-2` 去重后缀使 408 状态码解析退化为假 skip，应改读文件首行判 finality）；问题 1 与 S11#5 同源（先删旧 corpus 再抓 + 缺失即 skip → 静默绿）；问题 3/4/5/6 均为小改进。

---

## 3. 待维护者裁决清单（每条给建议值，裁决前不动）

| # | 事项 | 建议值 | 波及面 |
|---|---|---|---|
| 1 | 出腿泄漏缺陷单（cancel-after-200 下游腿不拆除） | 开 P1 缺陷单，E14 之后修复；修复点 `onTerminated` 出腿级联条件从「仅 RemoteBye」放宽为「存在入腿↔出腿映射即 `mDum->end(dialogSetId)` 并 erase」；修复后同步 `S11-cancel-race/README.md:56/:72` 与 `test_s11_cancel_race_contract.py:383-399`（该用例现把缺陷行为断言为基线，修复后会按设计失败） | `runtime_module.cxx` / S11 合同层 |
| 2 | 180 不转播（`onProvisional` 空实现，主叫无回铃音） | 单独立项/Story，不计入 E14 阻塞 | native FORWARD 路径 |
| 3 | 合同层「基线文件缺失→skip」语义（S10-1 / S5-S6-S7a-S9 P3） | 核心证据文件缺失改 fail（corpus 完整性属回归），可选头缺失保留 skip；**波及已合入的 S8 用例与 `test_derived_baseline.py`，需同批修改** | `src/platform/tests` 多文件 |
| 4 | helper 三件套抽取 vs 自包含（P4） | 保持每文件自包含 + 文件头注明刻意取舍 | 6 个 `test_s*_contract.py` |
| 5 | 补采脚本「先删旧 corpus 再抓」加固（S10-1b / S11#5） | 先写临时目录、校验通过后原子替换；失败不删旧 corpus；补 corpus 完整性用例 | `capture_non2xx.py` / `capture_cancel_race.py` |
| 6 | 提交切分（integration-process §五） | A = E13 残余两文件（`sink.py` + `api.py`）单独提交；B = E14 主体（先落第 4 节无争议小修后）；C = review 产物入库与否单独定 | git 历史切分，归维护者 |
| 7 | S6 端口断言处理（P2） | 抽模块常量 `_TRUNK_EP`/`_CORE_EP` + docstring 注明「本次 capture 临时端口，重抓需同步更新」 | `test_s6` |
| 8 | review 产物（`2026-11-01-e14-review.md` + `docs/reviews/review-e14/` + 本文件）是否入库 | 待定；若入库随批次 C，若不入库需在 .gitignore/handoff 约定中明确 | `docs/handoff` |

---

## 4. 无争议小修清单（无需决策，待维护者一声令下即执行）

- S9 `ok_cseq` 守卫；
- S7a Content-Length=230 断言 + answer 侧 documented-SDP-lines（parametrize）；
- S5 `startswith(ingress + "-b2b_")` 断言；
- S10 状态码解析改读文件首行判 finality；
- S11 README「~4.5s–12.5s 窗口」精确为「CANCEL 后约 4.5s 观测窗口（多次 run 一致）」；
- `sip-baseline/README.md` 覆盖度总结行尾动作语小改；
- summary/master list 补「测试用例数 vs capture 报文数」口径说明。

---

## 5. 与既有登记的关系

- cancel-after-200 行为偏差已作为待裁决项登记于 [`2026-10-30-r2612-cont-execution-plan-summary.md`](2026-10-30-r2612-cont-execution-plan-summary.md) §4.2；本文件以 review 的代码证据链将其升级为「已确认真实缺陷（待裁决排期）」。
- E14 批次状态与更正记录见 master list §1 与 execution-plan §10（2026-11-01 更新），本文不重复。

Written to disk: 2026-11-01. Status: disposition record for the four E14 review docs; adjudication pending per row; no code changed in this round.
