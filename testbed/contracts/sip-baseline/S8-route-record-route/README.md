# S8：Route/Record-Route 处理

## 场景描述
入腿 INVITE 携带 S-SBC 插入的 Route 头（RFC 3261），AS 必须将 INVITE 路由到该 Route 指向的地址。

## 关键断言
- 入腿 INVITE 带 `Route: <sip:127.0.0.1:47288;lr>`
- AS 将 INVITE 正确发送到 `127.0.0.1:47288`（即 core side 监听端口）
- Route 头在 AS 侧被消耗（翻腿后的出腿 INVITE 不再携带 Route）
- 当 AS 作为 UAC 发出 INVITE 时，会在 Via 中携带自己的地址，不需要 Record-Route（AS 是 B2BUA，每条腿独立）

## 消息来源
**与 S1 同一 capture**。参考：
- `../S1-basic-call/01-in-invite-trunk.txt` 第 11 行：Route 头
- `../S1-basic-call/03-out-invite-core.txt`：出腿 INVITE 正确送达 core 端口

## 抓取日期：2026-09-28

## 补采记录

- **2026-10-12**：对 `../S1-basic-call/07-in-200-core.txt` 补采 `Record-Route: <sip:127.0.0.1:47288;lr>` 头。非原始 POC 抓取，依据 REQ-F-5 point 4（下游对端返回带 Record-Route 的 200 OK）。其余字段保持原始抓取不变。
- **2026-11-02**：E16-F5 真实栈重抓（native reSIProcate，`probe_e16_f5_route_set.py`）：`../E16-f5-route-set/` 现为含下游 Record-Route 的真实抓取（core 200 OK 带 `Record-Route: <sip:127.0.0.1:<port>;lr>`，产品 `on_dialog_established` 观察到的 UAC 腿 `route_set` 恰含该 URI），取代上一行 2026-10-12 手工补采作为 REQ-F-5 point 4 的证据来源（原行保留不动）。pre/post 对照与观察原文见 `../E16-f5-route-set/README.md`。
