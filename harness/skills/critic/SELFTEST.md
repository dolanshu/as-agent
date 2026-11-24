# archive_round.py 定向自测记录（Phase 3，2026-11-24）

WHY：`archive_round.py` 是 critic round 的归档入口（Summary 后、critic 前），快照完整性与保史拒绝是 critic 可比性的地基；按任务隔离规则只做定向自测，不跑 make gate / 全量 pytest（Phase 2 并行工作中）。

## 复跑

```bash
bash harness/skills/critic/scripts/selftest_archive_round.sh
```

一次性沙箱落 `<repo>/tmp/archive-round-selftest.$$`（gitignored，trap 自动清理），真实 `execution/` 零触碰。调用约定与既有 CLI 一致：沙箱根含自己的 `execution/` 树，CWD=沙箱根（`feature_paths.py` WHY(port) 约定）；`harness_commit` 取 `git rev-parse --short HEAD`（沙箱在本仓内，解析到本仓 HEAD）。

## 结果：34 passed, 0 failed（2026-11-24，harness HEAD 83d2279 时点）

| 组 | 覆盖 | 结果 |
|---|---|---|
| 1. -h 契约 | exit 0；epilog 含 exit 3 保史拒绝条款 | 2 PASS |
| 2. 自动 round001 | 四目录快照齐全；task/summary 文件逐字节一致；`.append_task.lock` sidecar 被排除；meta 八字段逐一断言（feature_id / round=1 / requirement_version / ide_model=unpinned / date=当日 / source_paths / harness_commit==git HEAD / file_counts） | 13 PASS |
| 3. 自动递增 | 第二次自动归档 → round002，meta round=2 | 3 PASS |
| 4. 保史拒绝 | `--round 1` 重复 → exit 3；拒绝后 round001 全文件 md5 不变；自动递增不碰撞 → round003 | 4 PASS |
| 5. 显式参数 | `--round 5 --model probe-model --req-version req-v4` → round005，三字段如实记录 | 4 PASS |
| 6. 错误分支 | `--round 0` → exit 2；feature 目录缺失 → exit 2；dev_self_review 缺失 → exit 2 | 3 PASS |
| 7. 可选目录 | 无 test_plan/test_self_review 的 dev-only feature：归档成功、stdout 报 skipped、快照不造假目录、meta 不列缺席目录 | 5 PASS |

## 契约摘要（完整契约见 `archive_round.py` 模块 docstring；`-h` 为摘要 + exit codes，F3）

- 入口：`uv run --with pyyaml python harness/common/script/cli/archive_round.py --feature-id FEAT-NNN --req-version VER [--round N] [--model NAME]`（从仓根）。
- 快照：`dev_plan/` + `dev_self_review/` 必需；`test_plan/` + `test_self_review/` 存在才快照；排除隐藏项 / `*.lock` / `__pycache__`。
- 保史：round 目录已存在 → exit 3 拒绝，**无 --force**；自动递增在 feature 级 flock（`.archive_round.lock`）内计算，并发归档串行化。
- exit：0 成功 / 2 用法与运行时错误（含锁超时、git 失败）/ 3 重复 round 拒绝。
- meta：`round_meta.yaml` 记录 feature_id、round、requirement_version、harness_commit（自动）、ide_model（缺省如实记 `unpinned`）、date、source_paths、file_counts。

## 已知边界（如实记录）

- flock 为单机 advisory 锁（与既有 CLI 同模型，多主机 NFS 不在范围）。
- `harness_commit` 取运行时 CWD 所在仓 HEAD；沙箱自测依赖沙箱位于本仓内这一事实。
- 快照排除 `*.lock` 与隐藏项是有意的（进程状态非 round 内容）；如未来制品引入其他隐藏文件需重新评估该规则。