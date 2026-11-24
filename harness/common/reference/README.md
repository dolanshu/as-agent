# harness/common/reference — 纪律与契约参考文档（Phase 1 落地）

存放 IDE 中立的纪律与契约文档：

- `hard_constraints.md`（合并版）：ntas-ml 需求完整性/禁读他人对话史/制品只走 CLI/allowlist 纪律 + 3rdparty-as 门禁四步/decide() 纯函数/ADR 注解/SIP 探针实测/证据三元组/保史 append-only/状态回写留维护者 + 新仓 git 纪律（每独立任务自动 commit、message 说明 WHY、可建分支/tag、不 force-push 共享分支、不跳 hook）。
- `loop_step_gating.md`：8 步 loop 的人工 approve 闸门定义。
- artifact 契约与 `anti_patterns.md`：含防噪声新规（符号锚点引用、禁先例式 severity、doc-only finding 上限 minor、误报一次复核通道）。

WHY：纪律文档是 agent-loop 的 hard_constraints 底座，须与代码同仓演化、可追溯；防噪声新规针对 ntas-ml 557 条 findings 中 96% 行号漂移噪声的教训，出生即带。本目录当前为占位骨架。