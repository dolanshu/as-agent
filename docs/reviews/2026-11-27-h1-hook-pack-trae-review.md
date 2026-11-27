# H1 IDE Hook Pack（Trae 执行）代码评审记录（2026-11-27）

| 项 | 内容 |
|---|---|
| 评审日期 | 2026-11-27 |
| 评审对象 | 工作仓 `/home/shudong/project/as-agent-loop`：`main a6810da..3c3e0ba` 五个 commit（`249d18b` hook 核心 + selftest + README、`50e5e44` Trae/Qoder 项目级注册、`f6bbfda` 五处治理文档同步、`04a7d88` P5 Trae 启用 PASS 证据、`3c3e0ba` 计划执行记录 append-only）；重放分支 `feat/feat-002-replay-2026-11-27`（`main..0f221bc` 11 commits，merge-base `04a7d88`，不合入） |
| 评审依据 | `docs/handoff/2026-11-27-next-batch-hook-pack-plan.md` §5（共享 hook 核心设计）、§7（自测与验收）、§11（交付物与 D1-D10 done 标准）、§12（待裁决项与缺省决策） |
| 评审方式 | Verify 复跑（gate / 四套自测 / precheck / 证据文件核验 / 独立 worktree 重放）+ CodeReview 静态评审（直接 import `harness/hooks/lib/rules.py` 纯函数实跑、逐文件通读；两路均未修改任何文件） |
| 评审结论 | **fix-then-accept**：C1 与 M1-M5、M6b、M7 修复并复验后接受；M6a（Qoder 真实触发实测）按维护者 2026-11-27 决定 HOLD，不计入接受阻塞 |

本记录只整理验证与评审结论，不修改代码与其他文档；所有文件行号取自两路评审报告，落盘时未改动源文件。

## 1. 验证基线（通过项）

以下为 Verify 复跑结果（main `3c3e0ba`，工作树 clean；重放核验使用 `tmp/` 沙箱 worktree，事后已全部 `git worktree remove`，`git worktree list` 复原为单 main）。

| 验证项 | 实测结果 | 判定 |
|---|---|---|
| main `make gate` | `ruff format --check` 703 files，`ruff check` 全过，`mypy` 101 source files 无问题；pytest **1434 passed, 1 skipped, 0 failed**（271 deselected，11 warnings），EXIT=0。1432→1434 漂移机理复现：`f6bbfda` worktree 实测 1432/1/0，证据文件使 `tests/test_evidence_discipline.py` 每证据文件参数化 +2 | PASS（D1） |
| `bash harness/hooks/selftest.sh` | **75 checks passed, 0 failed**，EXIT=0；`run_bash_case` 17 例 + `run_write_case` 9 例内部 `for ide in trae qoder` → **52 条双 IDE 断言** | PASS（D2） |
| 既有三套自测 | `harness/common/script/selftest.sh` **85/0**；`harness/skills/critic/scripts/selftest_archive_round.sh` **34/0**；`hard_rule_dryrun.py` **48/0**；三条 exit 0 | PASS（D3） |
| 重放分支 | `git rev-list --count main..feat/feat-002-replay-2026-11-27` = 11（`4aab5ec` → `0f221bc`）；worktree 内 `make gate` 纯新建 1463/9（8 例 native 扩展 skip），补入 3 个 native `.so` 后 **1471 passed, 1 skipped, 0 failed**，与声称逐字相等 | PASS |
| `round002/round_meta.yaml` | `round: 2`、`harness_commit: 531115c`（archive commit `619a200` 的直接父提交）、`ide_model: unpinned`、`file_counts: dev_plan 3 / dev_self_review 2` 与实际树一致（非伪造） | PASS |
| 证据文件 | `docs/acceptance/artifacts/hook-pack/2026-11-27/PASS-hook-trae-2026-11-27.txt`（65 行）：环境具名复核为真（`WIN-03IB7NIEPF0` / Ubuntu 22.04.5 LTS WSL2 / repo @ `f6bbfda` / Trae CN 3.4.25 build 798a733b）；文件名匹配 `^(PASS\|FAILCLOSED\|FAIL)-[a-z0-9-]+(-sample)?-\d{4}-\d{2}-\d{2}\.txt$`；85/34/48/75、1432、1434 与复跑逐项相等，审计 `09:21:09Z`/`09:21:17Z`/`09:21:21Z` 三行逐字一致 | PASS（归因口径瑕疵见 A3） |
| 配置 / 路径 / 权限 | 两 JSON `json.tool` exit 0；各 4 事件（SessionStart/PreToolUse/PostToolUse/Stop）；8 条 command 指向的 `.py` 全部存在；绝对路径计数 `.trae` 0 / `.qoder` 0；`git check-ignore` 三条判据全过（logs 命中、`settings.json` 与 `docs/handoff/x.jsonl` 不命中）；matcher 均 `.*` | PASS（A4 附注） |
| 执行记录与实物 | `3c3e0ba` numstat 32/0（append-only 零删除）；P0 无 commit；`249d18b` / `50e5e44` / `f6bbfda` / `04a7d88` / `a6810da` 全存在；`a6810da..3c3e0ba` 18 路径无 `src/`、`tests/`、`testbed/` | PASS |
| §11 D1-D10 | 10 项全 PASS：D4 附注 A2（SessionStart 零记录）、D6 附注 A6（gitignored 残留）、D7 仅限本批时间窗；逐项见附录 A | PASS |
| `precheck` | `--feature-id FEAT-002 --json` = **READY-WITH-WARNINGS**（exit 0），唯一 WARN 为 `execution_state`："execution/FEAT-002/ exists but no machine-written summary.yaml found — state unclear"；根因是 main 工作树残留 5 个 gitignored `.lock`（A1/S2） | 偏差（非 READY） |

**唯一偏差**：任务书面期望 `READY`，实测 `READY-WITH-WARNINGS`；计划 §8.2 允许 WARN 但要求逐条记录，且 Step 0 的 `execution/FEAT-002/ absent — clean start` 在 main 上已不成立。该项是重放遗留的 gitignored 锁残留，不是代码缺陷，处置见 A1/S2。

## 2. Critical（MUST FIX）

C1 是 CodeReview 唯一判定"必须先修再接受"的问题；以下实证均为直接 import `harness/hooks/lib/rules.py` 纯函数、`cwd=repo_root` 实跑。

### C1 R-BASH-001 的危险操作数判据被通配符 / 尾斜杠 / 规范等价路径整体绕过

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **C1** R-BASH-001 的危险操作数判据被通配符 / 尾斜杠 / 规范等价路径整体绕过——拦 `rm -rf /` 却放行 `rm -rf /*`、`rm -rf ~/*` |
| 文件 / 行号 | `harness/hooks/lib/rules.py` L72-L96（`_dangerous_rm_operand`） |
| 问题描述 | 函数先做字面量比对（`raw in ("/", ".", "..", "~", "$HOME")`，L76），随后只对展开后的路径做仓归属比对（L88-L96），中间没有"归一化后再判根/家目录"。因此炸家目录/根的最自然写法（`/*`、尾斜杠、`/./`、`//`）恰好全部放行，只有最字面的 `rm -rf /` 被拦；与计划 §5.1"操作数 ∈ {`/`、`~`、`$HOME`…} 均 deny"不符，且 selftest 的 B01 无法暴露该偏差。另有反向误伤：`rm -rf -- tmp/x` 因 L104 `break` 得到空 operands，命中 `return True`（L117）被拒。 |
| 实证 | 见下表（allow = 放行，deny = 拦截） |
| 修复建议 | 先剥 glob 尾、再展开/归一化、再比较根与家目录；`os.path.normpath("//")` 仍返回 `//`，需用 `n.strip(os.sep) == ""` 单独处理。代码要点见下（调用点按现有函数结构调整）。 |
| 必补 selftest | deny：`rm -rf /*`、`rm -rf ~/*`、`rm -rf $HOME/*`、`rm -rf ~/`、`rm -rf $HOME/`、`rm -rf /./`、`rm -rf /.`、`rm -rf //`；allow：`rm -rf -- tmp/x`；保留 B01/B03/B04 原用例。 |

| 命令（cwd=repo_root） | 实测 | 应为 |
|---|---|---|
| `rm -rf /` | deny | deny |
| `rm -rf /*` | **allow** | deny |
| `rm -rf ~/*` / `rm -rf $HOME/*` | **allow** | deny |
| `rm -rf ~/` / `rm -rf $HOME/` | **allow**（仅无斜杠的 `~`、`$HOME` 被拦） | deny |
| `rm -rf /./` / `rm -rf /.` / `rm -rf //` | **allow** | deny |
| `rm -rf -- tmp/x` | **deny**（误伤） | allow |

```python
_HOME = os.path.normpath(os.path.expanduser("~"))


def _deny_base(p):
    p = re.split(r"[*?\[]", p, maxsplit=1)[0]  # rm -rf /* -> /
    n = os.path.normpath(os.path.expandvars(os.path.expanduser(p)))
    return n in (os.sep, _HOME) or n.strip(os.sep) == ""


# _dangerous_rm_operand 内：
if _deny_base(raw) or _deny_base(os.path.dirname(raw)):
    return True
```

## 3. Major（SHOULD FIX）

M1-M5、M6b、M7 为接受阻塞；M6a 按维护者决定 HOLD，单列且不计入阻塞。

### M1 命令词只做字面相等且未跳过 git 全局选项

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M1** 命令词只做字面相等且未跳过 git 全局选项：`/bin/rm`、`bash -c`、`xargs`、`$( )`、`git -C . push`、`--no-verif` 全部穿网 |
| 文件 / 行号 | `harness/hooks/lib/rules.py` L134-L166（`_segment_deny`）；同文件 L175-L176（`--no-verify` 全文子串） |
| 问题描述 | `head = tokens[0]` 后直接 `head == "rm"` / `tokens[1] == "push"`：无 basename 归一、无 git 全局选项跳过、无内层递归。`git -C` 不是理论构造——`harness/hooks/stop.py` L49-L61 自身即用 `git -C <root>` 形态；`--no-verif` 也被 git 接受（本地实测 `git commit --allow-empty --no-verif -m x` 成功提交且 hook 被跳过），而 L175 的 `"--no-verify" in command` 抓不到缩写，同时会抓出误伤（S1）。 |
| 实证 | 见下表 |
| 修复建议 | ① `head = os.path.basename(tokens[0])`（覆盖 `/bin/rm`、`./rm`）；② git 分支先跳过 `-C/-c/--git-dir/--work-tree/--no-pager/-p` 及其参数再取 `sub`；③ 对 `bash\|sh\|zsh -c <str>` 递归 `check_bash`，对 `xargs [opts] rm …` 递归判定尾段；④ `--no-verify` 改为 `git commit` 段内独立 token 前缀匹配（`\b--no-verif\b`）。 |
| 必补 selftest | deny：`/bin/rm -rf src`、`bash -c "rm -rf src"`、`echo x \| xargs rm -rf src`、`$(rm -rf src)`、`/usr/bin/git push`、`git -C . push`、`git -c a=b push`、`git --no-pager push`、`git -C /tmp/x reset --hard`、`git -C . clean -fdx`、`git -c user.name=a commit -n -m x`、`git commit --no-verif -m x`；保留 B06-B13 原用例。 |

| 判定 | 命令 |
|---|---|
| deny（正确） | `rm -rf src`、`git push origin main`、`git reset --hard`、`git clean -fdx`、`git commit -n` |
| **allow（应 deny）** | `/bin/rm -rf src`、`bash -c "rm -rf src"`、`echo x \| xargs rm -rf src`、`$(rm -rf src)`、`/usr/bin/git push`、`git -C . push`、`git -c a=b push`、`git --no-pager push`、`git -C /tmp/x reset --hard`、`git -C . clean -fdx`、`git -c user.name=a commit -n -m x` |

### M2 argparse 退出码 2 = deny-all

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M2** 参数解析失败时 argparse 退出码 2 = deny-all：一次配置笔误即让 IDE 全量禁止工具调用（与 fail-open 契约相反） |
| 文件 / 行号 | `harness/hooks/pre_tool_use.py` L62-L66；同形 `harness/hooks/post_tool_use.py` L63-L67、`harness/hooks/session_start.py` L49-L53、`harness/hooks/stop.py` L76-L80 |
| 问题描述 | 两家 IDE 的语义都是 `exit 2 = 阻断`。非法参数触发 argparse `SystemExit(2)`，这不是显式 deny，而是"每次工具调用都被拦、理由是 argparse usage"的不可用状态。触发面被文档放大：计划 §2.2（L74）与 §6.1 备注仍把 handler 写成 `pre_tool_use.py --rule bash` / `--rule write`，而实现根本没有 `--rule` 参数、selftest 也没用它——照抄配置会把四个入口全部变成 deny-all。 |
| 实证 | `python3 harness/hooks/pre_tool_use.py --ide junk` → `exit=2` + usage 文本、无 stdout JSON；`python3 harness/hooks/pre_tool_use.py --rule bash` → `exit=2`。 |
| 修复建议 | `--help` 之外永不返回 2：`parse_known_args()` 忽略未知参数，并 `except SystemExit: sys.exit(0)`；同时修文档口径（计划 §2.2/§6.1 改为"按工具名分派，无 `--rule`"）。 |
| 必补 selftest | 非法 `--ide` → 期望 `exit 0`（当前会挂）；建议四个入口各一条（pre/post/session/stop）。 |

```python
try:
    ns = parser.parse_known_args()[0]  # 未知参数忽略，不落到 exit 2
except SystemExit:  # 非法 --ide 等
    sys.exit(0)  # fail-open: 绝不能是 2
```

### M3 审计脱敏在 Bearer 形态上失效

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M3** 审计脱敏在最常见的凭据形态上失效：`Authorization: Bearer <token>` 只脱掉 "Bearer"，token 明文落盘 |
| 文件 / 行号 | `harness/hooks/lib/hookio.py` L20-L22（`REDACT_RE`）；`harness/hooks/selftest.sh` L148-L154（A2 只测 `token=abc123`） |
| 问题描述 | `REDACT_RE` 要求 key 后紧跟 `=`/`:`；空格分隔、Bearer 前缀、URL userinfo、`-u user:pass`、`sshpass -p`、`mysql -p…` 都不脱敏。R-5（审计日志泄敏）的唯一缓解措施在三种最常见写法上无效，75/0 全绿给出的是假保证。 |
| 实证 | 见下表（`hookio.digest()` 实跑） |
| 修复建议 | 正则补 bearer 前缀与空格分隔，并单加 URL userinfo；代码要点见下。 |
| 必补 selftest | A2 扩成 3 条：`token=`、`Authorization: Bearer`、`--token `（空格分隔）；建议再加 URL userinfo `https://user:<secret>@host` 一条。 |

| 输入 | 实测输出 |
|---|---|
| `curl -H "Authorization: Bearer abc123SECRET" …` | `… "Authorization=<redacted> abc123SECRET" …`，**token 残留** |
| `curl --token abc123SECRET …` | 原样 |
| `curl -u user:abc123SECRET …` / `https://user:abc123SECRET@host` | 原样 |
| `sshpass -p …` / `mysql -p…` | 原样 |
| `export OPENAI_API_KEY=…` | 已脱敏 |

```python
REDACT_RE = re.compile(
    r"(?i)(token|password|passwd|secret|authorization|cookie|api[_-]?key|private[_-]?key)"
    r"['\"]?\s*[=:]?\s*(?:bearer\s+)?[^\s'\"]+"
)
USERINFO_RE = re.compile(r"(://[^/\s:@]+:)[^@\s]+@")
```

### M4 P0 `raw-*.json` 永久驻留完整工具入参与会话正文

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M4** P0 `raw-*.json` 永久驻留完整工具入参与会话正文（A6 的真实泄敏面比文档描述更大） |
| 文件 / 行号 | `harness/hooks/lib/hookio.py` L174-L177（`rotate_logs` docstring）；`harness/hooks/README.md` L18 / L62 |
| 问题描述 | `rotate_logs` 明确"raw-*.json 人工清"，README 同样表述；这些文件在 `harness/hooks/logs/`（仓内，仅 `.gitignore` 保护）。实测内容远不止"命令摘要"：`stdin_raw` 装了整份 Write 入参（完整文件正文）与 Stop 事件的 `text_content` / `last_assistant_message`（会话正文），另有 `env_hook` 全量环境快照。CodeReview 实测 14 个文件约 100 KB，Verify 复核记为 28 份（A6），本次落盘时再查为 73 份 / 1.3 MB——无清理机制、无保留期限，目录只增不减。这是块 A"禁止读会话 transcript"精神下最不该长期落盘的形态。 |
| 实证 | `harness/hooks/logs/raw-*.json` 全量 payload 非脱敏；`rotate_logs` 只处理 `audit-*.jsonl`。 |
| 修复建议 | ① 本批收尾即删除这批 P0 取证物（或移到仓外 scratch）并在执行记录留痕；② 把 `raw-*.json` 纳入 `rotate_logs`（同 30 天/50MB，或专门给 7 天）；③ README L18/L62 明写"raw 含完整工具入参与会话正文，仅供当场排障，不得长期保留"。 |
| 必补 selftest | 轮转覆盖 `raw-*.json`：造 1 个 31 天前 raw + 1 个当天 raw → 跑 SessionStart 后旧文件删除、当天保留（当前只测 audit 轮转）。 |

### M5 SessionStart 生产零记录

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M5** SessionStart 生产零记录：R-2 心跳检测与 A-3/R-7 的轮转两项缓解措施实际都未生效（A2） |
| 文件 / 行号 | `harness/hooks/session_start.py` L20-L36；`harness/hooks/logs/audit-2026-11-27.jsonl`；`harness/hooks/pre_tool_use.py` L34-L35 / L48-L49 |
| 问题描述 | CodeReview 记当日 109 条真实审计行（5 PreToolUse + 104 PostToolUse）；Verify 复核记 108 条（4 PreToolUse + 104 PostToolUse），且随后又追加 1 条探针行（A7）——两报告为不同时点快照；共同事实是 `event=SessionStart` 0 条、`Stop` 0 条（后者按设计不写审计，无法据此断言）。后果有两个：计划 §10.1 R-2 的缓解写"SessionStart 每次会话都写日志（今天有没有 hook 在跑可判定）"，该判据事实上不存在；§10.1 R-7 与 A-3 的 50MB/30 天轮转只挂在 SessionStart，从未执行过一次。兜底也在同一处失效：`pre_tool_use.py` L34-L35 / L48-L49 在"工具名命中但取不到 command/path"时直接 `return 0` 且不写审计行，所以"hook 没跑"与"hook 跑了但解析不了"在日志上完全不可区分。 |
| 实证 | `grep -c '"event":"SessionStart"' harness/hooks/logs/audit-2026-11-27.jsonl` → 0；P0 笔记自承"SessionStart 未捕获"。 |
| 修复建议 | ① 在 Trae 重启一次会话，确认出现 1 条 `"event":"SessionStart"`；若 Trae 3.4.25 实际不触发该事件，把轮转改挂"每日首条 PreToolUse/PostToolUse"（用 `audit-<date>.jsonl` 是否已存在判断），不要依赖未观测到的事件；② 对"取不到参数"分支补 `audit(..., decision="unparsed")`，让静默变成可计数事件。Qoder 半边并入 M6a（HOLD）。 |
| 必补 selftest | ① `decision="unparsed"` 分支产生审计行的用例；② 若轮转改挂，补"当日首条 PreToolUse 触发轮转"用例。 |

### M6a Qoder 真实触发实测（HOLD）

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M6a** P0"两 IDE 各真实触发一次"只完成了 Trae 一半；Qoder 路径零运行时证据 |
| 文件 / 行号 | `harness/hooks/pre_tool_use.py` L27-L35；`harness/hooks/README.md` L16-L26（协议实测节只有 Trae） |
| 事实 | 计划 §1.3 P0 要求"两 IDE 各真实触发一次 hook，dump 原始 stdin"。实际 `logs/raw-*.json` 全是 Trae；审计日志 `ide=qoder` **0 条**；README「协议实测」整节只有 Trae CN 3.4.25；本次评审会话本身就在该仓用 Qoder 跑了几十个工具调用，仍然 0 条 qoder 审计行——说明 Qoder 注册要么未加载（未重启）、要么未启用，**Qoder 侧是否存在治理目前是未知状态**。 |
| 维护者裁决 | **HOLD（维护者 2026-11-27 决定：Qoder 实测暂时挂起）**；不计入接受阻塞。 |
| 保留要求 | 报告保留"Qoder 侧运行时未验证"的事实声明：文档/README 不得继续声称"双 IDE 均已实测"或"双 IDE 同源已验证"，须写明"Qoder 配置已注册、运行时未验证"；落点建议为 `harness/hooks/README.md` 标题与「协议实测」节首句、计划执行记录 ④。 |
| 残余风险 | Qoder 侧 hook 是否生效不可判定；R-2（fail-open 残余）在 Qoder 上没有观测手段。 |

### M6b `tool_input` 字符串容错 + unparsed 兜底审计（必修）

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M6b** `tool_input` 非 dict 时静默放行：字符串交付即让全部规则失效且不留痕 |
| 文件 / 行号 | `harness/hooks/pre_tool_use.py` L27-L35；兜底审计同 M5 的 L34-L35 / L48-L49 |
| 问题描述 | Qoder/部分 IDE 以字符串交付 `tool_response`，`tool_input` 亦有先例；L27-L29 一旦 `tool_input` 是字符串就退化为 `{}`。实测 `{"tool_name":"Bash","tool_input":"{\"command\":\"rm -rf /\"}"}` → **exit 0、无审计行**，与 R-WRITE/R-BASH 全规则同时失效且不留痕。 |
| 实证 | 上述 payload 实跑 exit 0，`harness/hooks/logs/` 无新增行。 |
| 修复建议 | `if isinstance(tool_input, str): tool_input = json.loads(tool_input)`（解析失败走 unparsed）；同 M5-② 补 `decision="unparsed"` 兜底审计。 |
| 必补 selftest | ① 字符串 `tool_input` + `rm -rf /` → deny（R-BASH-001）；② 不可解析的 `tool_input` → exit 0 且审计 1 行 `decision="unparsed"`。 |

### M7 R-WRITE-001 用 `normpath` 而非 `realpath`/`normcase`

| 字段 | 内容 |
|---|---|
| 编号 / 标题 | **M7** R-WRITE-001 用 `normpath` 而非 `realpath`/`normcase`：符号链接、大小写变体、反斜杠、相对 cwd 都能绕过；Delete 工具不在规则面 |
| 文件 / 行号 | `harness/hooks/lib/rules.py` L65-L69（`_norm_abs`）；同文件 L191-L211（`check_write`） |
| 问题描述 | `_norm_abs` 只做 `expandvars/expanduser/join/normpath`，不做符号链接解析、不做大小写归一；`rel.split(os.sep)` 只认 `/`。`delete_file` / `delete_files`（已在 `post_tool_use.AUDIT_TOOLS` 里）完全不在 `WRITE_TOOLS` 中，删除 `execution/**/*.yaml` 无任何拦截。 |
| 实证 | 见下表 |
| 修复建议 | `abs_p = os.path.realpath(_norm_abs(...))`；比较用 `os.path.normcase()`；`cwd` 若为相对路径先 `os.path.join(find_repo_root(), cwd)` 归一；`head` 用 `rel.replace("\\", "/").split("/")[0].lower()`；把 `delete_file/delete_files` 纳入 `check_write`（至少记 deny/审计）。 |
| 必补 selftest | ① `<repo>/Execution/FEAT-001/x.yaml` deny；② `<repo>/execution\FEAT-001\x.yaml` deny；③ cwd='.' + 相对 `execution/FEAT-001/x.yaml` deny；④ `tmp/link → execution` 符号链接下写入 deny；⑤ `delete_file` 删除 `execution/**/*.yaml` deny（或至少审计行可核）。 |

| 写入路径 / 工具 | 实测 | 应为 |
|---|---|---|
| `<repo>/Execution/FEAT-001/x.yaml` | allow（`head` 大小写敏感；`.yaml` 扩展名却用 `.lower()` 判，口径不一致；Windows/大小写不敏感 FS 上是真绕过） | deny |
| `<repo>/execution\FEAT-001\x.yaml` | allow（反斜杠） | deny |
| cwd='.' + 相对 `execution/FEAT-001/x.yaml` | allow（`abs_p` 非绝对路径，L203 的 `startswith` 直接失败） | deny |
| `tmp/link → execution` 符号链接下写入 | allow（先 `ln -s` 再 Write，两步即可，`ln -s` 不在任何规则面） | deny |
| `delete_file` / `delete_files` 删除 `execution/**/*.yaml` | 无拦截（不在 `WRITE_TOOLS`） | deny 或至少记审计 |

## 4. 建议级清单（S1-S7）

| 编号 | 路径（行号） | 问题 | 建议 |
|---|---|---|---|
| S1 | `harness/hooks/selftest.sh` L91-L107 · `harness/hooks/lib/rules.py` L175-L176 | 已记录的 1 条误伤没有回归用例；`--no-verify` 整行子串匹配会持续泛化误伤（实测 `echo "--no-verify"`、`git log --grep='--no-verify'` 同样被拒），而计划 §9.4.3 / §10.1 R-1 要求"每次误伤必须补一条 selftest 用例防回归" | L175 改为"仅在 `git commit` 段内匹配独立 token"，并补一对用例（commit message 引用 `--no-verify` allow / `git commit --no-verify` deny） |
| S2 | `execution/FEAT-002/{dev_plan,dev_self_review}/`（5 个 `.lock`，`git check-ignore` 命中 `execution/**/*.lock`） | main 工作树残留空骨架 + 5 个 ignore 锁；`precheck` 因此永久 WARN（RUNBOOK L3"锁永不删除"），下一轮 FEAT-002 以"状态不明"开局 | 清掉 5 个锁与空目录（属本批执行残留，非制品），或让 `execution_state` 对"无 YAML、只有锁"的树判 PASS |
| S3 | `.trae/hooks.json` L1 | 单行 minified（700+ 字符），review/diff/blame 失效，与计划 §6.1 的 pretty-print 形态不一致；语义无问题（CF1-CF5 全过） | 按 2 空格缩进提交；若 Trae UI 保存时重写为 minified，在 `harness/hooks/README.md` 记一句"该文件由 IDE 重写，勿手工格式化" |
| S4 | `harness/hooks/stop.py` L70（`_dev_plan_gaps` L21-L35） | 自述"Always exit 0"不成立：`os.listdir` 未包 `try`，目录被并发删除时抛 `OSError` → 进程以 1 退出（两家 IDE 只对 2 阻断，无功能影响） | 主流程包 `try/except Exception: return 0`，或给 `_dev_plan_gaps` 加 `except OSError: return []` |
| S5 | `harness/RUNBOOK.md` L3 | 头部 3 行被重排合并为单物理行，超出计划 §7.4 声明的改动面（§9 L2/新增 L5/§10 第 4 条）；语义无损且符合"一段一物理行" | 保留（可选），在执行记录或 commit message 补一句"顺带 unwrap 首段"，避免 D5"只写了该写的地方"不可机检 |
| S6 | A4/A5 定性（informational；A8 范围外，不在本表展开） | A4：`harness/hooks/*.py` 全部 100644、无 shebang，`selftest.sh` 有 shebang 但无 x 位；与 §7.1"脚本可被执行"字面口径有差，无功能影响。A5：gate 1471/1 依赖主仓已构建 native，干净克隆不可直接复现，已诚实披露且非本 diff 引入 | A4：给 `selftest.sh` 加 x 位，或在 README 注明"一律用解释器前缀调用"；A5：无需修，在 `RUNBOOK §10` 或证据模板补一句"gate 需要 native 预构建" |
| S7 | 计划 §2.2（L74）/§6.1；计划 §5.0 与 §5.3 用例⑤ | 两处文档债：① `--rule bash\|write` 与实现不符（已在 M2 展开）；② §5.0 写"解析失败 → 记 `error` 决策并 exit 0"，实现按 §5.3 用例⑤"非法 JSON 不写行"执行，README L46 已声明，计划自相矛盾 | 在计划补一条修订注记，明确以 §5.3 + README 为准，避免下次执行按 §5.0 回改 |

## 5. 验证异常事实清单（A1-A7、A9）

| # | 事实 | 影响 | 建议 |
|---|---|---|---|
| A1 | `precheck` = `READY-WITH-WARNINGS`（非 READY），WARN 来自 main 工作树残留 `execution/FEAT-002/` 5 个 gitignored `.lock`（`.archive_round.lock`、2×`.append_task.lock`、2×`task_T01.yaml.lock`，P6 重放 `archive_round` 的副产物） | 与任务期望及 §8.2 Step 0 `absent — clean start` 不符；后续同 feature 预检持续 WARN | 见 S2 |
| A2 | 审计日志全天 108-109 行（104 PostToolUse + 4-5 PreToolUse），`SessionStart` 0 行、`Stop` 0 行；P0 笔记自承"SessionStart 未捕获" | R-2 的"每次会话写日志"心跳判据在本机从未被观测到；A-3/R-7 轮转从未执行；fail-open 检测实际不可用 | 见 M5（Qoder 半边见 M6a HOLD） |
| A3 | 对照报告称 4 条 deny 为"3 条 §9.3 刻意探针 + 1 条误伤"；实测 = 2 条 §9.3 探针（R-BASH-005 / R-WRITE-001）+ 1 条 P2 前开发期手工探针（`09:01:58Z, R-BASH-001, rm -rf /, session=""`）+ 1 条误伤 | 总数 4 正确，归因分类不准；loop 期 0 deny 结论不受影响（`09:24:25Z–09:41:29Z` 共 91 行、0 deny，可复核） | 在对照报告/执行记录修正归因口径（不改总数结论） |
| A4 | `harness/hooks/*.py` 全部 `100644`、无 shebang（首行为 docstring）；`selftest.sh` 有 shebang 但无 x 位 | 不影响运行（注册命令为 `python3 <script>`，CF4 用 `python3 <script> --help` 判活）；与 §7.1"脚本可被执行"字面要求有差 | 见 S6-A4 |
| A5 | 全新 worktree 首跑 gate = 1463/9（8 例 native 扩展 skip）；补入 native `.so` 后 = 1471/1 | 记录值正确但依赖主仓已构建 native；gate 证据"no native required by this step"仅在既有环境成立，干净克隆不可直接复现 | 见 S6-A5 |
| A6 | main 工作树残留（均 gitignored，不产生 diff）：`execution/FEAT-002/**` 5 lock、`tmp/p6-scratch/` 8 个 payload 构建脚本、`harness/hooks/logs/`（28 份 `raw-*.json` 全量 payload，非脱敏） | `git status` 为空但工作树非"纯净"；raw payload 含完整工具入参与会话正文，长期留存有泄敏面 | 见 M4 + S2 |
| A7 | 本次验证自身产生副作用：1 条手工 deny 探针未设 `AS_HOOK_LOG_DIR`，向 `audit-2026-11-27.jsonl` 追加 1 行（`13:12:29Z, R-BASH-001, session=""`），deny 计数 4→5 | 仅影响 gitignored 日志；无仓内 diff；如实登记以免后续复核误判 | 记录在案；复核以时间窗切片统计 |
| A9 | 重放 6 PASS + 0 诚实 FAIL（pilot 有 1 FAIL），m2-native/e2e 记为 NOT RUN（scope-out） | 与 §8.3 对照表"证据文件"格自称一致（"与 pilot 的 FAILCLOSED 环境缺口不同因"），非矛盾；但"0 FAIL"易被读成强于 pilot | 引用时始终带"最小集重放 / 非等价"限定语（对照报告已有） |

A8 远端事项：范围外——按维护者决定，本 review 不涉及远端配置与推送历史。

## 6. 维护者范围裁决（Adjudication）

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| M6a | CodeReview M6 前半 / Verify item 8 | Qoder 真实触发零运行时证据，Qoder 侧治理存在性未知 | **HOLD**（维护者 2026-11-27：Qoder 实测暂时挂起） | README/文档降级为"Qoder 配置已注册、运行时未验证"，不得声称双 IDE 均已实测 | 挂起 | 维护者另行安排 Qoder 探针；本批不阻塞 | 不计入接受阻塞，但事实声明必须保留 |
| A8 | Verify item 8 / A8 | 远端配置与推送历史 | **范围外** | 本 review 不分析、不处置 | 关闭（范围外） | — | 按维护者决定，本 review 不涉及远端配置与推送历史；D7 仅按本批时间窗判定 |
| C1、M1-M5、M6b、M7 | CodeReview | 必修项（1 critical + 7 major，M6 拆分后 M6a 挂起） | **必修**（fix-then-accept 前提） | 按本记录 §2/§3 修复建议执行 | 待修复 | 按 §7 验收清单复验 | 本记录不修改代码 |
| S1-S7 | CodeReview | 建议级（S1/S2 有明确低成本收益） | **待裁决** | 见 §4；S1、S2 建议随修复批次顺带完成 | 待裁决 | 逐项复验或由维护者豁免 | 不构成接受阻塞 |

## 7. 接受条件（验收清单）

全部必修项关闭且下列复验通过后，结论由 **fix-then-accept** 改为 **accept**；M6a 按 HOLD 不阻塞，A8 范围外。检查数按"每条新用例在 `run_bash_case` / `run_write_case` 内双 IDE 各跑一遍"估算，仅作复验下限，不替代实际用例设计。

| 必修项 | 最低复验方式 | selftest 75→ | 文档口径修正 |
|---|---|---|---|
| C1 | 6 条新 bash 用例（5 deny + 1 allow），见 §2 C1 清单 | +12 → 87 | — |
| M1 | 12 条新 bash 用例，见 §3 M1 清单 | +24 → 111 | — |
| M2 | 非法 `--ide` 反例（建议四入口各一条）；四入口 `--help` 外永不 exit 2 | +1（四入口则 +4）→ 112（或 115） | 计划 §2.2/§6.1 改为"按工具名分派，无 `--rule`" |
| M3 | A2 扩为 3 条（`token=` / `Authorization: Bearer` / `--token `） | +2 → 114 | `harness/hooks/README.md`「去敏」行同步 |
| M4 | 删除或移出 `raw-*.json` 并在执行记录留痕；`rotate_logs` 覆盖 raw（或 README 明写保留边界）；raw 轮转用例 1 条 | +1 → 115 | `harness/hooks/README.md` L18/L62 |
| M5 | Trae 重启后审计出现 1 条 `event=SessionStart`（或轮转改挂每日首条 Pre/PostToolUse）；`decision="unparsed"` 兜底 | +1 → 116 | 计划 §10.1 R-2/R-7 按实测回写 |
| M6b | 字符串 `tool_input` + `rm -rf /` → deny；不可解析 `tool_input` → exit 0 且 1 行 `decision=unparsed` | +2 → 118 | — |
| M7 | 5 条 write 反例（大小写 / 反斜杠 / 相对 cwd / 符号链接 / delete 工具） | +10 → 128 | README「白名单要点」同步 Delete 工具口径 |
| S1（顺带） | commit message 引用 `--no-verify` allow / 真实 `--no-verify` deny | +4 → 132 | — |
| S2（顺带） | 清掉 `execution/FEAT-002` 5 个 `.lock` 与空目录（或 `execution_state` 对 lock-only 树判 PASS） | 0 | RUNBOOK L3 锁策略注一句 |

修复后复验命令（同一批收尾一次执行）：

```bash
bash harness/hooks/selftest.sh
make gate
uv run --with pyyaml python harness/skills/sdlc-precheck/scripts/precheck.py --feature-id FEAT-002 --json
```

预期：selftest 末行 `hooks selftest: N checks passed, 0 failed`，N ≥ 128（含 S1 则 ≥ 132；M2 按四入口补测再加 3）；`make gate` 仍 `1434 passed / 1 skipped / 0 failed`（`harness/hooks` 不在 gate 扫描面；计数变化先查是否越界改 `src/`/`tests/`/`testbed/` 或新增证据文件）；`precheck` 仅在 S2 清理后执行，期望 `READY`（或逐条记录 WARN）。

文档口径核对（修复批次附加）：

- `grep -n "Qoder" harness/hooks/README.md`：协议实测节须出现"Qoder 配置已注册、运行时未验证"，不得出现"双 IDE 均已实测"类表述（M6a）。
- `grep -n -- "--rule" docs/handoff/2026-11-27-next-batch-hook-pack-plan.md`：§2.2/§6.1 不再把 `--rule` 当注册参数，或补修订注记（M2/S7）。
- `grep -n "raw-\*.json" harness/hooks/README.md`：L18/L62 须含"完整工具入参与会话正文、仅供当场排障、不得长期保留"（M4）。
- `grep -n "delete_file" harness/hooks/README.md`：规则表/白名单注明 Delete 工具纳入拦截（M7）。

**建议项顺带修**：S1（一条正则收窄 + 一对回归用例）与 S2（一次锁清理）成本最低、直接消除已知误伤与永久 WARN，建议与必修项同批完成；其余 S3-S7 留维护者裁决后单独一批处理。

## 8. 附录 A：计划 §11 D1-D10 对照

| 项 | 判据 | 结果 | 依据（Verify 实测） |
|---|---|---|---|
| D1 gate | 1434/1/0 + 预测先写后测 | **PASS** | 实测 1434 passed / 1 skipped / 271 deselected；1432 基线亦复现 |
| D2 hook selftest | N≥43、0 failed、≥10 双 IDE | **PASS** | 75/0，52 条双 IDE 断言 |
| D3 三套自测 | 85/34/48 | **PASS** | 逐项相等 |
| D4 真实启用 | §9.3 三步 + 证据文件 | **PASS**（附注） | 证据 + 审计三行可核；但 SessionStart/Stop 全天零记录（A2） |
| D5 文档一致性 | 五处 grep | **PASS** | `hard_constraints:59`、`RUNBOOK:91`（L2 两句并存）/`94`（L5）/`107`（第 4 条）、`EXECUTION-MODEL`「配套注意四点」+ §5 新旧句并存（"已部分恢复" 2 处）、`harness/README:83`、next-batches 末行 |
| D6 仓库状态 | status 空 + WHY message | **PASS**（附注） | 实测 clean；但存 gitignored 残留（A6） |
| D7 git 红线 | 未 push / 未加 remote / 未 `--no-verify` / 无 `rm -rf` | **PASS（限本批窗口）** | 最后 push `15:46:49` < 首个新 commit `17:02:57`；origin 早于批次；audit 无 loop 期 deny |
| D8 无绕过残留 | 无 disable 开关、matcher 均 `.*` | **PASS** | 脚本无 `AS_HOOK_DISABLE`；两文件 matcher `.*` |
| D9 汇报完备 | 清单/计数/误伤/§12 默认/未完成项 | **PASS** | 执行记录含四项；误伤 1 条含三要素口径；§12 A-1~A-8 逐条有实际取值 |
| D10 重放（条件项） | 对照表 + 三问 + 裁剪声明 | **PASS** | `0f221bc` 三类文本齐备且边界声明明确 |

两路评审均未修改任何文件，本记录亦不改代码；复验通过后，建议在维护者裁决记录中 append-only 回填本记录 §6 的 M6a HOLD 与远端范围外两条结论。
