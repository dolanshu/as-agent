# harness/skills — loop 编排 skill（Phase 2 起逐步落地）

规划中的 skill（IDE 中立文档 + 薄适配）：

- `dev-loop/`：8 步编排（Setup→Solution→Plan→Plan-Review 多轮→Implement→Task-Review 多轮→Fix→Summary），域词按方案第四节映射表替换（FEAT-NNN/REQ-*、pytest 分层、Adjudication 表等）。**Phase 2 落地，是当前 AGENT.md §10 派发对照表指向的 loop 编排入口。**
- `test-loop/`：pytest 分层版（unit/contract/integration/e2e），暂缓到 Pilot B 之后。
- `build-verify/`：make gate → gate-strict → chart/alert-check → test-e2e → m2-native 验证链 + PASS-/FAIL- 证据落盘。
- `critic/`：feature 无关评审（gap 表 + Adjudication 格式 + 证据三元组），Phase 3 落地。
- `sdlc-precheck/`：**已落地（Phase 1）**。loop 开始前只读预检：分支/base tag、uv workspace 成员与 sync 状态、execution/<feature> 干净或续跑状态、make gate 可跑（干跑）、feature-id/REQ 登记。入口 `sdlc-precheck/SKILL.md` + `scripts/precheck.py`，结构化报告 verdict READY / READY-WITH-WARNINGS / BLOCKED（exit 0/0/1，用法错误 2）。

WHY：单仓一体化编排，避免 ntas-ml 跨仓人工拷贝丢 round 的问题；skill 文档保持 IDE 中立，IDE 差异收敛到 harness/agents/ 适配层。除 sdlc-precheck 外本目录仍为占位骨架。

## 落地验证记录（append-only）

- 2026-11-24 sdlc-precheck 干跑（Phase 1，从仓根，`uv run --with pyyaml`）：
  - FEAT-001 → 6 项全 PASS，verdict READY，exit 0。
  - FEAT-999（未登记）→ feature_registered FAIL，verdict BLOCKED，exit 1。
  - FEAT-999 `--req REQ-NF-19` → REQ 引用路径 PASS，verdict READY，exit 0。
  - `--json` → 结构化 {feature_id, timestamp, verdict, checks} 输出正常。
  - 非仓根运行 → exit 2 用法错误。
  - 临时 fixture execution/FEAT-001/（测后已清理）：无 summary.yaml → WARN 状态不明；有 summary.yaml → WARN RESUME（报 total=4 status={pending:2, done:2}），verdict READY-WITH-WARNINGS，exit 0。