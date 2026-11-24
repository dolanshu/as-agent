# Step 4. Implement

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for the artefact convention link and the hard-constraints link — this file does NOT repeat them.

## Single-writer discipline (writing parallelism = 1 — NOT negotiable)

Implement is a WRITING step: its subagents edit source. Per [`hard_constraints.md`](../../../common/reference/hard_constraints.md) block D and [`loop_step_gating.md`](../../../common/reference/loop_step_gating.md), writing subagents run STRICTLY one at a time regardless of `<task_parallel_count>` — that knob only governs read-only review batches. The inter-step gate at the Step 3 → Step 4 boundary is therefore plain `approve` / `revise` (no `approve-parallel` option is offered for a writing step). There is no `<step_4_run_mode>` to carry: this step is always sequential.

## Enumerate the work batch list

Build the topological batch list from the dev_plan's `depends_on` graph using `compute_parallel_batches.py`. The script also doubles as the canonical "what is still pending and ready to run" list — it filters on `--status pending` AND walks the `depends_on` graph so that no batch ever contains a task whose deps are still `pending` themselves. Edges that resolve to `done` tasks (typical for re-runs) are silently treated as already-satisfied.

```bash
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id <feature-id> \
    --status pending \
    --max-parallel 1 \
    --output json
```

`--max-parallel 1` is FIXED here (single-writer discipline): every batch is a single task, and the batch list is a dependency-safe sequential work order.

- Exit 0 → parse the `batches` list. Walk it one single-task batch at a time, in order.
- Exit 1 → no `pending` tasks remain; Implement is fully drained. Skip ahead to the user-approval gate at the end of this step.
- Exit 3 → cycle detected. STOP and surface the cycle to the user — a cyclic `depends_on` is a plan-quality blocker that the planner / reviewer must resolve via `update_requirement.py` (paired with a finding) before Implement can run. Ask via the approval gate whether to reroute back to Step 3 (Plan-Review) for the fix or to abandon the loop.
- Warnings (`warnings: ["task T?? depends_on=T?? is not in the loaded set …"]`) usually indicate a `depends_on` referring to a `done` task from a prior implement round — that is benign and the script already drops the edge. Surface the warning list to the user but continue.

## Spawn ONE implementer per task, strictly sequentially

Walk the `batches` list one batch (= one task) at a time. Spawn ONE `implementer` subagent (role file [`harness/agents/implementer.md`](../../../agents/implementer.md)); wait for it to return, run the post-checks below (including the trust-but-verify `git status` / `git diff` comparison against its self-report), and only then spawn the next. Never have two writing subagents in flight in the same worktree.

If any subagent reports a hard error (gate failure, build failure, schema-violating yaml, commit failure), STOP at the task boundary, surface the failures, and ask the user before spawning the next task.

Prompt template (self-contained):

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/implementer.md.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Category: <category-name>
Task: <task_id>
Paths AI may touch: <allowlist prefixes>

Implement task (task_id=<task_id>; the surrounding category
<category-name> is placement metadata only — see
harness/common/schema/category.schema.yaml) per its
`task_requirement` in
execution/<feature-id>/dev_plan/<category-name>/task_<task_id>.yaml.
Honour every rule in your role definition (R1.1, R1.2, R1.2.1,
R1.2.2, R2.1, R2.2, R3.1, R3.2).

Source-of-truth chain:
- execution/<feature-id>/dev_plan/<category-name>/task_<task_id>.yaml
  — the per-task spec.
- <requirement-file> — the underlying requirement (read together
  with docs/requirements/prd.md for the REQ-numbered clauses).
- execution/<feature-id>/solution.md section for <selected option>
  — IF AND ONLY IF the orchestrator named a selected option above.
  Otherwise, the requirement file alone is the design source of
  truth.

Verification: run the task's DoD commands. Unless the task spec
names a narrower check, run `make gate` and require it green at
the repo baseline (see harness/skills/build-verify/SKILL.md for
the full chain and environment prerequisites). Never weaken an
assertion to make a check pass.

After implementing + verifying, apply the round-N append + status
flip via update_status.py per R3.1, then git add <explicit paths
you touched — include the CLI-regenerated summary.yaml on both
sides and any changed dev_plan category.yaml: WHY(F5), the CLI
refreshes them on every mutation> && git commit (message
explains WHY). No push — this repo has no remote
(hard_constraints block D).
```

After every task subagent returns:

1. Read its Final Report and skim the diff.
2. Confirm round-N was appended and `status: done` flipped via `update_status.py` (the script's stdout is in the report).
3. Confirm the subagent's git report shows a commit SHA; verify with `git status --porcelain` and `git diff HEAD~1 --stat` that the actual changes match its self-report (trust but verify, hard_constraints block D). An uncommitted working tree coming back from a writer is a subagent failure — STOP and surface.
4. Only after the post-checks pass, advance to the next task.

After ALL batches in the list have run successfully, ask via the approval gate for approval to move to Step 5 (Task-Review = per-task batch + overall sweep). Step 5's per-task batch is read-only parallelizable, so the gate offers `approve-parallel` / `approve-sequential` / `revise` (see [`loop_step_gating.md`](../../../common/reference/loop_step_gating.md)).