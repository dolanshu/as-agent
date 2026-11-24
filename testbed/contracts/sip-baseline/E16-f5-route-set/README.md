# E16-F5：UAC 腿 route_set 来源（pre-fix / post-fix 基线）

## 场景描述

真实栈（native reSIProcate `_resip_runtime`，UDP loopback）上的一轮正常呼叫，接线方式同 `capture_cancel_race.py`：trunk 侧主叫 peer、core 侧被叫 peer、一条 FORWARD 规则。

- trunk peer 发入腿 INVITE，携带 S-SBC 形态的 `Route: <sip:127.0.0.1:<as-port>;lr>` 头（S1 baseline 第 11 行形态，见 `../S1-basic-call/01-in-invite-trunk.txt`）。
- core peer 对出腿 INVITE 回 **带 `Record-Route: <sip:127.0.0.1:<core-port>;lr>` 的 200 OK** + answer SDP（REQ-F-5 point 4 / S8 形态，见 `../S8-route-record-route/README.md`）。
- 呼叫完整走完：100 → 出腿 INVITE → 200（Record-Route）→ 双侧 ACK → 上游 200 → BYE → 双侧 200。

## 观察点

`ResipRuntimeListener.on_dialog_established` 回调 payload（含嵌套 `uac_leg` dict）原样记录在 `uac-leg-route-set-observed.txt`（JSON）。缺陷位置：`src/platform/native/resip_runtime/runtime_module.cxx` `buildUacLegDict`（L755）的 `route_set` 取自 AS 自己发出的 outbound INVITE，而非下游 200 OK（RFC 3261 §12.1.2）。

## 关键断言（post-fix 才能全绿）

- A1（wire，已满足）：core peer 的 200 OK 携带 `Record-Route: <sip:127.0.0.1:<core-port>;lr>`（`04-in-core-200.txt`）。
- A2（观察点，pre-fix 不满足）：`uac_leg.route_set` 含下游 200 OK 的 Record-Route（RFC 3261 §12.1.2；本次单跳无顺序歧义）。pre-fix 观察值是 `[]`。
- A3（REQ-F-5 相邻断言，pre-fix 不满足）：AS 转发给 trunk 的上游 200 OK 携带下游 Record-Route（handoff R2612_Cont.md §3「trunk 侧 Record-Route 头转发」）。pre-fix 观察为无（`06-out-trunk-200.txt`）。

## pre-fix 观察记录（抓取日期：2026-11-02）

- **`uac_leg.route_set` 实际观察值：`[]`（空列表）**。
- 外层 UAS leg `route_set` 同样为 `[]`（入腿 INVITE 只有 Route 头、无 Record-Route，`buildRouteSetList` 读 `h_RecordRoutes`）。
- **缺陷证据：`uac_leg.route_set` 不含下游 Record-Route** —— core 的 200 OK 明确携带 `Record-Route: <sip:127.0.0.1:47549;lr>`（`04-in-core-200.txt`），而观察到的 `uac_leg.route_set` 为空；与 `03-out-core-invite.txt`（AS 自己发出的出腿 INVITE 无任何 Record-Route 头）互相印证，证实 route_set 取自 outbound INVITE 而非下游 200 OK。
- 相邻观察：AS 发给 trunk 的上游 200 OK（`06-out-trunk-200.txt`）不带 Record-Route，与「下游回复里的 Record-Route 没往上游转」（R2612_Cont.md §3）一致。
- 排序观察：本轮 AS 收到 core 200 后先向下游发 ACK（`05-out-core-ack.txt`，DUM UAC 自动 ACK）再向上游转发 200（`06-out-trunk-200.txt`）；此前试跑也观察到过先转发 200、caller ACK 后再转发下游 ACK 的顺序（`capture_cancel_race.py` 系探针的已知调度抖动）。两种顺序均为合法观察，不影响观察点结论。

## 消息来源

**本探针真实抓取**（非 POC mock、非手工构造）：`uv run python testbed/contracts/sip-baseline/probe_e16_f5_route_set.py`，2026-11-02，reSIProcate `_resip_runtime` 实栈运行。重传去重后共 11 条 wire 消息，本轮无重传。

### 文件清单

| 文件 | 内容 |
|---|---|
| `01-in-trunk-invite.txt` | trunk → AS 入腿 INVITE（带 SDP offer；第 11 行 `Route: <sip:127.0.0.1:44847;lr>`） |
| `02-out-trunk-100.txt` | AS → trunk 100 Trying |
| `03-out-core-invite.txt` | AS → core 出腿 INVITE（**无 Record-Route 头**） |
| `04-in-core-200.txt` | core → AS 200 OK（**带 `Record-Route: <sip:127.0.0.1:47549;lr>`** + answer SDP） |
| `05-out-core-ack.txt` | AS → core 下游 ACK（对出腿 200 的自动 ACK） |
| `06-out-trunk-200.txt` | AS → trunk 上游 200 OK（**无 Record-Route**） |
| `07-in-trunk-ack.txt` | trunk → AS 2xx ACK |
| `08-in-trunk-bye.txt` | trunk → AS BYE |
| `09-out-trunk-200.txt` | AS → trunk 200 OK（for BYE） |
| `10-out-core-bye.txt` | AS → core 转发 BYE |
| `11-in-core-200.txt` | core → AS 200 OK（for BYE） |
| `uac-leg-route-set-observed.txt` | `on_dialog_established` payload 原样 JSON + wire 侧 Record-Route 观察值 |

端口为本轮临时端口：AS 监听 44847，trunk peer 46848，core peer 47549。

## post-fix 观察记录（抓取日期：2026-11-02）

修复：`runtime_module.cxx` `buildUacLegDict` 的 route_set 实参由 outbound INVITE 改为下游 2xx 应答（RFC 3261 §12.1.2），`make m2-platform-resip-build` 重建后用同一探针复跑，输出在 `postfix/` 子目录（wire 文件 + `uac-leg-route-set-observed.txt`；根目录文件保持 pre-fix 原样）。探针脚本结尾打印的 "pre-fix baseline captured" 是脚本固有措辞，本轮内容为 post-fix 抓取。

本轮端口：AS 监听 47142，trunk peer 47036，core peer 46969。本轮无重传。

- **`uac_leg.route_set` 实际观察值（`postfix/uac-leg-route-set-observed.txt` 原文）：`["sip:127.0.0.1:46969;lr"]`**——恰好含 core 200 OK 的 Record-Route URI 一个元素（reSIProcate `Uri::toString()` 形态，无尖括号；wire 侧为 `Record-Route: <sip:127.0.0.1:46969;lr>`，`postfix/04-in-core-200.txt`）。
- 外层 UAS leg `route_set` 仍为 `[]`（入腿 INVITE 只有 Route 头、无 Record-Route，与 pre-fix 一致——UAS 腿 route_set 取自入站消息自己的 Record-Route，未被本修复波及）。
- 本轮消息顺序为「先转发上游 200（`05-out-trunk-200.txt`）再发下游 ACK（`06-out-core-ack.txt`）」，与 pre-fix README 记录的调度抖动一致，不影响结论。

## pre/post 对照结论

- **A2 达成**：post-fix `uac_leg.route_set == [下游 200 Record-Route URI]`（pre-fix 观察为 `[]`），与 RFC 3261 §12.1.2 一致。
- **A3 仍不满足（范围外）**：AS 转发给 trunk 的上游 200 OK 仍不带 Record-Route（`postfix/05-out-trunk-200.txt`；观察 JSON `upstream_200_ok_record_route_headers: []`）。「trunk 侧 Record-Route 头转发」（handoff R2612_Cont.md §3）是独立于本修复的另一项工作，如实记录。
- 回归覆盖：`src/platform/tests/test_e16_f5_route_set_integration.py`（真实栈 integration：UAC 腿 route_set 取下游 200 Record-Route，UAS 腿 route_set 取入站 Record-Route，入腿 Route 头不进 route_set）。
