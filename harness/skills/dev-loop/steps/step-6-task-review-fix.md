# Step 6. Task-Review-Fix (driven by Step 5's HARD-RULE decision)

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for the artefact convention link and the hard-constraints link, and read [`step-5-task-review.md`](step-5-task-review.md) for the multi-round HARD RULE that routes Step 5 (per-task batch + overall sweep) → Step 6 → next Step 5 round — this file does NOT repeat them.

Step 6 is reached when Step 5's decision gate selected `proceed-to-fix` (mandatory under the HARD RULE if `round_max_severity ∈ {critical, major}`; optional at `minor`). Step 6 always feeds back into a fresh Step 5 round (`task_review_round + 1`), unless Step 5's gate had been at `minor` and the user opted to `declare-done` directly without a fix-then-re-review pass.

The work batch unions findings filed by BOTH the Step 5 per-task batch AND the Step 5 overall sweep — the fixer does not distinguish source; every `pending` / `blocked` finding under a task block is closed by the same procedure.

## Single-writer discipline (writing parallelism = 1 — NOT negotiable)

Step 6 is reached internally from Step 5's combined decision gate (when the user picked `proceed-to-fix`); there is no fresh inter-step approval question between Step 5 and Step 6. Fix is a WRITING step: per [`hard_constraints.md`](../../../common/reference/hard_constraints.md) block D, fixers run STRICTLY one at a time regardless of `<task_parallel_count>` and regardless of `<step_5_run_mode>` (that pick governs only the read-only review batches). The batch list below is a dependency-safe sequential work order.

## Enumerate the work batch list

Find every self-review block with at least one `pending` / `blocked` finding via `find_task.py`, capture the `task_id` list, then derive the topological batch list via `compute_parallel_batches.py` against the dev-plan tree (NOT the self-review tree — the dependency graph lives on the plan side). The fixer's edits MAY include code edits inside the allowlist plus self-review status flips and the optional `dev-plan blocked → done` unblock.

```bash
uv run --with pyyaml python harness/common/script/cli/find_task.py \
    --type dev-self-review --feature-id <feature-id> \
    --status pending,blocked --limit 10 --no-body
```

- Exit 0 → capture the full `task_id` list as `step6_touched_tasks` (the variable Step 5's per-task batch "Round 2+" scope reads).
- Exit 1 → no task block has any unresolved finding; Step 6 is a no-op. Loop back to Step 5 with `task_review_round + 1` anyway (the re-review will see zero findings and the gate will close the loop). The Step 5 overall sweep still runs as a sanity sweep against the whole tree. Skip the rest of this step.
- Truncation footer → finish this batch, then re-run the same command. Append every truncation batch's `task_id` values to `step6_touched_tasks`.

Then run the parallel-batches CLI on `step6_touched_tasks` to derive the topological order:

```bash
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id <feature-id> \
    --task-id <step6_touched_tasks comma-joined> \
    --max-parallel 1 \
    --output json
```

`--max-parallel 1` is FIXED (single-writer discipline): every batch is a single task.

- Exit 0 → parse the `batches` list. Walk it one single-task batch at a time, in order. Edges that resolve to tasks NOT in `step6_touched_tasks` are silently treated as already-satisfied (the fixer typically only touches a subset of the tree, so dropped edges to `done` tasks elsewhere are expected).
- Exit 3 → cycle detected. STOP — this is a plan-quality blocker. Surface to the user; route back to Step 3 (Plan-Review) for the fix.

## Spawn ONE fixer per task, strictly sequentially

Walk the `batches` list one batch (= one task) at a time. Spawn ONE `fixer` subagent (role file [`harness/agents/fixer.md`](../../../agents/fixer.md)); wait for it to return, run the post-checks below (including the trust-but-verify `git status` / `git diff` comparison), and only then spawn the next. If any fixer reports a hard error (gate failure, schema-violating yaml, commit failure), STOP at the task boundary and surface it before spawning the next.

Prompt template (self-contained):

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/fixer.md.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Category: <category-name>
Task: <task_id>
Paths AI may touch: <allowlist prefixes>

Fix every pending / blocked finding under task (task_id=<task_id>;
the surrounding category <category-name> is placement metadata
only — see harness/common/schema/category.schema.yaml) in
execution/<feature-id>/dev_self_review/<category-name>/task_<task_id>.yaml
per your role definition. Your scope is the union of
finding_requirement values for THIS task; do NOT widen.

Each finding's finding_requirement starts with the literal prefix
`[severity: critical|major|minor] — ` (followed by the P-tag). The
prefix is informational (the prior reviewer's classification);
leave it untouched. Address critical (P0) findings first, then
major (P1), then minor (P2) — but close every pending/blocked
finding before you exit (fix / block / disagree paths per your
role definition; a `disagreed` verdict needs rubric-cited evidence,
never silent dropping).

For each finding (in finding_index order):
1. Read finding_requirement; understand which file/function/scenario
   it requires you to fix (symbol anchors, not bare line numbers).
2. Make the code edit; run validators (task DoD commands; `make gate`
   green at baseline unless the spec names a narrower check — see
   harness/skills/build-verify/SKILL.md); confirm the fix. Never
   weaken an assertion to make a check pass.
3. Apply round-N append + status flip via update_status.py
   (--type dev-self-review) for that finding.

After every finding is closed, if the dev-plan task is currently
`status: blocked` AND every finding now has `status: done`, flip
the dev-plan task back to `status: done` via update_status.py
(--type dev-plan).

Then git add <explicit paths you touched — include the
CLI-regenerated summary.yaml on both sides and any changed
dev_plan category.yaml: WHY(F5)> && git commit (message
explains WHY). No push — no remote (hard_constraints block D).
```

After every fixer returns:

1. Confirm every finding's round-N was appended and `status: done` (or evidence-backed `blocked`/`disagreed`) flipped (via the report's `update_status.py` stdouts).
2. Confirm the dev-plan task was unblocked if applicable.
3. Confirm the git commit; verify actual changes with `git status --porcelain` / `git diff` against its self-report (trust but verify).
4. Only after the post-checks pass, advance to the next task.

## Commit fixer re-assignments (orchestrator-side)

The per-task fixers are confined to their own task's findings and CANNOT re-open another task. When a fixer judges that a finding's work belongs to a DIFFERENT task, it marks its own finding `blocked` and emits a `reassign_recommendation` block (with a `reassign_recommendation_count = N` line). The orchestrator runs sequentially here, so committing these cross-task re-opens is race-free — this mirrors Step 3's `append_recommendation` handshake. After ALL batches in this Step 6 have returned, for each fixer reply run `rg '^reassign_recommendation_count = '`; for every reply with `N > 0`, extract the single `reassign_recommendation:` YAML block and, for each entry:

1. Resolve the owner's `<owner_category>` from the plan tree, which always contains the task (`task_id` is the unique key): `uv run --with pyyaml python harness/common/script/cli/find_task.py --type dev-plan --feature-id <feature-id> --task-id <owner_task_id> --no-body` (header prints `category=<NAME>`). Run the same query under `--type dev-self-review` to decide the append shape in step 2: if a self-review block already exists use `"finding": { … }`, otherwise use `"findings": [ … ]`.
2. File the handed-off finding against the owner (shape per `harness/common/schema/self-review.schema.yaml`; use `"findings": [ … ]` when the owner has no self-review block yet, else `"finding": { … }`):

```bash
uv run --with pyyaml python harness/common/script/cli/append_task.py \
    --type dev-self-review --feature-id <feature-id> \
    --category <owner_category> \
    --task-json '{
      "task_id": "<owner_task_id>",
      "finding": {
        "finding_requirement": "<entry.finding_requirement, verbatim>",
        "what_is_done": "",
        "status": "pending",
        "done": false
      }
    }'
```

3. Re-open the owner's plan task so `done: false`:

```bash
uv run --with pyyaml python harness/common/script/cli/update_status.py \
    --type dev-plan --feature-id <feature-id> \
    --update-data '{
      "task_id": "<owner_task_id>",
      "status": "blocked",
      "what_is_done_append": "--- round <task_review_round> (re-assignment) ---\nRe-opened: Step-6 fixer of <source task_id> re-homed work here (see new finding)."
    }'
```

4. Add `<owner_task_id>` to `step6_touched_tasks` so the next Step 5 round re-reviews it, and to a `reopened_by_reassignment` set the Step 5 decision gate reads.

`motivation` is reporting-only — discard it (the rationale lives in the fixer's blocked-finding round-N note and in the finding you just filed). After all entries, run `uv run --with pyyaml python harness/common/script/cli/check_review_quality.py status --type dev-self-review --feature-id <feature-id>` and `uv run --with pyyaml python harness/common/script/cli/check_plan_quality.py status --type dev-plan --feature-id <feature-id>` (capture both stdouts), then orchestrator-side `git add execution/<feature-id>/dev_plan/ execution/<feature-id>/dev_self_review/ && git commit -m "<feature-id>: task-review-fix round <task_review_round> — re-homed M re-assigned finding(s) to <T??,…> and re-opened them"`. Explicit paths only — never `git add -A`. No push.

Because each re-opened owner is now `blocked` with a fresh `pending` finding, Step 6's enumeration (`find_task.py --status pending,blocked`) picks it up on the next cycle and the next Step 5 round re-reviews it. Surface every re-home in the round summary (`re-homed <finding> from <src> → <owner>; <owner> re-opened`). The loop MUST NOT be `declare-done`'d while any `reopened_by_reassignment` owner is still `blocked` — see Step 5's decision gate.

After ALL batches return successfully:

- **Increment `task_review_round`** by 1.
- **Loop back to Step 5** with `step6_touched_tasks` as the round-N+1 scope for the per-task batch (its "Round 2+" branch reads exactly this list); the overall sweep always rescans the whole tree regardless.
- The HARD RULE still applies: the new Step 5 round (per-task batch + overall sweep) will run, file any remaining findings (or none), and its combined decision gate decides whether ANOTHER Step 6 round is mandatory.

(There is NO standalone "user approval gate" between Step 6 and the next Step 5 — Step 5's decision gate already took the user's decision when it picked `proceed-to-fix`. The next user gate is the fresh Step 5 round's decision gate.)