# S11：CANCEL 与最终响应竞态

## 场景描述

ADR-0019 §5 S11：Caller 发送 CANCEL 后，若被叫同时返回最终响应（2xx 或 6xx），AS 不得产生重复 ACK / 错误路由，须按事务语义收敛。

真正的"同时到达"无法用脚本确定性驱动，本 README 记录的是竞态区间的**两个确定性时序边界**在产品 native 栈上的实际行为：

- `cancel-while-proceeding`：被叫先回 `180 Ringing`（下游早对话已建立、无最终响应），caller 再发 CANCEL —— CANCEL 先于任何下游最终响应到达（真实 B2BUA CANCEL 转发分支，`runtime_module.cxx` branch ①）；
- `cancel-after-200`：完整 happy path 走到 AS 向上游转发 200 OK、双腿 ACK 完成之后，caller 再发迟到的 CANCEL（竞态中 caller 实际会发出的报文形态：无 To tag、复用 INVITE 的 branch、CSeq 1 CANCEL）—— RFC 3261 §9.1 的"INVITE 已 Accepted"侧。

注：两个子例各自的消息集合在不同 run 中稳定一致，但 **AS 内部事件循环的调度会让个别消息的先后顺序在 run 之间变化**（下文标注了两处已观测到的顺序抖动）；capture 文件名中的 `NN` 是该 run 的 capture 顺序，因此本 README 用文件名通配式指代报文。

## 关键断言（仅记录 capture 实际显示的行为）

### cancel-while-proceeding 子例（12 条消息）

实际消息集合（样本 run 的逐字节报文；tag/branch 为该 run 实际值）：

1. `cancel-while-proceeding-*-in-trunk-invite.txt` — 主叫 INVITE（带 SDP offer），入腿 Call-ID `s11-cancel-race-cancel-while-proceeding-…@127.0.0.1`，主叫 Via（branch `z9hG4bK-9f08611a…` + rport），To 无 tag
2. `cancel-while-proceeding-*-out-trunk-100.txt` — AS 发上游 100 Trying：入腿 Call-ID，To 加 AS 本地 tag（样本 `281cd7ec`），单 Via = 主叫 Via（rport 回填）
3. `cancel-while-proceeding-*-out-core-invite.txt` — 出腿 INVITE：Request-URI = FORWARD 目标 `sip:+15559990002@127.0.0.1:46619;transport=udp`；出腿 Call-ID 由 AS 生成（样本 `UjBG7WIJNhegX3RocPSRFA..`，与入腿不同）；From 重写为 `<sip:as-runtime@127.0.0.1:44886>;tag=33b351ec`；入腿 SDP offer 原样带出；带 `Allow` 头
4. `cancel-while-proceeding-*-in-core-180.txt` — 被叫侧回 `180 Ringing`（本脚本注入，建立下游早对话；To tag `s11-core-peer` + Contact）
5. `cancel-while-proceeding-*-in-trunk-cancel.txt` — 主叫 CANCEL（竞态报文形态：与 INVITE 同 Request-URI、同 Via branch、同 From/Call-ID，CSeq `1 CANCEL`，To 无 tag）
6. `cancel-while-proceeding-*-out-trunk-200.txt` — **AS 对 CANCEL 回 200 OK**：CSeq `1 CANCEL`，入腿 Call-ID，单 Via = 主叫 Via（branch 保留、rport 回填），To = AS tag
7. `cancel-while-proceeding-*-out-trunk-487.txt` — AS 向上游发 `487 Request Terminated`（CSeq `1 INVITE`，入腿 Call-ID，To = AS tag，单 Via = 主叫 Via）
8. `cancel-while-proceeding-*-out-core-cancel.txt` — **AS 把 CANCEL 转发到下游**（真实 B2BUA CANCEL 转发）：Request-URI = 出腿目标，出腿 Call-ID，From = `as-runtime` tag，Via branch 与出腿 INVITE 的事务 branch 一致（样本 `z9hG4bK-524287-1---6b6878a6…`）；运行期观测 `RESIP_RUNTIME_OUTBOUND_CANCEL_FORWARD inbound_call_id=…`
9. `cancel-while-proceeding-*-in-core-200.txt` — 被叫对转发的 CANCEL 回 200（本脚本注入，标准 peer 行为）
10. `cancel-while-proceeding-*-in-core-487.txt` — 被叫对出腿 INVITE 回 `487 Request Terminated`（本脚本注入）
11. `cancel-while-proceeding-*-out-core-ack.txt` — **AS 自己对出腿 487 生成 ACK**：CSeq `1 ACK`，与出腿 INVITE 同 Call-ID、同 Via branch（non-2xx ACK 留在客户端事务内）
12. `cancel-while-proceeding-*-in-trunk-ack.txt` — 主叫 ACK（本脚本注入，non-2xx ACK 复用 INVITE branch，To = AS tag）

- **顺序抖动（观测到）**：上游 487（#7）相对"下游 CANCEL 转发（#8）/ 下游 487（#10）"的先后顺序随 run 变化——两个样本 run 中 #7 出现在 #10 之后（下游 487 到达后才发上游 487），另一次样本 run 中 #7 紧跟 #6 之后、先于 #8。两种顺序均被真实观测，capture 文件名的 `NN` 相应不同
- **180 不被转播**：观测窗口（1.0s）内 AS 未把被叫的 180 Ringing 转给主叫（capture 中无 `out-trunk-180` 文件）——观测行为，如实记录
- **无重复 ACK（S11 核心判据）**：trunk 侧 ACK 仅由主叫发出（capture 中无 `out-trunk-ack`，AS 不 ACK 自己发的上游 487）；core 侧 ACK 仅一条（AS 的 non-2xx ACK）
- **无错误路由**：出腿 INVITE 仅一条（无重复外呼、无新对话）；trunk 侧所有消息携带入腿 Call-ID，core 侧所有消息携带出腿 Call-ID，双腿隔离与文件名 in/out + trunk/core 标注一致
- **收敛形态**：CANCEL → 200（对 CANCEL）+ 下游 CANCEL 转发 → 487 映射回上游 → 每条非 2xx 恰好一个 ACK，双腿干净终结。符合 ADR-0019 §5 S11"按事务语义收敛、无重复 ACK/错误路由"的判据

### cancel-after-200 子例（11 条消息）

实际消息集合（样本 run 的逐字节报文）：

1. `cancel-after-200-*-in-trunk-invite.txt` — 主叫 INVITE（带 SDP offer），入腿 Call-ID `s11-cancel-race-cancel-after-200-…@127.0.0.1`
2. `cancel-after-200-*-out-trunk-100.txt` — AS 100 Trying（To 加 AS tag）
3. `cancel-after-200-*-out-core-invite.txt` — 出腿 INVITE（出腿 Call-ID 由 AS 生成，独立于入腿；SDP 带出）
4. `cancel-after-200-*-in-core-200.txt` — 被叫 200 OK（SDP answer，To tag + Contact；本脚本注入）
5. `cancel-after-200-*-out-trunk-200.txt`（CSeq `1 INVITE` 那条）— **AS 向上游转发 200 OK**：入腿 Call-ID，单 Via = 主叫 Via（rport 回填），SDP answer 逐字节透传，附 `Contact`/`Allow`；运行期观测 `RESIP_RUNTIME_UAS_ANSWER_RELAYED outgoing_call_id=…`
6. `cancel-after-200-*-in-trunk-ack.txt` — 主叫 ACK（2xx ACK，新 branch，CSeq `1 ACK`；本脚本注入）
7. `cancel-after-200-*-out-core-ack.txt` — **AS 自己对下游 200 生成 2xx ACK**（出腿 Call-ID）
8. `cancel-after-200-*-in-trunk-cancel.txt` — 主叫迟到的 CANCEL（竞态报文形态：To 无 tag，复用 INVITE branch，CSeq `1 CANCEL`；本脚本注入）
9. `cancel-after-200-*-out-trunk-200.txt`（CSeq `1 CANCEL` 那条）— **AS 对迟到的 CANCEL 回 200 OK**（入腿 Call-ID）——不是 481，也不是静默
10. `cancel-after-200-*-out-trunk-bye.txt` — **AS 主动向主叫发 BYE 拆除已建立的对话**：CSeq `2 BYE`，From = AS 侧（样本 tag `b4eec061`），To = 主叫侧（tag `s11-caller`），入腿 Call-ID（此前主叫未发过 BYE）
11. `cancel-after-200-*-in-trunk-200.txt` — 主叫（按真实 UA 行为，本脚本注入）对该 BYE 回 200 OK，拆除完成；样本 run 中该 BYE 重传 2 次（折叠计数，不落文件）

- **顺序抖动（观测到）**：主叫 ACK（#6）与 AS 对下游 200 的 2xx ACK（#7）的先后顺序随 run 变化（一次样本 run 先 #6 后 #7，另一次相反）；两者都出现，各恰好一条
- **呼叫未存续**：迟到的 CANCEL 之后，AS 回 200 并随即自己向主叫发 BYE 结束通话。capture 中无 `out-core-bye` / `out-core-cancel` —— **下游腿在观测窗口内没有收到任何拆除报文**（观测行为，如实记录，见诚实缺口）
- **无重复 ACK / 无错误路由**：core 侧 2xx ACK 仅一条；AS 不 ACK 自己发的上游 200（capture 无 `out-trunk-ack`）；发往主叫的 200（#9）与 BYE（#10）都按入腿 Call-ID 正确回到主叫侧
- **与占位 README 引用的 RFC 3261 §9.1 预期不符**：占位 README 写"INVITE 已 Accepted（已发 200 OK）则 CANCEL 被忽略、呼叫继续"；实际栈对已建立对话上的迟到 CANCEL 的处理是 **200（对 CANCEL）+ 主动 BYE 上游**，呼叫被 AS 主动终结。以 capture 为准

## 消息来源与补采记录

- **2026-11-01 产品 native `_resip_runtime`（reSIProcate 1.14.0，真实 UDP loopback）抓取**，脚本 `../capture_cancel_race.py`；每个子例独立 listener + 临时 UDP 端口，接线与 `src/platform/tests/test_m7_forward_two_leg_integration.py` 相同（trunk 侧主叫 peer、core 侧被叫 peer、一条 FORWARD 规则，目标 `sip:+15559990002@127.0.0.1:<core_port>;transport=udp`）。
- **非原始 POC capture**：POC 无确定性竞态工具（`S4-caller-cancel/` 的 POC capture 是收到 180 后固定 50ms 发 CANCEL 的 sippy 流程，不是本场景的竞态边界重放）；本目录 capture 全部来自本次产品栈实抓（多次运行观测，行为一致，落盘为最后一次样本 run）。
- 文件命名 `<sub-case>-NN-<in|out>-<trunk|core>-<desc>.txt`：in = 流向 AS，out = 离开 AS，trunk = 主叫侧，core = 被叫侧（同 S1/S10 方向约定）；保存的是逐字节原始报文。`NN` 为该 run 的 capture 顺序，个别消息的先后顺序随 AS 内部调度在 run 间抖动（上文已标注两处）。
- 连续字节相同的同 socket 报文按 UDP 重传处理：折叠计数并在脚本输出中报告，不落 capture 文件（样本 run：(a) 无重传；(b) trunk 侧折叠 2 次，即 AS BYE 的重传）。
- caller 侧 CANCEL 采用竞态真实报文形态（RFC 3261 §9.1：CANCEL 在 caller 收到任何响应之前构造——To 无 tag、复用 INVITE 的 branch 与 CSeq 号）；被叫侧 peer 按标准行为应答（(a) CANCEL→200、INVITE→487）。

## 诚实缺口

1. **真正的"同时到达"竞态不可确定性驱动**。本目录 capture 是竞态区间的两个确定性时序边界：CANCEL 严格先于下游最终响应（`cancel-while-proceeding`）、CANCEL 严格晚于上游 200 转发（`cancel-after-200`）。「CANCEL 与 2xx 在线路上毫秒级交错」以及 ADR-0019 §5 S11 提到的 **6xx 最终响应分支**，未被本次 capture 覆盖，本 README 与合同用例均不对这两个时序断言。
2. **CANCEL 先于任何下游响应（含 100）的分支不在本批范围**。`runtime_module.cxx` 的 `earlyCancelHarness` 分支（branch ②：CANCEL 在任何下游响应之前到达，DUM self-answers 487）是 harness 路径，由 E15/F-11 承载（`src/platform/tests/test_req_f11_cancel_race_integration.py` 与 `docs/acceptance/artifacts/m5/2026-10-12/FAILCLOSED-s11-cancel-before-any-downstream-response-2026-10-12.txt`），本批不采集、不断言。
3. **cancel-after-200 的下游腿拆除未观测到**。AS 回 200 并向主叫 BYE 之后，观测窗口内下游侧无任何 BYE/CANCEL（多次样本 run 在 ~4.5s–12.5s 的窗口内均未出现）。这是 capture 观测到的事实——可能是出腿泄漏，也可能由更长的栈内定时器兜底；本次不做推断性结论，出腿生命周期由后续 batch / 验收另行验证。
4. **cancel-while-proceeding 的"180 不被转播"是观测行为**（1.0s 观测窗口内无 `out-trunk-180`）；其内部机制（`onProvisional` 为空实现）是代码佐证，不是本次 wire 观测的结论。
5. 本批两个子例使用的 caller CANCEL 均为**无 To tag 的竞态形态**。带 To tag 的 CANCEL（caller 已学到 AS tag 后才发的形态）不属于竞态报文，未采集。

## 可执行证据（E14，2026-11-01）

- 合同用例：`src/platform/tests/test_s11_cancel_race_contract.py`（contract 层，14 例，全部读本目录 capture；缺失文件时 skip，即诚实缺口在合同层的表达）
- **计数口径**：此处「14 例」为合同用例数；23 个 .txt 为 capture 报文文件数（cancel-after-200 11 + cancel-while-proceeding 12），二者口径不同，不可相互核对。
- capture 复现：`uv run python testbed/contracts/sip-baseline/capture_cancel_race.py`（输出含每子例文件清单、折叠的重传计数与观测 NOTE）
