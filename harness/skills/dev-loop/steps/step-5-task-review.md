# Step 5. Task-Review (per-task batch + overall sweep; multi-round; HARD RULE applies)

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for global conventions and hard constraints — this file does NOT repeat them. The multi-round HARD RULE lives below in this step file (and in [`step-3-plan-review.md`](step-3-plan-review.md), since Step 3 is the other multi-round step).

Task-Review runs in **rounds**. Each round has TWO sequential parts:

1. **Per-task batch.** One `reviewer` subagent (Scenario: task-review, Scope: per-task — role file [`harness/agents/reviewer.md`](../../../agents/reviewer.md)) per task in scope (round 1 = every `done` task; round 2+ = only `step6_touched_tasks` — the task_id list the Step 6 fixer captured last round). Reviews are file-scoped; each spawn only audits its own task's implementation.
2. **Overall sweep.** After every per-task spawn in the round has returned, ONE `reviewer` subagent (Scenario: task-review, Scope: overall) against the WHOLE implemented dev-plan tree (every `done` task's on-disk code + audit trail). The overall reviewer catches cross-task defects per-task reviewers cannot see (cross-task signature mismatches, cross-task DRY, scenario / caller seam gaps, style drift, quality parity) and files its findings against the most-related EXISTING task block (no synthetic OVERALL task). The overall sweep ALWAYS scans the whole tree, even when the per-task batch is restricted to `step6_touched_tasks`.

After both parts return, the orchestrator computes the round aggregate folding per-task AND overall together, applies the HARD-RULE decision gate, and either advances to Step 6 (Fix) — which loops back into a fresh Step 5 round — or exits the loop.

Track each round with an integer `task_review_round` (start at 1) and echo `Task-Review round <task_review_round>:` in your message before spawning the per-task batch.

## Multi-round review discipline (HARD RULE)

After every round (per-task batch + overall sweep), the orchestrator inspects each subagent's Final Report for one machine-readable line and decides whether another round is mandatory.

**Per-subagent report line.** Each per-task `reviewer` reply AND the single overall-sweep `reviewer` reply MUST end with:

```
max_finding_severity = critical|major|minor|none
```

`max_finding_severity` is the strongest severity the reviewer assigned to any finding it filed this round. Step 5 does NOT use `append_recommendation_count` (that line is Plan-Review-only — only the Step 3 reviewers recommend new plan tasks; Task-Review files findings against existing tasks). If the overall reviewer surfaces a cross-task defect that genuinely needs a NEW plan task, it documents the gap in "Open risks / follow-ups" so the user can re-enter Step 3 on the next loop pass.

**Round aggregate.** The orchestrator computes (folding ALL per-task subagents AND the overall subagent):

- `round_max_severity` = strongest severity across all subagents in the round (`critical` > `major` > `minor` > `none`). Use `rg '^max_finding_severity = '` to grep each reply.

**Severity rubric** (single source: `harness/common/schema/self-review.schema.yaml`, restated in the reviewer role definition; the orchestrator trusts the reviewer's classification verbatim — do NOT second-guess severity in the orchestration layer):

- `critical` (↔ P0) — implementation is functionally wrong / fails the requirement / breaks existing behaviour; downstream Re-Review WILL fail.
- `major` (↔ P1) — implementation is incomplete or sloppy in a way that the next user / downstream consumer will hit; rework is required before the work is accepted.
- `minor` (↔ P2) — cosmetic / naming / comment / log-level; does not change runtime behaviour.

The P-tags are this repo's dual annotation (see SKILL.md "Severity dual annotation"); the machine-readable gate line stays in the critical/major/minor/none vocabulary UNCHANGED. Anti-noise rules (symbol anchors, rubric-not-precedent severity, doc-only ≤ minor) bind every reviewer — single source: [`hard_constraints.md`](../../../common/reference/hard_constraints.md) block C.

**Decision matrix** (orchestrator MUST follow). "Re-spawn" / "next round" below ALWAYS means another full Step 5 round = re-run the per-task batch followed by the overall sweep:

| `round_max_severity` | Decision |
|---|---|
| `critical` or `major` | **HARD RULE — mandatory next round (Step 6 (Fix) → next Step 5 round).** Spawn one `fixer` per task with `pending`/`blocked` findings (closing findings from BOTH the per-task batch AND the overall sweep), then re-run the per-task batch (`reviewer`, Scenario: task-review, Scope: per-task) against `step6_touched_tasks` followed by the overall sweep (Scope: overall, against the whole tree). User options: `proceed-to-fix` or `revise`. The "stop" / "approve" option is greyed out. |
| `minor` | AI/user discretion. Offer `declare-done` (close the loop), `proceed-to-fix` (still run Step 6 to clean minors), `revise`. Default recommendation: `proceed-to-fix` if minors are concentrated in ≥2 tasks, else `declare-done`. |
| `none` | AI/user discretion. Offer `declare-done` (close the loop), `another-round` (spot-check), `revise`. Default recommendation: `declare-done`. |

**Why the hard rule exists.** A reviewer (per-task OR overall) that finds even one `critical` or `major` defect has proven the implementation is not yet ready. Letting the user "approve" past such a round trains the loop to treat the rubric as advisory and ships broken code. The rubric is binding; the orchestrator enforces it. A false-positive `critical` wastes one fix-and-re-review round; a false-negative ships a bug. If the user disputes a severity, surface that as a `revise` action (re-spawn the reviewer with the disputed findings flagged), not as silent override. (Suspected false positives additionally have the ONE re-check channel of hard_constraints block C.)

## Per-round procedure

### 1. Enumerate the per-task batch scope

**Per-step parallel mode.** The user already chose `parallel` or `sequential` for THIS Task-Review run when they answered the inter-step approval gate at the boundary between Step 4 and Step 5 (`approve-parallel` / `approve-sequential` / `revise` form — see [`loop_step_gating.md`](../../../common/reference/loop_step_gating.md#loop-step-gating-discipline-shared-by-dev-loop-and-test-loop)). Carry that pick forward as `<step_5_run_mode>` and use it for EVERY round in THIS Task-Review run (Round 1, Round 2+ following Step 6 — there is no fresh user gate between Step 6 and the next Step 5 round). The Step 5 OVERALL sweep stays sequential regardless (only ONE subagent per round at the tail by design). Reviewers are read-only on source; parallel spawns are permitted by the single-writer discipline (hard_constraints block D).

- **Round 1:** all `done` tasks (the full Implement output). Use `compute_parallel_batches.py` so the topological batches respect `depends_on` even though the reviewer is read-only on dev_plan — concurrent reviewers across different tasks are safe (each writes only its own self-review block, and `append_task.py` already serialises via the loop-dir lock):

  ```bash
  uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
      --type dev-plan --feature-id <feature-id> \
      --status done \
      --max-parallel <task_parallel_count> \
      --output json
  ```

  (When `<step_5_run_mode> = sequential`, pass `--max-parallel 1`.)

- **Round 2+:** only the tasks that Step 6 just closed findings for (the tasks the fixer touched). You captured this `task_id` list during Step 6 as `step6_touched_tasks`; pipe it through `compute_parallel_batches.py` so the batches are still topologically ordered (in case the fixer touched two tasks where one depends on the other):

  ```bash
  uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
      --type dev-plan --feature-id <feature-id> \
      --task-id <T??,T??,...> \
      --max-parallel <task_parallel_count> \
      --output json
  ```

  Edges that resolve to tasks not in the filtered set are silently treated as already-satisfied (warnings are emitted to stderr — surface them to the user but continue).

In both rounds:

- Exit 0 → parse the `batches` list. Walk batches sequentially; spawn `len(batch)` per-task reviewers concurrently per batch when `<step_5_run_mode> = parallel`, one at a time when `<step_5_run_mode> = sequential`.
- Exit 1 → in round 1 means no `done` tasks (Step 4 produced nothing) — surface as a blocker. In round 2+ means the fixer closed everything and there's nothing left to re-review per-task; treat the per-task batch's `max_finding_severity` as `none` and still run the overall sweep (it may still surface a cross-task defect even when per-task is silent).
- Exit 3 → cycle detected. STOP and surface; this is a plan-quality blocker.

> The overall sweep (step 4 below) ALWAYS audits the WHOLE implemented dev-plan tree, NOT the per-round scope, and is ALWAYS a single sequential subagent at the tail. The scope filters above govern the per-task batch only.

### 2. Per-task batch: spawn ONE task-review `reviewer` per `task_id` in each batch

Walk the `batches` list one batch at a time. Inside a batch:

- If `<step_5_run_mode> = parallel`: spawn `len(batch)` reviewers concurrently — one per `task_id` in the batch. Wait for ALL of them to return before advancing.
- If `<step_5_run_mode> = sequential`: spawn the batch's tasks one at a time.

Prompt template (self-contained; used per-task whether spawned in parallel or in sequence):

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/reviewer.md —
Scenario: task-review, Scope: per-task.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Category: <category-name>
Task: <task_id>
Paths under review: <allowlist prefixes>
Selected solution option: <label or "none — requirement-only review">
Task-Review round: <task_review_round>

Task-review task (task_id=<task_id>; the surrounding category
<category-name> is placement metadata only — see
harness/common/schema/category.schema.yaml) per your reviewer
role definition. Walk through every dimension and every check
item of the multi-dimensional review section — no skipping.
File code-level findings into
execution/<feature-id>/dev_self_review/<category-name>/task_<task_id>.yaml
via append_task.py --type dev-self-review --category <category-name>.
Every finding's finding_requirement MUST start with the literal
prefix `[severity: critical|major|minor] — ` per the schema rubric,
followed by the dual-annotation P-tag (`[P0]`/`[P1]`/`[P2]`).
If at least one finding is `critical`, flip the dev-plan task
`status: done → blocked` via update_status.py.

Your Final Report MUST include the Severity summary section
(per-finding table with the P-tag column + the line
`max_finding_severity = critical|major|minor|none`). The
orchestrator greps that line verbatim to decide whether another
Fix → Re-Review round is mandatory.

After the per-task review, finalise with
git add execution/<feature-id>/dev_self_review/ execution/<feature-id>/dev_plan/
&& git commit (message explains WHY; skip_when_clean). No push —
no remote.
```

### 3. Per-task post-checks

After every per-task reviewer in a batch returns:

a. Read its Final Report; confirm the multi-dimensional table.
b. Confirm any new findings appear under `execution/<feature-id>/dev_self_review/<category-name>/task_<task_id>.yaml`.
c. Confirm the subagent's git report; verify with `git status --porcelain` (trust but verify).
d. **Capture the line** `max_finding_severity = …` (`rg '^max_finding_severity = '`). Record it in your per-round tally.
e. After ALL subagents in the batch have returned, advance to the next batch. After ALL batches in the round have run, move to step 4 below (overall sweep).

### 4. Overall sweep: spawn ONE task-review `reviewer` (Scope: overall)

After every per-task spawn has returned and steps 3.a-3.e have run for each, spawn ONE overall reviewer against the whole implemented tree.

**Pre-flight check.** Confirm the per-task batch has fully returned for THIS round before spawning the overall reviewer. The overall reviewer's prompt MUST include every per-task reviewer's Final Report severity table so it can suppress duplicates. If any per-task spawn is still in flight, STOP and wait.

Sequential — only one overall spawn per round. Prompt template:

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/reviewer.md —
Scenario: task-review, Scope: overall.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Paths under review: <allowlist prefixes>
Selected solution option: <label or "none — requirement-only review">
Task-Review round: <task_review_round>
Per-task batch scope (overall sweep always rescans the whole tree):
    <"all done tasks" (round 1) OR
     "step6_touched_tasks = T??,T??,..." (round 2+)>

Per-task reviewers' round summary (verbatim):
<paste every per-task subagent's "Severity summary" section,
 in the order the per-task subagents ran. Include the full
 per-finding table + the max_finding_severity line so the
 overall reviewer can cross-reference and suppress
 duplicates.>

Task-overall-review the WHOLE implemented dev-plan per your
reviewer role definition (Scope: overall). Walk through every
dimension and every check item — no skipping. File any
cross-task code-level findings into
execution/<feature-id>/dev_self_review/<host_category>/task_<host_task_id>.yaml
via append_task.py --type dev-self-review --category <host_category>
against the most-related EXISTING task_id (no synthetic OVERALL
task). Every finding's finding_requirement MUST start with the
literal prefix `[severity: critical|major|minor] — ` + the P-tag,
identify every involved task_id, and cite the dimension. If
at least one finding is `critical`, flip the affected
dev-plan task(s) `status: done → blocked` via
update_status.py (no --category flag).

Your Final Report MUST include the Severity summary section
(per-finding table + the line `max_finding_severity =
critical|major|minor|none`). Step 5 does NOT use
`append_recommendation_count` (Task-Review never appends
new plan tasks). If a cross-task defect needs a new plan
task, surface that in "Open risks / follow-ups" so the
parent / user can re-enter Step 3 on the next loop pass.

After the overall review, finalise with
git add execution/<feature-id>/dev_self_review/ execution/<feature-id>/dev_plan/
&& git commit (skip_when_clean if your review yielded no
findings AND no flip). No push — no remote.
```

### 5. Overall reviewer post-checks

After the overall subagent returns:

a. Read its Final Report; confirm the multi-dimensional pass/fail table is present AND the "Cross-references to per-task findings" section is present (proves it cross-referenced before filing).
b. Confirm any new findings appear under `execution/<feature-id>/dev_self_review/<category>/task_T<NN>.yaml`.
c. Confirm the subagent's git report shows a SHA (or "nothing to commit").
d. **Capture the line** `max_finding_severity = …` (`rg '^max_finding_severity = ' <reply>`). Record it as `overall_max_severity` in the round tally.
e. Capture any "Open risks / follow-ups" the overall reviewer surfaced that recommend new plan tasks — Task-Review cannot append them itself; if the user agrees the gap is real, the next loop iteration must re-enter Step 3 (Plan-Review).

> The overall reviewer is allowed (and expected when the implementation converges) to file zero findings. In that case its Final Report carries `max_finding_severity = none`, and contributes nothing to the round aggregate — the decision gate is then driven by the per-task lines alone.

### 6. Compute round aggregate (fold per-task AND overall)

- `round_max_severity` = strongest severity across ALL per-task subagents AND the overall subagent in this round (`critical` > `major` > `minor` > `none`).
- Step 5 does NOT contribute to an `append_recommendation_count` line (Task-Review never appends new plan tasks). The Plan-Review counterpart (`round_append_count` from Step 3) is unrelated.

### 7. Round summary to user

Tell the user:

- Round number, number of per-task reviews + 1 overall review.
- Per-task tally: `<critical_count> critical (P0), <major_count> major (P1), <minor_count> minor (P2)` (per-task subagents only).
- Overall tally: same shape (overall subagent only).
- Combined `round_max_severity = …`.
- Tasks now `blocked` in dev_plan (combine per-task + overall flips).
- Any "new plan task needed" follow-ups the overall reviewer surfaced (so the user knows whether to re-enter Step 3 on the next pass).

## Decision gate after the round (HARD RULE)

**Re-assignment guard (precondition to any clean exit).** If Step 6 re-opened any task via a fixer re-assignment (`reopened_by_reassignment` is non-empty) and any such owner is still `blocked` — its handed-off finding not yet closed — the loop CANNOT be `declare-done`'d this round, regardless of `round_max_severity`. That re-homed work is deliberately unresolved; treat the round as still carrying open work (offer `proceed-to-fix` / `revise`, never `declare-done`) until every re-opened owner is back to `done`.

Apply the "Multi-round review discipline (HARD RULE)" decision matrix above using `round_max_severity` folded from per-task AND overall (per step 6). All options are offered through the IDE approval gate (structured question when available, else plain-text option list):

- **`round_max_severity ∈ {critical, major}` → mandatory Fix + Re-Review.** Options:
  - `proceed-to-fix` → advance to Step 6 (Fix) for tasks with pending/blocked findings (from both the per-task batch AND the overall sweep), then return to Step 5 with `task_review_round + 1` once Step 6 finishes (Step 6 captures the touched-task list as `step6_touched_tasks` for round-N+1's per-task scope; the overall sweep always rescans the whole tree).
  - `revise` → free-form correction notes; orchestrator delegates to a custom fixer or re-spawns the reviewers (per-task and/or overall).
  - **No `approve` / `declare-done` option.** Per the HARD RULE, the loop cannot exit Task-Review while any `critical` / `major` finding stands (per-task OR overall).

- **`round_max_severity = minor` → AI/user discretion.** Options:
  - `proceed-to-fix` (recommended for hygiene when minors are concentrated in ≥2 tasks) → advance to Step 6 to clean up minors, then return to Step 5 round +1 (per-task batch + overall sweep).
  - `declare-done` → exit the loop and report the final state; the minor findings stay filed under `execution/<feature-id>/dev_self_review/<category>/task_T<NN>.yaml` as a paper trail for future passes.
  - `revise` → free-form correction notes.

- **`round_max_severity = none` → loop done by default.** Options:
  - `declare-done` (default) → exit the loop, report final state.
  - `another-round` → unusual but allowed if the user wants extra confidence (e.g. after a major refactor) — re-run per-task batch + overall sweep.
  - `revise` → free-form correction notes.

The orchestrator MUST follow this matrix verbatim; it does NOT get to second-guess severity. If the user pushes back on a severity classification, treat that as `revise` (re-spawn the relevant reviewer with the disputed finding flagged), not as silent override.

When the user picks `proceed-to-fix`, advance to [`step-6-task-review-fix.md`](step-6-task-review-fix.md). Step 6 reads the union of pending/blocked findings filed by the per-task batch AND the overall sweep — the fixer does not distinguish source; every finding is closed by the same procedure. When Step 6 returns, increment `task_review_round` by 1 and loop back to this step (per-task batch against `step6_touched_tasks`, then overall sweep against the whole tree).

## Final summary contribution

Per [`loop_final_summary.md`](../../../common/reference/loop_final_summary.md), Step 5 is where the loop normally exits, so it owns the loop's `Final exit reason` label and surfaces its own per-step counter.

- **Notes column.** Carry `rounds_run=<task_review_round>` (the final round number this step reached before the exit decision).
- **`Final exit reason` label.** The orchestrator sets this from the gate that actually exited the loop:
    - `step-5-clean-no-fix-needed` — Step 5 round 1 came back with `round_max_severity ∈ {none, minor}` AND the user picked `declare-done`; Step 6 was never entered.
    - `step-6-then-step-5-clean` — Step 6 ran at least once, then a subsequent Step 5 round came back with `round_max_severity ∈ {none, minor}` AND the user picked `declare-done`.
    - `user-terminated-early` — the user broke out of any earlier step (revise → "stop" or session abort) before Step 5 produced a clean round.
    - `user-revised-to-stop` — at any gate (Step 5 included) the user chose `revise` with notes whose effective resolution was "stop the loop without continuing".

Both clean labels (`step-5-clean-no-fix-needed` and `step-6-then-step-5-clean`) require the user to have explicitly picked `declare-done`; an `another-round` choice keeps the loop running and produces no exit label yet.