# FEAT-001 round001 retro — Pilot A（ADR-0032 纯文档循环）复盘

日期：2026-11-24；执行者：Phase 4a Pilot A 执行 agent（任务板 Task #5）。
本文件按任务指令落 round001 目录（archive_round 快照之后追加，不改写快照内容；快照 commit 与本文件 commit 分离，append-only）。

## 1. 执行模式

**单会话顺序扮演角色（降级模式）**：环境无 IDE Agent/Task 派发工具，按方案第七节降级。planner（Step 2）→ reviewer（Step 3 两轮）→ implementer（doc-deliverable pass）每次切换重读 harness/agents/ 对应角色定义并以其约束为准；reviewer 阶段对磁盘实证核验后立案（5 个 finding 全部有符号锚点），未沿用 planner 立场。制品（handoff/review/summary）均如实记录该模式。task_parallel_count=1；分支决策 stay main（记录于 kickoff 块）。

## 2. 回环轮数与 finding 统计

- Plan-Review：**2 轮**。round 1：5 findings（2 major/P1 + 3 minor/P2），机器行 max=major → HARD-RULE 强制 round 2（无 approve 可绕过——机制真实运转的核心证据）。round 2：reviewer-as-fixer 重写 3 规格（update_requirement）+ 关闭 5 findings（update_status）+ readback 验证 + overall 复核 0 新 finding → max=none/append=0 → proceed（pilot 代行批准）。
- **噪声率（doc-only-scope finding / 总 finding）= 3/5 = 60%**。3 个 minor 均为纯文档格式/清单完整性问题（README 表头格式、batch-index 条件纪律、待回写清单缺项）；2 个 major 为需求覆盖缺口（证据边界条款无落点、判据 4 可配置属性缺失），按块 C 规则不适用 doc-only≤minor 上限——上限规则本身运转正确。
- 0 disagreed、0 伪造/凑数 finding、0 空转轮次。round 2 是矩阵强制的真实修复轮，非表演轮。
- 观察：doc-only plan 的 finding 天然偏 minor（60%），但 major 覆盖类 finding 证明 rubric 的"覆盖影响豁免上限"分支必要且可用。Phase 5 防噪声 rubric 无需因本试点放宽。

## 3. CLI / harness 缺陷与摩擦点（回写 Phase 5 anti_patterns 修订）

| # | 类别 | 现象 | 绕过方式（未改 harness 既有文件） | Phase 5 建议 |
|---|---|---|---|---|
| F1 | harness 环境假设 | step-0-setup.md 扫描命令假定 `rg` 在 PATH；本机（dev-win03ib7niepf0）zsh 无 rg | 系统 grep 等价执行，kickoff 块如实注记 | step 文件给出 rg 缺失 fallback（grep -ril）或 precheck 增加 rg 可用性检查 |
| F2 | CLI 副产物 | append_task/update_status/archive_round 生成 0 字节锁文件（.append_task.lock、task_T*.yaml.lock、.archive_round.lock），仓 .gitignore 未覆盖 → 随 explicit-path commit 入库（965372f 起多个 commit 含锁文件） | 已入库者如实保留（不改 .gitignore、不重写历史）；后续不再主动 add 锁文件；收尾时删除未跟踪的瞬态 .archive_round.lock（0 字节、锁已释放）保 git status 干净 | CLI 用 tempfile/进程锁替代持久锁文件，或 harness 落盘时同步建议 .gitignore 条目（一次性、经批准） |
| F3 | CLI 人机工程 | -h 契约输出长，终端一次读取被截断（前会话） | 分段 sed -n 读取 | -h 输出精简 + 完整契约指向 reference 文档 |
| F4 | CLI 契约易错点 | update_status 的 what_is_done_append 不自动插 `--- round N ---` 分隔首行，调用者易漏（implementer R3.1 审计依赖它） | payload 构造脚本统一加首行 | CLI 增加 --round 参数自动插分隔行，或校验首行格式告警 |
| F5 | step 文档缺口 | update_status 会同步更新 category.yaml/summary.yaml 聚合，但 step-4/implementer 的 explicit-path commit 指引只点名 task yaml → T01/T02 聚合变更滞留工作树，T03 commit 才带上 | T03 commit 显式补 add 聚合文件并注记 | implementer.md/step 文档明确：status 更新后 commit 须含 summary/category 聚合路径 |
| F6 | 环境/工具（非 harness） | IDE Write 工具禁写 /tmp（error 45405）；zsh 不对未加引号变量分词致 `$CLI` 调用失败 | scratch 目录改工作区内仓外（/home/shudong/project/pilot-a-scratch/）；CLI 调用改 shell 函数包装 | harness 文档的 CLI 示例避免裸变量拼接命令行；scratch 指引注明 IDE 写权限边界 |
| F7 | 基线口径 | 证据守护测试按证据文件参数化（test_evidence_discipline.py），新增 PASS 文件使 gate tally 1428→1430（+2 用例，0 failed） | PASS 证据/handoff 如实记录 +2 机理，不谎称"基线不变" | 任务/文档中"基线 tally"表述应注明随证据文件数动态增长；防噪声规则可加"tally 漂移须解释机理"条款 |
| F8 | 流程裁剪 | 纯文档试点无标准 exit 标签（step-5-clean-no-fix-needed 依赖被跳过的 Step 5） | summary 如实记录替代收敛路径 step-3-converged + doc-deliverable pass，不伪造 Step 5 裁决 | dev-loop 可考虑官方 doc-only 裁剪模式（定义替代 exit 标签），避免每次试点自行声明 |

无阻塞性缺陷：全部摩擦点均在不改 harness 既有文件前提下绕过，loop 完整走通。

## 4. 成本感受

- 墙钟：loop 19m52s（13:56:17Z–14:16:09Z）+ 归档/retro/收尾若干分钟；单会话降级下 reviewer 实证核验与角色切换重读是主要时间开销。
- gate 便宜（~12s/次，共 6 次），纯文档循环跑 gate 不构成成本压力。
- token 大头：harness 契约阅读（SKILL/steps/agents/schema/-h，多次上下文压缩后重读）与 reviewer 磁盘实证。payload 构造脚本（mkpayloads/mkrewrite 等，scratch 目录）一次写多次用，摊薄了 CLI 调用成本。
- 压缩恢复成本显著：本 loop 经历两次上下文压缩，恢复依赖磁盘制品（execution/ yaml、timing 文件、scratch payload）——**制品即记忆**的设计被实战验证有效；/tmp timing 文件在恢复中起了关键作用。

## 5. 结论

HARD-RULE 收敛矩阵、防噪声 rubric、CLI 制品纪律、证据三元组、8 列 Adjudication、pilot 代行批准标注全部真实运转并有制品证据。harness 可用性达到试点目的；F1–F8 供 Phase 5 修订（anti_patterns 与 step/CLI 打磨），无需求侧返工。