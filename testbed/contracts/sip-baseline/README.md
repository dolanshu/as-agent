# POC SIP 行为基线（sippy）

本目录存放 POC（`3rtparty_AS_POC` @ `4ddf3df3`）在 sippy 上抓取的 SIP 消息样例。

**重要**：基线以**外部可观测消息行为**形式记录，不以 sippy API 形式记录。
对拍时只校验：方法、响应码、关键头域存在性、消息顺序。不校验头域顺序、Via branch 具体值、SDP `o=` 时间戳。

## 场景映射

| S# | 场景 | POC 工具/测试 | 状态 |
|---|---|---|---|
| S1 | 基本呼叫（INVITE→100→180→200→ACK→BYE→200） | capture_call.py | ✅ 已抓取 |
| S2 | 无匹配规则→404 | capture_call.py（传无匹配号码） | ✅ 已抓取 |
| S3 | 策略拒绝→603 | capture_call.py（传 +86168* 匹配 R-BLOCK-90） | ✅ 已抓取 |
| S4 | Caller 放弃→CANCEL→200 OK | 复用 POC run_call()，CallScenario(abandon=True) | ✅ 已抓取 |
| S5 | 双腿 B2BUA（两侧 Call-ID 不同） | capture_call.py（S1 已验证） | ✅ S1 同 capture |
| S6 | Request-URI 改写 | capture_call.py（S1 已验证） | ✅ S1 同 capture |
| S7a | SDP 完全透传 | capture_call.py（S1 已验证） | ✅ S1 同 capture |
| S7b | SDP 按契约改写 | POC 无此功能（sippy 端不做媒体锚定，ADR-0006） | ❌ 基线缺失 → probe 阶段补充 |
| S8 | Route/Record-Route 处理 | capture_call.py（S1 有 Route 头） | ✅ S1 同 capture |
| S9 | in-dialog 请求路由 | POC chained topology 覆盖（RFC 3261 Route set 处理） | ✅ E14 合同用例（S1 同 capture；Route set / re-INVITE / UPDATE 缺口见其 README） |
| S10 | 非 2xx 分支（486 Busy Here / 480 Temporarily Unavailable / 408 Request Timeout） | POC ReturnUas 只返回 200 OK，无 busy 分支 | ✅ E14 产品栈补采（486/480 全序列；408 诚实缺口见其 README） |
| S11 | CANCEL 与最终响应竞态 | POC 无显式竞态测试 | ✅ E14 产品栈补采（竞态两时序边界；cancel-after-200 行为偏差见其 README） |
| E15 | CANCEL 分支②（下游零响应收 CANCEL，REQ-F-11 修复后补采）+ 分支①回归 | capture_e15_cancel_branch2.py | ✅ 产品栈实抓（2026-11-01；capture 见 `E15-cancel-branch2/`，三分支 parity 记录见 `docs/acceptance/artifacts/e15/2026-11-01/PARITY-e15-cancel-three-branches.md`） |

## POC 基线覆盖度总结

| 类别 | 覆盖 S 编号 |
|---|---|
| ✅ 已抓取 | S1, S2, S3, S4（S5/S6/S7a/S8 在 S1 capture 中验证） |
| ❌ POC 无现成工具 | S7b, S9, S10, S11 → 已由 E14 产品栈补采（2026-11-01） |

> 注（2026-11-01，E14）：S9 / S10 / S11 已于 E14（2026-11-01）以产品 native 栈真实抓包补采关闭（含诚实缺口），详见各场景 README。

## 来源

- POC 仓库：`/home/shudong/project/3rtparty_AS_POC` @ `4ddf3df3`
- 抓取工具：`tools/capture_call.py`（S1/S2/S3）；testbed 下的 `capture_abandon.py`（S4，复用 POC run_call API）
- 抓取日期：2026-09-28
