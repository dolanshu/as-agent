---
name: dev-loop
description: End-to-end orchestration loop that drives one feature (FEAT-NNN / REQ-* registered in docs/requirements/features.md) from (optional) Solution through Plan, Plan-Review, Implement, Task-Review, and Task-Review-Fix against a single requirement file (directly referencing docs/requirements/req-*.md + prd.md — no copying), gating every big step on explicit user approval. Use when the user asks to plan, implement, review, or fix-from-review a feature, or references this skill by name (`dev-loop`).
disable-model-invocation: true
---

# dev-loop

End-to-end orchestration loop for delivering one feature against a single requirement file. Each big step is gated by explicit user approval; each heavy-lifting step delegates to a role subagent (`harness/agents/`) dispatched through the current IDE's Agent/Task mechanism so the parent stays in pure orchestration mode.

WHY(port): ported from ntas-ml `tas_dev/.cursor/skills/dev-loop/` (SKILL.md + steps/step-0~7). The 8-step skeleton, per-step human approval gates, and the HARD-RULE convergence matrix (reviewer Final Report machine-readable line `max_finding_severity = critical|major|minor|none`; critical/major force Fix→re-Review with the approve option greyed out; minor is human discretion; none defaults to declare-done) are preserved UNCHANGED. Domain adaptation follows the bootstrap plan §4 mapping table (`docs/handoff/2026-11-24-as-agent-loop-bootstrap-plan.md`):

| ntas-ml concept | as-agent-loop replacement |
|---|---|
| feature-id `ntasfm-13193` | `FEAT-NNN` / `REQ-*` — existing ids registered in `docs/requirements/features.md`; no new number series |
| requirement file copied into `execution/requirement/` | directly reference `docs/requirements/req-*.md` + `docs/requirements/prd.md` (no copying; the `<requirement-file>` variable mechanism is kept) |
| C++/YANG/SBL engineer roles | Python / as_platform / reSIProcate C++ engineer |
| multi-repo allowlist (`sbl`, `cm-data-model`, …) | single monorepo; allowlist = workspace-relative PATH prefixes (`src/…`, `testbed/…`, `tests/…`, `docs/…`) |
| model-pinned `dev-*-subagent` | `harness/agents/{planner,implementer,reviewer,fixer}.md` role files with `Scenario:` / `Scope:` parameters; NO model pinning (recorded limitation, see `harness/agents/README.md`) |
| Cursor `AskQuestion` | IDE-neutral approval gate (structured-question tool when available, else plain-text option list) — see [`loop_step_gating.md`](../../common/reference/loop_step_gating.md) |
| `git add` / `commit` / `push` per subagent | `git add <explicit paths>` / `git commit` only — no remote, no push; message explains WHY (hard_constraints block D) |
| parallel writing subagents | writing subagent parallelism = 1 (single-writer discipline); only read-only review batches may run in parallel; overall sweep always ONE sequential spawn |
| `create_mr.py` (GitLab MR) in Step 7 | REMOVED — Step 7 = auto-commit verification + pending write-back list (待回写清单) + `archive_round.py` round snapshot |
| SonarQube / SBL checklists | AGENT.md engineering discipline (§5 coding conventions, §7 ADR annotations, §9 gate) + `make gate` verification |

## Orchestration mode (IDE adaptation — degraded scheme, measured in Phase 1)

→ See [`harness/agents/README.md`](../../agents/README.md). The orchestrating session MUST explicitly Read this SKILL.md and the current step file before acting; subagents are dispatched via the IDE's Agent/Task mechanism (tool name per `AGENT.md` §10.1 table). Every spawn prompt MUST be self-contained (appended messages cannot interrupt a running turn): goal, boundaries, verification commands, report format, PLUS (1) the [`hard_constraints.md`](../../common/reference/hard_constraints.md) link (subagent reads it before work), (2) the file allowlist, (3) `Feature ID:` + `Requirement file: <requirement-file>`, (4) the role definition file path (`harness/agents/<role>.md`) with its `Scenario:` / `Scope:` parameters, (5) `Category:` / `Task:` where per-task.

## Inputs you MUST collect from the user up front (Setup)

Before dispatching ANY subagent, gather and confirm (structured questions where the answer is yes/no or single-choice; plain text only for genuinely free-form input). Full checklist: [`steps/step-0-setup.md`](steps/step-0-setup.md).

1. **Feature ID** — `FEAT-NNN` (or a `REQ-*` slug for requirement-only work) already registered in `docs/requirements/features.md`. Used as the per-feature subtree slug (`execution/<feature-id>/…`) and in every spawn prompt's `Feature ID:` field.
2. **Requirement file** (`<requirement-file>`) — workspace-relative path, DEFAULT = the registered `docs/requirements/req-*.md` document (read together with `docs/requirements/prd.md` for REQ-numbered clauses). Direct reference, never copied into `execution/`. Any other existing path is accepted; the orchestrator verifies existence and passes `Requirement file: <requirement-file>` verbatim in EVERY spawn prompt.
3. **Paths AI may touch** — workspace-relative path prefixes the loop may read and modify (e.g. `src/platform/src/as_platform/`, `src/platform/tests/`, `testbed/contracts/`). All source edits are scoped to this allowlist; reads outside it are forbidden (hard_constraints block A).
4. **Run the Solution step?** — yes/no. If no, the loop jumps straight to Plan and the planner stays strictly on the requirement.
5. **(If Solution = yes, asked AFTER Solution completes) Selected option** — the user picks one option label from `execution/<feature-id>/solution.md`. Record the exact label.
6. **`task_parallel_count`** — max concurrent subagents inside the READ-ONLY review steps (Step 3 Plan-Review, Step 5 Task-Review) per-task batches. Suggested values `1` / `2` / `4`; default `2`. Writing steps (Step 4 Implement, Step 6 Fix) ALWAYS run with effective parallelism 1 regardless of this knob (single-writer discipline, hard_constraints block D). Passed to `compute_parallel_batches.py --max-parallel` when deriving review batch lists.
7. **Feature branch (optional)** — whether to create `feat/<feature-id>` before work starts; default: stay on the current branch. Also record `loop_base_ref = git rev-parse HEAD` at kickoff (the diff base for Step 7's lines-changed table).

After collecting inputs, present the kickoff confirmation summary (step-0 file) and wait for explicit approval before the first big step.

## Severity dual annotation (dev-loop domain extra)

Findings keep the schema-mandated literal prefix `[severity: critical|major|minor] — ` (single source: `harness/common/schema/self-review.schema.yaml`). This repo ADDITIONALLY dual-annotates every finding and every severity table with the 3rdparty-as gap-review scale: **critical ↔ P0, major ↔ P1, minor ↔ P2** (critical→P0). The P-tag follows the prefix inside `finding_requirement` (e.g. `[severity: critical] — [P0] …`) and appears as a column in Final Report severity tables. The machine-readable gate lines (`max_finding_severity = …`, `append_recommendation_count = N`) stay in the critical/major/minor/none vocabulary UNCHANGED — the HARD-RULE matrix reads them verbatim.

## Artefact convention

→ See [`dev_artifact.md`](../../common/reference/dev_artifact.md).

## CLI scripts

→ See [`loop_cli_scripts.md`](../../common/reference/loop_cli_scripts.md). Invocation from the repo root: `uv run --with pyyaml python harness/common/script/cli/<script>.py` (`-h` first for the compact summary + exit codes, then read the module docstring in full — it is the canonical contract; WHY(F3): long `-h` output was truncated by IDE terminal capture, a file read never truncates).

## Hard constraints honoured by every subagent

→ See [`hard_constraints.md`](../../common/reference/hard_constraints.md).

## Step gating discipline

→ See [`loop_step_gating.md`](../../common/reference/loop_step_gating.md).

## Step timing tracking

→ See [`loop_step_timing.md`](../../common/reference/loop_step_timing.md).

# Big steps

Walk these one at a time, gating on user `approve` / `revise` between every transition. Every step's procedure lives in its own file under [`steps/`](steps/); this top-level file is the index — it names which role each step dispatches and links to the per-step file for the full procedure.

- **Step 0 — Setup (no subagent).** Run `sdlc-precheck` first, collect inputs, echo the kickoff block, gate on user approval. → [`steps/step-0-setup.md`](steps/step-0-setup.md)
- **Step 1 — (Optional) Solution.** Dispatch `planner` (Scenario: solution) once to write `solution.md`, then ask the user to pick the final option. → [`steps/step-1-solution.md`](steps/step-1-solution.md)
- **Step 2 — Plan.** Dispatch `planner` (Scenario: plan-design) once to emit the dev_plan tree (categories + tasks, E18 work-plan spec template + ADR-0020 toggle adjudication section). → [`steps/step-2-plan.md`](steps/step-2-plan.md)
- **Step 3 — Plan-Review (multi-round; HARD RULE applies).** Each round runs `reviewer` (Scenario: plan-review, Scope: per-task) per task, then ONE `reviewer` (Scenario: plan-review, Scope: overall) against the whole tree; orchestrator folds severities + recommendation counts and loops until the gate permits exit. → [`steps/step-3-plan-review.md`](steps/step-3-plan-review.md)
- **Step 4 — Implement.** Dispatch ONE `implementer` per `pending` plan task, STRICTLY SEQUENTIAL (writing parallelism = 1). → [`steps/step-4-implement.md`](steps/step-4-implement.md)
- **Step 5 — Task-Review (multi-round; HARD RULE applies).** Each round runs `reviewer` (Scenario: task-review, Scope: per-task) per task in scope, then ONE `reviewer` (Scenario: task-review, Scope: overall) against the whole tree; orchestrator folds severities and either advances to Step 6 (Fix) or exits. → [`steps/step-5-task-review.md`](steps/step-5-task-review.md)
- **Step 6 — Task-Review-Fix.** Dispatch ONE `fixer` per task with pending/blocked findings, STRICTLY SEQUENTIAL (writing parallelism = 1); always loops back into a fresh Step 5 round. → [`steps/step-6-task-review-fix.md`](steps/step-6-task-review-fix.md)
- **Step 7 — Summary (no subagent).** Orchestrator verifies the auto-commit trail, computes the lines-changed table (`count_diff_lines.py --repo . --target-branch <loop_base_ref>`), writes the final summary per [`loop_final_summary.md`](../../common/reference/loop_final_summary.md) INCLUDING the pending write-back list (状态词/验收矩阵/VERSION 留维护者), and invokes `archive_round.py --feature-id <fid> --req-version <requirement-file>` for the committed round snapshot (CLI landed; its module docstring is the canonical contract — `-h` carries the compact summary + exit codes, F3). NO MR creation. Runs ONLY when Step 5's gate chose `declare-done`. → [`steps/step-7-summary.md`](steps/step-7-summary.md)

# Final summary

→ See [`steps/step-7-summary.md`](steps/step-7-summary.md). Step 7 IS the final summary for dev-loop; it uses the shared [`loop_final_summary.md`](../../common/reference/loop_final_summary.md) mechanism (output path / shape / discipline) plus the dev-loop-specific additions declared in the step file.

# Anti-patterns to avoid

→ See [`dev_anti_patterns.md`](../../common/reference/dev_anti_patterns.md).