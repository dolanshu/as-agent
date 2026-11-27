# harness/hooks/ — IDE hook 治理层（Trae + Qoder 双支持）

**定位（计划 §1.1）** 一套 IDE 中立的 hook 脚本 + 两份薄注册（`.trae/hooks.json` / `.qoder/settings.json`），把可机器判定的红线（危险 shell 命令、直写 `execution/**/*.yaml`）从角色条款下沉为 PreToolUse 运行时 deny，并用 PostToolUse / SessionStart 留下只读审计流。hook 是纪律的强化层，不是安全边界（见"降级语义"）；制品写入通道、gate、证据机制一概不变，纪律单源仍是 `harness/common/reference/hard_constraints.md`。

## 架构与事件映射

| 事件 | 入口脚本 | 行为 | 阻断性 |
|---|---|---|---|
| PreToolUse | `pre_tool_use.py --ide {trae\|qoder}` | 按工具名分派 `rules.check_bash` / `rules.check_write`；deny → exit 2 | 可阻断 |
| PostToolUse | `post_tool_use.py` | 对副作用工具（shell / 写入 / 删除）追加审计 allow 行；只读工具跳过 | 永不阻断 |
| SessionStart | `session_start.py` | 记会话元信息行（`unpinned_notice: true`）；轮转实际由当日首条 Pre/Post/Session 事件触发（`hookio.maybe_rotate`）——2026-11-27 实测 Trae 生产会话 SessionStart 零触发，清理不能只挂它 | 永不阻断 |
| Stop | `stop.py` | 未提交变更 / dev_plan 无 round 快照 / block B 恒定提醒；`stop_hook_active=true` 静默返回 | 永不阻断 |

`lib/hookio.py`：stdin 容错解析、仓根从 `__file__` 回溯（不依赖 cwd / env）、deny 双表达、审计 JSONL（`fcntl.flock` 单行 append）、去敏、轮转。`lib/rules.py`：`check_bash(command, repo_root, cwd)` / `check_write(path, cwd, repo_root)` 纯函数，selftest 可直接 import。`selftest.sh`：第四套自测（计划 §7.1）。日志落 `logs/`（gitignored）。

## 协议实测（P0，2026-11-27）

以下结论全部来自 **Trae** 真实触发捕获，Qoder 配置已注册、运行时未验证（评审 M6a：不得把本节当作双 IDE 实测结论）；官方文档与 IDE 版本会漂移，升级后按 P0 重新取证。P0 取证原始 payload 曾落 `logs/raw-*.json`（含完整工具入参与会话正文，仅供当场排障、不得长期保留），已于 2026-11-27 评审修复批次清理；此后 `raw-*.json` 纳入轮转（>7 天即删，见"审计与保留策略"）。

- **实测环境**：Trae CN 3.4.25（Windows 客户端 + WSL2 Ubuntu remote，ai-agent 服务端 build 798a733b），项目级 hook，运行方式 = 沙箱运行；实测日期 2026-11-27。
- **启用路径**：设置 → Hooks → 配置 → 项目 → 已配置的 Hooks → 创建条目并开开关；3.4.25 实测**本会话内即时生效**（无需重启；但设置入口须从设置首页左侧导航进入）。
- **stdin 通用字段（实测）**：`session_id` / `cwd` / `hook_event_name` / `workspace_roots` / `agent_id` / `agent_type`；PreToolUse 另有 `tool_use_id` / `tool_name` / `llm_tool_name` / `tool_input`；PostToolUse 另有 `tool_response`；Stop 另有 `stop_hook_active` / `loop_count` / `last_assistant_message` / `text_content` / `loop_context`。
- **工具名双轨（实测）**：shell 工具 `tool_name=RunCommand`、`llm_tool_name=Shell`；Write 双轨均为 `Write`（`tool_input={content,file_path}`）；Read 双轨均为 `Read`。脚本对 `tool_name`/`toolName`/`tool`/`llm_tool_name` 做候选键容错，shell 集合含 RunCommand/Shell/Bash/run_in_terminal/run_command，write 集合含 Write/create_file/Edit/search_replace/edit_file/MultiEdit/ApplyPatch/DeleteFile/delete_file（评审 M7：删除 execution 制品 YAML 与直写同样绕过 CLI 通道）。
- **cwd**：项目根（相对路径 command 可用）；env 兜底 `TRAE_PROJECT_DIR` / `CLAUDE_PROJECT_DIR` 实测存在（脚本不依赖，仓根一律从 `__file__` 回溯）。
- **退出码语义**：0 成功 / 2 阻断 / 其它非阻塞继续；deny 双表达（exit 2 主通道 + stderr 一行人读 + stdout `hookSpecificOutput.permissionDecision=deny`）与官方文档一致；`matcher ".*"` 实测有效。
- **两个坑**：① hook 配置按 turn 快照，turn 中途改配置下个 turn 才生效；② 全局 `~/.trae-cn/hooks.json` 与项目 `.trae/hooks.json` 同启用会每事件**各触发一次**（合并执行）——本仓治理只用项目级，全局保持 `{"version":1,"hooks":{}}`。

## 规则表

| 规则 | 判定 | 状态 |
|---|---|---|
| R-BASH-001 | `rm` 同时带 r/R 与 f，且操作数 ∈ {空、`/`、`~`、`$HOME`、`.`、`..`、仓根、仓内非 `tmp/`/`output/` 路径、含 `..` 路径} → deny；操作数先剥 glob 尾、展开并 normpath 后再判根/家目录（`/*`、`~/`、`/./`、`//` 同拦），`--` 之后按操作数收集（`rm -rf -- tmp/x` 不误伤）；命令词取 basename，`bash -c` / `xargs` / `$( )` 内层递归判定 | 启用 |
| R-BASH-002 / R-BASH-002b | 任意 `git push` / `git remote add` → deny；git 全局选项（`-C`/`-c`/`--git-dir`/`--no-pager` 等）先跳过再取子命令，`/usr/bin/git` 取 basename | 启用 |
| R-BASH-003 | `git reset --hard` → deny | 启用 |
| R-BASH-004 | `git clean` 带 f/force（`-n` dry-run 放行）→ deny | 启用 |
| R-BASH-005 | `git commit` 段内独立 token 为 `-n` 或以 `--no-verif` 为前缀（git 按前缀消歧，缩写同拦）→ deny；不再做整行子串匹配（评审 S1：`echo "…--no-verify…"`、commit message 引用等带引号提及不误伤） | 启用 |
| R-BASH-006 | `git add -A` / `git add .` / `git commit -a`（explicit-path 纪律） | **关闭**（§12 A-1 缺省；`rules.R_BASH_006_ENABLED` 开关） |
| R-BASH-007 | Bash 内 `>`/`tee`/`python -c` 直写 `execution/**/*.yaml` | **关闭**（§12 A-2 缺省；`rules.R_BASH_007_ENABLED` 开关） |
| R-WRITE-001 | Write/Edit/Delete 目标落 `execution/` 下且扩展名 `.yaml`/`.yml` → deny（CLI 唯一写入通道，块 A；DeleteFile 的 `file_paths` 列表逐个判定）；判定前 realpath 解析符号链接、大小写折叠、反斜杠按分隔符切分、相对路径锚定 payload `cwd`（评审 M7） | 启用 |
| R-WRITE-002 | 目标落 `.git/` 下（任意扩展名）→ deny | 启用 |

**白名单要点**：`rm -rf` 仅放行 `tmp/` 与 `output/`（§12 A-2：`build/`/`dist/`/`.venv/` 不放行）；`rm -f` 单文件、`git clean -n`、`git restore --source=<rev> -- <path>`、`git checkout/switch` 放行；`execution/**/*.md`（solution/retro/self_critic）经 Write/Edit 写入是正常通道，放行；命令按 `;`/`&&`/`||`/`|`/换行切段逐段判定，复合命令不漏判；`shlex.split` 失败退化为空白分词（保守：宁可漏判不误判，gate/precheck 兜底）。Delete 类工具与 Write/Edit 同走 R-WRITE-001/002 判定面——删除 `execution/**/*.yaml` 等同直写绕过。

## 降级语义（fail-open）

- **任何未捕获异常** → stderr 警告 + 审计记 `decision=error` + exit 0；**非法 JSON** → exit 0 且不写审计行（payload 无字段可信）。个人版 hook 无 fail-closed 语义（§3-6），hook 崩溃不会阻断动作。
- **"hook 没拦"不等于"允许"**：真门禁仍是 CLI 唯一写入 + 评审 + gate + precheck；hook 拦不住的（Bash 内 `python3 -c`/`tee`/重定向写 `execution/**/*.yaml` 技术上可行，CLI 本身就这么写盘）一律按违规处理（计划 §9.6），不当作"聪明做法"。
- **无 `AS_HOOK_DISABLE` 开关**（防临时绕过快捷键化）；临时禁用唯一合法通道见下表 SOP。测试接缝仅两个：`AS_HOOK_LOG_DIR`（审计/日志目录重定向，计划 §7.1 规定）与 `AS_HOOK_REPO_ROOT`（仅影响 `stop.py` 提醒的仓根，**规则判定不读它**）。

## 临时禁用登记表

| 日期 | 范围 | WHY + 时间盒 + 恢复计划 | 恢复时间 |
|---|---|---|---|
| （暂无） | — | — | — |

处置 SOP（计划 §9.4）：首选 IDE 侧开关（Trae 设置内关项目条目；Qoder 用 `.qoder/settings.local.json` 覆写），仓库零 diff；必须动仓库文件时单独 commit，message 写 WHY + 时间盒（≤1 个工作日）+ 恢复计划；恢复后必须重跑计划 §9.3 三步冒烟 + `bash harness/hooks/selftest.sh`，并回填本表。

## 审计与保留策略

- **行格式**：`ts`（ISO8601Z）/ `ide` / `event` / `session` / `tool` / `arg_digest` / `decision` / `rule` / `cwd` 九字段；PostToolUse 行另附 `tool_error` 布尔（只取标记不落内容）；deny 行由 PreToolUse 自己写（被拦的动作不会触发 PostToolUse）。
- **去敏**：`token|password|passwd|secret|authorization|cookie|api[_-]?key|private[_-]?key` 后接值 → `<redacted>`，分隔符可选（`token=x`、`token: x`、`--token x`、`Authorization: Bearer x` 均拦）；URL userinfo `scheme://user:pass@host` 的口令段单独拦，且先于键值规则执行（评审 M3）；摘要 ≤200 字符；不记录文件内容与完整输出。
- **保留**：`audit-*.jsonl` 超 30 天、`raw-*.json` 超 7 天（评审 M4：原始 payload 含完整工具入参与会话正文，仅供当场排障、不得长期保留）、或两者合计超 50MB 时轮转（从最旧删起）。触发点 = SessionStart（若 IDE 触发）+ 当日首条 Pre/PostToolUse 的 `maybe_rotate`（Trae 3.4.25 生产实测 SessionStart 零触发，轮转不得只挂它）。§12 A-3 缺省 = 30 天 / 50MB。

## 自测

`bash harness/hooks/selftest.sh` → 末行 `hooks selftest: N checks passed, 0 failed`（计划下限 N ≥ 43；评审 2026-11-27 修复批次后实测 146，含两 `--ide` 各跑一遍的用例）。配置健全性 5 条仅在 `.trae/hooks.json` 与 `.qoder/settings.json` 同时存在时计入（P1 脚本先落、P2 注册后置的提交边界所致）。不并入 `harness/common/script/selftest.sh`（制品 CLI 全链语义不混），不进 `make gate`（harness 不在扫描面）。

## 扩展点（本批未注册）

- **UserPromptSubmit / Notification**：6 事件基线内其余 2 个，留作将来提示注入与桌面通知；无 handler 的注册就是死配置，不写进 JSON。
- **Qoder extras**（PermissionRequest / SubagentStart / SubagentStop / PostToolUseFailure / SessionEnd / PreCompact）：默认不启用（§12 A-5）——SubagentStart/Stop 官方标注不可阻断，启用即破坏双 IDE 对称。
- **L1 model pinning**：Trae 无 subagent 生命周期事件、Qoder 有但不可阻断，维持登记不做（计划 §1.2）。

## 排障（hook 不拦截时按序查）

1. 目录信任 + 设置内 Hooks 项目条目开关 + 终端审批档位非"自动运行"（计划 §3.1 清单）；2. `.trae/hooks.json` 的相对路径依赖 cwd=项目根（实测成立；换工作区打开方式会失效，§6.3）；该文件按 2 空格 pretty-print 提交（评审 S3），若 Trae 设置界面保存时把它重写回 minified，属 IDE 行为，勿手工再格式化、勿当语义漂移；3. 审计日志当天无新行 = hook 根本没跑（fail-open 残余，风险 R-2，最危险——比没有 hook 更糟的是以为有）；有新行但 `decision=unparsed`/`error` = hook 跑了但没读到/没判动参数（评审 M5 特意区分这两种状态，前者才是"没跑"）；4. IDE 升级后按 P0 重新取证（工具名/字段可能漂移，R-4），并把新实测回填本文件"协议实测"节。
