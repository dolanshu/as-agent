---
name: sdlc-precheck
description: Read-only pre-flight check before any dev-loop/test-loop starts in as-agent-loop — verifies branch/base tag, uv workspace sync, execution/<feature> cleanliness or explicit resume state, gate runnability, and feature registration; emits a structured READY/READY-WITH-WARNINGS/BLOCKED report and never mutates anything.
---

# sdlc-precheck — loop 开始前的只读预检

WHY：loop 一旦开跑就会写 `execution/<feature-id>/`、切分支、跑实现——地基不对（分支漂了、workspace 没同步、旧制品状态不明、feature 没登记）时这些写入全是污染。本 skill 在 Step 0 之前把地基一次性核清，**只读、不修复**；修复动作由编排器与用户确认后另行执行。

约束单源：本 skill 及其调用方受 [`hard_constraints.md`](../../common/reference/hard_constraints.md) 全部条款约束（此处只链接，不复述）。IDE 注册/派发方式见 [`harness/agents/README.md`](../../agents/README.md)（当前采用显式读取本 SKILL.md + IDE 派发的降级方案）。

## 何时运行

- 每次 dev-loop / test-loop 启动前（编排会话 Step 0 的第一动作）。
- 续跑（resume）已有 `execution/<feature-id>/` 制品前。
- 用户报告环境异常、要求确认「现在能不能开跑」时。

## 调用（从仓根）

```bash
uv run --with pyyaml python harness/skills/sdlc-precheck/scripts/precheck.py \
    --feature-id FEAT-NNN [--req REQ-XX] [--base-tag TAG] [--json]
```

- `--feature-id`：本次 loop 的 FEAT 编号（必填）。
- `--req`：FEAT 尚未在 features.md 登记时的显式 REQ-* 引用（登记表中已有该 REQ 也算通过）。
- `--base-tag`：基线 tag，默认 `base-r2612-e254292`（Phase 0 基线）。
- `--json`：机器可读报告（供编排器解析）；缺省为逐行文本。

## 6 项检查（各 PASS / WARN / FAIL）

| check | 内容 | FAIL 条件 |
|---|---|---|
| `branch` | 当前 git 分支；detached HEAD 记 WARN | 不在 git 仓 |
| `base_tag` | 基线 tag 存在且是 HEAD 祖先；非祖先记 WARN（历史分叉） | tag 不存在 |
| `workspace` | 根 pyproject.toml 声明的 uv 成员均有 pyproject.toml；`uv sync --check` 干净 | 成员缺失或 sync 不同步 |
| `execution_state` | `execution/<fid>/` 不存在 = PASS（clean start）；存在且有机器写的 summary.yaml = WARN（RESUME，报 total/status）；存在但无 summary = WARN（状态不明） | —（本项只 WARN，判断留给人） |
| `gate_runnable` | `make -n gate` 干跑可解析（**不真跑 gate**，gate 四步定义见 AGENT.md §9，不可改） | 干跑失败 |
| `feature_registered` | FEAT 编号在 `docs/requirements/features.md` 有登记，或 `--req` 引用已登记 | 两者皆无 |

## 结构化报告与 verdict

- 每行 `[PASS|WARN|FAIL] <check>: <detail>`；`--json` 时输出 `{feature_id, timestamp, verdict, checks:[{check,status,detail}]}`。
- verdict：任一 FAIL → `BLOCKED`（exit 1）；无 FAIL 有 WARN → `READY-WITH-WARNINGS`（exit 0）；全 PASS → `READY`（exit 0）。用法错误 exit 2（含未从仓根运行）。

## verdict 处置规则（编排器必须遵守）

1. **BLOCKED**：停止，把 FAIL 项原样上报用户（STOP 上报，禁静默绕过——hard_constraints 块 A）。不得自行「修好再跑」：登记 feature、补 tag、sync 环境都是写动作，须用户确认。
2. **READY-WITH-WARNINGS**：逐条向用户呈现 WARN。`execution_state` 为 RESUME 时必须与用户确认「续跑还是清场重开」后才能进 loop；detached HEAD / tag 分叉同理。
3. **READY**：可直接进入 loop Step 0。
4. 无论何种 verdict，报告本身应随 loop 记录留痕（编排器可把文本报告贴入 Step 0 记录），保史 append-only。