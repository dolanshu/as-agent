# S10：非 2xx 分支（486 Busy Here / 480 Temporarily Unavailable / 408 Request Timeout）

## 场景描述
ADR-0019 §5 S10：被叫返回 `486 Busy`、`480 Temporarily Unavailable`、`408 Request Timeout` 时，AS 必须将相应的最终响应转达给主叫，并清理对应 leg。

## 关键断言（仅记录 capture 实际显示的行为）

### 486 / 480 子例（各 7 条消息，两个子例形状一致）
实际消息序列（样本 run，按 capture 顺序）：

1. `486-01-in-trunk-invite.txt` — 主叫 INVITE，入腿 Call-ID `s10-non2xx-486-…@127.0.0.1`，主叫 Via（branch + rport），To 无 tag
2. `486-02-out-trunk-100.txt` — AS 发上游 100 Trying：入腿 Call-ID，回主叫 Via（rport 已回填 `rport=44957`），To 加 AS 本地 tag
3. `486-03-out-core-invite.txt` — 出腿 INVITE：Request-URI = FORWARD 目标 `sip:+15559990002@127.0.0.1:46909;transport=udp`；出腿 Call-ID 由 AS 生成（`TpBUAfSSL-Q-aia8054_Sg..`，与入腿不同）；From 重写为 `<sip:as-runtime@127.0.0.1:48297>;tag=…`；To 重写为路由目标；仅一个 AS 自己的 Via；带 `Allow` 头
4. `486-04-in-core-486.txt` — 被叫侧回 `486 Busy Here`，出腿 Call-ID，AS Via 原样回显
5. `486-05-out-core-ack.txt` — **AS 自己生成对出腿非 2xx 的 ACK**：CSeq `1 ACK`，与出腿 INVITE 同 Call-ID、同 Via branch（ACK-for-non-2xx 留在客户端事务内）
6. `486-06-out-trunk-486.txt` — 上游最终响应：**状态码不改写**（486→486、480→480），保持入腿 Call-ID 与主叫 From tag，单个 Via = 主叫 Via（branch 保留、rport 回填）
7. `486-07-in-trunk-ack.txt` — 主叫 ACK，入腿 Call-ID

- 双腿隔离：**trunk 侧文件全部携带入腿 Call-ID，core 侧文件全部携带出腿 Call-ID**，与文件名 in/out + trunk/core 标注一致
- 运行期观测（capture 脚本控制台）：`RESIP_RUNTIME_UAC_FAILURE status=486` → `RESIP_RUNTIME_UAS_FAILURE_MAPPED downstream_status=486 upstream_status=486`，与 `call_controller._PASSTHROUGH_FAILURE_STATUSES`（含 408/480/486/503/504）及 `runtime_module.cxx mapUpstreamFailureStatus` 的同码透传一致

### 408 子例（观测窗口 8.0s）
- 观测到：`408-01-in-trunk-invite.txt`（入腿 INVITE）→ `408-02-out-trunk-100.txt`（AS 100 Trying）→ `408-03-out-core-invite.txt`（出腿 INVITE，独立 Call-ID）；出腿 INVITE 在窗口内重传 4 次（符合 T1 退避节奏的预期次数；capture 脚本折叠为重传计数，不落文件）
- 观测不到：**上游最终响应**。8.0s 内 AS 未向主叫发出任何 ≥200 响应 → 诚实缺口（见下节）

## 消息来源与补采记录

- **2026-11-01 产品 native `_resip_runtime`（reSIProcate 1.14.0，真实 UDP loopback）抓取**，脚本 `../capture_non2xx.py`；每个子例独立 listener + 临时 UDP 端口，接线与 `src/platform/tests/test_m7_forward_two_leg_integration.py` 相同（trunk 侧主叫 peer、core 侧被叫 peer、一条 FORWARD 规则）。
- **非原始 POC capture**：POC 无此分支工具（`ReturnUas` 只跑 200 OK 流程），原 README 的 POC 缺口记录见 git 历史。
- 文件命名 `<status>-NN-<in|out>-<trunk|core>-<desc>.txt`：in = 流向 AS，out = 离开 AS，trunk = 主叫侧，core = 被叫侧（同 S1 方向约定）；保存的是逐字节原始报文。
- 连续字节相同的同 socket 报文按 UDP 重传处理：折叠计数并在脚本输出中报告，不落 capture 文件。
- 408 子例如实记录：仅落 3 条实际观测到的消息；**没有为不存在的消息伪造 capture 文件**。

## 可执行证据（E14，2026-11-01）
- 合同用例：`src/platform/tests/test_s10_non_2xx_branch_contract.py`（16 例，contract 层：15 passed + 1 skipped）
- **计数口径**：此处「16 例」为合同用例数；17 个 .txt 为 capture 报文文件数（486/480 各 7 + 408 共 3），二者口径不同，不可相互核对。
- 408 的 skip 就是诚实缺口在合同层的表达：`test_408_upstream_final_response` 在无对应 capture 时 skip（docstring 指向本节），一旦未来补采到最终响应，同一用例自动转为断言

## 诚实缺口（408）
- 观测结果：出腿 INVITE 发出后，8.0s 观测窗口内 AS 未产生任何上游最终响应；窗口内仅见出腿 INVITE 重传 4 次。该时长量级与 reSIProcate 默认客户端事务 Timer B（32×T1≈32s）一致（推测，未在本次观测中直接验证）。
- 影响断言：ADR-0019 §5 S10 的"被叫 408 时 AS 向主叫转达最终响应"这一条，在本次 capture 中**未被观测到**；本 README 与合同用例均不声称该行为成立。
- 后续：将观测窗口覆盖 native 超时行为（窗口 ≥ Timer B，或先确认产品配置的出腿超时值）后补采 408 的最终响应；该项未指派到具体 batch。
