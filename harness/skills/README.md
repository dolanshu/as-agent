# harness/skills — loop 编排 skill（Phase 2 起逐步落地）

规划中的 skill（IDE 中立文档 + 薄适配）：

- `dev-loop/`：8 步编排（Setup→Solution→Plan→Plan-Review 多轮→Implement→Task-Review 多轮→Fix→Summary），域词按方案第四节映射表替换（FEAT-NNN/REQ-*、pytest 分层、Adjudication 表等）。**Phase 2 落地，是当前 AGENT.md §10 派发对照表指向的 loop 编排入口。**
- `test-loop/`：pytest 分层版（unit/contract/integration/e2e），暂缓到 Pilot B 之后。
- `build-verify/`：make gate → gate-strict → chart/alert-check → test-e2e → m2-native 验证链 + PASS-/FAIL- 证据落盘。
- `critic/`：feature 无关评审（gap 表 + Adjudication 格式 + 证据三元组），Phase 3 落地。
- `sdlc-precheck/`：uv 成员/native 可构建/execution 干净/分支确认预检。

WHY：单仓一体化编排，避免 ntas-ml 跨仓人工拷贝丢 round 的问题；skill 文档保持 IDE 中立，IDE 差异收敛到 harness/agents/ 适配层。本目录当前为占位骨架。