# harness/agents — IDE 适配层（Phase 1 实测落地，2026-11-24）

存放 planner / implementer / reviewer / fixer / critic 角色定义（Phase 2/3 落地），以及当前 IDE（Qoder/Trae 系）的 skill/subagent 派发适配。

分层原则：schema/CLI/reference/loop 步骤文档全部 IDE 中立，本目录是唯一薄适配层。并行策略：writing subagent 并行度=1（单写者纪律，见 `../common/reference/hard_constraints.md` 块 D）；只读 plan-review/task-review 可并行。

## 1. 实测结论（证据与判定）

**判定：IDE 原生 skill/agent 注册目录在本环境不可确证 → 采用方案第七节允许的降级方案：「编排会话显式读取 SKILL.md + IDE 派发机制」。**

实测证据（全部只读探查）：

| # | 证据 | 观察 | 结论 |
|---|------|------|------|
| 1 | Qoder builtin `skill-creator/SKILL.md`、`agent-creator/SKILL.md`（`~/.qoder-cn/remote/protocol-v1/installs/0.5.6/.../qoder-worker-runtime/builtin/`） | 注册目录写作 `<project>/${QODER_CONFIG_DIR}/skills\|agents/<name>/` 与 `~/${QODER_USER_CONFIG_DIR}/...`；agent-creator 第 33 行明确注释这两个占位符由 `argumentSubstitution.ts` 在 prompt 模板内解析，**不是 shell 环境变量** | 原生注册机制在文档层面存在，但目录名取决于运行时解析 |
| 2 | 当前进程环境（`env`）与文件系统 | `QODER_CONFIG_DIR`/`QODER_USER_CONFIG_DIR` 未设置；工作区与 HOME 下均无 `.qoder/` 目录；`~/.config/QoderCN` 仅含 SharedClientCache；`~/.qoder-cn` 无 skills/ 目录 | 无法确证实际注册目录取值，原生注册**不可实测验证** |
| 3 | 工作区既有 skill 样例（`3rtparty_AS_POC/.cursor/skills/feature-delivery/SKILL.md`、`harness/legacy/trae/skills/review-record/SKILL.md`） | 均为 SKILL.md + YAML frontmatter（name/description，可选 disable-model-invocation）组织 | SKILL.md 格式跨 IDE 通用，显式读取无兼容问题 |
| 4 | `AGENT.md` §10.1 派发对照表 + 本会话自身 | Trae：`Agent` 工具 + `subagent_type`；CodeBuddy：`Task` 工具 + `name` + `mode="acceptEdits"`；本会话即经 IDE 团队派发机制运行的 expert agent（TaskGet/TaskUpdate/SendMessage 可用） | IDE 派发机制在本环境**实际可用**，是 subagent 执行的可靠通道 |

## 2. 采用方案（降级方案，如实记录）

### 2.1 Skill：显式读取调用

- skill 以 `SKILL.md`（frontmatter 必填 `name`/`description`，单行 description ≤1024 字符）组织于 `harness/skills/<skill-name>/`，可附 `scripts/`、`references/`。
- 编排会话在进入某 loop 前**显式 Read 对应 SKILL.md 全文**并按其步骤执行；不依赖 IDE 自动触发。skill 正文只引用 `harness/common/reference/` 单源文档，不复述规则。
- 若日后确证原生注册目录（例如维护者确认 `QODER_CONFIG_DIR` 解析值），可将 `harness/skills/<name>/` 复制或软链到该目录并用 `/skills reload` 验证——届时在本文件追加注记即可，skill 内容无需改动（格式已兼容 builtin creator 规范）。

### 2.2 Subagent：IDE 派发 + 自包含 spawn prompt

- subagent 经当前 IDE 的 Agent/Task 派发机制执行（工具名按 `AGENT.md` §10.1 对照表选择；用错机制会静默降级为只读——原仓 M0 已踩过此坑）。
- **spawn prompt 必须自包含**（追加消息无法打断运行中的 turn）：目标、边界、验证命令、报告格式，以及全部硬约束入口——
  1. `harness/common/reference/hard_constraints.md` 链接（要求 subagent 开工前读取）；
  2. 文件 allowlist（可读/可写路径清单）；
  3. `feature-id` 与 `Requirement file: <requirement-file>` 路径；
  4. 角色定义文件路径（`harness/agents/<role>.md`，Phase 2/3 落地）。
- 单写者纪律：同一工作树同时只有一个 writing subagent；编排器以 `git status`/`git diff` 对照其自报核验（trust but verify）后再关闭并派发下一个。只读 review 批可并行。
- 派发不可用时的兜底：停下报告维护者，经明确批准后才可由主 agent 直接执行（`AGENT.md` §10.1）；或降级为单 agent 顺序执行 loop 步骤 + 独立会话扮演 critic。

## 3. 局限（如实记录）

- **不做 model pinning**：ntas 的按角色钉模型能力放弃；所有角色用会话默认模型。理由：当前 IDE 的 model 字段语义（tier 而非具体模型）不可确证，且方案明确允许放弃。
- **原生注册目录未确证**：见 §1 证据 2；采用显式读取降级方案，功能等价但失去 IDE 自动触发/斜杠命令便利。
- **派发工具名随 IDE 变化**：本适配层不硬编码工具名，以 `AGENT.md` §10.1 对照表 + 实测为准。