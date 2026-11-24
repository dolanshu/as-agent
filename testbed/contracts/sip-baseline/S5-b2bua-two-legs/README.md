# S5：双腿 B2BUA（两侧 Call-ID 不同）

## 场景描述
AS 作为 B2BUA，入腿和出腿使用不同的 Call-ID。

## 关键断言
- 入腿 Call-ID：`48f64baa94fdfcfdd79af4128905d375`（样本 run）
- 出腿 Call-ID：`48f64baa94fdfcfdd79af4128905d375-b2b_1`
- 出腿 Call-ID 由 sippy 的 `outbound_call_id()` 生成，规则是 `<trunk_call_id>-b2b_<n>`

## 消息来源
**与 S1 同一 capture**。请参考 `../S1-basic-call/` 目录下的 `01-in-invite-trunk.txt` 和 `03-out-invite-core.txt`，对比 Call-ID 字段。

- **沿用 S1 capture（非新增补采）**：本场景复用 S1 同一 capture，**本次未新增补采报文**；本 README 中的链路说明与下方合同用例引用均为补充说明，不构成新增 capture。

## 抓取日期：2026-09-28

## 可执行证据（E14，2026-11-01）
- 合同用例：`src/platform/tests/test_s5_two_leg_b2bua_contract.py`（4 例，contract 层）
