# DATA_CONTRACT — execution/ 制品与结论性产物的数据契约（Phase 5 固化，2026-11-24）

以现状实测为准的制品契约索引。**schema 正文不复述**：字段语义、不变式、状态机的权威单源是 `harness/common/schema/*.schema.yaml`（生成/变更/审计任何制品前重读）；本文件只固化目录布局、写入通道、可比性字段、双轨产物命名与 gitignore 边界。操作序列见 [`RUNBOOK.md`](RUNBOOK.md)。

---

## 1. execution/ 目录契约

树布局权威单源：[`dev_artifact.md`](common/reference/dev_artifact.md)（含锁 sidecar 注记）。要点：

```
execution/requirement/<feature-id>-req.md   # 约定俗成的输入位置（推荐而非强制文件名）；
                                            # dev-loop 默认直接引用 docs/requirements/req-*.md + prd.md，
                                            # 不复制；实际路径以 Step 0 捕获的 <requirement-file> 为准
execution/<feature-id>/
    solution.md                             # Step 1 可选产物（planner 唯一可写）
    dev_plan/                               # 计划树：<category>/category.yaml + task_T<NN>.yaml
    dev_self_review/                        # 自评审树：镜像目录名，无 category.yaml，findings 列表
    test_plan/ test_self_review/            # test-loop 对应树（如启用）
    round<NNN>/                             # archive_round 冻结快照 + round_meta.yaml；
                                            # retro.md / self_critic.md 归档后追加（不改写快照）
```

- `task_id` 是 **loop-dir 全局连续编号**（T01…，跨 category 不重置）；category 纯组织分组，不构成 id 命名空间。
- `round<NNN>` 零填充 ≥3 位；快照与追加物（retro/self_critic）append-only，commit 分离。

## 2. schema 引用（单源，生成/变更/审计前重读）

| 制品 | schema |
|---|---|
| `dev_plan/<cat>/category.yaml` | [`category.schema.yaml`](common/schema/category.schema.yaml) |
| `dev_plan/<cat>/task_T<NN>.yaml` | [`dev-plan.schema.yaml`](common/schema/dev-plan.schema.yaml) |
| `dev_self_review/<cat>/task_T<NN>.yaml`（与 test-loop 共享；含 severity 前缀契约与 **Rubric 单源**，F11） | [`self-review.schema.yaml`](common/schema/self-review.schema.yaml) |
| `test_plan/<cat>/task_T<NN>.yaml` | [`test-plan.schema.yaml`](common/schema/test-plan.schema.yaml) |

## 3. 状态机（正文见 schema，此处只列词汇与耦合）

- **plan task**：`pending → done | blocked`；不变式 `status=done ⇔ done=true`（pending/blocked ⇔ false）。归一化：`check_plan_quality.py status`。
- **finding**：`pending → done | blocked | disagreed`（disagreed 保留给 review-fix 角色，经一次复核通道裁决）；同样 done 耦合。归一化：`check_review_quality.py status`。
- **审计轨迹**：`what_is_done` append-only；每轮以 `--- round N (YYYY-MM-DD) ---` 分隔首行开始（N 递增）。WHY(F4)：`update_status.py` 对缺失分隔首行的 append **自动生成**该头（N=既有 round 数+1，本地日期）；显式头原样通过（向后兼容）；空串 no-op。契约正文：`update_status.py` 模块 docstring SEPARATOR 段。
- **HARD-RULE 机器行**（reviewer/fixer Final Report → 编排器唯一读取通道）：`max_finding_severity = critical|major|minor|none`、`append_recommendation_count = N`、`reassign_recommendation_count = N`；critic 为 `max_gap_severity = P0|P1|P2|none`。收敛矩阵正文：step-3 / step-5 文件。

## 4. CLI 唯一写入通道

**禁手改** `execution/` 四树内任何 YAML（含机器管理的 summary.yaml）——hard_constraints 块 A。索引与调用约定单源：[`loop_cli_scripts.md`](common/reference/loop_cli_scripts.md)。

- 调用：从仓根 `uv run --with pyyaml python harness/common/script/cli/<name>.py …`（`execution/` 相对 CWD 解析，`feature_paths.py` WHY(port)）。
- 契约口径（WHY(F3)）：`-h` = 紧凑摘要 + EXIT CODES 逐字 + 全契约指针；**完整契约 = 模块 docstring**（文件读取不截断），首用前通读。
- 10 CLI：`find_task` / `append_task` / `update_status` / `update_requirement` / `compute_parallel_batches` / `check_plan_quality` / `check_review_quality` / `count_diff_lines` / `unwrap_md` / `archive_round`。
- **聚合副作用**（WHY(F5)）：每个 mutating CLI 经 `regenerate_after_mutation` 刷新两侧 `summary.yaml` 与 plan 侧各 `category.yaml` 的 `summary:` 块——commit 时必须随任务 explicit paths 带上（角色文件 Final git commit 节）。
- 锁模型：loop-dir 级 `.append_task.lock` / feature 级 `.archive_round.lock` / per-task `<file>.lock`，flock 单机语义（50ms 指数退避、30s 超时、锁文件永不删除）；`--type` 是 loop 绑定标志，混用破坏锁命名空间。
- 自测：`bash harness/common/script/selftest.sh`（全链）；断言记录 [`SELFTEST.md`](common/script/cli/SELFTEST.md)。

## 5. round_meta 可比性字段（archive_round.py 自动生成）

契约单源：`archive_round.py` 模块 docstring（WHAT IT DOES / OUTPUT 段）。字段（插入序保持）：

| 字段 | 语义 |
|---|---|
| `feature_id` / `round` | 定位快照 |
| `requirement_version` | `--req-version` 自由字符串（版本号 / 路径 / `<path>@<commit>`），跨需求修订可比 |
| `harness_commit` | `git rev-parse --short HEAD` 自动捕获，跨 harness 版本可比（注意：纯数字短 SHA 会被 PyYAML 加引号保字符串） |
| `ide_model` | `--model` 或字面量 `unpinned`（本仓无 model pinning，如实记录） |
| `date` | YYYY-MM-DD |
| `source_paths` / `file_counts` | 快照来源与文件数（test_* 缺席记 skipped，绝不伪造） |

覆盖拒绝：目标 round 目录已存在 → **exit 3，无 --force**；快照排除 `.*`、`*.lock`、`__pycache__`。

## 6. 产物双轨：过程制品 vs 结论性产物

| 轨 | 位置 | 命名/格式 | 纪律 |
|---|---|---|---|
| 过程制品 | `execution/<fid>/…`（plan/review/round 快照/retro/self_critic） | §1 布局 + schema | CLI 唯一写入；append-only；随任务 commit |
| 一次性 summary | `output/dev-loop_<fid>_<loop-start>_summary.md` | [`loop_final_summary.md`](common/reference/loop_final_summary.md) | gitignored，本地即弃，永不入库 |
| 交接/计划文档 | `docs/handoff/YYYY-MM-DD-<slug>.md` | 日期前缀 + kebab-case slug（现存文件实测惯例） | append-only；结论须带证据三元组 |
| 评审记录 | `docs/reviews/YYYY-MM-DD-<feat>-<slug>.md` | 复查轮 `-round2` 后缀**并存**；8 列 Adjudication 表（权威：`harness/legacy/trae/rules/review-adjudication.md`） | 裁决/签字留维护者 |
| 验收证据 | `docs/acceptance/artifacts/<batch>/<date>/` | **守护正则**（`tests/test_evidence_discipline.py` EVIDENCE_NAME，逐字）：`^(PASS\|FAILCLOSED\|FAIL)-[a-z0-9-]+(-sample)?-\d{4}-\d{2}-\d{2}\.txt$` | 文件名即裁决；FAIL/FAILCLOSED 正文非空真实 transcript；环境实测具名（env-probe）；索引行标 "Not pass evidence"；tally 自指规程见 build-verify Evidence protocol 第 5 条（F7/F13） |

四层证据机制与三元组正文单源：[`build-verify/SKILL.md`](skills/build-verify/SKILL.md) Evidence protocol。

## 7. gitignore 边界（仓根 .gitignore 实测）

| 规则 | 语义 |
|---|---|
| `execution/**/*.lock` | WHY(F2)：flock sidecar 0 字节、无审计价值、永不入库；已入库的 8 个历史锁文件经 `git rm --cached` 移出索引（历史保留，磁盘保留）。**范围仅 execution/**——仓根 `uv.lock` 是真依赖锁文件，保持 tracked |
| `execution/**/*.zip`、`execution/**/round*/**/conversation*`、`execution/**/round*/**/*dump*`、`execution/**/conversations/` | 大二进制/可再生载荷不入史（结构化 plan/review/retro 保持 tracked） |
| `output/` | loop 一次性 summary 本地即弃 |
| `tmp/` | 自测/干跑一次性沙箱 |
| `artifacts/` + `!docs/acceptance/artifacts/` | 本地捕获物忽略，但**验收证据目录显式反排除**（证据必须入库） |

新增 ignore 规则须一次性、经批准、注释 WHY；不得借 ignore 掩盖应入库的制品。