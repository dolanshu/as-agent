# EXECUTION-MODEL — harness 三层执行模型（维护者确认口径）

本文解释 harness 的分层执行模型，消除"IDE 模式 vs CLI 模式"的术语歧义：编排（谁产出内容）、制品（怎么合法落盘）、验证（怎么证明改对了）是三层正交关注点，不是三种互斥运行模式；操作手册（逐命令重放）见 [`CLI-REPLAY.md`](CLI-REPLAY.md)，运行规程（预检 → loop → 证据 → 归档 → 审计 → 复盘全序列）见 [`RUNBOOK.md`](RUNBOOK.md)。

## 一、三层执行模型（正交三层）

同一轮 loop 里三层同时存在、各答各的问题：编排层决定"内容由谁产出"，制品层决定"内容经什么通道落盘"，验证层决定"改对了拿什么证明"。三层正交意味着可以各自更换实现——换 IDE、换会话形态、换执行者都不影响另两层的命令与纪律，这正是同一套 harness 能在 IDE 派发、单会话、纯人工三种形态下产出完全相同制品的机理。

| 层 | 回答的问题 | 形态 |
|---|---|---|
| 编排层 | 计划文本、finding 结论、代码由谁产出？ | IDE 派发 subagent / 单会话 AI 顺序扮演 / 纯人工扮演——三种等价形态，可混用 |
| 制品层 | plan/finding/归档记录怎么落盘？ | 唯一通道：shell CLI（`uv run --with pyyaml python harness/common/script/cli/<name>.py …`）；三种编排形态都必须用；手改 YAML 被纪律禁止 |
| 验证层 | 怎么证明改对了？ | shell 命令：`make gate`、`make gate-strict`、`make test-e2e`、自测脚本、证据文件落盘、`git commit` |

三层的边界要讲透：编排层只产出"内容"（plan 的 `task_requirement` 文本、finding 的结论与 severity 分级、代码 diff），不直接写制品；制品层只做状态机的落盘、校验与锁，不生成任何内容；验证层只消费真实命令输出，不接受口头结论。任何一层都不能替代另一层——IDE 派发得再好，制品仍必须过 CLI；CLI 跑得再顺，内容质量仍取决于角色产出；gate 再绿，也只覆盖它实际跑过的步骤（skip 永不算 green）。

## 二、术语澄清：CLI 不是一种"运行模式"

CLI 不是一种"运行模式"，而是制品层与验证层的 shell 执行通道：`append_task.py` / `update_status.py` / `update_requirement.py` / `archive_round.py` 等 10 个 CLI 负责落盘与校验，`make gate` 等命令负责验证——它们与"谁在编排"正交，三种编排形态下逐字相同。此前口语里的"CLI 模式"是历史误称，准确说法是"编排层不依赖 IDE 派发（单会话或人工驱动）+ 制品与验证走 shell CLI"。

因此读到旧文档或旧对话里的"纯 CLI 模式""CLI 模式"时，一律按上述准确说法理解：[`CLI-REPLAY.md`](CLI-REPLAY.md) 的"纯 CLI 重放"指的是把编排层降为人工或单会话驱动后，制品与验证两层照原样逐命令执行，而不是另一套绕过 IDE 的流程变体。这也解释了为什么纯 CLI 重放与 Pilot B 的实际执行同构——Pilot B 当时就是"单会话编排 + shell CLI 制品与验证"，只是当年按旧口语被叫作"降级单会话模式"。

## 三、Pilot B 精确还原（维护者确认）

Pilot B（FEAT-002，分支 `feat/feat-002-whitelist-and`）是三层模型的第一个完整实证；以下还原经维护者确认，重点纠正"每个角色一个 subagent"的常见误读：

1. **编排层**：Leader 用 Agent 工具把整个 Pilot B 一次派发给一个工程会话（工程师 Jimmy）；该会话内部无进一步派发工具，因此 planner / reviewer / implementer / fixer / critic 五个角色由同一会话顺序扮演，每次切换角色必须重读 `harness/agents/<role>.md`。不是"每个角色一个 subagent"。
2. **制品层**：每一步都通过 shell CLI 落盘——`append_task.py` 建任务、`update_requirement.py` 写 finding、`update_status.py` 流转状态、`archive_round.py` 归档；全部有 git commit 与 `execution/FEAT-002/round001/round_meta.yaml` 留痕。
3. **验证层**：`make gate` / `make gate-strict` / `make test-e2e` / 证据文件写盘 / `git commit`，均为 shell 命令。
4. **证据指针**：`execution/FEAT-002/round001/retro.md`（§1 执行模式、§2 回环统计）、`docs/handoff/2026-11-24-feat-002-whitelist-and-pilot-b.md`（§4 commit 链）——注：这两个文件在当前 main 不可见，随分支 `feat/feat-002-whitelist-and` 保留（`git show` 只读查看）。

## 四、换 IDE / agent 工具的影响面（如 Trae）

换 IDE 或 agent 工具时，只有编排层可变：目标工具能否派发子 agent，决定采用"派发形态"还是"单会话形态"——前者按 `harness/agents/<role>.md` 逐个派发，后者经维护者批准后由单会话顺序扮演并每次切换重读角色定义。制品层与验证层命令一条不变，照抄 [`CLI-REPLAY.md`](CLI-REPLAY.md) 即可执行——这正是三层正交的工程价值：换工具的成本被限制在编排层。

配套注意四点：其一，critic 建议独立会话以保持四角色分离（同会话执行须按 [`RUNBOOK.md`](RUNBOOK.md) §9 F12 显式登记独立性缺口并留白独立复核/签字）；其二，`archive_round.py` 对已存在的 round 以 exit 3 拒绝、无 `--force`（保史），重放同一 feature 必须用新 round 或新 feature，不能覆盖既有快照；其三，目标工具自带的 hooks / model pinning 等治理能力缺失时，如实按 [`RUNBOOK.md`](RUNBOOK.md) §9 局限表登记，不改机制；其四，IDE hook 治理层已部分恢复（2026-11-27 起，Trae/Qoder 项目级双支持，仅 PreToolUse / PostToolUse / SessionStart / Stop 四个事件，单源 [`hooks/README.md`](hooks/README.md)）——两家均无 subagent 生命周期事件，L1 model-pinning 局限不变。

## 五、与 ntas-ml 的差异（一句话）

与 ntas-ml 同构的是 8 步 dev-loop、HARD-RULE 回环与角色分解；差异只有四点：无模型钉死（`ide_model: unpinned`）、写 subagent 串行（max-parallel 1 单写者纪律）、无 hooks 治理（precheck + prompt 内嵌约束替代；2026-11-27 追记：IDE hook 层已部分恢复——Trae/Qoder 项目级 PreToolUse 拦截与 PostToolUse 审计已启用，git pre-commit 仍未装）、单仓一体化（替代三仓人工胶水）。