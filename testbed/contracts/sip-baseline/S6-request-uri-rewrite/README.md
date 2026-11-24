# S6：Request-URI 改写

## 场景描述
AS 根据 routing rule 的 `translate` action 改写 Request-URI。

## 关键断言（样本 run）
- 入腿 RURI：`sip:+8613800138000@127.0.0.1:45363`（E.164 格式）
- 出腿 RURI：`sip:013800138000@127.0.0.1:47288`（national 格式）
- 改写**推断**由 R-MOB-CM-40 规则完成（`strip_prefix: "+86"` + `prepend: "0"` + `to_format: national`）——**未在本 baseline 层断言**。本 capture 只观测到入腿 E.164 与出腿 national 两个 user 形态，形态差异本身不足以归因到某条具体配置规则；归因需要 rule engine 层的证据，不在本层范围内。
- 端口说明：上文 `45363` / `47288` 为本次 capture 的临时端口，非合同内容。合同用例只断言两腿目标不同，不断言具体端口号；重抓 capture 后需同步更新此处引用。

## 消息来源
**与 S1 同一 capture**。请参考 `../S1-basic-call/` 目录下的 `01-in-invite-trunk.txt`（入腿）和 `03-out-invite-core.txt`（出腿），对比 Request-URI 行。

- **沿用 S1 capture（非新增补采）**：本场景复用 S1 同一 capture，**本次未新增补采报文**；本 README 中的链路说明与下方合同用例引用均为补充说明，不构成新增 capture。

## 抓取日期：2026-09-28

## 可执行证据（E14，2026-11-01）
- 合同用例：`src/platform/tests/test_s6_request_uri_rewrite_contract.py`（4 例，contract 层）
