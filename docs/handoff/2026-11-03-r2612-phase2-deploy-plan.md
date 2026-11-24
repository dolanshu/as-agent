<!--
Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-->

# R2612 Phase 2 Deploy 执行计划

> **性质**：执行计划草案。不做启动授权、不做里程碑签署、不改 status word、不 bump VERSION、不 git commit。
> **上游**：`R2612_Cont.md`（18 项人话摘要）、`2026-10-29-r2612-cont-execution-plan.md`（E9–E17 批次映射；§0-3 为 D4 resources 裁决来源）、`R2612_Struct_Plan.md` §7（E1–E8 已完成）。
> **本文聚焦**：Phase 2 中与 **deploy/ 目录直接相关** 的可落地项，按执行顺序切分为 **D1–D6** 六个子批次（D6 = 远端离线部署验证）。§0 给出最终目标与验收口径，§1 给出本计划在 Phase 2 全景中的位置，§2 划清「先决环境条件」与「项目交付边界」。
> 证据采集：2026-11-03，全部来自仓库文件系统、git 索引与文件原文直接检查；远端环境事实来自 `jd-jump` 实机检查（同日）。

---

## 0. 最终目标与验收口径

**目标（一句话）**：Phase 2 Deploy 侧完成后，用**正式离线打包链**（交付物 3.2：`bundle-images.sh` → 媒体 → `load-images.sh`）把 chart 0.2.0 打成 airgap 包，并**从零、离线**部署到一台干净 Linux 主机（远端 kind 承载），`helm install` 一次性部署 AS + config-service + NetworkPolicy，两 Pod 均 Ready（含 resources 与 startupProbe），`values.yaml` / `values-onprem.example.yaml` / `Chart.yaml` 三者完全对齐，alert 规则语法绿（数据面依赖 X1 scrape 接线，另行推进）。

**验收清单**（全部满足即达标，缺一即未完成）：

| # | 验收项 | 证据形态 |
|---|---|---|
| 1 | 五份 stale 文档无未标注旧值 | D1 出口检查 |
| 2 | alert 规则语法绿、X1 依赖标注落盘 | `make alert-check` + 复核记录 |
| 3 | NetworkPolicy 有 Egress、Ingress 已收紧，渲染通过 | `make chart-check` + `kubectl --dry-run=client` |
| 4 | 两个 deployment 均有 resources + 探针（AS 用 `httpGet /health` startupProbe） | 渲染产物检查 |
| 5 | chart 0.2.0 经**正式打包链**（3.2）产出 airgap 包，远端 checksum 校验 + `load-images.sh` 导入 + `helm install` 后 rollout Ready | **D6** 远端执行记录（含 `SHA256SUMS` 校验输出） |
| 6 | HPA 70% 有 resources requests 分母；三份 chart 文件版本对齐 | D5 复核记录 |
| 7 | `make gate` / `make gate-strict` 全绿 | 门禁输出 |

> **口径声明**：验收项 #5 只证明「装得上、跑得起来」。远端机 2C/1.9GB+swap，**性能与资源数据一律不作数**（沿用 2026-10-29 执行计划 §0-3 的「目标环境复测」注）；真实客户集群的首次部署验证归属外部硬依赖「真实集群引流」批次，不在本计划内冒充完成。

---

## 1. Phase 2 全景与本计划的位置

Phase 2（E9–E12）各侧与本计划的关系：

```text
E9  五份 stale 文档补注        ── deploy/交付文档部分 → 本文 D1
E10 M5D-1 告警语义 + X1 标注   ── deploy/alerts 部分 → 本文 D2
E10 M5D-4 NetworkPolicy        ── 本文 D3
E10 M5D-5 resources+probe      ── 本文 D4
E10 M5D-2 scale-down guard     ── 代码侧 downscale_guard.py，不在本文
E10 M5D-3 OTLP 可观测丢弃      ── 代码侧 telemetry/__init__.py，不在本文
E11 PG15 AmbiguousFunction     ── 代码侧 audit_store.py，不在本文
E12 B2/B3 requirement + ADR    ── docs/requirements/、docs/architecture/adr/，不在本文
外部硬依赖 7 项                ── 运营商 PKI / 客户 K8s / 双站点 / 生产 HA /
                                  真实集群引流 / 真实集群备份 / X1 scrape 接线；
                                  全部停线（§8-1），不在任何本地批次推进
D6 离线打包 + 部署端到端验证    ── 本文自设批次：把 §0 验收项 #5 从纸面推断变成实测；
                                  同时对交付物 3.1（preflight）/ 3.2（airgap 包）做首次端到端实测
```

**读者须知**：本文只是 E9/E10 的 deploy/ 切片，不覆盖 Phase 2 其它侧；D5（复核登记）完成后，Phase 2 Deploy 侧即视为收口，剩余工作全部归属代码侧批次与外部硬依赖。

---

## 2. 环境要求：先决条件与项目交付边界

### 2.1 边界总表（什么是环境必须给的，什么是项目 cover 的）

| 类别 | 内容 | 提供方 / 载体 |
|---|---|---|
| **项目 cover（交付物内提供）** | Helm chart（templates / values / values-onprem.example） | `deploy/helm/` |
| | 容器镜像与离线传输产物（`bundle-images.sh` 产 `images/*.tar` + `load-images.sh` 导入） | `docs/delivery/scripts/` + `docs/delivery/airgap-package.md` |
| | 离线安装流程与前置核对单 | `docs/delivery/install-guide.md`（D1 补注时核对覆盖度） |
| | NetworkPolicy / HPA / probes / resources 配置 | `deploy/helm/templates/` |
| | alert 规则文件（数据面等 X1） | `deploy/alerts/` |
| | 部署验证 harness（kind 集群编排脚本） | `deploy/kind/` |
| | 回滚手册 | `docs/operations/rollback-playbook.md` |
| | 客户交付文档集（按 `delivery-manifest.md` 白名单：手册 + 架构/验收摘要精选版 + known-issues 脱敏汇总） | `docs/delivery/delivery-manifest.md`（D5 动作 5 产出） |
| **先决环境条件（环境必须满足，项目不负责提供，缺失即阻塞）** | x86_64 Linux 主机，内核 ≥ 5.x，Docker ≥ 24（cgroup v2 + overlay），或等价客户 K8s 集群 | 客户 / 验证机 |
| | 磁盘 ≥ 20G 可用；内存 ≥ 2G（**验证机不足 2G 时加 swap 可跑，但资源数据不作数**；客户环境按下限或以上） | 客户 / 验证机 |
| | 外部 PG 15 Service（生产 chart 默认 `stateStores.enabled=false`，不捆绑 PG）；验证场景可用 bundled `postgres-0`（ADR-0026）替代 | 客户运维给定 |
| | 外部 Redis Service | 客户运维给定 |
| | OTLP collector 目标地址（若启用 OTLP，egress 用） | 客户运维给定 |
| | TLS 证书（运营商 PKI，外部硬依赖，停线） | 客户 / 运营商 |
| | 镜像投递通道（airgap 包物理/网络投递） | 客户 / 交付流程 |
| **一次性准备（仅验证环境，非交付流程）** | kind / kubectl / helm 二进制（`dl.k8s.io`、`kind.sigs.k8s.io` 已实测可达） | D6 前置动作 |

> **关键区分**：交付流程本身**不需要公网**——工具链下载只发生在「验证机准备」阶段，不是 install-guide 的一部分；客户环境按 airgap 通道走（镜像 tar 包 + load 脚本）。这与维护者裁决一致：真实环境大概率不通公网，离线通道即主通道。

### 2.2 本地验证环境（D1–D4 门禁运行前提）

| 项 | 要求 | 证据 / 来源 |
|---|---|---|
| 测试容器四件套 | `as-m4b8-dev-postgres-1`（55432）、`as-redis-test`（6379）、`as-pg-logical-test`（55433）、`as-pg15-test`（55434），`restart=unless-stopped` | `docs/environments.md` §7 |
| make 门禁 | `make gate` / `gate-strict` / `chart-check` / `alert-check` 可用 | §7 验证链 |

### 2.3 远端验证环境（jd-jump，2026-11-03 实机检查）

| 项 | 事实 | 评估 |
|---|---|---|
| 主机 | 京东云 ECS `lavm-xkztzcybca`（ssh 别名 `jd-jump`），root 直登 | ✅ |
| OS / 内核 | Ubuntu 22.04.3，5.15，x86_64 | ✅ kind 支持范围 |
| CPU / 内存 / swap | 2C / 1.9G / **无 swap（D6 前置加 2G）** | ⚠️ 内存不升配（维护者裁决），swap 方案；资源数据不作数 |
| 磁盘 | 26G 可用 | ✅ |
| Docker | 29.8.0，overlayfs + cgroup v2 | ✅ |
| 内核前提 | overlay 已加载、ip_forward=1 | ✅ |
| kind / kubectl / helm | 未装（D6 前置补齐） | 下载源已验证可达 |
| 公网 | Docker Hub 直连**不通**；daemon.json 三个 mirror 全失效（`hello-world` 拉取即失败）；`dl.k8s.io` / `kind.sigs.k8s.io` / `ghcr.io` 可达 | **离线通道为唯一可靠镜像通道**（维护者裁决确认，且等价 airgap 实测） |

---

## 3. Phase 2 Deploy 范围界定

| 来源批次 | 项号 | 内容 | 是否涉及 deploy/ | 纳入本计划 |
|---|---|---|---|---|
| E9 | §13 五份 stale 文档补注 | delivery/airgap-package.md、install-guide.md、rollback-playbook.md | ✅ 是 | **D1** |
| E10 | M5D-1 告警规则表达式/阈值语义修正 + 标注 X1 依赖 | deploy/alerts/as-alerts.yaml | ✅ 是 | **D2** |
| E10 | M5D-4 NetworkPolicy 补 Egress + 收紧 Ingress | deploy/helm/templates/state-networkpolicy.yaml | ✅ 是 | **D3** |
| E10 | M5D-5 AS Pod resources + startupProbe | deploy/helm/values.yaml、deployment.yaml、config-service-deployment.yaml | ✅ 是 | **D4** |
| 本文自设 | 离线打包 + 部署端到端验证 | 远端主机 + 正式离线打包链（交付物 3.2）+ deploy/kind harness 实测 | ✅ 是 | **D6** |
| E10 | M5D-3 OTLP 导出可观测丢弃 | deploy/ 无直接改动（代码侧 telemetry/__init__.py） | ❌ 否 | — |
| E10 | M5D-2 scale-down guard 两态测试 | 代码侧 downscale_guard.py | ❌ 否 | — |
| E11 | PG15 AmbiguousFunction 修复 | 代码侧 audit_store.py | ❌ 否 | — |
| E12 | B2/B3 requirement + ADR 起草 | 纯文档，落 docs/requirements/、docs/architecture/adr/ | ❌ 否 | — |
| — | HPA 阈值已落地（2026-10-13） | deploy/helm/values-onprem.example.yaml L88-96 | ✅ 已完成 | 仅做 **D5 复核登记** |

**结论**：Phase 2 Deploy 侧包含 **D1–D6** 六个子批次：D1–D4 有代码/配置落盘动作，D5 为复核登记，D6 为离线打包 + 部署端到端实测。

---

## 4. 磁盘基线（2026-11-03 复核）

| 维度 | 事实 | 证据 |
|---|---|---|
| 分支 / 提交 | `R2612`；工作树 clean（`git status --short` = 0 行）；分支上 8 笔提交 `a81e13d → d48785b` | `git log --oneline -12` |
| 门禁 | `make gate` **1181 passed / 249 deselected / 0 failed**；`make gate-strict` 全绿 | E1 / E6 记录 |
| deploy/helm chart | `Chart.yaml` version `0.2.0`；`values-onprem.example.yaml` HPA 阈值已填（CPU/MEM 70%） | `deploy/helm/Chart.yaml`、`values-onprem.example.yaml` L88-96 |
| deploy/alerts | 10 条 rule，`promtool check` 通过；规则文件 L70-76 自述无 scrape 注解 / 无 ServiceMonitor（依赖 X1） | `deploy/alerts/as-alerts.yaml` |
| deploy/helm/templates | `state-networkpolicy.yaml` 仅 Ingress、from 用 `part-of` 全放行；`deployment.yaml` 无 resources、无 startupProbe；`config-service-deployment.yaml` 用 tcpSocket | 对应模板文件 |
| 测试容器 | `as-m4b8-dev-postgres-1`（55432）、`as-redis-test`（6379）、`as-pg-logical-test`（55433）、`as-pg15-test`（55434）；四容器 `restart=unless-stopped` | `docs/environments.md` §7 |

---

## 5. 依赖顺序与并行度

```text
D1 文档卫生（五份 stale 文档补注）          ── 无依赖，可最先做
D2 告警规则语义修正 + X1 标注              ── 无依赖，可并行 D1
D3 NetworkPolicy 补全                      ── 需维护者确认出口清单（§6-D3，Service 口径），可并行 D1/D2
D4 Pod resources + startupProbe            ── 需上游裁决值（2026-10-29 执行计划 §0-3：requests cpu=200m/mem=256Mi，limits cpu=1/mem=512Mi），可并行 D1–D3
D6 远端离线部署验证                        ── 前置只依赖远端准备（不依赖 D1–D4）；
                                              先跑 chart 0.2.0 基线验证通道，D3/D4 落盘后复跑
D5 复核登记（HPA 阈值、chart 版本、values 对齐）  ── 依赖 D1–D4 完成后做最终对齐；D6 记录并入 D5 摘要；
                                              其中动作 5（交付文档白名单）无前置依赖，须在 D6 复跑打包前产出
```

**硬依赖只有 D3 需要维护者确认出口清单**；其余均可并行评估。但遵循 `AGENT.md` §10.1 **同一工作树同时只允许一个 writing subagent**，主 agent 串行调度、逐批核对。

---

## 6. 子批次详细计划

### D1 文档卫生批次（对应 E9 §13 + §18 状态文字）

| 项 | 内容 |
|---|---|
| **规模** | **S**（半个工作日） |
| **目标文件** | 1. `docs/delivery/airgap-package.md` L30 / L57 / L104 的 `0.0.0-skeleton`<br>2. `docs/delivery/install-guide.md` L20 / L73 的「O1 undecided」<br>3. `docs/product/ne-datasheet.md` L39 / L73<br>4. `docs/operations/rollback-playbook.md` L82 / L162<br>5. `docs/product/version-lifecycle.md` L85 |
| **动作** | 遵循「**保留原文 + 追加 annotation**」规则：在旧值旁加括号注释 `（本值已变更为 XX，见 YYY）`，不删旧文字、不改表结构。<br>同时 `docs/acceptance/test-plan.md` REQ-F-1 小节：按既有裁决只追加状态文字与用例指针，**不动 `- [ ]` checkbox**。 |
| **验证** | `make gate` 1181 passed / 249 deselected / 0 failed；`tests/test_evidence_discipline.py` 与 `test_requirements_registry.py` 绿。 |
| **出口** | 五份文档无未标注旧值；`test-plan.md` REQ-F-1 checkbox 一个未勾。 |

---

### D2 告警规则语义修正 + X1 依赖标注（对应 E10-1 M5D-1）

| 项 | 内容 |
|---|---|
| **规模** | **S–M** |
| **前置动作（必须第一步）** | **逐条复核 `deploy/alerts/as-alerts.yaml` 的 10 条 rule**，以磁盘为准重列「真问题清单」，写进 `docs/handoff/2026-11-03-alert-rule-audit.md`。**禁止照抄 `R2612_Cont.md` 旧描述改代码**。<br>磁盘事实（2026-10-29 复核）：<br>- 引用的 `as_*` 指标（`as_sip_responses_total`、`as_telemetry_dropped_total`、`as_state_store_available`、`as_active_calls`、`as_downscale_removable`）**全部有定义**（`src/platform/src/as_platform/telemetry/metrics.py` L46-51）<br>- `clamp_min` 形态合法：`clamp_min(sum(increase(as_sip_responses_total[5m])), 1)`，阈值 `> 0.01`（非 `> 0`）<br>- 遥测阈值 `sum(increase(as_telemetry_dropped_total[15m])) >= 50`<br>- **真正根因**：AS Pod 模板无 `prometheus.io/scrape` 注解，chart 无 ServiceMonitor / PodMonitor —— 这是外部项 **X1 scrape 接线**（`next-release-v1.1-plan.md` §2 第 7 行） |
| **本地可闭环动作** | 1. 表达式 / 阈值语义如有微调（按复核清单）<br>2. **在规则文件头部与 `docs/operations/alerting.md` 追加标注**：`as_*` 规则在 X1 scrape 接线前无数据，**不得顺带推进 X1 相关 chart 改动**（停线） |
| **验证** | `make alert-check` → **SUCCESS: &lt;复核后实际条数&gt; rules found**（若复核未增删则为 10）；`promtool check rules` 通过。 |
| **出口** | 复核记录落盘；规则文件与文档有 X1 依赖标注；`make alert-check` 绿。 |

---

### D3 NetworkPolicy 补全（对应 E10-4 M5D-4）

| 项 | 内容 |
|---|---|
| **规模** | **M** |
| **现状** | `deploy/helm/templates/state-networkpolicy.yaml`：<br>- 仅 `Ingress`（L30-31）<br>- `from` 用 `app.kubernetes.io/part-of` 全放行（L32-36），粒度过粗<br>- 无 `Egress` |
| **需维护者确认的出口清单（集群内 Service 口径）** | 1. 集群 DNS（kube-dns / coredns，53/UDP+TCP）<br>2. PG Service：生产 profile 外部 PG（chart 默认 `stateStores.enabled=false`，Service 名/地址待运维给定）；验证 profile 为 bundled `postgres-0`（ADR-0026）<br>3. Redis Service（同上，待运维给定；验证 profile 为 bundled Redis）<br>4. OTLP collector 出口（若启用 OTLP，端口 4317/4318，目标由运维给定）<br>5. 其它运维明确的出口<br><br>⚠️ **口径说明**：egress 对象一律写**目标集群内的 Service / namespace selector**；`docs/environments.md` §7 的 compose 测试容器与宿主机端口（55432 等）仅是本地验证环境，不得写进 NetworkPolicy。 |
| **动作** | 1. 补 `Egress` 规则（按确认清单）<br>2. 收紧 `Ingress.from`：改为按 `component` + `namespaceSelector`（如 `component: as-platform` / `as-config-service` / `as-console`）<br>3. 同步 `deploy/helm/values.yaml` 对应 values（如启用/关闭 NetworkPolicy 的开关） |
| **验证** | `make chart-check` 通过；`kubectl dry-run=client -f <rendered>` 无语法错误；D3 落盘后由 D6 复跑做部署级验证。 |
| **出口** | 模板落盘；values 对齐；`make chart-check` 绿。 |

---

### D4 Pod resources + startupProbe（对应 E10-5 M5D-5）

| 项 | 内容 |
|---|---|
| **规模** | **M** |
| **已裁决值（2026-10-29 执行计划 §0-3）** | requests `cpu=200m` / `mem=256Mi`，limits `cpu=1` / `mem=512Mi`，并加「目标环境复测」注（与 `values-onprem` 的 70% 同源） |
| **现状** | - `deploy/helm/templates/deployment.yaml` L128-131：`resources` 由 `values.yaml` 注入，当前 `values.yaml` L115 / L119 / L140 为空<br>- `deployment.yaml` L132-152：**无 `startupProbe`**（仅有 liveness/readiness）<br>- `config-service-deployment.yaml` L90-103：用 `tcpSocket`，语义与 AS 的 `httpGet /health` 不一致 |
| **动作** | 1. `deploy/helm/values.yaml` 填入上述 resources 值（含注）<br>2. `deployment.yaml` 补 `startupProbe`：`httpGet /health`、初始延迟 10s、周期 10s、失败阈值 30（约 5 分钟窗口，覆盖 reSIProcate 栈启动）<br>3. `config-service-deployment.yaml` 统一为 `httpGet /health`（需确认 config-service 有 `/health` 端点；若无，补最小健康端点） |
| **验证** | `make chart-check` 通过；渲染后 `kubectl apply --dry-run=client` 无误；`make gate` 绿；D4 落盘后由 D6 复跑做部署级验证。 |
| **出口** | values.yaml 落盘；两个 deployment 模板补齐 probe；`make chart-check` 绿。 |

---

### D6 离线打包 + 部署端到端验证（维护者裁决 2026-11-03：远端 server 承载，走正式 airgap 打包链）

| 项 | 内容 |
|---|---|
| **规模** | **M** |
| **目标机** | 京东云 ECS `jd-jump`（`lavm-xkztzcybca`）：Ubuntu 22.04 / 5.15 / x86_64 / 2C / 1.9G / 26G 可用 / Docker 29.8.0（cgroup v2 + overlay）/ root。实机事实见 §2.3。 |
| **裁决记录** | 内存不升配 → **加 2G swap**（资源数据不作数，见 §0 口径声明）；镜像走**离线通道**（真实环境大概率不通公网，离线即主通道） |
| **前置动作** | 1. 远端加 2G swap 并写入 fstab 持久化<br>2. 清理 `/etc/docker/daemon.json` 三个失效 mirror（aliyun docker-ce / ustc / 163；实测 `hello-world` 拉取失败）<br>3. 安装 kind / kubectl / helm（`dl.k8s.io`、`kind.sigs.k8s.io` 已实测可达；helm 备选 get.helm.sh，不通则本地下载 scp）<br>4. **基础镜像来源实测**：Docker Hub 直连不通；备选顺序 = 本地已有镜像缓存 `docker save` 上传 / 可达 mirror / `ghcr.io`（实测 401=可达） |
| **打包链（走正式交付物 3.2，不用裸 save/scp）** | 本地 `docker build` → 重写 `docs/delivery/scripts/images.txt`（指向本地 build 的 tag 与版本）→ `bundle-images.sh` 产出 `airgap-out/`（`images/*.tar` + `3rdparty-as-0.2.0.tgz` + `SHA256SUMS` + `MANIFEST.txt`）→ scp 整目录 → 远端 `sha256sum -c SHA256SUMS` → `load-images.sh`（校验 + 导入 + 预检）→ helm install。全程不依赖远端访问任何 registry。D6 **复跑**时按 D5 动作 5 的 `delivery-manifest.md` 白名单把交付文档随包放入 `airgap-out/docs/`（基线跑不含文档，只验通道）。 |
| **包验证分层** | ① 打包侧：`airgap-out/` 产出后本地 `sha256sum -c SHA256SUMS`；② 传输侧：远端 `sha256sum -c`（区分「传输损坏」与「打包错误」）；③ **可用性：在远端做，不在本地**——远端 `load-images.sh` 导入 + `preflight.sh` + helm install → rollout Ready（远端机不通 Docker Hub，即客户离线机房的模拟）；④ 真实客户环境首装验证仍归外部硬依赖「真实集群引流」，本批次不冒充 |
| **步骤** | 1. rsync 仓库到远端（或 git bundle）<br>2. 远端跑 `docs/delivery/preflight.sh`（**交付物 3.1 首次实测**）<br>3. `deploy/kind/scripts/m5-kind-up.sh` 起集群 `as-m5`<br>4. helm install（bundled PG profile，ADR-0026，`M5_BUNDLED_STATE=1`；dev credentials）<br>5. 等 rollout：两 Pod Ready（含 startupProbe 生效）<br>6. `make m5-kind-verify`（gate + chart-check + Pod metrics + config-service port-forward）<br>7. 过程与遗留项记录到 D5 摘要文件 |
| **分两跑** | **基线跑**：现 chart 0.2.0，验证「通道 + 环境」本身可行（不依赖 D1–D4，不含交付文档）；**复跑**：D3/D4 落盘后执行，验证改动后的部署级正确性 + 按 `delivery-manifest.md` 白名单随包交付文档（§0 验收项 #5 的最终证据来自复跑） |
| **验证** | rollout Ready；`make m5-kind-verify` 通过；NetworkPolicy egress 生效性抽查（AS Pod 连 PG/Redis/DNS 通、断网项被拒）。 |
| **出口** | 远端 `helm install` → 两 Pod Ready；打包链全程无 registry 依赖的记录落盘；交付物 3.1 / 3.2 首次实测证据落盘；airgap 实测结论回写 `docs/delivery/airgap-package.md` 补注（遵循 D1 保留原文规则），并作为 B6 review 结论确认的输入（确认权在维护者）。 |

---

### D5 复核登记批次（对齐与收尾）

| 项 | 内容 |
|---|---|
| **规模** | **S–M** |
| **动作** | 1. 复核 `deploy/helm/values-onprem.example.yaml` HPA 阈值（CPU/MEM 70%）与 `values.yaml` 的 `resources` 分母一致性（HPA 70% 需有 requests 分母）<br>2. 确认 `Chart.yaml` version `0.2.0` 与 `values-onprem.example.yaml`、`values.yaml` 对齐<br>3. 在 `next-release-v1.1-plan.md` §4-9 追加一行「HPA 阈值已于 2026-10-13 落地 + 证据指针」（原文不动）<br>4. 在 `docs/handoff/2026-11-03-phase2-deploy-summary.md` 落盘本批次执行摘要（改动文件清单、验证命令输出、遗留项、D6 远端验证记录）<br>5. **生成交付文档白名单** `docs/delivery/delivery-manifest.md`（维护者裁决 2026-11-03，分级如下，白名单为唯一随包文档口径）：<br>　**应交付**：`install-guide.md`、`airgap-package.md`、`rollback-playbook.md`、`version-lifecycle.md`、`operations/alerting.md`（含 X1 无数据声明）、`preflight.sh`、`scripts/`（bundle/load/images.txt）<br>　**不交付**：`docs/handoff/`、`docs/reviews/`、`docs/acceptance/artifacts/`、`docs/agents/`、`AGENT.md`、`docs/plan.md`、`next-release-*.md`、`product-packaging-plan.md`<br>　**灰区（已裁决处理方式）**：① `architecture/`（HLD/LLD/ADR）与 `requirements/` + `test-plan.md` → 给**摘要/精选版**而非全文；② `known-issues/` → **脱敏汇总**（不单篇交付）；③ `ne-datasheet.md` → 随 `product-packaging-plan.md` 第三批一并定 |
| **验证** | `make chart-check`、`make alert-check`、`make gate` 全绿；`delivery-manifest.md` 白名单逐条指向真实存在的文件（脚本核对，无死链）。 |
| **出口** | 所有 deploy/ 相关配置对齐；§0 验收清单逐项可勾（登记形态，不动任何既有 status word / checkbox）；`delivery-manifest.md` 白名单落盘；文档登记齐全；门禁全绿。 |

---

## 7. 通用验证链（每批执行后必跑）

```bash
# 核对实际改动
git status --short

# 核心门禁
make gate                          # 期望 1181 passed / 249 deselected / 0 failed
make gate-strict                   # gate + REQ-G-3 扫描；期望 checked 73 files / clean

# deploy/ 专用
make chart-check                   # 动了 deploy/helm 必须跑
make alert-check                   # 动了 deploy/alerts 必须跑；期望 SUCCESS: 10 rules found
make test-e2e                      # 期望 12 passed

# 部署级验证（D6，远端 jd-jump；本机仅 dry-run 与打包）
#   本地: docker build -> bundle-images.sh -> airgap-out/ -> scp
#   远端: sha256sum -c -> load-images.sh -> preflight.sh -> helm install (bundled PG, ADR-0026)
ssh jd-jump "cd <repo> && make m5-kind-verify"

# 集成层（可选，需先起 PG 容器）
docker start as-m4b8-dev-postgres-1 as-redis-test     # 55432 / 6379，restart=unless-stopped
AS_PG_TEST_DSN=postgresql://postgres:postgres@127.0.0.1:55432/as_config \
  uv run pytest -m integration -q
```

> **注意 1**：本机未起 PG 时，集成层会呈现 137 errors + 1 failed 的**环境性**形态（E3/E7 已甄别）。不要把这种红归因为改动。
> **注意 2**：kind 验证时若 shell 设置了 `http_proxy`/`https_proxy`，勿用裸 `curl http://127.0.0.1` 验证（会走代理 403/000）；按 `deploy/kind/README.md` 的既有约定。

### 7.1 远端手动核验清单（jd-jump，D6 基线实测环境）

> 环境：`ssh jd-jump` 直登 root；kind 集群 `as-m5`、namespace `as-m5`；远端工具链 kind v0.25.0 / kubectl v1.31.9 / helm v3.16.4（/usr/local/bin）。以下命令 2026-11-04 全部实测通过；期望输出逐条给出，任何一条不符即部署态已漂移，按 §6-D6 步骤重跑。

```bash
# 1) 工作负载全量状态 —— 期望：5 个 Pod 全 Running 且 READY 1/1，config-migrate Job Completed
kubectl -n as-m5 get pods,jobs

# 2) rollout 细目（可选）—— 期望逐个 "successfully rolled out"
kubectl -n as-m5 rollout status deployment -l app.kubernetes.io/instance=as

# 3) startupProbe 生效证据 —— 期望 AS 为 httpGet /health/live（10s/10s/30）、config-service 为 httpGet /health（10s/10s/30）
kubectl -n as-m5 get deploy as-3rdparty-as-translation -o jsonpath='{.spec.template.spec.containers[0].startupProbe}'
kubectl -n as-m5 get deploy -l app.kubernetes.io/component=config-service -o jsonpath='{.items[0].spec.template.spec.containers[0].startupProbe}'

# 4) 数据面抽查 —— 期望输出 "metrics OK"（Pod 内 /metrics 断言 as_active_calls 存在）
TR=$(kubectl -n as-m5 get pod -l app.kubernetes.io/use-case=translation -o jsonpath='{.items[0].metadata.name}')
kubectl -n as-m5 exec "$TR" -- python -c "import urllib.request; lines=urllib.request.urlopen('http://127.0.0.1:8080/metrics').read().decode().splitlines(); assert any(l.startswith('as_active_calls') for l in lines); print('metrics OK')"

# 5) config-service HTTP 200（port-forward）—— 期望输出 200
CFG=$(kubectl -n as-m5 get pod -l app.kubernetes.io/component=config-service -o jsonpath='{.items[0].metadata.name}')
kubectl -n as-m5 port-forward "pod/$CFG" 18000:8000 >/tmp/pf.log 2>&1 & sleep 3
NO_PROXY='*' curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18000/
kill %1 2>/dev/null

# 6) NetworkPolicy egress 抽查 —— 第一条期望 "PG egress OK"，第二条期望 "external blocked as designed: TimeoutError"
kubectl -n as-m5 get networkpolicy -o name
kubectl -n as-m5 exec deploy/as-3rdparty-as-translation -- python -c "import socket; socket.create_connection(('as-3rdparty-as-postgres',5432),3); print('PG egress OK')"
kubectl -n as-m5 exec deploy/as-3rdparty-as-translation -- python -c "
import socket
try: socket.create_connection(('93.184.216.34',443),3); print('external reachable (unexpected)')
except Exception as e: print('external blocked as designed:', type(e).__name__)"

# 7) 离线包与前置复检（可选）—— 期望 sha256sum -c 全 OK；preflight PASS=8 FAIL=0
cd /root/airgap-out && sha256sum -c SHA256SUMS
bash /root/3rdparty-as/docs/delivery/preflight.sh --namespace as-m5
```

> 判读口径：1/3/4/6 四项全过 = §0 验收项 #5 的部署级证据仍然成立（两 Pod Ready + 打包链导入链完好）。资源数据一律不作数（§0 口径声明）；本清单只验「装得上、跑得起来」，不验性能。

---

## 8. 停线与纪律（本计划不得越过）

1. **外部硬依赖 7 项不在本文范围**：运营商 PKI / 客户 K8s / 双站点 / 生产 HA / 真实集群引流 / 真实集群备份 / X1 scrape 接线 —— 重启条件统一是「维护者单独裁决 + 外部资源到位」，**不得作为本地工作顺带推进**（`next-release-v1.1-plan.md` §9）。
2. **不动 `make gate` 的四步定义**（`AGENT.md` §9）。
3. **不改任何 status word、不改 `report.md` 计数、不签任何 REQ / 里程碑、不 bump `VERSION`、不打 tag**。
4. **不 commit、不 push**（`AGENT.md` §10.4；commit 切分与 tag 归维护者）。
5. **同一工作树同时只允许一个 writing subagent**；主 agent 只规划与核对，不直接写文件。
6. **改上游文档必须整链同步**（requirement / ADR / HLD-LLD / contract / 验收 / review record），只改代码不算完成。
7. 若本计划被后续证据或维护者裁决推翻，**追加一行说明（日期 + 被推翻项 + 依据）**，不得静默替换。

---

## 9. 执行授权请求

| 批次 / 事项 | 是否需要维护者预先裁决 | 裁决内容 |
|---|---|---|
| D1 | 否 | 无 |
| D2 | 否 | 无（复核以磁盘为准） |
| D3 | **是** | Egress 出口清单，**集群内 Service 口径**：DNS / PG Service（生产 profile 外部 PG 的 Service 名，或确认沿用 bundled 形态）/ Redis Service / OTLP collector 地址 |
| D4 | 否 | resources 值已裁决（2026-10-29 执行计划 §0-3）；startupProbe 参数按上述默认值执行 |
| D6 | 否（已裁决） | 远端机、swap 方案、打包链走交付物 3.2 均已于 2026-11-03 裁决；D6 前置动作（装工具链、加 swap、清失效 mirror）可先行 |
| D5 | 否 | 无 |

**建议**：D6 前置动作 + 基线跑先行（验证通道本身）；维护者并行确认 **D3 出口清单**；随后授权 **D1–D4 并行评估、串行执行**，D6 复跑后 D5 收尾。

---

## 10. 附录：关键文件索引（仓库相对路径）

| 主题 | 路径 |
|---|---|
| 告警规则 | `deploy/alerts/as-alerts.yaml` |
| Helm chart 根 | `deploy/helm/` |
| values.yaml | `deploy/helm/values.yaml` |
| values-onprem.example.yaml | `deploy/helm/values-onprem.example.yaml` |
| Chart.yaml | `deploy/helm/Chart.yaml` |
| deployment.yaml (AS) | `deploy/helm/templates/deployment.yaml` |
| config-service-deployment.yaml | `deploy/helm/templates/config-service-deployment.yaml` |
| state-networkpolicy.yaml | `deploy/helm/templates/state-networkpolicy.yaml` |
| hpa.yaml | `deploy/helm/templates/hpa.yaml` |
| kind 验证 harness | `deploy/kind/`（README + scripts） |
| 5 份 stale 文档 | `docs/delivery/airgap-package.md` 等 |
| test-plan.md | `docs/acceptance/test-plan.md` |
| 环境变量表 | `docs/environments.md` |

---

## 修订记录

| 日期 | 修订 | 依据 |
|---|---|---|
| 2026-11-03 | 初版落盘 | E9/E10 批次映射 + 磁盘复核 |
| 2026-11-03 | 按 review 修订：新增 §0 最终目标与验收、§1 Phase 2 全景、§2 环境要求；D3 出口清单由 compose 测试容器口径改为集群内 Service 口径；D2 出口条数改为复核后实际值；附录路径改仓库相对路径；章节号 0–7 → 0–10（内部交叉引用已同步） | 维护者 review：缺乏整体规划 / 无环境要求 / 无最终目标；D3 口径错误与附录路径问题为复核发现 |
| 2026-11-03 | 新增 **D6 远端离线部署验证**批次：§2.1 重构为「先决环境条件 vs 项目 cover 边界总表」，§2.3 落盘 `jd-jump` 实机检查事实；§0 目标改为「从零、离线部署」并加资源数据不作数口径声明；验收清单 #5 改由 D6 承载；§5/§7/§9/§10 同步 | 维护者裁决：找远端 server 承载部署验证；内存不升配改用 swap；确认离线通道（真实环境大概率不通公网）；要求文档区分先决环境条件与项目 cover 范围 |
| 2026-11-03 | D6 修订：离线通道由裸 `docker save`/scp 改为**正式打包链**（交付物 3.2 `bundle-images.sh` → `load-images.sh`），步骤加入 `preflight.sh`（交付物 3.1 首次实测）；新增「包验证分层」行（checksum 两端各一次，可用性验证在远端、不在本地）；批次名改「离线打包 + 部署端到端验证」 | 维护者确认：正式软件 deploy 前提是 package；安装包验证在远端做 |
| 2026-11-03 | 新增「交付文档白名单」子项（D5 动作 5，落 `docs/delivery/delivery-manifest.md`）：应交付 / 不交付 / 灰区三分级，灰区按裁决处理（架构与验收给摘要精选版、known-issues 给脱敏汇总、ne-datasheet 随 packaging-plan 第三批定）；D6 复跑时交付文档随包入 `airgap-out/docs/`；§2.1 边界总表与 §5 依赖顺序同步 | 维护者确认：交付包不含任何 .md 文档但交付文档集此前无白名单定义（复核发现）；按建议值落盘 |
| 2026-11-04 | 新增 §7.1 远端手动核验清单：jd-jump 上手动 check 部署结果的 7 步命令与判读口径（基于 D6 基线实测环境） | 维护者要求：文档化远端 deploy 结果核验方法 |

---

Written to disk: 2026-11-03. Status: planning document only; not signed, not scheduled, not committed.
