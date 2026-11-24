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

# R2612 评审整改验收（2026-10-31）

> **被验收对象**：[`2026-10-30-r2612-committed-review.md`](./2026-10-30-r2612-committed-review.md) 的 R-1…R-16 共 16 条发现，整改落在 5 个新 commit
> （`426d17f` · `861cad7` · `f8c2bbf` · `8a48b61` · `145c3c7`），`HEAD` = `145c3c7`，分支 `R2612`，范围 commit 数 10 → **15**。
> **方法**：逐条在磁盘上独立复核（`git show --stat` / `--name-only` / `git grep` / 全仓链接存在性脚本 / `python3 scripts/check_adr_annotations.py` / `uv run pytest` / `bash -n` / `py_compile` / `make -n`）。
> **不采信 commit message 自述**：下表"证据"列均为本次实测输出。
> **未执行**：`make gate` 全量 / docker / kind。**git 写操作：无**（不 commit / 不 push / 不 tag / 不 branch）。
> **不在范围**：工作区未提交改动（24 改 + 14 未跟踪），一处不验。
> **Reviewer**：AI agent，代维护者。**需维护者会签**——本记录不替代会签、不闭环任何里程碑。

---

## 0. 需要维护者做的事（3 项，每条给建议值）

| # | 事项 | 建议值 |
|---|---|---|
| **V1** | R-12 **未修完**：4 处旧路径仍在活文档——`docs/architecture/lld.md:142`（`deploy/kind/m5-*-evidence.sh`）、`docs/product/compliance-matrix.md:93,277`、`docs/product/one-pager.md:182`（`testbed/e2e/test_*.py`） | 一个补丁 commit 改 4 处：`deploy/kind/scripts/` 与 `tests/e2e/`；**约 4 行**，建议与 V3 同批 |
| **V2** | R-2 残留 1 处：`tools/env-probe.sh:32,400` 注释仍写 `AGENT.md §11 / §13`（§11 已无密钥条款） | 删掉 `§11 /` 只留 §13（2 行）。另两个**工作区脏文件** `docs/product/version-lifecycle.md`、`docs/operations/rollback-playbook.md` 的同款引用随未提交批次一起改 |
| **V3** | `docs/reviews/README.md` 的两条索引行（r2612 评审 + 本验收）仍**未入库**（工作区 ` M `）；`docs/reviews/2026-10-30-e12-b2-b3-review.md` 仍未跟踪 | 与 V1 同批提交索引行；e12 评审件按维护者节奏入库 |

---

## 1. 逐条验收结论

| 发现 | 主题 | 状态 | 实测证据 |
|---|---|---|---|
| **R-1** | E3 漏改的可执行路径 | ✅ **已闭环** | `git grep` 复扫 `REPO_ROOT}/platform\|ROOT}/services/\|REPO / "platform"` 全仓**零命中**（仅剩迁移清单与评审件中的历史引述）；实测落地 9 文件 14 处（评审件原写 6/12，已在 §9 订正） |
| **R-2** | `AGENT.md` §11 三条规则被删 | ✅ **已裁决并整改** | 维护者裁决 AGENT.md 不动（打回"恢复三条"建议）；`f8c2bbf` 把 **8 文件 16 处** `AGENT.md §11` 引用改指 §13；`AGENT.md:281 ## 13. Security` 存在。残留见 V2 |
| **R-3** | 活文档断链 8 处 | ✅ **已闭环** | `R2612_Struct_Plan.md:21` → `./R2612_Cont.md`；`plan.md:522` → `../src/platform/…`；`hld.md:52` / `call-state-recovery-options.md:106,107,126` → `../../src/…`；4 份 `src/**/README.md` 已修；**`426d17f` 触碰的 25 个文件断链数 = 0**（未引入新断链） |
| **R-4** | 账本 rename 225 vs 191 | ✅ **已订正** | 账本改为"**191 处 rename**（170 纯 + 21 带改；git 实测 `git show --name-status --diff-filter=R 2e259c9`）"，并附 224/226 口径说明 |
| **R-5** | 账本收尾行自相矛盾 | ✅ **已订正** | 删除 "the E8 changes await the 7th commit"，改为"…plus `c626031` … and `d48785b` … landed" |
| **R-6** | REQ-G-3 docstring 静默豁免 | ✅ **已闭环** | 实测 `python3 scripts/check_adr_annotations.py` → `checked 73 files` + **21 条 `docstring-only:` warning 逐条打印 file:line: kind name** + `check_adr_annotations: clean`，**exit=0**（gate-strict 仍绿，豁免由静默变可见） |
| **R-7** | Makefile 消毒段空格/空条目 | ✅ **已闭环** | 实测 `empty :=` 显式定义；新增 `ifneq ($(findstring $(space),$(LD_LIBRARY_PATH)),)` 分支——含空格时 `_agent_dirs :=`（跳过消毒，不半施）；`make -n help` exit=0 |
| **R-8** | restart 策略不可复现 | ✅ **已闭环** | `deploy/compose/compose.yml:23` 实测 `restart: unless-stopped`（含注释说明与 `docs/environments.md` §7 对应） |
| **R-9** | `testbed/README.md` testpaths | ✅ **已闭环** | 实测改为 `tests, src/platform, src/apps, src/services, testbed`（与根 `pyproject.toml:59` 一致） |
| **R-10** | ADR-0014 逐字引用悬空 | ✅ **已闭环** | `testbed/README.md:54/56/58` 恢复三条可引用原句（"Load testing must go through real sockets." / "v1 does not deliver the testbed…" / "SIPp may be used here. It is GPL…"）；ADR 正文未动 |
| **R-11** | `scripts/README.md` 过度概括 | ✅ **已闭环** | 改为"…**or run manually as engineering capability**（not every entry is wired to a Makefile target today; see the table below）" |
| **R-12** | 活文档旧路径文本 | ⚠️ **部分** | `one-pager.md`（9 处 `apps/`→`src/apps/`、`platform/`→`src/platform/`）、`lld.md`（8 处 `platform/xxx`→`src/platform/xxx`）、`README.md` 环境变量表（`src/apps/…`、`src/services/…`）已修；**4 处 e2e / kind 路径未修** → V1 |
| **R-13** | ADR 正文链接断链 | ✅ **按裁决不动** | 0023/0024/0025 正文链接仍断，属 E3 裁决 (a)；维持登记 |
| **R-14** | F-n 与 REQ-F-9 撞车 | ✅ **已闭环** | `R2612_Struct_Plan.md:21` 新增编号命名空间声明（"F-1…F-10 是结构发现编号…与 REQ-F-9 等同名不同义"） |
| **R-15** | 汇总文档三处数字口径 | ✅ **已闭环** | `8a48b61` 订正：docs/README 补全 **6 行**；handoff 索引"36"注明为 `3b1c873` 值（HEAD 38）；rename 224 注明不含两次文档归位（范围 226）；汇总文档同时首次入库 |
| **R-16** | `.gitignore` 段落 | ✅ **已闭环（小瑕）** | `.codebuddy/teams/` 已移到 agent session 段；仅该注释行紧贴 `.workbuddy/` 无空行（纯格式，可选） |

---

## 2. 回归证据（本次实测）

| 项 | 结果 |
|---|---|
| 门禁与守卫 | `uv run pytest -q tests/test_layer_boundaries.py src/platform/tests/test_library_independence.py tests/test_workspace_layout.py tests/test_evidence_discipline.py tests/test_requirements_registry.py` → **230 passed** |
| REQ-G-3 | `checked 73 files` + 21 条 docstring-only warning + `clean`，**exit 0** |
| 语法 | `426d17f` 触碰的全部 `.sh` / `.py` 逐个 `bash -n` / `py_compile` → **全部通过** |
| Makefile | `make -n help` → **exit 0** |
| 断链 | `426d17f` 触碰文件 **0 断链**；全仓已跟踪 md 断链 69 处，全部落在 ADR 正文（裁决 (a)）、`docs/reviews/` 历史评审件、`docs/acceptance/` 记录与 `node_modules` 之外既有项 → **无新增** |
| 越界检查 | `426d17f` 28 个文件逐一比对：全部落在 R-1/R-3..R-5/R-7..R-12/R-14..R-16 范围内，**无夹带**；`861cad7` 仅 `check_adr_annotations.py`；`f8c2bbf` 仅 8 个活文档的 §11→§13 |

---

## 3. 结论

**验收通过（accept）** —— R-1…R-16 中 **15 条已闭环**（含 R-2 按维护者裁决改引用、R-13 按既有裁决不动），残留 3 项（V1 文档路径 4 处、V2 脚本注释 2 行 + 两个脏文件、V3 索引行未入库）**均为文档/注释级，不阻塞 push**。

- 阻塞项 B1（可执行路径）、B3（断链）已消除；B2 由维护者裁决收敛为引用整改，已完成主体。
- 未执行 `make gate` 全量与 docker/kind，本验收的"绿"限于上表实测项。

## 4. 签署

| Role | Name | Date | Signature |
|---|---|---|---|
| Reviewer（AI agent，代） | AI agent | 2026-10-31 | 见上文 |
| **Maintainer（本人签署）** | | | **待维护者填写** |

## 5. Adjudication

| ID | 来源 | 问题摘要 | 裁决 | 修改方案 | 状态 | 验证方式 | 备注 |
|---|---|---|---|---|---|---|---|
| V-1 | `426d17f` 未覆盖 | `lld.md:142`、`compliance-matrix.md:93,277`、`one-pager.md:182` 仍为 `deploy/kind/m5-*.sh` / `testbed/e2e/…` | 需修 | 改 `deploy/kind/scripts/` 与 `tests/e2e/`（约 4 行） | 待处理 | `git grep` 复扫 | 不阻塞 push |
| V-2 | `f8c2bbf` 未覆盖 | `tools/env-probe.sh:32,400` 注释仍引 `AGENT.md §11 / §13` | 需修 | 只留 §13（2 行）；两个脏文件随未提交批次改 | 待处理 | `grep` | 不阻塞 push |
| V-3 | 工作区 | `docs/reviews/README.md` 两条索引行未入库；e12 评审件未跟踪 | 需入库 | 与 V-1 同批提交 | 待处理 | `git status` | 不阻塞 push |
| R-1…R-11、R-14…R-16 | `426d17f` | 14 条发现 | 已整改 | 见 §1 | **已闭环** | 见 §2 实测 | — |
| R-2 | `f8c2bbf` | §11 引用悬空 | **维护者裁决：AGENT.md 不动**，改引用指 §13 | 8 文件 16 处 | 已闭环（V-2 除外） | `grep` | 建议被裁决覆盖，属正常流程 |
| R-13 | E3 裁决 (a) | ADR 正文链接断链 | 不改 | 维持登记 | 已裁决 | — | — |
