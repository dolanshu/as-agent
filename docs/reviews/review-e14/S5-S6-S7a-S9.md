# E14 baseline contract 用例 code review：S5 / S6 / S7a / S9

- **审查日期**：2026-11-01（E14 handoff）
- **审查范围**：4 个复用 S1 capture 的 baseline contract 测试文件 + 对应 4 个场景 README + `S1-basic-call/01..14` 全部 txt
- **审查依据**：仅下列被实际读取的文件（未读取任何其它文件，包括 test_s8 / ADR / integration test / scripts）
  - `src/platform/tests/test_s5_two_leg_b2bua_contract.py`
  - `src/platform/tests/test_s6_request_uri_rewrite_contract.py`
  - `src/platform/tests/test_s7a_sdp_pass_through_contract.py`
  - `src/platform/tests/test_s9_in_dialog_routing_contract.py`
  - `testbed/contracts/sip-baseline/S5-b2bua-two-legs/README.md`
  - `testbed/contracts/sip-baseline/S6-request-uri-rewrite/README.md`
  - `testbed/contracts/sip-baseline/S7a-sdp-pass-through/README.md`
  - `testbed/contracts/sip-baseline/S9-in-dialog-routing/README.md`
  - `testbed/contracts/sip-baseline/S1-basic-call/01..14 *.txt`（14 个，逐个读完）
- **测试结果（外部给定，未重跑）**：整体 44 passed / 1 skipped；本组 4 文件应全部 pass。

---

## 一、结论

**有条件 LGTM（Approve with nits）**：可以合入，无需阻塞，但有 **6 条待处理项**（其中 3 条建议在合并窗口内处理，3 条可记为 follow-up）。

理由：

1. **证据全部属实，零「证据不符」**。4 个文件 docstring 中引用的每一条 file:line 证据我都对 S1 原始 txt 逐行核对过，行号与取值完全一致（详见第二节核对表）。这是本次审查最重要的结论：不存在编造或漂移。
2. **代码意图清晰、作用域诚实**。每个模块级 docstring 都明确划界——"这是 baseline contract，不是 real-stack replay"，并把 wave 2（e2e replay）与 E15（re-INVITE/UPDATE）明确排除在外。S9 更进一步把「BYE 不携带 Route 头」断言为**观测事实而非需求**，并在 docstring 与 README 的诚实缺口里双向呼应。这种做法应当在后续 S* 用例中沿用为范式。
3. **缺陷均为稳健性/文档层面的小问题**，没有发现错误断言、假阳性（永真断言）或解析逻辑错误。

---

## 二、证据核对结果（逐条实测）

### S5（双腿 Call-ID 不同）

| docstring 证据 | 实测 | 结论 |
| --- | --- | --- |
| `01-in-invite-trunk.txt:6` → `Call-ID: 48f64baa94fdfcfdd79af4128905d375` | 01 第 6 行确为该值 | 属实 |
| `03-out-invite-core.txt:6` → `Call-ID: 48f64baa94fdfcfdd79af4128905d375-b2b_1` | 03 第 6 行确为该值 | 属实 |
| trunk 腿 7 个文件行号 01:6 / 02:5 / 06:5 / 09:5 / 10:6 / 13:6 / 14:5 | 逐文件核对，全部命中 `48f64baa...375` | 属实 |
| core 腿 7 个文件行号 03:6 / 04:5 / 05:5 / 07:5 / 08:6 / 11:6 / 12:5 | 逐文件核对，全部命中 `48f64baa...375-b2b_1` | 属实 |

补充实测：`_TRUNK_LEG_MESSAGES`（S5:40-48）+ `_CORE_LEG_MESSAGES`（S5:51-59）合计 14 个文件名，**恰好覆盖 S1 的 01..14 全部消息，无遗漏、无重复**，且按呼叫顺序排列。这点值得肯定。

### S6（Request-URI 改写）

| docstring 证据 | 实测 | 结论 |
| --- | --- | --- |
| `01:1` → `INVITE sip:+8613800138000@127.0.0.1:45363 SIP/2.0` | 完全一致 | 属实 |
| `03:1` → `INVITE sip:013800138000@127.0.0.1:47288 SIP/2.0` | 完全一致 | 属实 |

补充实测：`ingress_user[3:] == egress_user[1:]`（S6:121）即 `"13800138000" == "13800138000"`，成立。

### S7a（SDP 透传）

| docstring 证据 | 实测 | 结论 |
| --- | --- | --- |
| offer body：`01` 第 23-33 行 vs `03` 第 21-31 行 | 两处 body 内容逐行相同 | 属实 |
| answer body：`07` 第 13-23 行 vs `09` 第 12-22 行 | 两处 body 内容逐行相同 | 属实 |
| `Content-Length: 230` 位置 01:21 / 03:19 / 07:11 / 09:10 | 四处行号全部正确 | 属实 |
| SDP 文档行：v=0@23、o=- 4101 4101 IN IP4 192.0.2.10@24、c=IN IP4 192.0.2.10@26、m=audio 40000 RTP/AVP 0 8 101@28 | 四个行号与取值全部正确 | 属实 |

补充实测（我在 S1 目录做了只读字节检查，未修改任何文件）：

- 4 个文件均为 **CRLF 行尾**（`file` 输出 "ASCII text, with CRLF line terminators"）——**证实 S7a 模块 docstring（S7a:24-26）关于 CRLF 的论断不是臆测**。
- 4 个 body 从 `\r\n\r\n` 之后起算，**字节长度均恰好 230，且均以 `\r\n` 结尾**，与 `Content-Length: 230` 完全一致。即 S7a 用 `read_bytes()` 而非 `read_text()` 是**必要且正确**的选择：若用 `read_text()`，body 会被 universal newlines 转成 219 字节 LF 文本，虽然 `offer_in == offer_out` 依旧成立，但"230 字节一致"这一层证据就不可核验了。

### S9（in-dialog 路由）

| docstring 证据 | 实测 | 结论 |
| --- | --- | --- |
| core 腿 Call-ID `-b2b_1` @ 03:6 与 11:6 | 一致 | 属实 |
| local tag `28dd5ef2583235ef5d23e9e9276b4cbc` @ 03:4 | 03 第 4 行 From tag 确为该值 | 属实 |
| remote tag `443d391da474eeddd812c252851d3246` @ 07:4 | 07 第 4 行 To tag 确为该值 | 属实 |
| BYE 角色互换 @ 11:4-5（From=remote / To=local） | 11 第 4/5 行确为 `443d...` / `28dd...` | 属实 |
| trunk 腿 Call-ID `48f64baa...375` @ 01:6 与 13:6 | 一致 | 属实 |
| remote tag `b609018f3db67e29442268935be4c876` @ 01:4 | 01 第 4 行 From tag 确为该值 | 属实 |
| local tag `e9d7cbe8c2f52e366e0f8124a1c4ea3c` @ 09:4 | 09 第 4 行 To tag 确为该值 | 属实 |
| BYE 角色 @ 13:4-5（From=local / To=remote） | 13 第 4/5 行确为 `e9d7...` / `b609...` | 属实 |
| `CSeq: 1069597384 BYE` @ 11:7，被 12:6 回声，同 Call-ID @ 12:5 | 全部命中 | 属实 |
| `CSeq: 1129720840 BYE` @ 13:7，被 14:6 回声，同 Call-ID @ 14:5 | 全部命中 | 属实 |
| 11 / 13 均零个 `Route:` 头 | 11、13 两文件全文无 Route 头 | 属实 |

**注意一处易错点已验证无误**：`/header_values` 按 `route:` 前缀匹配（S9:70-77），而 11/13 本身也不含 `Record-Route`，且两条 BYE 均无 body，因此不存在把 body 里的文本误判为头部的风险。零 Route 头这条观测事实是干净的。

### CRLF 对断言的影响（审查项 5）

- **S5 / S6 / S9 不受影响**：三者都用 `Path.read_text()`（会把 CRLF 转 LF），但 S5/S9 的取值走 `line.split(":",1)[1].strip()`，`strip()` 会吃掉 `\r`；S6 用 `splitlines()[0]`，行尾符被剥离。断言结果与"\r 是否存在"无关。**这是安全的设计，无需改动。**
- **S7a 必须保真**：见上，已用 `read_bytes().decode()` 正确处理，是这 4 个文件里唯一需要注意的地方，作者已经处理对了。

---

## 三、问题清单（6 条）

### P1（中）S9:209 在缺少 CSeq 时会抛 IndexError，而不是断言失败

`test_both_byes_are_answered_with_200_ok_on_their_own_legs` 先校验了 `bye_cseq` 非空且以 `BYE` 结尾（S9:206-208），但对 `ok_cseq` **没有做非空校验** 就直接 `ok_cseq[0]`（S9:209）。若 200 OK 丢失 CSeq（回归场景），测试报 `IndexError`（ERROR）而非清晰的 assertion failure；错误信息里精心写的 `"<missing>"`（S9:211）也永远不会显示出来，因为它在 `ok_cseq[0]` 之后才被求值。

建议：在 S9:206 附近补一句 `assert ok_cseq, f"the {label} leg's 200 OK must carry a CSeq"`，与同组的 `bye_call_ids / ok_call_ids` 双校验（S9:197）保持一致风格。

### P2（中）S6 把 mock 栈的临时端口钉死进断言，且与更换例重复

`127.0.0.1:45363` / `127.0.0.1:47288` 是 mock S-SBC 一次样本 run 的**临时端口**，却被写成三条独立硬断言（S6:82-84、S6:96-98、S6:136-137）。S6 真正要守的合同是 **RURI user 部分的 E.164 → national 变换**；端口只是"两腿落在不同 endpoint"的载体。

后果：将来重新抓 capture（端口必然变化）时，这 3 例全部红，且红的原因与 R-MOB-CM-40 规则毫无关系，制造噪音并诱导维护者"改数字让它绿"。

同时，第 4 例（S6:126-138）与前两例的 `host_port` 断言**完全重复**：`test_ingress_request_uri_is_e164_aimed_at_the_trunk_side`（S6:81-84）和 `test_egress_request_uri_is_national_aimed_at_the_core_side`（S6:95-98）已经断言过同样的两个 `host_port`；第 4 例唯一的新信息是 `ingress_target != egress_target`（S6:138），而它自己的两条前断言（S6:136-137）还没有 failure message。

建议（择一）：
- 保守：保留"两腿目标不可相同"，去掉对具体端口号的等值断言，改为断言两者不同 + 二者均为环回侧；或
- 更好：保留现值但提取为模块常量 `_TRUNK_EP / _CORE_EP`，并在 docstring 注明"这是本次 capture 的临时端口，重抓需同步更新"，让脆弱点显式化。

### P3（中）基线文件缺失被降级为 skip，contract 层应硬失败

4 个文件的 `_message()` 在文件不存在时一律 `pytest.skip`：S5:73-74、S6:52-53、S7a:64-65、S9:65-66。S7a 还额外有 3 处"body 为空即 skip"的守卫（S7a:92-93、S7a:108-109、S7a:125-126）。

问题在于语义：这批用例的存在理由是"把 README 的可执行证据落成型"。若 S1 文件被改名/移动/SDP body 丢失（正是最需要红色警报的回归），结果是**静默 skip**——在 CI 上表现为覆盖率悄悄缩水，而不是失败。contract 层跑这类 highly-stable fixture 数据时，`skip` 是"可选依赖不在"的语义，此处并不适用。

（当前状态下这些 skip 均未被触发——本组 4 文件应全 pass，给定的 1 个 skipped 与本组无关。）

建议：改为 `pytest.fail(...)`，或至少 `pytest.skip` 上追加 `allow_module_level` 之外的显式标记并在 CI 里对 `contract` marker 的 skip 数量设上限。**此项涉及团队对 contract 层的整体约定，需要维护者决策**（见第四节 D1）。

### P4（低）4 个文件重复实现同一组 helper，存在发散风险

`_baseline_root()` / `_message()` / `_header_values()` 三件套在 S5:62-90、S6:41-54（前两个）、S9:54-77 几乎逐字重复；`_baseline_root()` 连 S7a:48-54 也是同一份。4 份拷贝的后果是任何一处加固（例如 P3 的 skip→fail 改造、或给 `_header_values` 加紧凑头/续行头处理）都需要在 4 处同步，容易漏。

理解 contract 层可能刻意追求"每个用例文件自包含、可单独拷走执行"——如果是这个意图，建议在 4 个文件头部统一注释说明该取舍，避免后来者误以为是无意重复。**此项需要维护者确认取舍**（见第四节 D2）。

### P5（低）两处 README 条款没有任何断言支撑

- **S5 README:9**："`出腿 Call-ID` 由 sippy 的 `outbound_call_id()` 生成，规则是 `<trunk_call_id>-b2b_<n>`"。这条被列在 **关键断言** 小节里，但测试**明确排除**了它——S5:100-101 的 docstring 自陈"this test asserts only the inequality, not the suffix itself"。于是 README 声称的关键断言中有一条实际不可执行。
- **S6 README:9**："改写由 R-MOB-CM-40 规则完成：`strip_prefix: "+86"` + `prepend: "0"` + `to_format: national`"。capture 只观测到两个 user 形态，**无法归因到某条配置规则**；测试 docstring（S6:20-23）诚实地声明了"不是 rule engine 的 replay"，但 README 的措辞是陈述事实。

两处都是"文档声称强于证据"的同型问题，方向相反也能修：
- 加断言：S5 可断言 `egress_call_id.startswith(ingress_call_id + "-b2b_")`（S1 数据满足条件，加即得）；S6 若要断言需引入规则配置文件，不建议在 baseline 层做。
- 或降调：把这两条从"关键断言"移出，改写为背景说明/归因推测。

建议：**S5 加那条 startswith 断言**（成本极低，且能立刻让 README 与代码对齐）；S6 走"降调"路线，把规则的归因挪到 wave 2 的 replay 用例或标注为"由 R-MOB-CM-40 完成（推断，未在本层断言）"。

### P6（低）S7a 的可免费拿到的字节级证据没有落成断言

- docstring（S7a:87、S7a:103）把 `Content-Length: 230` 列为 offer/answer 两份 body 的证据，但**代码里没有任何断言检查它**。我实测 4 个 body 的字节长度**恰好都是 230**（含尾部 CRLF），也就是说这条断言现在写出来必然通过，属于免费yet被遗漏的证据。缺少它，一旦有人误删 SDP 里一行同时同步改 Content-Length，byte-for-byte 相等仍成立，缺陷被漏掉。
- `test_the_captured_bodies_carry_the_documented_sdp_lines`（S7a:114-139）只检查 **offer**（`_OFFER_INGRESS`）；answer body 的 `v=0 / o= / c= / m=` 未检查。README:8-10 的叙述是对称的。
- README:10 的"所有 `a=` 属性原样保留"仅通过 offer 的 byte 相等**隐式**覆盖，未被直接点名。

建议：给 S7a 补一条 Content-Length 与实际 body 字节数一致的断言（正是这批已 verified 的 230/230/230/230），并把 documented-lines 检查用 `pytest.mark.parametrize` 覆盖 offer 与 answer 两侧。此项纯增强，不阻塞合并。

---

## 四、README 一致性核对

| 场景 | README 声称例数 | 测试实际 test 函数数 | 一致 |
| --- | --- | --- | --- |
| S5 | 4 例（README:17） | 4（`test_the_two_legs_start_different_call_ids`、`test_the_trunk_facing_leg_keeps_one_call_id`、`test_the_core_facing_leg_keeps_one_call_id`、`test_egress_call_id_differs_from_ingress_call_id_overall`） | ✅ |
| S6 | 4 例（README:17） | 4 | ✅ |
| S7a | 3 例（README:18） | 3 | ✅ |
| S9 | 4 例（README:22） | 4 | ✅ |

其余一致性观察：

- **消息来源声明一致**：4 个 README 均写明"与 S1 同一 capture"，与 4 个测试 `_SOURCE_SCENARIO = "S1-basic-call"` 完全对应，且模块 docstring 都引用了 README 的原文措辞。✅
- **诚实缺口双向呼应（质量亮点）**：S9 README:17-19 列了两条缺口（无 Route 头 ⇒ "按 Route set 返回"无法支撑；re-INVITE/UPDATE 依赖未实现的 E15）；S9 模块 docstring:21-31 与 `test_neither_in_dialog_bye_carries_a_route_header`（S9:215-227）把同一缺口在代码侧重申了一遍，且明确"断言为观测事实、不是需求"。文档与代码没有互相夸大——这是本批最值得推广的写法。✅
- **S9 README:10** "双腿对话标识（Call-ID、tag）在 INVITE → BYE 全程稳定" 有测试覆盖（S9:91-172 逐腿校验 Call-ID + From/To tag 角色互换）。✅
- **S5 README:12 / S6 README:12 / S7a README:13 / S9 README:13-15** 指向的具体 S1 文件名与测试 `_INGRESS_INVITE` / `_EGRESS_INVITE` / 11-14 等常量一致，无悬空引用。✅
- **待修正**：S5 README:9 与 S6 README:9 两条"关键断言"缺少断言支撑——见 P5。

---

## 五、需要维护者决策的点

| 编号 | 决策项 | 选项 |
| --- | --- | --- |
| D1 | contract 层 fixture 缺失时的语义（P3） | A. 统一改为 `pytest.fail`（推荐，contract 层证据缺失应红）；B. 保留 skip，但 CI 对 `contract` marker 的 skip 数设上限；C. 维持现状 |
| D2 | helper 三件套是否抽到共享 conftest/fixture（P4） | A. 抽取（防发散）；B. 保持自包含、但在 4 个文件头写明这是刻意取舍（需负责人确认） |
| D3 | S5 README:9 的 `-b2b_<n>` 规则如何收口（P5） | A. 在 S5 加 `startswith` 断言让 README 成立（推荐，成本最低）；B. 把该条从"关键断言"降为背景说明 |
| D4 | S6 的临时端口是否保留（P2） | A. 去掉端口等值断言、只留"两腿 target 不同"（推荐）；B. 保留但抽常量并注明重抓需同步 |

P1（IndexError）、P6（补 Content-Length 断言）属纯技术修补，**无需决策，建议随手修掉**。

---

## 六、值得肯定的地方（供后续 S* 用例沿用）

1. `_baseline_root()`（如 S5:62-68）向上遍历 `parents` 定位 `testbed/contracts/sip-baseline`，**不硬编码目录深度**，比常见的 `../../..` 稳健。
2. `pytestmark = pytest.mark.contract` 在 4 个文件中统一（S5:30 / S6:32 / S7a:35 / S9:39），分层干净。
3. S6 的 `_split_request_uri`（S6:57-70）对非预期 request line **大声失败**而不是带着错值继续断言，避免了"用错的中间值比较出一堆假结论"。
4. S9 把 RFC 3261 §12.2.1.1 的角色互换（UAS/UAC 换位导致 From/To tag 互换）写进 docstring（S9:93-104、S9:133-146），断言可读且有规范出处，不是裸比对 tag 字符串。
5. S7a 对 CRLF 的处理经过实测验证确有必要且实现正确——这是本批唯一有字节级陷阱的地方，处理得当。

---

## 七、审查边界声明

- 本次**未读取**任务清单之外的任何文件（未读 test_s8、任何 ADR 正文、integration test、scripts、conftest），因此不对这些文件发表意见。
- docstring 中出现的外部引用（如 S5:21 的 `tests/e2e/test_s1_replay_contract.py`、S6:131 提到的 S8 用例、S9:16 的"S8 fold-back precedent"、S9:23 的 E15）**仅核对了引用的一致性，未核对其真实性**，因为这些文件不在本次可读范围内。
- S9:21 / S9:221 引用的 "ADR-0019 §5"、S7a:20 引用的 "ADR-0006"、S7a:120 引用的 "RFC 5737" 均**未在本次审查中打开 ADR/RFC 原文核对**。
- 本次未修改除本文件外的任何文件；对 S1 目录所做的字节检查为只读 shell 命令（`file` + `python3` 读取 md5/长度/尾部字节），未产生写入。
