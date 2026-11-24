# harness/ — agent-loop 编排底座（普通目录，非 uv workspace 成员）

先例：scripts/、tools/ 同为非成员工具目录。harness/ 不声明 pyproject、不参与 make gate 的 ruff/mypy 成员检查，但受守护测试与工程纪律约束。

- [`RUNBOOK.md`](RUNBOOK.md)：操作手册（预检→loop→证据→归档→审计→复盘→git 纪律；已知局限与对策；维护者闸门）。
- [`DATA_CONTRACT.md`](DATA_CONTRACT.md)：制品数据契约（execution/ 布局、schema 引用、状态机、CLI 唯一写入通道、round_meta、产物双轨、gitignore 边界）。
- `common/schema/`：4 个制品 YAML schema（Phase 1 移植）。
- `common/script/cli/`：10 个域无关 CLI（Phase 1 移植 9 个 + Phase 3 archive_round）。
- `common/reference/`：合并版 hard_constraints、loop 闸门、artifact 契约、anti_patterns。
- `skills/`：dev-loop / build-verify / critic / sdlc-precheck（test-loop 留待后续批次）。
- `agents/`：IDE 薄适配层与角色定义（Phase 1 实测后落地）。
- `legacy/`：原 .trae/.codebuddy 资产归档（只读备查）。

WHY：单仓一体化 harness，吸取 ntas-ml 三仓胶水教训；loop 编排入口为 `harness/skills/dev-loop`（Phase 2 落地），派发对照见 AGENT.md §10 修订注记。