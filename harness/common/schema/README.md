# harness/common/schema — 制品 YAML schema（Phase 1 移植）

存放从 ntas-ml `.cursor/common/` 移植的 4 个 IDE 中立 YAML schema：dev-plan、test-plan、self-review、category。

WHY：schema 是制品 CLI 与 loop 各步之间的数据契约，必须域无关、IDE 中立，作为单仓一体化 harness 的底座（吸取 ntas-ml 三仓胶水丢 round 的教训）。本目录当前为占位骨架，Phase 1 落地实际 schema 文件。