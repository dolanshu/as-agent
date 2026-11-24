# Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.

# 交付物白名单（delivery-manifest）

依据：`docs/handoff/2026-11-03-r2612-phase2-deploy-plan.md` §6-D5。
路径均为仓库相对路径。白名单分级：应交付 / 不交付 / 灰区处理。

## 一、应交付

| 仓库相对路径 | 说明 |
| --- | --- |
| docs/delivery/install-guide.md | 安装指南 |
| docs/delivery/airgap-package.md | 离线打包与导入说明（含 D6 实测补注） |
| docs/operations/rollback-playbook.md | 回滚手册 |
| docs/product/version-lifecycle.md | 版本生命周期说明 |
| docs/operations/alerting.md | 告警运维说明（D2 新建） |
| docs/delivery/preflight.sh | 部署前预检脚本（交付物 3.1；D6 实测 PASS=8 FAIL=0） |
| docs/delivery/scripts/bundle-images.sh | 离线镜像打包脚本（D6 实测全链跑通） |
| docs/delivery/scripts/load-images.sh | 离线镜像导入脚本（D6 修复双前缀缺陷后实测跑通） |
| docs/delivery/scripts/images.txt | 镜像清单（bundled profile：2 产品镜像 + postgres:12.22 + redis:7-alpine） |

## 二、不交付（内部工作文档，保留在仓库、不进入交付包）

| 仓库相对路径 | 说明 |
| --- | --- |
| docs/handoff/ | 批次交接记录（含本摘要所依据的执行计划） |
| docs/reviews/ | 评审记录 |
| docs/acceptance/artifacts/ | 验收证据原始工件 |
| docs/agents/ | agent 执行纪律文档 |
| AGENT.md | agent 纪律 |
| docs/plan.md | 内部总计划 |
| docs/next-release-v1.1-plan.md（及 next-release-*.md） | 下版本排期记录 |
| docs/product/product-packaging-plan.md | 产品包装内部计划 |

## 三、灰区处理

| 仓库相对路径 | 处理方式 |
| --- | --- |
| docs/architecture/ | 给摘要精选版：仅收录面向部署/运维的架构结论，不带内部裁决过程 |
| docs/requirements/ + docs/acceptance/test-plan.md | 给摘要精选版：仅收录对外承诺的需求条目与验收口径 |
| docs/known-issues/ | 脱敏汇总：去除内部环境与裁决细节后汇总已知问题 |
| docs/product/ne-datasheet.md | 随 product-packaging-plan.md 第三批定（容量值受 O1 停线约束，不得提前填数） |
