# harness/common/script/cli — 制品 mutating CLI（Phase 1 移植 9 个 + Phase 3 archive_round）

存放 10 个域无关制品 mutating CLI：find_task、append_task、update_status、update_requirement、compute_parallel_batches、check_plan_quality、check_review_quality、count_diff_lines、unwrap_md（Phase 1 自 ntas-ml 只读移植）+ archive_round（Phase 3 落地，round 一键快照）。共性：stdlib + PyYAML，flock 锁 + 状态机 + 拓扑并行分批 + 质量 lint + round 快照归档。

WHY：制品只允许经 mutating CLI 写入（hard constraint），保证状态机与并发安全；CLI 是 loop 各步唯一的制品写入通道。

已落地 10 个 CLI（Phase 1 移植 9 个 + Phase 3 新增 archive_round；`../common/` 10 个依赖模块；源：ntas-ml tas_dev/.cursor/common/script/，只读移植，archive_round 为本仓新增）。调用约定：

- 从仓根运行（`execution/` 相对 CWD 解析，见 `../common/feature_paths.py` 的 WHY(port) 注记）。
- 统一入口：`uv run --with pyyaml python harness/common/script/cli/<name>.py …`（workspace 成员不依赖 PyYAML，故用 `--with` 临时注入，不改 pyproject）。
- 每个 CLI 的完整契约见其模块 docstring（.py 文件头部，用文件读取通读）；`-h` 输出摘要 + exit codes + 全契约指针（WHY(F3)：防 IDE 终端截断长 -h 输出，见 FEAT-001 retro）。全链自测记录见 [SELFTEST.md](SELFTEST.md)，复跑：`bash harness/common/script/selftest.sh`。
- 纪律与步骤闸门引用单源：`harness/common/reference/hard_constraints.md`、`loop_cli_scripts.md`。