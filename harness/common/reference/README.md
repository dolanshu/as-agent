# harness/common/reference — 纪律与契约参考文档（Phase 1 落地）

存放 IDE 中立的纪律与契约文档：

- `hard_constraints.md`（合并版，单源）：A ntas-ml 需求完整性/禁读他人对话史（CHEATING）/制品只走 CLI/allowlist 纪律；B 3rdparty-as 门禁四步/decide() 纯函数/ADR 注解/SIP 探针实测/证据三元组/保史 append-only/不重开已裁决项/状态回写留维护者；C 防噪声新规；D 新仓 git 纪律（每独立任务自动 commit、message 说明 WHY、可建分支/tag、不 force-push 共享分支、不跳 hook）。
- `loop_step_gating.md`：loop 大步间的人工 approve 闸门 + 并行执行闸门（IDE 中立化；写步骤单写者串行，只读 review 批可并行）。
- `loop_cli_scripts.md`：9 个 CLI 索引 + `uv run --with pyyaml` 调用约定。
- `loop_step_timing.md` / `loop_final_summary.md`：逐步/逐轮计时与终局 summary（output/ 本地 gitignore；含待回写清单）。
- `dev_artifact.md`：execution/ 制品树契约；`dev_anti_patterns.md`：通用反模式 + 防噪声条目（符号锚点、禁先例式 severity、doc-only 上限 minor、误报一次复核）。

WHY：纪律文档是 agent-loop 的 hard_constraints 底座，须与代码同仓演化、可追溯；防噪声新规针对 ntas-ml 557 条 findings 中 96% 行号漂移噪声的教训，出生即带。组织原则：单源链接——agent/skill 正文只引用本目录文档，不复述规则。

Phase 1 已落地（源：ntas-ml tas_dev/.cursor/common/reference/，只读移植；各文件头部 WHY(port) 注记说明适配点）。test_artifact.md / test_anti_patterns.md 随 Phase 2 test-loop 落地。