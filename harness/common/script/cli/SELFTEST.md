# CLI 全链自测记录（Phase 1 移植验证）

- 日期：2026-11-24
- 环境：linux (WSL2) / uv workspace（8 成员）/ `uv run --with pyyaml python`（PyYAML 经 `--with` 注入，workspace pyproject 未改动）
- 复跑：`bash harness/common/script/selftest.sh`（任意 CWD 均可；脚本自定位仓根）
- 沙箱：`<仓根>/tmp/selftest.$$`，内含独立 `execution/` 树，trap EXIT 自动清理；真实 `execution/` 零触碰
- 最终结果：**73 passed, 0 failed**（script exit 0）

## 调用约定

所有 CLI 从仓根（或含 `execution/` 的沙箱根）运行——`feature_paths.EXECUTION_DIR` 相对 CWD 解析（源行为原样保留，见 `../common/feature_paths.py` WHY(port) 注记）。统一入口：

```
uv run --with pyyaml python harness/common/script/cli/<name>.py …
```

## 分节结果

| # | 覆盖 | 结果 |
|---|------|------|
| 1 | 9 个 CLI `-h` 契约（exit 0） | 9/9 PASS |
| 2 | append_task dev-plan：cat-a/C01、cat-b/C02 自动创建；T01–T04 全局连续编号；summary.yaml 机器写入（total: 4） | PASS |
| 3 | append 负分支：自引用 depends_on / 重复 depends_on / 非尾部显式 task_id 均 exit 2 | PASS |
| 4 | find_task：pending 过滤、--task-id 定位、无匹配 exit 1 | PASS |
| 5 | update_status：T01→done（done:true 不变式 + what_is_done_append）；T02→blocked（done:false）；未知 key exit 2 | PASS |
| 6 | update_requirement：T03 task_requirement 原位重写 | PASS |
| 7 | check_plan_quality all / check_review_quality all（空树）exit 0 | PASS |
| 8 | compute_parallel_batches：拓扑分层 `[[T01],[T02,T03],[T04]]`；--max-parallel 1 切为 4 个串行批 | PASS |
| 9 | **依赖环 exit 3 分支**（FEAT-901：T01↔T02）：text 与 json 双格式均 exit 3，text 含 cycle 见证路径，json `"error":"cycle"` | PASS |
| 10 | self-review 链：新建 block（2 findings，severity 前缀）→ 追加单 finding → finding_index 定位 done → exact-match 定位 disagreed → index/match 同传 exit 2 → lint 绿 → summary total_findings: 3 | PASS |
| 11 | test-plan 链：addressed_requirement/test_case_reference 必填校验（空列表 exit 2）；passed_commit 自动 none；规则 1 none→真实 SHA（git log -n1 -- Makefile 取证，--passed-commit-repo 指向本仓）；不存在 SHA exit 2；缺 --passed-commit-repo exit 2 | PASS |
| 12 | renumber：不带 --fix-id-gap 为 opt-in no-op（exit 0 + skipped 提示）；带 --fix-id-gap 关闭空洞（T02→T01、T03→T02），review 孪生文件同步改名 + 内层 task_id 重写；back-fill 例外（review 侧补建 T02 block）验证 | PASS |
| 13 | count_diff_lines：对真实仓 base-r2612-e254292..HEAD 只读统计，total=6356 ≥ ex_ut=6356 ≥ ex_ut_ex_comment=5649 | PASS |
| 14 | unwrap_md：--check 有变更 exit 1 → 重写 exit 0 → --check 干净 exit 0；段落合并、fence 保真 | PASS |

## 过程注记

- 首轮 71/72：唯一 FAIL 是测试预期错误——renumber 不带 `--fix-id-gap` 按源设计返回 0（opt-in no-op），并非 exit 2。已修正 selftest.sh 预期为 exit 0 + skipped 消息断言；CLI 行为本身与源一致，未改动。
- 环构造方式：先 append T01 depends 悬空 T02（append 只做形状校验，悬空降级为 batches warning），再 append T02 depends T01 闭环——同时验证了悬空容忍与环检测两条路径。
- passed_commit 规则 2/3（失效 SHA 覆盖、committer-date 新者胜）由 `common/task_updates.apply_passed_commit` 实现并随源移植，本轮覆盖规则 1 与非法 SHA 拒绝；规则 2/3 的多 commit 场景留待 Phase 2 test-loop 集成测试。

## 补记：2026-11-25 复跑（Task #9 文档补齐前验证，append-only，不改写上方 Phase 1 记录）

- 日期：2026-11-25
- 环境：linux (WSL2, Ubuntu 22.04) / uv workspace（8 成员）/ bash；脚本自定位仓根，仓内 `tmp/` 一次性沙箱运行，真实 `execution/` 零触碰（自测后 `git status` 干净）
- 复跑命令与结果（两脚本 exit 0）：
  - `bash harness/common/script/selftest.sh` → **85 passed, 0 failed**
  - `bash harness/skills/critic/scripts/selftest_archive_round.sh` → **34 passed, 0 failed**
- 与 Phase 1 记录（73 checks / 9 CLI）的差异：分节结构仍为 14 节、编号一致，断言总数 73 → 85；增量来自后续批次增强——第 1 节现已含 archive_round `-h` 探针与 F3 exit-3 契约断言（本节 14 checks）；archive_round 全链 34 checks 由上方独立自测脚本记录（Phase 3 新增，Phase 1 时不存在）。
- 动态数字漂移注记：第 13 节 count_diff_lines 本轮实测 `total=12263 ex_ut=12263 ex_ut_ex_comment=11435`（Phase 1 记录为 6356/6356/5649）——该节对真实仓按 `git diff <base>..HEAD` 只读统计，数字随 HEAD 谱系自然增长，非回归。
- 现场观察（只记录不改动，selftest.sh 不在本任务修订范围）：selftest.sh 第 1 节标题仍写 "all 9 CLIs"，而该节实际已覆盖全部 10 个 CLI 的 `-h` 契约（archive_round 经末尾探针 + exit-3 grep 断言单独验证），属标题字样滞后，留待下次触碰该脚本时顺手修正。