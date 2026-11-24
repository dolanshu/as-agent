# harness/ — agent-loop 编排底座（普通目录，非 uv workspace 成员）

先例：scripts/、tools/ 同为非成员工具目录。harness/ 不声明 pyproject、不参与 make gate 的 ruff/mypy 成员检查，但受守护测试与工程纪律约束。

- `common/schema/`：4 个制品 YAML schema（Phase 1 移植）。
- `common/script/cli/`：9 个域无关 mutating CLI（Phase 1 移植）。
- `common/reference/`：合并版 hard_constraints、loop 闸门、artifact 契约、anti_patterns。
- `skills/`：dev-loop / test-loop / build-verify / critic / sdlc-precheck（Phase 2 起落地）。
- `agents/`：IDE 薄适配层与角色定义（Phase 1 实测后落地）。
- `legacy/`：原 .trae/.codebuddy 资产归档（只读备查）。

WHY：单仓一体化 harness，吸取 ntas-ml 三仓胶水教训；loop 编排入口为 `harness/skills/dev-loop`（Phase 2 落地），派发对照见 AGENT.md §10 修订注记。