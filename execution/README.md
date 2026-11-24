# execution/ — agent-loop round 制品区

结构（Phase 2 起逐步填充）：

- `requirement/`：输入需求（引用 docs/requirements/req-*，FEAT/REQ 作 slug）。
- `<FEAT-NNN>/dev_plan/`、`<FEAT-NNN>/dev_self_review/`：制品只经 harness/common/script/cli 的 mutating CLI 写入。
- `<FEAT-NNN>/roundNNN/`：critic 归档快照 + self_critic.md + retro.md（同仓免拷贝，archive_round.py 一键快照并记录可比性字段：需求版本/harness commit/模型/日期）。

WHY：单仓一体化保存 loop 全过程制品，避免 ntas-ml 跨仓人工拷贝丢 round。大制品（`*.zip`、round 快照中的对话 dump）已加入 `.gitignore`（见其 WHY 注记）：结构化制品入库可审计，原始大载荷留本地。结论性产物仍按原仓纪律落 docs/handoff、docs/reviews、docs/acceptance/artifacts。