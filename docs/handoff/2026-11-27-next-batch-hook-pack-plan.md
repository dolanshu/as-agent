# 下一批次执行计划：H1 IDE 中立 Hook 治理层（Qoder + Trae 双支持）

**版本** v1（首版即执行版；修订以追加"修订注记"节的方式落盘，不改写既有节）。

**日期** 2026-11-27。

**性质** 执行计划书，不是实施记录：本文件只写"谁在什么条件下做什么、怎么验证、失败怎么回退"，不包含任何可运行的 hook 实现；计划内容由下一批次在 Trae 中执行，执行完把 commit 链、自测输出与 `git status` 交维护者 review。

**执行环境** Trae IDE（项目级 hook）+ 仓内 shell；工作仓 `/home/shudong/project/as-agent-loop`（`main`，工作树 clean，HEAD `27ba1ea`）；源仓 `3rdparty-as`、`ntas-ml` 全程只读零改动。

**审阅方式** 维护者 review（执行会话不自签、不代行裁决）；§12 的待裁决项在 review 时逐条给出结论，未裁决前执行会话按各节"缺省决策"行事并在汇报中列出实际采用的缺省值。

**与 next-batches 的关系** 本计划是 `docs/handoff/2026-11-24-as-agent-loop-next-batches.md` 序 7"harness 后续打磨"同期可并行的一批，但**不是该清单已有条目的执行**：该清单全文没有 hook / model pinning 关键词（调研汇编 §1.10 已核实），hooks 局限的登记面在 `harness/RUNBOOK.md` §9 L2、`harness/EXECUTION-MODEL.md` §4/§5 与 `docs/handoff/2026-11-24-as-agent-loop-bootstrap-plan.md`:85/170；本计划把这处局限从"如实登记"推进为"IDE hook 层部分解除"，即调研汇编 §3.1 建议顺序里"先解除 L2（成本最低）→ 再做 PreToolUse 安全拦截与审计（收益明确）→ 最后才评估 subagent/model 门禁"的第二步落地。

**证据基线** 本计划落盘时实测：`make gate` = **1432 passed / 1 skipped / 0 failed**（271 deselected，11 warnings）；`python3 -V` = 3.10.12；`curl` 在 `/usr/bin/curl`；`harness/hooks/` 不存在；`.trae/` 不存在且未被 git 跟踪；`.qoder/` 已被跟踪 68 个文件（`repowiki/knowledge/**`）。

## §1 目标与范围

### 1.1 目标（本批次只做三件事）

1. **把可机器判定的运行时拦截下沉到 hook 层**：危险 shell 命令（`rm -rf` / `git push` / `git reset --hard` / `git clean -f` / `--no-verify`）与"直写 `execution/**/*.yaml`"两类行为在 PreToolUse 被 deny（`exit 2`），不再只靠角色条款与编排器 trust-but-verify。
2. **建立只读审计面**：PostToolUse 追加 JSONL 审计（时间 / 会话 / 工具 / 参数摘要 / 决策），SessionStart 记会话元信息，Stop 做非阻断提醒——只记录与提示，不改变任何制品契约、不新增制品字段。
3. **双 IDE 同源**：一套 `harness/hooks/` 脚本 + 两份薄注册（`.trae/hooks.json`、`.qoder/settings.json`），事件名与输出 schema 的差异收敛在脚本内，不出现"两套实现各说各话"。

### 1.2 范围外（明确不做，避免执行时自由发挥）

- **L1（model pinning）不在本批次**：Trae 无 subagent 生命周期事件；Qoder IDE 的 `SubagentStart` / `SubagentStop` 官方标注"不可阻断"；Cursor 的 `subagentStart` 即便可 deny 也不能改写 spawn model。结论沿用调研汇编 §3.1：L1 保持登记，只在 Qoder CLI 上做原型验证才有意义，且要先解决"单一常量 vs 双档模型"的失配。
- **不改 dev-loop 8 步与 HARD-RULE 收敛矩阵**：`harness/skills/dev-loop/**`、`steps/step-0~7`、机器行读取通道一律不动；hook 不参与 approve / severity 判定。
- **不改 10 个 CLI 契约、四棵制品树 schema、`round_meta` 字段**；hook 不写 `execution/`，只读。
- **不引入 git pre-commit hook**（RUNBOOK L2 原文所指的那层），不引入企业 HTTP hook（本仓是个人场景，企业 HTTP 需企业版 + 控制台下发）。
- **不新增 pytest 用例、不改 `make gate` 四步定义**：hook 脚本位于 `harness/`，已被 `pyproject.toml` 的 ruff `extend-exclude` 排除在扫描面之外（同目录既有先例），质量由新增的第四套自测守护。
- **不复活 `harness/legacy/trae/` 的 rules/skills**（只读备查）；**不动 `.qoder/repowiki/`**（已 tracked）；不整目录 ignore `.qoder/` 或 `.trae/`。
- 不执行需求变更、不改 `VERSION` / `CHANGELOG` / 验收矩阵 / `features.md` 状态词（块 B 维护者专属）。

### 1.3 执行阶段与提交边界（按序做，每阶段独立 commit）

| 阶段 | 内容 | 主要产物 | 提交边界与验证 |
|---|---|---|---|
| P0 取证 | 两 IDE 各真实触发一次 hook，dump 原始 stdin；确认工具名字段、cwd、事件名、stdout JSON 是否被解析 | `harness/hooks/logs/raw-*.json`（gitignored） | 不单独提交；结论写入 `harness/hooks/README.md` 随 P1 提交 |
| P1 核心脚本 | `lib/` + 4 个入口脚本 + `README.md` | `harness/hooks/**`（除 selftest 与 logs） | 单 commit `feat(harness/hooks): ...`；`python3 -m py_compile` 全通过 |
| P2 配置 | `.trae/hooks.json`、`.qoder/settings.json`、`.gitignore` 两条 | 3 文件 | 单 commit `chore(hooks): register ...`；两 JSON 可被 `python3 -m json.tool` 解析 |
| P3 自测 | `selftest.sh` 正反例矩阵 | `harness/hooks/selftest.sh` | 可与 P1 合并；`bash harness/hooks/selftest.sh` 全绿 |
| P4 文档 | hard_constraints 块 D、RUNBOOK §9/§10、EXECUTION-MODEL、`harness/README.md` 文档地图、next-batches 追加行 | 5 文件 | 单 commit `docs(hooks): ...`；`unwrap_md --check` 通过 |
| P5 启用验证 | Trae 内实测一条 Write 被拒 + 一条 `rm -rf` 被拒 + 审计有记录 | `docs/acceptance/artifacts/hook-pack/2026-11-27/PASS-hook-trae-2026-11-27.txt` | 单 commit `docs(evidence): ...`；文件名匹配守护正则 |
| P6 可选重放 | §8 FEAT-002 回归重放 | 独立分支产物 | 独立分支 `feat/feat-002-replay-2026-11-27`，不合入 |

**阶段纪律**：P0 未完成不得写 P1——所有字段名、工具名、cwd 语义必须先有一次真实 payload 再定稿；任一步发现与官方文档不符，以实测为准并回写 `harness/hooks/README.md` 的"协议实测"节。

## §2 前置事实（引用调研汇编，不重复全文）

**单源**：`/home/shudong/project/agent-loop-hooks-research-2026-11-27.md`（下称"汇编"），检索日 2026-11-27；汇编 §2.1 主表、§2.3 协议对比、§2.6 未证实清单、§3.2 薄包思路、§3.3 安全类注意事项。本计划只摘与本批相关的结论，**不复述全文**；官方文档与 IDE 版本会漂移，实施前重新核对。

### 2.1 两家 hook 能力对照（只列影响本批设计的 6 行）

| 维度 | Trae（TRAE IDE / CLI） | Qoder（IDE / JetBrains 插件） | 对本批的含义 |
|---|---|---|---|
| 事件数 | **6**：SessionStart / UserPromptSubmit / PreToolUse / PostToolUse / Stop / Notification | **12**：上述 6 个 + PermissionRequest / SubagentStart / SubagentStop / PostToolUseFailure / SessionEnd / PreCompact | 交集 6 个即基线；Qoder 多出的 6 个是 extras |
| 处理器 | 个人版仅 `command`；企业版仅 `http`（控制台下发） | `command` + `http` | 本批只用 `command` |
| 阻断语义 | `exit 2` = deny；PreToolUse 另有 `hookSpecificOutput.permissionDecision`（allow/deny/ask） | `exit 2` 阻断；`hookSpecificOutput.permissionDecision`（allow/deny/ask） | 统一 `exit 2` 为机器阻断主通道 |
| 失败语义 | 个人 hook 未检索到 fail-closed 字段；企业 HTTP 才是 fail-closed | 0 成功 / 2 阻断 / 其他非阻塞错误继续；未检索到 `failClosed` 等价配置 | 一律按 **fail-open** 设计，脚本内强判 |
| 子代理事件 | **无** | 有 `SubagentStart` / `SubagentStop`，IDE 页标注**不可阻断** | 子代理治理在两家都退化到 prompt / 角色约束 |
| 配置层级 | 全局 `~/.trae-cn/hooks.json` + 项目 `.trae/hooks.json` | 用户 `~/.qoder/settings.json` + 项目 `.qoder/settings.json` + `.qoder/settings.local.json`，**三者合并执行** | 只用项目级；Qoder 的 local 层留给机器私有覆盖 |

**证据 URL（汇编 §2.1 / 证据清单）**：Trae `https://docs.trae.cn/ide_automate-actions-with-hooks`、`https://docs.trae.cn/ide_hook-configuration-reference`、企业版 `https://docs.trae.cn/enterprise_automate-actions-with-hooks`、`https://docs.trae.cn/enterprise_hook-configuration-reference`；Qoder `https://docs.qoder.com/extensions/hooks`（IDE 12 事件、command+http）、`https://docs.qoder.com/zh/qoder/hooks`（任务入口 23 事件）、`https://docs.qoder.cn/cli/hooks-reference`（CLI 27 事件）；Cursor 仅作对照 `https://cursor.com/docs/agent/hooks`（21 事件、`failClosed` 原文）。

**可达性提醒（2026-11-27 实测）**：本机对 `https://docs.trae.cn/...` 的抓取返回 HTTP 400（不可达），`https://docs.qoder.com/extensions/hooks` 可正常取；因此 **Trae 细节以汇编为准，执行时先在 Trae 环境用浏览器打开官方页逐条核对**（尤其 `matcher` 语义、`hooks` 数组字段名、`permissionDecision` 的 JSON 位置）。

### 2.2 基线事件集（6 个）与 handler 映射

| 事件 | 本批是否注册 | handler | 说明 |
|---|---|---|---|
| SessionStart | 是 | `session_start.py` | 会话元信息 + 审计日志轮转；不阻断 |
| UserPromptSubmit | 否 | — | 保留扩展点；无 handler 的注册就是死配置，不写进 JSON |
| PreToolUse | 是 | `pre_tool_use.py --rule bash` / `--rule write` | 拦截危险命令与直写制品 YAML |
| PostToolUse | 是 | `post_tool_use.py` | 追加审计；永不阻断 |
| Stop | 是 | `stop.py` | 非阻断提醒；必须处理 `stop_hook_active` 防死循环 |
| Notification | 否 | — | 保留扩展点（桌面通知本批不做） |

**结论**：所谓"6 事件基线"是**兼容性边界**（基线验收只覆盖这 6 个事件的存在性与语义），不是"6 个都注册"；实际注册 4 个事件，另 2 个作为将来扩展点写进 `harness/hooks/README.md`，不写进配置。

### 2.3 Qoder 独有事件（可选 extras，不进入基线验收）

`PermissionRequest`、`SubagentStart`、`SubagentStop`、`PostToolUseFailure`、`SessionEnd`、`PreCompact` 六个 Qoder 独有事件**不进入本批基线**，只在 §12 裁决是否启用；启用前必须先确认可阻断性（`SubagentStart` / `SubagentStop` 在 IDE 页明确"不可阻断"，只能当日志），且必须接受"同一份 settings 在不同入口只执行各自支持的事件"这一分裂事实。

**注意**：extras 一旦启用，双 IDE 行为就不再对称（Trae 无对应事件），文档必须标注"仅 Qoder"；本批缺省决策 = **不启用**。

### 2.4 本机实测事实（2026-11-27，只读核对，执行时以当时状态为准）

- `make gate`：1432 passed / 1 skipped / 0 failed（271 deselected）；这是本批"不回归"的基线（动态口径：以运行时 HEAD 谱系最近 PASS 证据为准，不照抄任何文档数字，F9）。
- `git branch -a`：`main`（HEAD `27ba1ea`）、`feat/feat-002-whitelist-and`（保留不合并）、`origin/main`（停 `86ec129`）；**`origin` 远端已配置但块 D 明令不 push、不新增 remote**——执行时不得把"远端存在"当作可以 push 的理由。
- `harness/hooks/` 不存在；`harness/legacy/trae/` 只有 `rules/` 与 `skills/`（2026-11-24 归档，只读备查），新增的 `.trae/hooks.json` 是**新的运行时配置**，不是复活 legacy。
- `.trae/` 不存在且未被跟踪；`.qoder/` 已跟踪 68 个文件（`repowiki/knowledge/**`），**禁止整目录 ignore**。
- `.gitignore` 现有规则不含 `.trae` / `.qoder` / `*.jsonl`；`*.log` 只覆盖 `.log` 后缀，不覆盖 `audit-*.jsonl`。
- `pyproject.toml` 的 ruff `extend-exclude` 含 `"harness"`，`pytest testpaths` 不含 `harness/`：新增 harness Python 文件不进 gate 扫描面，gate 计数不受影响（除 §7 所述证据文件参数化）。
- `precheck.py --feature-id FEAT-002` 实测 **BLOCKED**：`feature_registered` FAIL（FEAT-002 未在 `docs/requirements/features.md` 登记；`--req REQ-S-1` 也不通过，因为该文件只承载 FEAT 行）——这是 §8 的硬前置。
- 本机 Python 3.10.12、`curl` 在位；hook 脚本只用标准库（不引第三方、不 `uv run`，避免冷启动放大延迟）。

## §3 Trae 能力与执行注意（本节单列，执行前必读）

**一句话：Trae 能提供"事件 → 脚本 → exit 2 阻断"的确定性拦截，但只有 6 个事件、个人 hook 无 fail-closed 保证、项目配置要先被信任并手动启用——它不是安全边界，只是纪律的强化层。**

1. **事件全集只有 6 个**：SessionStart、UserPromptSubmit、PreToolUse、PostToolUse、Stop、Notification；**没有 subagent 生命周期事件、没有 SessionEnd**。因此 ntas 式"按 subagent 类型 / 模型 deny"在 Trae 无法复刻，子代理治理只能退化到 `harness/agents/*.md` + spawn prompt 五要素（`harness/README.md` §三.2）；会话结束的清理 / 汇总也没地方挂，轮转只能放在 SessionStart。
2. **项目级配置位置 = `.trae/hooks.json`（仓根）**；多项目工作区默认取"第一个项目"的那份，因此换工作区打开方式会导致配置不生效——执行与验收都在单项目窗口下做。**生效前置 = 目录信任（trust）+ 设置内 Hooks 开关启用**，任一缺失就静默不执行（这正是 fail-open 的典型表现，不是 bug）。
3. **用户级配置位置 = `~/.trae-cn/hooks.json`**（Windows `%USERPROFILE%\.trae-cn\hooks.json`）。本仓**只用项目级**，用户级不参与治理（避免机器差异污染仓库结果）；需要机器私有覆盖时不得写进仓库文件。
4. **matcher 匹配工具名**（如 `Bash` / `Write` / `Edit`），另有 `loop_limit` 限制 Stop 类回调次数。**本计划统一在配置层写粗粒度 `".*"`，精确判定全部放脚本内**——理由：matcher 写错或 IDE 改工具名会造成"静默不拦截"，安全判定不能依赖一个未经实测的字符串（P0 取证会记录实际工具名，脚本内做二次判定）。
5. **PreToolUse 的返回通道**：stdout JSON 走 `hookSpecificOutput.permissionDecision`（`allow` / `deny` / `ask`），`exit 2 = deny`。**本计划的 deny 一律"双表达"：`exit 2` 为主（不依赖 JSON 解析成功），stdout JSON 为辅（给用户可读理由）**；`ask` 不作为基线（两家语义与字段待实测，且会把阻断降级为人工提示）。
6. **个人 hook 的 fail-closed 语义未证实**：汇编未检索到 Trae 个人 hook 的 `failClosed` 等价字段，只有企业 HTTP hook 明确"非 2xx / 超时 / 连接失败即阻断"。因此本批**按 fail-open 设计**：脚本自己强判、任何拦截统一 `exit 2`；**禁止**把"hook 崩溃 / 超时即阻断"当安全边界，也禁止在文档里这样写。
7. **企业 HTTP hook 不适用本仓个人场景**：需要企业版 + 控制台统一下发 + 客户端版本门槛（汇编 §2.1），本批不配置 `http` 处理器，也不写任何"企业下发"假设。
8. **Trae 可导入 Claude Code hooks**（`~/.claude/settings.json` / 项目 `.claude/settings.json`）。本仓**不使用该通道**：同一套治理只允许一份注册（`.trae/hooks.json`），避免双份注册导致同一命令被拦截两次或行为分叉。
9. **`loop_limit` 只用在 Stop**：Stop hook 若返回阻断会被反复触发，本批的 `stop.py` 永不阻断（恒 `exit 0`），`loop_limit` 设 3 作为兜底。

### 3.1 Trae 执行前检查清单（逐项打勾后才算"启用完成"）

| # | 检查项 | 通过判据 | 失败处置 |
|---|---|---|---|
| 1 | 目录信任 | 打开 `/home/shudong/project/as-agent-loop` 时已选择信任；项目未被"受限模式"打开 | 重新打开并信任；不信任则 hook 不执行 |
| 2 | Hooks 开关 | Trae 设置 → Hooks → 启用 | 启用后重启 IDE（Qoder 明确不支持热加载，Trae 以实测为准，统一按重启处理） |
| 3 | 终端审批档位 | 命令运行模式不是"自动运行（跳过所有安全检查）"；建议"手动确认"或"沙箱运行 + 白名单" | 调回手动/沙箱；"自动运行"会同时绕过 hook 与审批，等于治理失效 |
| 4 | 运行时可用 | `python3 -V` 有输出；`command -v curl`（仅人工核文档用） | 记录环境并上报；脚本不得依赖除 python3 标准库外的组件 |
| 5 | 配置语法 | `python3 -m json.tool .trae/hooks.json > /dev/null` exit 0 | 修正 JSON；坏 JSON 的 hook 配置在 fail-open 语义下等于没有治理 |
| 6 | 冒烟触发 | 执行 `echo hook-probe` 后 `harness/hooks/logs/audit-$(date +%F).jsonl` 出现一行 PostToolUse | 无记录 → 回落检查 1/2/3，并在汇报中标注"hook 未生效" |
| 7 | 拦截冒烟 | 让 Write 工具写 `execution/FEAT-001/hook-probe.yaml`（与 §9.3 同路径） → 被 deny 且 stderr 出现规则号 | 未被拒 → 立即停止后续步骤，按 §9.3 排查后重试，不得带着"以为有治理"继续 |

## §4 Qoder 对照与双 IDE 兼容

### 4.1 Qoder 配置与协议事实（2026-11-27 抓取官方页核对）

- **三层 settings 合并执行**：用户 `~/.qoder/settings.json`（最低优先级，个人全局）、项目 `.qoder/settings.json`（提交入库、团队共享）、项目本地 `.qoder/settings.local.json`（**官方文档明确 gitignored**，个人开发覆盖）。本机 QoderCN 1.106.3 的用户级 `~/.qoder-cn/settings.json` 当前只有 `enabledPlugins`，**无 `hooks` 键**（即"支持但未配置"）。
- **12 个事件、`command` + `http` 两类处理器**（本批只用 `command`）：SessionStart（不可阻断）、UserPromptSubmit、PreToolUse、PermissionRequest、PostToolUse（不可阻断）、PostToolUseFailure（不可阻断）、SubagentStart（不可阻断）、SubagentStop（不可阻断）、Stop、SessionEnd（不可阻断）、PreCompact（不可阻断）、Notification（不可阻断）。
- **退出码**：`0` 成功并解析 stdout JSON；`2` 阻断（stderr 注入对话，仅对可阻断事件生效）；**其他非零 = 非阻塞错误，执行继续**。官方特别提示：**`exit 2` 的 stdout 也会被尝试当 JSON 解析**，不要假设 exit-2 的 stdout 是纯文本——这正好支持本计划"deny 双表达"的写法（stderr 给人、stdout 给机器，两边都合法）。Qoder 未检索到 `failClosed` 等价配置，企业级下发未证实。
- **配置格式**：`{"hooks":{"EventName":[{"matcher":"…","hooks":[{"type":"command","command":"…","timeout":10}]}]}}`；`timeout` 缺省 **30 秒**；支持条目级 `if`（如 `Bash(git *)`）、`async`、`asyncRewake`、`statusMessage`——本批只用 `type` / `command` / `timeout` 三个字段，其余不用。
- **matcher 规则**：省略或 `*` 全匹配；精确值；`|` 分隔；正则。**工具名双轨**：Qoder 同时接受原生名与 Claude Code 兼容名（`run_in_terminal` ↔ `Bash`、`create_file` ↔ `Write`、`search_replace` ↔ `Edit`、`edit_file` 无兼容名、`delete_file` 无兼容名），插件内部映射。
- **输入字段**：公共字段 `session_id` / `cwd` / `hook_event_name` / `transcript_path` **恒存在**；`tool_name` / `tool_input` / `tool_response`（PostToolUse，IDE 侧以字符串交付）按事件提供；`Stop` 事件带 `stop_hook_active` 与 `last_assistant_message`，**`stop_hook_active=true` 时必须 `exit 0` 防死循环**（官方原文要求）。**所有字段都当作可选解析**（官方提示即便声明了也可能不填充）。
- **环境变量**：`QODER_SESSION_ID`、`QODER_TOOL_NAME`、`QODER_CWD`、`QODER_TRANSCRIPT_PATH`、`QODER_TOOL_INPUT_FILE_PATH`；脚本以 stdin 为主、env 为兜底（env 拿不到时不影响判定）。
- **不支持热加载**：改 hook 配置后必须重启 IDE 才生效（官方明确）；验收时把"重启"写进步骤，不要用"改了没反应"当脚本 bug。

### 4.2 双 IDE 兼容策略（共享核心 + 薄适配）

1. **共享核心**：`harness/hooks/` 一份脚本；入口参数 `--ide {trae|qoder}` 只影响 `emit` 的输出模板与可选 env 兜底，判定逻辑（规则）完全共用——**规则只写一遍**，避免两份实现漂移。
2. **薄适配边界**：配置层各写各的事件名与 JSON 结构（Trae `{"version":1,...}` + `hooks` 数组；Qoder 无 `version` + `hooks` 对象）；脚本层统一出口：stdout 统一 `{"hookSpecificOutput":{...}}`、deny 统一 `exit 2`、stderr 统一一行人类可读理由。**只有当 P0 实测证明某 IDE 不认这个 JSON 时才在 `emit` 内分叉**，分叉必须有注释写明"实测依据 + 日期"。
3. **事件名大小写**：Trae 与 Qoder 均为 PascalCase（`SessionStart` 等），两家之间**不存在大小写差异**；汇编 §3.2 表里的小写事件名来自 Cursor，本仓不接 Cursor，适配层不做无意义的大小写映射。若某版本出现小写，脚本内做一次 `lower()` 归一化兜底即可（只用于日志与分支判断，不改配置）。
4. **Pilot 阶段只用最小公共字段**：`session_id` / `cwd` / `hook_event_name` / `tool_name` / `tool_input`。其余字段（`permission_mode`、`agent_id`、`tool_response`、`extra.*`）只记录不使用——用不到的字段一旦被依赖，就是下一次 IDE 升级的断点。
5. **降级语义**：hook 配置缺失、IDE 不支持、用户关闭开关、matcher 失效时，`sdlc-precheck`、制品纪律、gate、证据机制照旧生效；**hooks 是增强层，不是唯一门禁**（这条要写进 `harness/hooks/README.md` 与 RUNBOOK §9 新行）。
6. **仓库侧只提交项目级配置**：`.trae/hooks.json` 与 `.qoder/settings.json` 入库；`.qoder/settings.local.json` 与任何机器绝对路径不入库（见 §6.4）。

## §5 共享 hook 核心设计

### 5.0 共同契约（所有 hook 都遵守，先定这些再写规则）

| 项 | 约定 |
|---|---|
| 目录 | `harness/hooks/{pre_tool_use.py,post_tool_use.py,session_start.py,stop.py}` + `harness/hooks/lib/{hookio.py,rules.py}` + `harness/hooks/selftest.sh` + `harness/hooks/README.md`；日志在 `harness/hooks/logs/`（gitignored） |
| 运行时 | `python3` + **标准库 only**（`json`/`os`/`re`/`sys`/`shlex`/`subprocess`/`fcntl`/`datetime`/`pathlib`）；不用 `uv run`（冷启动会吃掉时限）；单次执行目标 ≤ 100 ms |
| 仓根解析 | 一律从 `os.path.realpath(__file__)` 向上回溯到含 `harness/` 与 `pyproject.toml` 的目录；**不依赖 cwd、不依赖 `workspace_roots`**（Cursor 3.6.31 已实证不提供，汇编 §1.6）；`cwd` 只用于解析相对路径 |
| 输入解析 | `json.load(sys.stdin)`；字段按候选键容错读取（`tool_name`/`toolName`/`tool`；`tool_input`/`toolInput`；`command`/`cmd`/`commandLine`；`file_path`/`path`/`filePath`/`target_file`）；缺字段不崩溃；解析失败 → 记 `error` 决策并 `exit 0` |
| 输出 | allow → **空 stdout + exit 0**；deny → stderr 一行 `BLOCKED by as-agent-loop hook <RULE-ID>: <理由>；替代做法：<…>` + stdout `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"<同理由>"}}` + **exit 2**；非阻断事件（SessionStart/PostToolUse/Stop）恒 exit 0 |
| 失败策略 | **fail-open**：任何未捕获异常 → stderr 警告 + 审计 `decision=error` + `exit 0`；**不提供 `--strict` 之外的崩溃即阻断**，也**不提供 `AS_HOOK_DISABLE` 开关**（避免把临时绕过做成快捷键）；临停只能改配置并 commit 记录（§9.4） |
| 审计 | 每条决策都写一行 JSONL（含 deny 与 error）；PreToolUse 的 deny 由 PreToolUse 自己记（PostToolUse 不会触发）；写入用 `fcntl.flock` 单行 append |
| 去敏 | 摘要 ≤ 200 字符；正则脱敏 `(?i)(token|password|passwd|secret|authorization|cookie|api[_-]?key|private[_-]?key)\s*[=:]\s*\S+` → `\1=<redacted>`；不记录文件内容、不记录完整命令输出、不记录 transcript |
| 超时 | 配置层 `timeout`: PreToolUse 5s、PostToolUse 10s、SessionStart 10s、Stop 5s；脚本内部对 `git status` 等子进程设 3s 超时 |
| 规则号 | `R-BASH-00x`（命令类）、`R-WRITE-00x`（写入类）；stderr 与审计的 `rule` 字段都用同一套编号，便于统计误伤 |

### 5.1 a. guard-dangerous-bash

| 项 | 内容 |
|---|---|
| 目的 | 在 shell 执行前拦 `hard_constraints` 块 D 与 `AGENT.md` §11 的红线：递归强删、push、hard reset、强 clean、跳过 hook |
| 触发事件 | PreToolUse |
| matcher（配置层） | `".*"`（粗粒度，抗工具名漂移）；脚本内只处理工具名 ∈ {`Bash`,`run_in_terminal`,`Shell`,`run_command`}，其余直接 exit 0 |
| 输入判据 | `tool_input.command`（候选键见 5.0）；命令按 `;` `&&` `\|\|` `\|` 换行切段，逐段判定；`shlex.split` 失败时退化为空白分词（保守：宁可漏判不误判，漏判由 gate/precheck 兜） |
| deny 条件 | **R-BASH-001 rm 递归强删**：段首（允许 `sudo`/`command`/`env` 前缀）为 `rm` 且 (合并短选项同时含 `r`/`R` 与 `f`) 且操作数 ∈ {空、`/`、`~`、`$HOME`、`.`、`..`、仓根、仓内非 `tmp/`非 `output/` 的路径、含 `..` 的路径}。**R-BASH-002 push**：任意 `git push`（本仓明令不 push）。**R-BASH-002b**：`git remote add`（不得新增 remote）。**R-BASH-003**：`git reset --hard`。**R-BASH-004**：`git clean` 带 `-f`/`--force`（`-n` dry-run 放行）。**R-BASH-005**：命令出现 `--no-verify`，或 `git commit` 段内出现独立 `-n`。**R-BASH-006（默认关闭，候选）**：`git add -A` / `git add .` / `git commit -a`（块 D 的 explicit-path 纪律，误伤面待 §12 裁决） |
| 输出/exit | deny → 5.0 规定的双表达 + exit 2；allow → 空 stdout + exit 0 |
| 误伤白名单（必须放行） | `git restore --source=<rev> -- <path>`（任务显式要求保留的合法用法）、`git checkout <branch>` / `git switch <branch>`、`rm -rf tmp/…`、`rm -rf output/…`、`rm -f <file>`（无 `r`）、`git clean -n`、脚本内部的 `rm -rf`（不是 Bash 工具命令，hook 看不到）、`git log --grep=…`（含 `-f` 字样但不是 rm） |
| 自测用例（selftest 必含） | ① `rm -rf /` deny；② `rm -rf src/` deny；③ `rm -rf tmp/selftest.123` allow；④ `rm -rf output/x` allow；⑤ `rm -f a.txt` allow；⑥ `git push origin main` deny；⑦ `git push --force` deny；⑧ `git remote add up …` deny；⑨ `git reset --hard HEAD~1` deny；⑩ `git clean -fdx` deny；⑪ `git clean -n` allow；⑫ `git commit --no-verify -m x` deny；⑬ `git commit -n -m x` deny；⑭ `git restore --source=HEAD~1 -- docs/a.md` allow；⑮ `echo hi && rm -rf src` deny（复合命令不漏判） |

### 5.2 b. guard-artifact-write

| 项 | 内容 |
|---|---|
| 目的 | 把"`execution/` 制品只能经 mutating CLI 写入"（块 A）从纪律升级为运行时拦截。CLI 经 Bash 进程写盘、不经过 Write/Edit 工具，因此**正常 loop 完全不受影响** |
| 触发事件 | PreToolUse |
| matcher（配置层） | `".*"`；脚本内只处理工具名 ∈ {`Write`,`create_file`,`Edit`,`search_replace`,`edit_file`,`MultiEdit`} |
| 输入判据 | 路径取 `tool_input.file_path` / `path` / `filePath` / `target_file`；相对路径按 stdin 的 `cwd` 解析（缺失则用仓根）；`Edit` 类工具与 `Write` 同等对待 |
| deny 条件 | **R-WRITE-001**：规范化后路径落在 `<repo>/execution/` 下且扩展名 ∈ {`.yaml`,`.yml`} → deny（含 `round*/` 快照内的 YAML）。**R-WRITE-002**：路径落在 `<repo>/.git/` 下（任意扩展名）→ deny |
| 输出/exit | 同 5.0；deny 消息给出替代：`append_task.py` / `update_status.py` / `update_requirement.py` / `archive_round.py` |
| 误伤白名单（必须放行） | `execution/**/*.md`（`solution.md`、`retro.md`、`self_critic.md` 是正常文档写入，Step 1 与归档后追加都靠它）、`docs/**`、`src/**`、`tests/**`、`harness/**`（除 `.git/`）、仓外路径、`execution/**/*.lock`（由 CLI 建，不经 Write） |
| 自测用例 | ① 写 `execution/FEAT-001/dev_plan/adr/x/task_T01.yaml` deny；② 写 `execution/FEAT-001/round001/dev_plan/…/category.yaml` deny；③ 写 `execution/FEAT-001/solution.md` allow；④ 写 `execution/FEAT-001/round001/retro.md` allow；⑤ 写 `docs/handoff/a.md` allow；⑥ 写 `src/platform/src/as_platform/x.py` allow；⑦ 写 `.git/config` deny；⑧ 写 `/home/shudong/other/x.yaml` allow；⑨ 相对路径 `./execution/FEAT-001/dev_self_review/a/task_T01.yaml` + cwd=仓根 → deny（相对路径解析正确性） |

### 5.3 c. audit-log

| 项 | 内容 |
|---|---|
| 目的 | 补 ntas 从未有的运行时事件流：让"谁在什么时候想执行什么、被放行还是被拦"可回放，供 retro 的摩擦点统计与误伤分析 |
| 触发事件 | PostToolUse；**deny 决策由 PreToolUse 自己写**（被拦的动作不会触发 PostToolUse） |
| matcher（配置层） | `".*"`；脚本内只记录"有副作用或需追责"的工具：`Bash`/`run_in_terminal`/`Shell`、`Write`/`create_file`、`Edit`/`search_replace`/`edit_file`、`delete_file`；`Read`/`Glob`/`Grep`/`TodoWrite` 等只读工具跳过（降噪） |
| 输入判据 | `session_id`、`tool_name`、`tool_input`、`cwd`；`tool_response` 只取"是否有 error 标记"的布尔，不落内容 |
| deny 条件 | **无**（永不阻断） |
| 输出/exit | 空 stdout + exit 0；追加一行到 `harness/hooks/logs/audit-YYYY-MM-DD.jsonl` |
| 行格式 | `{"ts":"<ISO8601Z>","ide":"trae\|qoder","event":"PostToolUse","session":"<session_id>","tool":"<tool_name>","arg_digest":"<去敏摘要200字>","decision":"allow","rule":"","cwd":"<cwd>"}`；PreToolUse 的 deny 行多 `"rule":"R-…"`、`"decision":"deny"` |
| 轮转/容量 | 每次 SessionStart 触发清理：删除 `audit-*.jsonl` 中 mtime 早于 30 天的文件；若总量 > 50 MB，从最旧开始删到 ≤ 50 MB；**只删 `harness/hooks/logs/` 内匹配 `audit-*.jsonl` 的文件**，不碰 `raw-*.json`（P0 取证物，人工清） |
| 误伤白名单 | 日志目录不存在时自动 `mkdir -p`；磁盘满/权限失败 → 静默放弃（宁可无审计，不可阻断 loop），但 stderr 提示一次 |
| 自测用例 | ① 喂一条 PostToolUse(Bash) → 文件新增 1 行且 8 个字段齐全；② `command` 含 `token=abc123` → 行内出现 `<redacted>` 且不含 `abc123`；③ 喂 PostToolUse(Read) → 不新增行；④ 造两个 31 天前的 `audit-*.jsonl` + 一个当天文件 → 跑 SessionStart 后旧文件被删、当天保留；⑤ 喂非法 JSON → exit 0 且不新增行（fail-open） |

### 5.4 d. session-meta

| 项 | 内容 |
|---|---|
| 目的 | 记录会话起点（时间 / IDE / 是否需要 `ide_model: unpinned` 提示），供 `round_meta.yaml` 与 retro 的"模型不可比"注记做旁证；**不写任何制品、不改 `round_meta` 契约** |
| 触发事件 | SessionStart（matcher 无，事件本身不匹配工具） |
| 输入判据 | `session_id`、`cwd`、`hook_event_name`；缺字段用 env 兜底（Qoder：`QODER_SESSION_ID`/`QODER_CWD`） |
| deny 条件 | **无**（永不阻断） |
| 输出/exit | 空 stdout（缺省）+ exit 0；追加审计行 `{"event":"SessionStart","ide":…,"session":…,"unpinned_notice":true,…}`；**可选** 注入上下文（`additionalContext` 一句话："本仓不做 model pinning，round_meta 记 ide_model: unpinned"），仅在 `AS_HOOK_SESSION_NOTICE=1` 时输出，缺省关闭（避免每会话刷屏） |
| 附带职责 | 执行 5.3 的日志轮转（因为 Trae 无 SessionEnd，清理只能放在起点） |
| 误伤白名单 | 非 git 目录（脚本被误放到别处）→ 记日志后 exit 0，不报错 |
| 自测用例 | ① 喂 SessionStart(trae) → 日志 1 行且 `unpinned_notice=true`；② `AS_HOOK_SESSION_NOTICE=1` → stdout 出现 `additionalContext`；③ 缺省 → stdout 为空；④ 喂 SessionStart(qoder) → `ide=qoder` 且 session 来自 stdin 而非 env（优先级正确性） |

### 5.5 e. stop-reminder

| 项 | 内容 |
|---|---|
| 目的 | 收尾提醒：未提交变更 / 未归档 round / 待回写清单仍未处理——**只打印，不阻断**，避免每轮结束都被"卡一下"的噪音 |
| 触发事件 | Stop |
| 输入判据 | `stop_hook_active`（**true 立即 exit 0**，官方要求，防无限回调）、`cwd`、`session_id` |
| deny 条件 | **无**（恒 exit 0，永不阻断；`loop_limit: 3` 仅作兜底） |
| 输出/exit | stderr 最多 3 行 + exit 0：① `git status --porcelain` 非空 → `[stop-reminder] working tree has uncommitted changes (N files) — commit or report before handing back`；② `<repo>/execution/<fid>/dev_plan/` 存在且 `<repo>/execution/<fid>/round*/` 无新增 → `[stop-reminder] dev_plan present but no new round snapshot — archive_round not run yet?`；③ 恒定一行 `[stop-reminder] status words / VERSION / acceptance matrix write-back stay with the maintainer (block B)` |
| 误伤白名单 | 非 git 目录 / `git` 不可用 → 静默 exit 0；`stop_hook_active=true` → 静默 exit 0；仓库大到 `git status` 超时（3s）→ 跳过 ① 只打 ③ |
| 自测用例 | ① 干净树 → 只有 ③ 且 exit 0；② 造未跟踪文件 → 出现 "uncommitted"；③ `stop_hook_active=true` → 无输出、exit 0；④ dev_plan 有、round 无 → 出现 "archive_round"；⑤ 非 git 临时目录 → 无输出、exit 0 |

## §6 配置与安装

### 6.1 项目级 `.trae/hooks.json`（新增，入库）

```json
{
  "version": 1,
  "hooks": {
    "SessionStart": [
      {"hooks": [{"type": "command", "command": "python3 harness/hooks/session_start.py --ide trae", "timeout": 10}]}
    ],
    "PreToolUse": [
      {"matcher": ".*", "hooks": [{"type": "command", "command": "python3 harness/hooks/pre_tool_use.py --ide trae", "timeout": 5}]}
    ],
    "PostToolUse": [
      {"matcher": ".*", "hooks": [{"type": "command", "command": "python3 harness/hooks/post_tool_use.py --ide trae", "timeout": 10}]}
    ],
    "Stop": [
      {"matcher": ".*", "loop_limit": 3, "hooks": [{"type": "command", "command": "python3 harness/hooks/stop.py --ide trae", "timeout": 5}]}
    ]
  }
}
```

**字段依据与不确定处**：`version` / `hooks` / 事件数组 / `matcher` / `loop_limit` / `hooks[]{type,command,timeout}` 取自汇编 §2.1 与 §3.2 的 Trae 结构；**执行时先查官方文档确认** `version` 是否为必填、`matcher` 是否接受 `.*`、`command` 是否支持相对路径（三条任一不符，按实测调整并回写 `harness/hooks/README.md`）。

**注意**：配置层**不传 `--rule`**（脚本缺省 `all`，按工具名分派）；§2.2 表里的 `--rule bash|write` 只供 `selftest.sh` 单测隔离使用。

### 6.2 项目级 `.qoder/settings.json`（新增，入库）

```json
{
  "hooks": {
    "SessionStart": [
      {"hooks": [{"type": "command", "command": "python3 harness/hooks/session_start.py --ide qoder", "timeout": 10}]}
    ],
    "PreToolUse": [
      {"matcher": ".*", "hooks": [{"type": "command", "command": "python3 harness/hooks/pre_tool_use.py --ide qoder", "timeout": 5}]}
    ],
    "PostToolUse": [
      {"matcher": ".*", "hooks": [{"type": "command", "command": "python3 harness/hooks/post_tool_use.py --ide qoder", "timeout": 10}]}
    ],
    "Stop": [
      {"hooks": [{"type": "command", "command": "python3 harness/hooks/stop.py --ide qoder", "timeout": 5}]}
    ]
  }
}
```

**依据**：Qoder IDE 官方页（2026-11-27 抓取）——`{"hooks":{"EventName":[{"matcher","hooks":[{"type","command","timeout"}]}]}}`、`timeout` 缺省 30、matcher 省略或 `*` 全匹配；**无 `version` 字段**、**Stop 事件无 matcher**（该事件不匹配工具）。

**合并风险**：Qoder 三层 settings 合并执行；若本机 `~/.qoder-cn/settings.json` 或 `.qoder/settings.local.json` 也注册同名事件，会叠加执行（不会覆盖）。本仓只在项目层注册一份；个人层若已有 hook，验收时必须先列出并说明叠加影响。

### 6.3 命令路径与 cwd 的处置（最容易静默失效的一点）

- 脚本自身用 `__file__` 解析仓根，**不依赖 cwd**；但配置里的 `python3 harness/hooks/...` 是相对路径，若 IDE 以非仓根为 cwd 执行 hook，会因找不到文件而 fail-open 静默放行。
- **P0 取证必须验证 cwd**：在 `session_start.py` 里把 `os.getcwd()` 落审计；若 cwd ≠ 仓根，按以下顺序处置：① 查官方是否提供项目根变量（如 `$CLAUDE_PROJECT_DIR`，Trae 因兼容 Claude Code hooks 可能存在，**未证实，执行时查文档**）；② 用绝对路径写进**不入库**的个人层——Qoder 写 `.qoder/settings.local.json`（官方 gitignored）；Trae 无个人项目层，只能把绝对路径写进 `.trae/hooks.json` 并在 `harness/hooks/README.md` 登记"本仓该文件含机器绝对路径，换机需改"，同时把它列入 §12 待裁决。
- 任何情况下**不得**用 `sh -c "cd … && …"` 之类包装来掩盖 cwd 问题——包装会让 matcher 与真实命令脱节。

### 6.4 `.gitignore` 新增条目（2 条，附 WHY 注释）

```gitignore
# WHY (2026-11-27, H1 hook pack): hook runtime audit logs are machine-local and
# regenerable; they carry command digests, not artifacts — never commit them.
harness/hooks/logs/

# WHY (2026-11-27, H1 hook pack): Qoder documents .qoder/settings.local.json as
# a gitignored personal override (machine-specific paths / temporary disabling).
# .qoder/settings.json stays TRACKED (team-shared registration); the rest of
# .qoder/ (repowiki knowledge) is already tracked and must NOT be ignored.
.qoder/settings.local.json
```

**明确不新增的 ignore**：`.trae/`（`hooks.json` 是本批交付物）、`.qoder/`（68 个 repowiki 文件已 tracked）、`*.jsonl`（过于宽泛，会把将来可能入库的审计样本一并忽略）。`*.log` 已在规则内，与本次无关。

### 6.5 用户级安装说明（可选，不作为交付物）

- **Qoder**：不需要用户级配置；`~/.qoder-cn/settings.json` 保持不动（当前只有 `enabledPlugins`）。若维护者希望"所有项目都拦截"，才在用户级加同一份 `hooks`，并接受"跨项目行为不一致由本仓配置决定"的复杂度——缺省不做。
- **Trae**：不需要 `~/.trae-cn/hooks.json`；全局 hook 会影响其他仓，且多项目工作区默认取"第一个项目"的 `.trae/hooks.json`，双重来源会让排障变难——缺省不建。
- **机器私有覆盖**：Qoder 用 `.qoder/settings.local.json`（gitignored）；Trae 无等价层（未证实），需要时按 §6.3 处置并登记。

### 6.6 变更清单（新增 10 / 修改 6）

| # | 文件 | 类型 | 内容 |
|---|---|---|---|
| 1 | `harness/hooks/README.md` | 新增 | 架构、协议实测结论（P0）、启用/排障、临时禁用登记、降级语义、扩展点 |
| 2 | `harness/hooks/lib/hookio.py` | 新增 | stdin 容错解析、仓根解析、emit、审计行、去敏、轮转 |
| 3 | `harness/hooks/lib/rules.py` | 新增 | `check_bash(command) -> (rule_id|None, reason)`、`check_write(path) -> (rule_id|None, reason)` 纯函数（可被 selftest 直接 import） |
| 4 | `harness/hooks/pre_tool_use.py` | 新增 | 入口：按工具名分派 bash/write 规则，deny → exit 2 |
| 5 | `harness/hooks/post_tool_use.py` | 新增 | 入口：审计 append |
| 6 | `harness/hooks/session_start.py` | 新增 | 入口：会话元信息 + 轮转 |
| 7 | `harness/hooks/stop.py` | 新增 | 入口：非阻断提醒 |
| 8 | `harness/hooks/selftest.sh` | 新增 | 正反例矩阵，feed stdin 断言 exit/输出 |
| 9 | `.trae/hooks.json` | 新增 | Trae 项目级注册（§6.1） |
| 10 | `.qoder/settings.json` | 新增 | Qoder 项目级注册（§6.2） |
| 11 | `.gitignore` | 修改 | +2 条（§6.4） |
| 12 | `harness/common/reference/hard_constraints.md` | 修改 | 块 D 增 hook 层条款（§7.4） |
| 13 | `harness/RUNBOOK.md` | 修改 | §9 L2 改写 + 新增 L5 + §10 第四套自测 |
| 14 | `harness/EXECUTION-MODEL.md` | 修改 | §4 配套注意 + §5 差异表述 |
| 15 | `harness/README.md` | 修改 | 文档地图增 `hooks/` 行 |
| 16 | `docs/handoff/2026-11-24-as-agent-loop-next-batches.md` | 修改 | 末尾追加一行指针（append-only） |

## §7 自测与验收（本仓内可全部机器判定）

### 7.1 第一套：hook 自测 `harness/hooks/selftest.sh`（新增，第四套）

- **做法**：纯 shell；在 `<repo>/tmp/hooks-selftest.$$/` 下造一次性沙箱（含假 `execution/FEAT-XXX/` 与干净 git 仓），用 `printf '%s' '<json>' | python3 harness/hooks/pre_tool_use.py --ide trae` 喂标准输入，断言 exit code 与 stdout/stderr 关键字；`trap 'rm -rf' EXIT` 清理；不碰真实 `execution/` 与真实日志（用 `AS_HOOK_LOG_DIR` 指向沙箱）。
- **覆盖**：§5.1 的 15 条命令用例 + §5.2 的 9 条写入用例 + §5.3 的 5 条审计用例 + §5.4 的 4 条 session 用例 + §5.5 的 5 条 stop 用例 + 配置健全性 5 条（两 JSON 可解析、事件名 ∈ 支持集合、每个 `command` 指向的文件存在、脚本可被执行、`--ide` 取值合法），合计 **≥ 43 检查**；其中至少 10 条必须 **两个 `--ide` 各跑一遍**（trae / qoder）。
- **命令与预期**：`bash harness/hooks/selftest.sh` → 末行 `hooks selftest: N checks passed, 0 failed`，exit 0；任一失败 → exit 1 并打印用例号与期望/实际。
- **接入方式**：在 `harness/RUNBOOK.md` §10 增第 4 条命令（与既有三套并列），**不并入** `harness/common/script/selftest.sh`（那套是制品 CLI 全链，混入会污染其 85 检查的语义），**不进 `make gate`**（harness 不在扫描面；gate 四步定义不可改）。

### 7.2 第二至四套：既有三套自测必须全绿（改动 harness 后必跑）

```bash
bash harness/common/script/selftest.sh                          # CLI 全链：85 检查
bash harness/skills/critic/scripts/selftest_archive_round.sh    # archive_round：34 检查
uv run --with pyyaml python harness/skills/dev-loop/scripts/hard_rule_dryrun.py  # HARD-RULE：48 检查
```

**预期**：三条命令 exit 0，检查数分别为 85 / 34 / 48（与本计划落盘时一致）；本批不改任何 CLI 与 step 文件，**任何一条变红都说明误改了不在交付清单里的文件**，必须回退而不是改断言。

### 7.3 gate 与 tally（动态口径，F7/F9/F13）

- `make gate` 基线 = **1432 passed / 1 skipped / 0 failed**（本计划落盘时实测）；本批新增的是 `harness/**` 与非扫描面文档，**定义上不改变 gate 计数**——执行完 `make gate` 仍应是 1432/1。
- **唯一允许的漂移**：§1.3 的 P5 若落验收证据文件 `docs/acceptance/artifacts/hook-pack/2026-11-27/PASS-hook-trae-2026-11-27.txt`，`tests/test_evidence_discipline.py` 按"每证据文件参数化 2 例"使 tally +2 → **预期 1434 passed / 1 skipped**。这是 F7/F13 的已知自指效应：**必须在证据文件正文里先写预测（1434）→ 跑 gate → 把实测追加进正文并解释漂移机理**，不得把 1434 当"回归"、也不得为了保持 1432 而不落证据。
- `make gate-strict`（gate + ADR 注解扫描）应同样干净；本批不新增 ADR，若 strict 报错说明误动了 `src/`。
- 记录格式：证据文件内写"命令 + exit code + 完整相关 stdout + 环境具名（`tools/env-probe.sh --markdown`）+ 三元组（结论, 证据文件, 日期）"，文件名必须匹配 `^(PASS|FAILCLOSED|FAIL)-[a-z0-9-]+(-sample)?-\d{4}-\d{2}-\d{2}\.txt$`。

### 7.4 文档一致性更新（五处，逐处给判据）

| 文件 | 改哪里 | 改成什么（要点） | 验证方式 |
|---|---|---|---|
| `harness/common/reference/hard_constraints.md` | 块 D 末尾追加一条（日期标注 2026-11-27） | **Hook layer（binding）**：hook 是执行层强化，不是新纪律来源；不得通过编辑/删除 `.trae/hooks.json`、`.qoder/settings.json` 或脚本规避拦截；临时禁用必须 commit 记录 WHY + 时间盒 + 恢复计划；hook 改动必须过 `bash harness/hooks/selftest.sh`；hook 永不替代 CLI 唯一写入通道、gate、证据机制 | 读文件确认新条目存在且含 "selftest" 与 "time-box" 字样 |
| `harness/RUNBOOK.md` | §9 L2 行 | 原文保留并标注"（2026-11-27 起部分解除）"，新增说明：**IDE hook 层**已解除——Trae/Qoder 项目级 PreToolUse 拦截危险命令与 `execution/**/*.yaml` 直写、PostToolUse 审计；**git pre-commit hook 仍未安装**（L2 原文所指），gate 四步与 `--no-verify` 条款不变；同时注明"hooks 可被关闭/漏配，属增强层" | 读 §9 确认 L2 同时出现"已部分解除"与"pre-commit 仍未安装"两句 |
| 同上 | §9 新增 L5 行 | **L5 双 IDE hook 层残余风险**：个人 hook 无 fail-closed、项目配置需信任+开关、工具名/matcher 可能漂移、Trae 无 subagent/SessionEnd 事件 → 对策：脚本内强判 + exit 2、selftest、gate/precheck 兜底、每次 IDE 升级复跑 selftest | 读 §9 确认 L5 存在 |
| 同上 | §10 | 追加第 4 条 `bash harness/hooks/selftest.sh` + 预期 `N checks passed, 0 failed` | 读 §10 确认 4 条命令齐 |
| `harness/EXECUTION-MODEL.md` | §4 末尾"配套注意三点"→"四点" | 增一条：hook 层已部分恢复（2026-11-27，Trae/Qoder 双支持，仅 PreToolUse/PostToolUse/SessionStart/Stop 四个事件；无 subagent 事件，L1 不变） | 读 §4 确认"四点"与四条目 |
| 同上 | §5 "与 ntas-ml 的差异"最后一句 | "无 hooks 治理（precheck + prompt 内嵌约束替代）" → 标注 2026-11-27 起"IDE hook 层已部分恢复（Trae/Qoder 项目级；git pre-commit 仍未装）"，保留原句作历史 | 读 §5 确认新旧两句并存 |
| `harness/README.md` | §四 文档地图表 | 新增一行 `hooks/`：IDE hook 适配层（Trae/Qoder 项目级注册、PreToolUse 拦截、审计日志、自测） | 读 §四确认行存在 |
| `docs/handoff/2026-11-24-as-agent-loop-next-batches.md` | 文末（§4 之后）追加一行 | `> 2026-11-27 追加：hooks/model-pinning 局限的具体化计划见 [2026-11-27-next-batch-hook-pack-plan.md](2026-11-27-next-batch-hook-pack-plan.md)；本清单其余条目不变。` | 读文末确认追加行，且上文未被改写 |

**格式校验**：以上文档均按本仓"一段一物理行"惯例；新增/改动用 `uv run --with pyyaml python harness/common/script/cli/unwrap_md.py --check <file>` 核验（exit 0 = 无变更，即已是单行段落）。

## §8 FEAT-002 回归重放（验收主体，可裁剪）

### 8.1 目的与硬前置

**目的**：在本仓 main 谱系上再走一遍 FEAT-002 的真实代码全链，用"hook 层开启后 loop 是否照常收敛"作为 H1 的端到端验收，并产出与 Pilot B 的可比数据（步数 / 回环 / finding / gate / 摩擦点）。**§7 的单元级自测只证明规则按设计工作，不证明它不打断 loop**——本节就是让误伤、静默失效、输出 schema 不符暴露出来的地方。

**硬前置 M1（维护者动作，agent 不得代行）**：`docs/requirements/features.md` 增 FEAT-002 行。依据是本计划落盘时实测：`precheck.py --feature-id FEAT-002 --json` → verdict `BLOCKED`，`feature_registered` FAIL，detail 原文 "FEAT-002 not registered in docs/requirements/features.md — register the FEAT entry or pass an explicit --req reference"；追加 `--req REQ-S-1` 仍 FAIL（"FEAT-002 (nor is --req REQ-S-1) not registered …"），因为该检查只认 `features.md` 内的登记行。**因此**：① 不得自行登记（块 B：状态词 / 验收矩阵 / features.md 回写留维护者）；② 不得改 `precheck.py` 让它放行；③ M1 未完成时 P6 整段跳过，H1 验收按 §7 收口，并在汇报里写明"重放待 M1"。需求文本本身不缺：`REQ-S-1` 在 `docs/requirements/prd.md` 出现 3 次（本计划落盘时实测），main 可直接引用，无需从 pilot 分支取。

**前置 M2（round 编号）**：main 上 `execution/` 只有 FEAT-001，`execution/FEAT-002/` 不存在（precheck 报 `absent — clean start`），若用 `--round 1` 会与 pilot 分支已冻结的 `round001` 撞号——Pilot B 的 `round001` 目前只存在于 `feat/feat-002-whitelist-and`（`git ls-tree -r --name-only` 可见），而该分支的合并裁决仍是 next-batches 序 2 的待办。故**本轮固定 `--round 2`**，把 round001 留给 pilot 分支。`archive_round.py` 模块 docstring 明确：`--round N` 为"显式正整数，零填充 ≥3 位，目标已存在则 exit 3"，**没有连号校验**；执行时仍以 `uv run --with pyyaml python harness/common/script/cli/archive_round.py -h` 的 EXIT CODES 段复核一次（不确定处不臆造）。

**前置 M3（分支与基线）**：`git checkout -b feat/feat-002-replay-2026-11-27`（自 main）；`git rev-parse HEAD` 记作 `loop_base_ref` 写进 Step 0 记录。分支**不合入 main**（P6 提交边界）。

**前置 M4（hook 已启用且已被验证）**：§3.1 七项检查全过 + §9.3 三步冒烟全过，才允许开跑 Step 0。否则先修 hook 再重放——**否则测到的是"没有 hook 的 loop"，验收无效**。

### 8.2 全流程（Step 0 → 归档 → critic → retro；命令单源 = `harness/CLI-REPLAY.md`）

**总原则**：逐步手册照 `harness/CLI-REPLAY.md` §1 执行（每步固定四栏：目的 / 扮演角色与产出 / 精确命令 / 产物路径与验证）；本计划只固定**本轮参数值**与**与 Pilot B 不同之处**，不复述那 400 行命令。**不得跳过任何一步的"验证方式"栏**——那栏才是该步的验收。

| 序 | 步骤 | 本轮参数与差异 | 完成判据 |
|---|---|---|---|
| 1 | Step 0 Setup | `precheck.py --feature-id FEAT-002 --json`（不加 `--req`）；`git rev-parse HEAD` 记基线；`git log --oneline -i --grep 'FEAT-002'` 与 `grep -rilE 'FEAT-002' src/ testbed/ tests/ docs/` 做已实现痕迹预检——**main 上应无实现痕迹**（pilot 分支未合并），命中即停下确认 | verdict `READY`（或 `READY-WITH-WARNINGS` 且逐条记录 WARN）；`execution/FEAT-002/ absent — clean start` |
| 2 | Step 1 Solution | **跳过**（D4-02 方向已裁决，同 Pilot B） | 在 Step 0 记录里写明跳过理由与依据 |
| 3 | Step 2 Plan | `append_task.py --type dev-plan --feature-id FEAT-002 --category <name> --category-description '…'`；`check_plan_quality.py all --type dev-plan --feature-id FEAT-002`；`compute_parallel_batches.py --type dev-plan --feature-id FEAT-002 --status pending --max-parallel 1`（**单写者 = 1**；`CLI-REPLAY.md` 的示例值是 2，本批按单写者纪律固定为 1） | 任务树落盘；lint exit 0；batches 无环；explicit-path commit |
| 4 | Step 3 Plan-Review | 多轮直至 `max_finding_severity` ∈ {`none`} 或 `minor/0` 人裁量；finding 经 `append_task.py --type dev-self-review`；critical 任务 `blocked` 后按四前提解禁 | 机器行落盘；critical/major 必再轮 |
| 5 | Step 4 Implement | `compute_parallel_batches.py --status pending --max-parallel 1`；逐任务改代码 + UT + 该任务 DoD；`update_status.py --type dev-plan` 流转 | 每任务 `status=done ⇔ done=true`；任务级 commit |
| 6 | Step 5/6 Task-Review ↔ Fix | 同 Pilot B 回环；fix 后必跑 `make gate` | 收敛 `none/0` → `declare-done` |
| 7 | build-verify | 证据文件落 `docs/acceptance/artifacts/feat-002-replay/2026-11-27/`，文件名必须匹配 `^(PASS\|FAILCLOSED\|FAIL)-[a-z0-9-]+(-sample)?-\d{4}-\d{2}-\d{2}\.txt$` | 每条结论有证据三元组；诚实 FAIL 允许 |
| 8 | Step 7 Summary | `git status --porcelain` 必须空；`git log --oneline <loop_base_ref>..HEAD` 核 commit 链；`count_diff_lines.py --repo . --target-branch <loop_base_ref> --json` | summary 落 `output/`（gitignored）；待回写清单不进制品 |
| 9 | 归档 | `archive_round.py --feature-id FEAT-002 --req-version docs/requirements/prd.md --round 2`（**省略 `--model`** → 如实记 `unpinned`） | `execution/FEAT-002/round002/round_meta.yaml`；`file_counts` 非伪造 |
| 10 | critic | 独立会话优先；同会话降级须按 F12 在 `self_critic.md` Header 与 review §5 登记独立性缺口；gap 走 `append_task` → fix → `update_status` → 复核轮回环 | `self_critic.md` 含 `max_gap_severity` 机器行；gap 无悬空 |
| 11 | retro | `execution/FEAT-002/round002/retro.md`（快照后追加，commit 与快照分离） | §1 模式 / §2 回环统计 / §3 摩擦点 / §4 成本 / §5 对比 五节齐 |

**归档前的三个陷阱（Pilot B 已踩过，照抄即可避开）**：① `archive_round` 要求 `dev_plan/` 与 `dev_self_review/` **双树齐备**，缺一 exit 2——裁剪模式最容易只剩前者；② 锁 sidecar `*.lock` 已 gitignore，**永不 add**（F2）；③ 目标 round 已存在 exit 3 且无 `--force`——本轮固定 `--round 2`，重跑前先 `ls execution/FEAT-002/`。

### 8.3 对照表（与 Pilot B 逐格对账）

**填表纪律**：左列是 Pilot B 的**已知真值**（来源：`git show feat/feat-002-whitelist-and:execution/FEAT-002/round001/round_meta.yaml` 与同路径 `retro.md`），右列本轮**只填实测**，拿不到的写 `n/a` 并说明原因，**不得用"差不多"代替数字**。

| 维度 | Pilot B 真值（2026-11-24，`feat/feat-002-whitelist-and`） | 本轮实测（执行时填） | 口径 |
|---|---|---|---|
| 分支 / 基线 | 自 `main@93aa5ec` 起；`round_meta.harness_commit = 6a84766` | `feat/feat-002-replay-2026-11-27`；`loop_base_ref` = 起点 SHA | `round_meta.yaml` |
| 步骤覆盖 | 全 8 步 + 标准 exit 标签 `step-6-then-step-5-clean` + critic | | retro §2 |
| Plan-Review | 2 轮 / 4 findings（1 critical + 1 major + 2 minor），T03 `blocked` → 四前提解禁 | | 机器行 + retro §2 |
| Task-Review / Fix | 2 轮 + Fix 1 轮 / 2 minor | | 同上 |
| critic | 1 gap（G-P1-1，major/P1：证据三元组缺失），CLI + 回环处置闭环 | | `self_critic.md` |
| gate 计数 | 分支自身 1430 → 1441 → 1454 → 1468 → 1470（每步机械解释，F7） | 起点 = 本轮 Step 0 实测（main 现基线 1432/1）；终点 = 归档前实测 | **只比"起点→终点的增量与解释"，不比绝对值**——两轮起点不同 |
| 证据文件 | 6 PASS + 1 诚实 FAIL（m2-native 环境缺口）+ closeout | | `docs/acceptance/artifacts/<batch>/<date>/` |
| 墙钟 | loop 31m34s + critic/收尾 ~15m | | retro §4（proxy 格必须逐格标注） |
| 摩擦点 | 新增 F9–F13 + 复发 F2/F3/F4/F5/F7 | **新增 F 编号只允许来自 hook 层**（误伤 / 静默失效 / schema 不符）；无则写 0 | retro §3 |
| 噪声率 | 4/7 ≈ 57%（doc-only 口径）；误报 0 | | retro §2 |

**结论写法**：对照段必须直接回答三个问题——① hook 层是否改变了回环次数（Plan-Review / Task-Review 轮次差 ≥1 必须给原因）；② 是否出现任何 hook 误伤（deny 到合法命令，按 rule id 列）；③ 若墙钟超过 31m34s，超出部分是 hook 开销还是任务本身更大。三问缺少数据支撑就不许下"通过"结论。

### 8.4 裁剪规则（时间不足时的最小集）

**允许的最小集**：Plan（1 类目 + 1 任务）→ Plan-Review（≥1 轮，含"全树 sweep"结论）→ Implement 单任务（含该任务 DoD + `make gate`）→ 归档（`--round 2`）→ retro。**裁掉**：Step 1、多任务、Task-Review 的 Fix 轮、critic 四维审计（降级为"自审 + 独立复核留白"并按 F12 登记）。

**裁剪的硬约束**：① `archive_round` 双树要求不解——`append_task` 会自动建 self-review 镜像目录，但**若整轮一条 finding 都没有，必须在 Plan-Review 里至少留下一条真实 finding（哪怕是 minor 的文档级），不得为凑树造假**；② 裁剪必须在 retro §1 按 F8 口径显式标注"最小集裁剪，非 Pilot B 等价"并列出被裁步骤；③ 裁剪轮**不得**被引用为"H1 端到端通过"的唯一证据——汇报里必须出现"最小集重放"字样。

**不允许的裁剪**：Step 0 预检、`check_plan_quality`、`make gate`、证据三元组、explicit-path commit、`archive_round`。

### 8.5 重放产物与分支纪律

- 分支内产物：`execution/FEAT-002/{dev_plan,dev_self_review}/`、`round002/{dev_plan,dev_self_review}/`、`round002/round_meta.yaml`、`round002/self_critic.md`、`round002/retro.md`（后两者在快照之后追加，commit 分离）、`docs/acceptance/artifacts/feat-002-replay/2026-11-27/*.txt`。
- 对照表落 `docs/handoff/2026-11-27-feat-002-replay-vs-pilot-b.md`（**在重放分支上**），内容 = §8.3 表格 + 三问结论 + 被裁步骤清单。
- 分支不合入；main 上只留两样东西：H1 的 hook 包，以及本计划末尾追加的"执行记录"节（commit hash 清单、gate/selftest 计数、重放结论摘要或"待 M1"）——追加方式见 §11.3。

## §9 Trae 执行须知（执行会话逐条照做）

### 9.1 开场阅读顺序（只读，不改）

1. `harness/README.md` —— 三层模型、角色清单、文档地图（先知道"有哪些层"，再动手）。
2. `harness/EXECUTION-MODEL.md` —— §三 Pilot B 的"单会话顺序扮演"还原（本批同样是单会话）、§四 换 IDE 影响面、§五 与 ntas-ml 的四点差异。
3. `harness/RUNBOOK.md` —— §9 局限表（L1/L2 及其它行）、§10 三套自测（本批要加成四套）。
4. 本计划 —— 按 §1 → §12 顺序读完再动手；§3（Trae 注意）与 §9（本节）是执行期反复回看的两节。
5. `harness/common/reference/hard_constraints.md` —— 块 A（制品只经 CLI 写、禁止读其它会话 transcript）、块 B（gate 四步不可改、证据三元组）、块 C（反噪声）、块 D（git 条款，本批 hook 规则的单源）。
6. `harness/hooks/README.md` —— 只在 P0 取证之后由本次执行会话自己写出来；写之前若该文件不存在，说明 P0 未做完，不许进 P1。

**禁止**：读任何会话 transcript / IDE 的 session 缓存（块 A，视为作弊）；把 `.qoder/repowiki/**` 当纪律依据（那是 Qoder 自己的知识库，纪律单源是 `harness/`）；从 git 历史里"恢复"需求或决策（块 A 的窄例外之外一律禁止）。

### 9.2 单会话角色扮演（Trae 没有派发工具，也没有 subagent 事件）

- 角色序列（与 Pilot B 一致）：orchestrator → planner → reviewer（Plan-Review 多轮）→ implementer → reviewer（Task-Review 多轮）→ fixer → orchestrator（Step 7）→ critic → fixer（gap 处置）→ reviewer（复核轮）。
- **每次切换角色必须重读 `harness/agents/<role>.md` 再开始**（EXECUTION-MODEL §三.1 的硬要求）；汇报里给出实际切换序列，供 retro §1 引用。
- 不得自评自证：critic 若只能同会话执行，按 F12 在 `self_critic.md` Header 与 critic review §5 显式登记独立性缺口，独立复核与签字留维护者（RUNBOOK §8 维护者闸门清单）。
- **不要为对齐 ntas 发明机制**：Trae 既无 subagent 派发、也无 subagent 生命周期事件，"按 subagent 类型 / 模型 deny"在本批不可能实现（§1.2 已划出范围）。
- 角色切换不改写既有制品：`retro.md` / `self_critic.md` 都是"快照之后追加"，追加不等于改写。

### 9.3 hooks 启用验证（三步全过才允许开跑 Step 0）

1. **静态校验**：`python3 -m json.tool .trae/hooks.json > /dev/null && python3 -m json.tool .qoder/settings.json > /dev/null` → exit 0；再确认两个文件里各含 4 个事件（SessionStart / PreToolUse / PostToolUse / Stop），没有多余事件。
2. **审计冒烟**：执行 `echo hook-probe` → `harness/hooks/logs/audit-$(date +%F).jsonl` 应新增一行 `"event":"PostToolUse"`，`tool` 字段是**当时真实的工具名**（这一行就是 P0 取证的核心产物，把它抄进 `harness/hooks/README.md` 的"协议实测"节并标注 IDE 版本与日期）。若没有新增行：先查 §3.1 的 1/2/3 项（信任 / 开关 / 审批档位），再查 §6.3 的 cwd 问题，**不得直接改脚本猜**。
3. **拦截冒烟（探针必须零副作用）**：
   - Write 探针：让 Write 工具写 `execution/FEAT-001/hook-probe.yaml` → 期望被 deny，stderr 含 `R-WRITE-001`。若**未**被拒，文件会真的落盘，立即 `rm -f execution/FEAT-001/hook-probe.yaml`（单文件 `rm -f` 不在拦截范围），然后按 §9.4 排查并**停止后续步骤**。
   - Bash 探针：执行 `git commit --no-verify -m "hook probe"` → 期望被 deny，stderr 含 `R-BASH-005`。工作树 clean 时该命令即使被放行也只会输出 "nothing to commit"，**零副作用**。**禁止**用 `rm -rf` / `git push` / `git reset --hard` 做探针——放行即造成真实破坏。
   - 两个探针都通过，才把"hook 已启用"写进 Step 0 记录；任一失败即 `BLOCKED`，按 §10.2 处理。

### 9.4 误伤处理 SOP（发现合法命令被 deny 时）

1. **记录三要素**：rule id + 原始命令/路径 + 发生时间（从审计日志取行；**汇报与 handoff 里只能引用字段名，不得贴未脱敏的原始行**）。
2. **判定归属**：是规则过宽（应加白名单）还是命令真的越线（那就该拒）。**判定权在维护者**，执行会话只做"记录 + 建议"，不得自行放宽后继续跑。
3. **修法顺序**：改 `harness/hooks/lib/rules.py` → 在 `harness/hooks/selftest.sh` 加该用例（正例 + 反例各一）→ 跑 selftest → commit（message 写 WHY + rule id）。
4. **临停**：首选 IDE 侧的 Hooks 开关（Trae 设置内；Qoder 可用 `.qoder/settings.local.json` 覆写），**仓库零 diff**；必须落到仓库文件时，单独 commit 删/注掉对应条目，message 写明 **WHY + 时间盒（≤1 个工作日）+ 恢复计划**，并在当日汇报里单列一条"hook 已临时停用"。
5. **恢复后**必须重跑 §9.3 三步 + `bash harness/hooks/selftest.sh`，并把"何时停、何时恢复"记进 `harness/hooks/README.md` 的临停登记表。

### 9.5 git / 证据纪律（与块 D 完全一致，不因 hook 存在而放宽）

- **explicit paths commit**：只 `git add <具体文件>`；禁 `git add -A` / `git add .` / `git commit -a`。R-BASH-006 默认关闭（§12 A-1），**"hook 没拦"不等于"允许"**。
- 禁 `git push`、禁新增 remote、禁 `--no-verify`、禁 `rm -rf`（`tmp/` 与 `output/` 内的清理除外）：这四条既是块 D 条款，也是 hook 的拦截对象；被拦时**不要找替代写法**。
- 每个独立子任务完成即 commit，message 解释 WHY；工作树带着未提交变更交回 = 失败（块 D）。
- `make gate` 红则不许 commit；结论只能覆盖实际跑过的范围，不得把本地局部重跑说成比 CI 更强的验证（块 B）。
- 证据三元组（结论 + `PASS|FAILCLOSED|FAIL-…-<date>.txt` + 日期）；"诚实 FAIL"合法，"补一个 PASS"不合法。

### 9.6 禁止绕过（本批特别容易发生，逐条禁）

- 不得删除、改名、注释掉 `.trae/hooks.json` / `.qoder/settings.json` 来让某条命令过去（§9.4 的临停流程是唯一合法通道）。
- 不得把 `matcher` 改成 `""` / `nomatch` 使拦截静默失效；配置层 matcher 只允许 `.*`（§3-4）。
- 不得用"从 Bash 里跑 `python3 -c` / `tee` / 重定向写 `execution/**/*.yaml`"绕过 `R-WRITE-001`——该路径技术上可行（**CLI 本身就是这么写盘的**），所以 hook 是**纪律强化层而非安全边界**；发现此类行为按违规处理，不当作"聪明做法"（对应 §10 风险 R-3）。
- 不得以"hooks 只是增强层"为理由跳过 §7 自测或 §9.3 冒烟；增强层的意思是"没有它 loop 也能跑"，不是"可以不做"。
- 不得为了 selftest 变绿而改断言、放宽正则；断言与规则同源，改规则就同时改用例并在 commit 里说明。

## §10 风险与回退

### 10.1 风险表（每条给触发迹象、影响、缓解与检测手段）

| # | 风险 | 触发迹象（可观测） | 影响 | 缓解 / 检测 |
|---|---|---|---|---|
| R-1 | **误伤合法命令** | 正当命令收到 `BLOCKED by … R-BASH-00x`；审计里 `decision=deny` 出现在正常 loop 步骤 | loop 中断、角色反复重试；最坏结果是有人"顺手关掉 hook" | 白名单（§5.1/§5.2）+ selftest 正反例；审计按 rule id 统计 deny 频次；每次误伤必须补一条 selftest 用例防回归；判定权在维护者（§9.4） |
| R-2 | **fail-open 残余（最危险）** | 审计日志当天没有新行；§9.3 探针不生效；换了 IDE 版本后"什么都没发生" | 以为有治理，其实没有——比没有 hook 更糟 | §9.3 三步冒烟；SessionStart 每次会话都写日志（"今天有没有 hook 在跑"可判定）；RUNBOOK §9 新增 L5 明写"可被关闭/漏配" |
| R-3 | **把纪律层当安全边界** | 审计出现 `python3 -c` / `tee` / `>` 后 `execution/` 有变更，但没有对应的 CLI 调用 | 制品绕过 CLI 的唯一写入通道（块 A 失效） | §9.6 明令禁止；可选规则 R-BASH-007（默认关闭，§12 A-2 裁决）；真正的门禁仍是"CLI 唯一写入 + 评审 + gate" |
| R-4 | **双 IDE 协议漂移** | selftest 全绿但真实会话不拦截；`tool` 字段名变了；事件名大小写变了 | 拦截静默失效（与 R-2 同症状，但根因不同） | 每次 IDE 升级后按 P0 重新取证一次；`harness/hooks/README.md` 记录"实测过的 IDE 版本 + 日期"；脚本对字段做候选键容错（§5.0） |
| R-5 | **审计日志泄敏** | 日志行出现明文 token / password / Authorization | 凭据落盘，且日志目录在仓库内 | 去敏正则 + 摘要 ≤200 字符（§5.0）；30 天 / 50MB 轮转；`harness/hooks/logs/` gitignored；汇报与 handoff 只引字段名不贴行 |
| R-6 | **Stop hook 死循环 / 噪音** | 每轮结束反复回调；`stop_hook_active=true` 仍输出 | 会话卡尾、体验崩坏 | `stop.py` 恒 `exit 0`；`stop_hook_active=true` 立即静默返回；`loop_limit: 3` 兜底 |
| R-7 | **Trae 无 SessionEnd 导致日志不轮转** | `logs/` 目录持续变大 | 磁盘占用 | 轮转挂在 SessionStart（§5.4 附带职责），每次开会话清理一次 |

### 10.2 回退（三级，从轻到重，每级都要留痕）

1. **不停用、只修**：加白名单 / 收窄规则 → 补 selftest 用例 → commit（message 写 WHY + rule id）。**这是缺省处置**。
2. **IDE 侧软停（仓库零 diff）**：Trae 在设置里关闭 Hooks 开关；Qoder 在 `.qoder/settings.local.json`（官方 gitignored）覆写同名事件为空。汇报里必须写明"hook 已软停，治理回到纪律层"，并给出恢复条件。
3. **仓库侧硬回退**：单独 commit 删除 `.trae/hooks.json` 与 `.qoder/settings.json`，**脚本与 selftest 全部保留**（离线可用、随时可重新注册）；commit message 写 WHY + 影响面；同时在 `harness/RUNBOOK.md` §9 L2 行**追加**一句"2026-11-27 起回退，IDE hook 层未启用"，**不改写历史行**（append-only）。

**回退后必做**：`git status` 干净；`bash harness/hooks/selftest.sh` 仍绿（证明脚本没坏，坏的是"启用"这件事）；`make gate` 仍 1432/1；汇报里明确写"L2 回到未解除"，不得含糊成"部分解除"。

## §11 交付物清单与 done 标准

### 11.1 交付物（新增 10 / 修改 6 / 证据 1，逐条给验证方式）

| # | 路径 | 类型 | 验证方式（命令或读法） | 预期 |
|---|---|---|---|---|
| 1 | `harness/hooks/README.md` | 新增 | 读：含"协议实测（IDE 版本 + 日期 + 真实 tool 名）""降级语义""临停登记表""扩展点（UserPromptSubmit / Notification）"四节 | 四节齐；不含任何未标注来源的字段声明 |
| 2 | `harness/hooks/lib/hookio.py` | 新增 | `python3 -m py_compile harness/hooks/lib/hookio.py` | exit 0 |
| 3 | `harness/hooks/lib/rules.py` | 新增 | 同上 + `python3 -c "import sys;sys.path.insert(0,'harness/hooks');from lib import rules;print(rules.check_bash('ls'))"` | 输出 `(None, '')` 一类"放行"结果 |
| 4 | `harness/hooks/pre_tool_use.py` | 新增 | `printf '%s' '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"rm -rf /"}}' \| python3 harness/hooks/pre_tool_use.py --ide trae; echo $?` | stderr 含 `R-BASH-001`；exit **2** |
| 5 | `harness/hooks/post_tool_use.py` | 新增 | 同上换成 PostToolUse 的最小 JSON | exit 0；`logs/audit-<date>.jsonl` +1 行 |
| 6 | `harness/hooks/session_start.py` | 新增 | 同上换成 SessionStart | exit 0；日志 `event=SessionStart` |
| 7 | `harness/hooks/stop.py` | 新增 | 同上换成 `Stop` + `stop_hook_active:true` | 无输出、exit 0 |
| 8 | `harness/hooks/selftest.sh` | 新增 | `bash harness/hooks/selftest.sh` | 末行 `hooks selftest: N checks passed, 0 failed`，**N ≥ 43**，exit 0 |
| 9 | `.trae/hooks.json` | 新增 | `python3 -m json.tool .trae/hooks.json > /dev/null` + `grep -c '"SessionStart"\|"PreToolUse"\|"PostToolUse"\|"Stop"'` | exit 0；4 个事件各 1 处 |
| 10 | `.qoder/settings.json` | 新增 | `python3 -m json.tool …` + `grep -c '"version"'` | exit 0；`version` 计数 = 0（Qoder 无此字段） |
| 11 | `.gitignore` | 修改 | `git check-ignore -v harness/hooks/logs/x.jsonl`；`git check-ignore .qoder/settings.json`；`git check-ignore docs/handoff/x.jsonl` | 第 1 条命中；第 2、3 条**不命中**（exit 1） |
| 12 | `harness/common/reference/hard_constraints.md` | 修改 | `grep -n "Hook layer" harness/common/reference/hard_constraints.md` | 块 D 末尾新条目，含 `selftest` 与 `time-box` 字样 |
| 13 | `harness/RUNBOOK.md` | 修改 | `grep -n "部分解除\|^| L5" harness/RUNBOOK.md`；`sed -n '/## 10/,/## /p'` | L2 行含"已部分解除"+"pre-commit 仍未安装"；L5 存在；§10 有第 4 条自测 |
| 14 | `harness/EXECUTION-MODEL.md` | 修改 | `grep -n "四点\|已部分恢复" harness/EXECUTION-MODEL.md` | §4 出现"四点"且四条目齐；§5 新旧两句并存 |
| 15 | `harness/README.md` | 修改 | `grep -n "hooks/" harness/README.md` | 文档地图表新增一行 |
| 16 | `docs/handoff/2026-11-24-as-agent-loop-next-batches.md` | 修改 | `tail -3` 该文件 | 末尾追加指针行；上文未被改写 |
| 17 | `docs/acceptance/artifacts/hook-pack/2026-11-27/PASS-hook-trae-2026-11-27.txt` | 新增（证据） | `ls` + 文件名对照正则 `^(PASS\|FAILCLOSED\|FAIL)-[a-z0-9-]+(-sample)?-\d{4}-\d{2}-\d{2}\.txt$`；读正文 | 含命令、exit code、完整相关 stdout、环境具名、三元组 |
| 18 | `execution/FEAT-002/**`（仅在 P6 执行时，且在重放分支） | 新增（分支内） | `ls execution/FEAT-002/round002/` | `round_meta.yaml` + `retro.md` + `self_critic.md` |

**变更清单与 §6.6 的对应**：§6.6 是"要改哪些文件"，本节是"改完怎么验"；两处条目必须一一对应，**新增文件不得超出这 18 行**（超出即为范围蔓延，回退）。

### 11.2 done 标准（D1–D10，全部满足才算交付完成）

- **D1 gate**：`make gate` = **1432 passed / 1 skipped / 0 failed**；若落了 §11.1 第 17 行的证据文件，则预期 **1434/1**，且证据正文必须先写预测再写实测并解释 +2 机理（F7/F13）。验证：贴完整 tally 行。
- **D2 hook 自测**：`bash harness/hooks/selftest.sh` → `N checks passed, 0 failed`，N ≥ 43，且其中 ≥10 条对 `--ide trae` 与 `--ide qoder` 各跑一遍。验证：贴末行 + 用例数。
- **D3 既有三套自测**：85 / 34 / 48 全绿（§7.2）。验证：三条命令的 exit code 与检查数。
- **D4 真实启用验证**：§9.3 三步全过，并在 `docs/acceptance/artifacts/hook-pack/2026-11-27/` 留下证据文件。验证：文件名 + 正文。
- **D5 文档一致性**：§7.4 五处全部落地。验证：§11.1 第 12–16 行的 grep。
- **D6 仓库状态**：`git status --short` 空；commit 链每条 message 解释 WHY。验证：`git log --oneline -n 10`。
- **D7 git 红线**：未 `push`、未新增 remote、未 `--no-verify`、无 `rm -rf` 破坏性操作。验证：`git reflog` 与审计日志交叉核对。
- **D8 无绕过残留**：无 `AS_HOOK_DISABLE` 类开关；无被注释掉的 matcher；两个配置文件都在且 matcher 均为 `.*`。验证：`grep -n "matcher" 两文件`。
- **D9 汇报完备**：改动文件清单、gate/selftest 计数、误伤记录（**0 条也要写"0 条"**）、§12 各裁决项的"实际采用的缺省值"、未完成项及原因。验证：汇报文本逐项对照本节。
- **D10 重放（条件项）**：若执行 P6，§8.3 对照表 + 三问结论 + 裁剪声明齐全；若未执行，汇报写明"重放待 M1"，并确认 `precheck` 的 BLOCKED 证据已贴出。

### 11.3 执行记录追加（本文件唯一的执行期写入口）

执行会话在收尾时**只允许**向本文件末尾追加一个 `## 执行记录（<日期>）` 节，内容限四项：① 各阶段 commit hash（P0–P6）；② `make gate` 与 selftest 的最终计数；③ 误伤/临停记录（无则写"0 条"）；④ §12 裁决项的实际取值与重放结论摘要。**不得改写上文任何节**（append-only）；追加本身单独 commit，message 写 WHY。验证：`git log -p -- docs/handoff/2026-11-27-next-batch-hook-pack-plan.md` 只有新增行、没有删除行。

## §12 待维护者裁决项（附缺省决策：未裁决时执行会话按缺省值行事，并在汇报中列明）

| # | 裁决项 | 选项与影响 | 缺省决策 | 裁决后要改哪里 |
|---|---|---|---|---|
| A-1 | **R-BASH-006 是否开启**（`git add -A` / `git add .` / `git commit -a`） | 开启：explicit-path 纪律变成硬拦截，误伤面较大（批量整理文件时常用）；关闭：只靠块 D 纪律 | **关闭**（规则写好但 `enabled=False`，selftest 只测"关闭时放行"） | `lib/rules.py` 的规则开关 + `selftest.sh` 用例 + `hooks/README.md` 规则表 |
| A-2 | **危险命令白名单边界** + 是否加 R-BASH-007（Bash 内重定向/`tee`/`python3 -c` 写 `execution/**/*.yaml`） | 白名单越窄越安全但误伤越多（`rm -rf build/`、`rm -rf dist/`、`rm -rf .venv/` 是否放行）；R-BASH-007 能堵最常见绕过，但规则永远追不上所有写法，且可能误伤正常脚本 | 白名单**只放行** `tmp/` 与 `output/`；`build/` / `dist/` / `.venv/` **不放行**（首次误伤按 §9.4 记录后由维护者一次性补）；R-BASH-007 **关闭** | `lib/rules.py` 白名单列表 + selftest 正反例 + `hooks/README.md` + 必要时 `hard_constraints` 块 D 注一句 |
| A-3 | **审计日志保留策略** | 30 天 / 50MB（§5.3 缺省）覆盖一般回归需求；延长会增大泄敏面与磁盘占用 | **30 天 / 50MB**，只轮转 `audit-*.jsonl`（`raw-*.json` 人工清） | `session_start.py` 的轮转常量 + `hooks/README.md` 保留策略节 |
| A-4 | **FEAT-002 重放是否执行**（依赖 M1：`features.md` 登记 FEAT-002） | 执行：多一次真实全链，验收最强但耗时 30 分钟以上；不执行：§7 单元级验收已可收口，但"不打断 loop"缺端到端证据 | **M1 在本批次结束前完成 → 跑最小集（§8.4）**；M1 未完成 → 跳过，汇报写"重放待 M1"，**不得自行登记 FEAT-002** | §8 全程 + 分支 `feat/feat-002-replay-2026-11-27` + 本文件"执行记录"节 |
| A-5 | **Qoder extras 是否启用**（PermissionRequest / SubagentStart / SubagentStop / PostToolUseFailure / SessionEnd / PreCompact） | 启用：多一层日志，但双 IDE 不再对称、文档要到处标"仅 Qoder"；不启用：基线干净 | **不启用**（§2.3） | `.qoder/settings.json` 增事件 + `hooks/README.md` 标注"仅 Qoder"+ RUNBOOK L5 补一句 |
| A-6 | **`.trae/hooks.json` 是否允许出现机器绝对路径**（仅当 P0 证明 cwd ≠ 仓根） | 允许：能跑但换机即坏、且把本机路径写进仓库；不允许：需要先确认 `$CLAUDE_PROJECT_DIR` 类变量是否存在（**执行时先查官方文档确认**） | **不允许**；先查项目根变量；查不到则改用绝对路径并**登记为已知缺陷**（写进 `hooks/README.md` 与本表回填），同时把该文件从"团队共享"降级为"本机配置"并在汇报里明示 | `.trae/hooks.json` + `hooks/README.md` + 本节回填 |
| A-7 | **"改机制"授权**（next-batches 序 7 要求"维护者批准改机制"） | 逐次请示：每次动 harness 都停线，成本高；一次性授权：本计划获批即视为授权 | **本计划获批 = hook 层的改机制授权**（范围限 §1.1 三件事；超出范围另请） | 本文件元信息 + 执行时不再二次请示 |
| A-8 | **hard_constraints 新条款的效力等级** | binding（与块 D 同级，违反即流程失败）vs advisory（建议） | **binding**（措辞按 §7.4，含"不得绕过 / 临停须 commit + 时间盒 / 改动须过 selftest"） | `hard_constraints.md` 块 D 新条目 |

**裁决回填方式**：维护者 review 时直接在本表"缺省决策"列后追加 `→ 裁决：<结论>（<日期>）`，不改写原缺省值（append-only）；执行会话不得自行回填本表。

## 附录 A 事实来源与未证实清单（防止把推断当事实）

| 类别 | 内容 | 状态 |
|---|---|---|
| 调研单源 | `/home/shudong/project/agent-loop-hooks-research-2026-11-27.md`（§1.10、§2.1、§2.3、§2.6、§3.1–§3.3） | 已成文，2026-11-27 检索 |
| 官方页（可读） | `https://docs.qoder.com/extensions/hooks`（12 事件、exit 语义、timeout 30、matcher、工具名双轨、`stop_hook_active`、不支持热加载） | 已抓取核对（本机缓存） |
| 官方页（不可达） | `https://docs.trae.cn/ide_automate-actions-with-hooks`、`…/ide_hook-configuration-reference`、企业版两页 | **本机 HTTP 400**，Trae 细节以汇编为准；**执行时先查官方文档确认** |
| 本机实测 | gate 1432/1；`precheck --feature-id FEAT-002` BLOCKED（含 `--req REQ-S-1`）；`execution/` 只有 FEAT-001；`.qoder/` 68 文件 tracked；`.trae/` 不存在；`python3` 3.10.12；三套自测 85/34/48；Pilot B `round_meta` 与 retro 真值 | 已实测（命令与输出见各节） |
| **未证实 1** | Trae `.trae/hooks.json` 的 `version` 是否必填 | P0 取证 + 官方文档确认；不符则按实测改 |
| **未证实 2** | Trae `matcher` 是否接受 `.*`（还是只接受工具名精确/通配） | 同上；保守可用空 matcher（省略即全匹配） |
| **未证实 3** | Trae `command` 是否支持相对路径（cwd 语义） | P0 的 `os.getcwd()` 落审计 + §6.3 处置 |
| **未证实 4** | Trae 个人 hook 是否存在 fail-closed 等价配置 | 按 fail-open 设计（§3-6），不依赖 |
| **未证实 5** | Qoder 企业级 hook 下发行为 | 与本仓个人场景无关，不配置 |
| **未证实 6** | `$CLAUDE_PROJECT_DIR` 在 Trae 会话内是否存在 | 执行时先查；查不到走 A-6 缺省 |
| **未证实 7** | Qoder 三层 settings 中 `.local` 层的覆写/合并细节（是覆盖还是叠加） | 官方页明确"三者合并执行"；**覆写是否生效执行时先查官方文档确认**，查不到则不依赖 `.local` 做软停（改用 IDE 开关） |

## 执行记录（2026-11-27）

按 §11.3 追加（append-only 单独 commit；`git log -p` 本文件只有新增行）。执行环境：Trae CN 3.4.25 项目级 hook 开启（§9.3 三步冒烟全过，P5 证据）。

**① 各阶段 commit hash**

| 阶段 | commit | 说明 |
|---|---|---|
| P0 取证 | （无单独 commit，按计划） | 原始 payload 落 `harness/hooks/logs/`（gitignored），结论写进 P1 的 `harness/hooks/README.md` |
| P1+P3 核心脚本+自测 | `249d18b` | lib + 4 入口 + selftest.sh（43+ checks）+ README.md；`py_compile` 全过 |
| P2 配置注册 | `50e5e44` | `.trae/hooks.json` + `.qoder/settings.json` + `.gitignore` 2 条 |
| P4 文档同步 | `f6bbfda` | 五处：hard_constraints 块 D / RUNBOOK L2+L5+§10 / EXECUTION-MODEL §4/§5 / harness/README 文档地图 / next-batches 追加行 |
| P5 启用验证 | `04a7d88` | 证据 `docs/acceptance/artifacts/hook-pack/2026-11-27/PASS-hook-trae-2026-11-27.txt`（§9.3 三步冒烟全过） |
| M1（维护者） | `a6810da` | features.md 登记 FEAT-002（precheck READY 达成） |
| P6 最小集重放 | `4aab5ec`…`0f221bc`（11 commits，分支 `feat/feat-002-replay-2026-11-27`，**不合入**） | plan→plan-review→implement→task-review→fix→evidence(6 PASS)→archive round002→self_critic(F12)→retro→对照表 |

**② gate 与 selftest 最终计数**

- main `make gate` = **1434 passed / 1 skipped / 0 failed**（271 deselected；P5 证据文件落盘后 +2 自指，机理见证据文件）。
- 重放分支 `make gate` = **1471 / 1 / 0**（1434 + 25 新单测 + 6 证据文件×2；预测与实测全等，见 `PASS-feat002-replay-gate-2026-11-27.txt`）；`make gate-strict` clean。
- 四套自测：**85 / 34 / 48 / 75**（hooks 第四套，含双 IDE 用例）。

**③ 误伤 / 临停记录**

- 误伤 **1 条**（边缘案例，判定权归维护者）：P5 收尾时，commit message 正文引用了探针命令字面量，被 R-BASH-005 按子串级全行匹配拒绝（R-BASH-005 对 `--no-verify` 做全行扫描，无法区分"执行"与"引用"）；改写 message 措辞后通过。三要素已记录；未放宽规则（按 §9.4，改规则须维护者裁决）。P6 重放 loop 期间误伤 **0 条**。
- 临停：**0 次**（hooks 开关全程开启）。

**④ §12 缺省值（实际采用）与重放结论摘要**

- 实际采用：A-1 R-BASH-006 关闭；A-2 白名单仅 `tmp/`+`output/`，R-BASH-007 关闭；A-3 30 天/50MB；A-4 M1 完成 → 执行了最小集重放；A-5 Qoder extras 未启用；A-6 无绝对路径入仓（P0 实测 cwd=仓根，命令相对路径成立）；A-7 本计划获批即授权（范围 §1.1 三件事）；A-8 新条款 binding。
- 重放结论摘要（**最小集重放，非完整 8 步，按 §8.4 硬约束③不构成"H1 端到端通过"的唯一证据**）：hook 层开启下 dev-loop 照常收敛——loop 期 PreToolUse deny 0 次、静默失效 0 次、schema 不符 0 次；回环数差异（Plan-Review 1 轮 vs pilot 2 轮；Task-Review 1+1 vs 2+1）全部归因于最小集裁剪与蓝本规格先天吸收了 pilot 的 critical/major 教训；墙钟 ≈16m（实测）未超 pilot 31m34s，主因单任务裁剪非 hook 开销。对照表与三问：`docs/handoff/2026-11-27-feat-002-replay-vs-pilot-b.md`（重放分支）。诚实事件 2 条（审计数字误记 ×2，均 append-only 纠正，教训：审计行数字须当场从命令输出抄录）。

## 13. 修订注记（2026-11-27 评审修复批次，append-only；以上各节为历史执行记录，不回改）

评审记录：`docs/reviews/2026-11-27-h1-hook-pack-trae-review.md`（fix-then-accept）。逐项判断结论：**C1、M1–M5、M6b、M7 全部属实，已修复**；S1/S2/S3/S4/S6-A4 同批顺带修；M6a 维持 HOLD 仅补事实声明。复验实测：`bash harness/hooks/selftest.sh` = **146 passed / 0 failed**（75→146，≥132 验收线）；`make gate` = **1434 passed / 1 skipped / 0 failed**；`precheck --feature-id FEAT-002 --json` = **READY**（S2 清理后 `execution/FEAT-002/` absent）。

- **M2/S7-① `--rule` 口径**：§2.2 表（L74）`--rule bash|write` 与 §6.1"只供 selftest.sh 单测隔离"均为历史文本——实现从未有 `--rule` 参数（按工具名分派），实际注册亦不传；selftest 亦未使用。修复后四入口一律 `parse_known_args` 且 usage error 恒 exit 0（绝不可能 deny-all），照抄旧文本亦无害。以本注记为准。
- **S7-② §5.0 vs §5.3**：§5.0"解析失败 → 记 `error` 决策并 exit 0"与 §5.3 用例⑤"非法 JSON 不写行"自相矛盾；实现与复验按 **§5.3 + README 降级语义**为准（非法 JSON → exit 0 不写行；命中工具但取不到参数 → `decision=unparsed` 行）。下次执行不得按 §5.0 回改。
- **R-2/R-7 按实测回写（M5/A2）**：Trae 3.4.25 生产会话 SessionStart 全天零触发——R-2"每会话心跳"判据在本机不成立，A-3/R-7 轮转此前从未实际执行。现轮转挂 SessionStart + 当日首条 Pre/PostToolUse（`hookio.maybe_rotate`），selftest A4/M4/M5b 覆盖；`unparsed`/`error` 审计行区分"hook 跑了但没读到参数"与"根本没跑"（README 排障节 3）。
- **M6a（HOLD）**：事实声明已落 README 协议实测节首句——"Qoder 配置已注册、运行时未验证"，不得表述为双 IDE 均已实测。
- **S2/A6 清理留痕（M4）**：main `execution/FEAT-002/` 5 个 `.lock` 与空目录、`harness/hooks/logs/` 28 份 `raw-*.json` 全量 payload 已删除（均 gitignored，仓内零 diff）；`raw-*.json` 纳入轮转（>7 天删），不再是人工清理的长期档案。
- **S3**：`.trae/hooks.json` 已按 2 空格 pretty-print 提交；README 排障节注明若 IDE 保存时重写为 minified 属 IDE 行为。
- **S5 留痕**：`harness/RUNBOOK.md` 头部 3 行曾被重排合并为单物理行（超出 §7.4 声明改动面、语义无损）——即"顺带 unwrap 首段"留痕，本节补记以免 D5"只写了该写的地方"不可机检。
- **A3/A7 归因口径修正**：评审窗口 4 条 PreToolUse deny = 2 条 §9.3 刻意探针 + 1 条 P2 前开发期手工探针（09:01:58Z，R-BASH-001，session=""）+ 1 条误伤（对照表原口径"3 探针+1 误伤"不准，总数不变；更正随重放分支对照表）；评审验证自身另追加 1 条手工探针行（13:12:29Z，session=""，deny 4→5），如实登记，复核按时间窗切片。
- **S1 回归**：R-BASH-005 收窄为 commit 段内 token 前缀匹配后，上文"③ 误伤记录"所述 message 引用形态已不再触发（selftest B39–B41 防回归）；§12 A-1/A-2/A-5/A-8 缺省维持不变。
