# harness/legacy — 旧 agent 流程资产归档（只读备查）

本目录归档自源仓 `3rdparty-as`（R2612 @ e254292）快照中的人工流程编排资产，2026-11-24 由 `git mv` 移入：

- `trae/`：原 `.trae/`（rules/hard-rules、rules/review-adjudication、skills/context-handoff、skills/review-record）。
- `codebuddy/`：原 `.codebuddy/`（agents/deploy-executor、rules/hard-rules；`teams/` 为会话状态，保持 gitignore 不入库）。

WHY：新仓以 `harness/` 下的 IDE 中立 agent-loop 编排替代旧的人工流程资产；旧资产移出主路径但保留备查（保史纪律），不再作为派发入口。新编排见 `harness/skills/dev-loop`（Phase 2 落地）与 `AGENT.md` §10 修订注记。