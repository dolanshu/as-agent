# S9：in-dialog 请求路由

## 场景描述
dialog 建立后，in-dialog 请求（BYE）仍由 AS 按对话处理并翻腿转发（ADR-0019 §5 S9：收到 `BYE` / `re-INVITE` / `UPDATE` 后仍由 AS 处理并按 Route set 返回）。

## 关键断言（样本 run）
- core 腿收到 in-dialog BYE：Call-ID = `48f64baa94fdfcfdd79af4128905d375-b2b_1`（出腿 C_out），From tag = `443d391da474eeddd812c252851d3246`（core 侧远端 tag）、To tag = `28dd5ef2583235ef5d23e9e9276b4cbc`（AS 本地 tag），与 `03/07` 建立的 core 腿对话标识一致
- AS 在 trunk 腿发起对应 BYE：Call-ID = `48f64baa94fdfcfdd79af4128905d375`（入腿 C_in），From tag = `e9d7cbe8c2f52e366e0f8124a1c4ea3c`（AS 本地 tag）、To tag = `b609018f3db67e29442268935be4c876`（trunk 侧远端 tag），与 `01/09` 建立的 trunk 腿对话标识一致
- 两侧 BYE 各自获得 200 OK：core 腿回应 CSeq `1069597384 BYE`，trunk 腿回应 CSeq `1129720840 BYE`
- 双腿对话标识（Call-ID、tag）在 INVITE → BYE 全程稳定

## 消息来源
**与 S1 同一 capture**。参考 `../S1-basic-call/` 目录下 in-dialog BYE 交换段：
- `11-in-bye-core.txt` / `12-out-200-core.txt`：core 腿 BYE → 200 OK
- `13-out-bye-trunk.txt` / `14-in-200-trunk.txt`：trunk 腿 BYE → 200 OK
- **沿用 S1 capture（非新增补采）**：本场景复用 S1 同一 capture，**本次未新增补采报文**；本 README 中的链路说明与下方合同用例引用均为补充说明，不构成新增 capture。

## 诚实缺口
- 本 capture 的两条 in-dialog BYE 均不携带 Route 头，S9 定义中 "按 Route set 返回" 的 Route set 处理断言无法从本 capture 支撑，本批次不声称（合同用例仅将 "BYE 无 Route 头" 断言为基线的观测事实）
- re-INVITE / UPDATE 的 in-dialog 路由依赖 E15（F-9 native 侧 re-INVITE/UPDATE/PRACK 未实现），本批次不覆盖

## 可执行证据（E14，2026-11-01）
- 合同用例：`src/platform/tests/test_s9_in_dialog_routing_contract.py`（4 例，contract 层）

## 抓取日期：2026-09-28（S1 同 capture）
