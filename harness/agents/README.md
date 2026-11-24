# harness/agents — IDE 适配层（Phase 1 实测后落地）

存放 planner / implementer / reviewer / fixer / critic 角色定义，以及当前 IDE（Qoder/Trae 系）的 subagent 派发适配。

分层原则：schema/CLI/reference/loop 步骤文档全部 IDE 中立，本目录是唯一薄适配层。Cursor 专属机制的替代：model pinning 放弃（记为局限）；hooks 治理改为 sdlc-precheck 脚本 + spawn prompt 内嵌硬约束；`Task(subagent_type=…)` 换成当前 IDE 的 subagent/Agent 派发机制。

并行策略：writing subagent 并行度=1（单写者纪律保留，防同树写冲突）；只读 plan-review/task-review 可并行。

WHY：Phase 1 首个动作是实测当前 IDE 的 skill 注册目录与 subagent 定义语法，适配层路径以实测为准、不预设；若派发不可用，降级为单 agent 顺序执行 loop 步骤 + 独立会话扮演 critic。本目录当前为占位骨架。