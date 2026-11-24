# harness/common/script/cli — 制品 mutating CLI（Phase 1 移植）

存放从 ntas-ml 移植的 9 个域无关制品 CLI：find、append、update_status、update_requirement、compute_parallel_batches、check_plan_quality、check_review_quality、count_diff_lines、unwrap_md（stdlib + PyYAML，flock 锁 + 状态机 + 拓扑并行分批 + 质量 lint）。

WHY：制品只允许经 mutating CLI 写入（hard constraint），保证状态机与并发安全；CLI 是 loop 各步唯一的制品写入通道。后续按域化需要新增 archive_round.py（round 一键快照）。本目录当前为占位骨架，Phase 1 落地并逐个 `-h` 与最小样例自测。