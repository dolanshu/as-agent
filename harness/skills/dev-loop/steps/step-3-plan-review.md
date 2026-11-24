# Step 3. Plan-Review (per-task batch + overall sweep; multi-round; HARD RULE applies)

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for global conventions and hard constraints — this file does NOT repeat them. The multi-round HARD RULE lives below in this step file (and in [`step-5-task-review.md`](step-5-task-review.md), since Step 5 is the other multi-round step).

Plan-Review runs in **rounds**. Each round has TWO sequential parts:

1. **Per-task batch.** One `reviewer` subagent (Scenario: plan-review, Scope: per-task — role file [`harness/agents/reviewer.md`](../../../agents/reviewer.md)) per `pending` task (round 1) or per `pending`/`blocked` task (round 2+). Reviews are file-scoped; each spawn only audits its own task's spec.
2. **Overall sweep.** After every per-task spawn in the round has returned, ONE `reviewer` subagent (Scenario: plan-review, Scope: overall) against the WHOLE dev-plan tree. The overall reviewer catches cross-task defects per-task reviewers cannot see (conflicts, sequencing, quality parity, DRY across tasks, REQ-coverage at the seams, convention drift) and files its findings against the most-related EXISTING task block (no synthetic OVERALL task).

After both parts return, the orchestrator computes round aggregates folding per-task AND overall together, applies the HARD-RULE decision gate, and either loops (re-running both parts) or exits.

Track each round with an integer `plan_review_round` (start at 1) and echo `Plan-Review round <plan_review_round>:` in your message before spawning the per-task batch.

## Multi-round review discipline (HARD RULE)

After every round (per-task batch + overall sweep), the orchestrator inspects each subagent's Final Report for two machine-readable lines and decides whether another round is mandatory.

**Per-subagent report lines.** Each per-task `reviewer` reply AND the single overall-sweep `reviewer` reply MUST end with:

```
max_finding_severity = critical|major|minor|none
append_recommendation_count = N
```

`max_finding_severity` is the strongest severity the reviewer assigned to any finding it filed this round. `append_recommendation_count` is the number of brand-new plan tasks the reviewer recommends the orchestrator commit via `append_task.py` (Plan-Review only — neither the Step 5 per-task reviewer nor the Step 5 overall reviewer emits this line).

**Round aggregates.** The orchestrator computes (folding ALL per-task subagents AND the overall subagent):

- `round_max_severity` = strongest severity across all subagents in the round (`critical` > `major` > `minor` > `none`). Use `rg '^max_finding_severity = '` to grep each reply.
- `round_append_count` = sum of `append_recommendation_count` across all subagents. Use `rg '^append_recommendation_count = '` to grep each reply.

**Severity rubric** (single source: `harness/common/schema/self-review.schema.yaml`, restated in the reviewer role definition; the orchestrator trusts the reviewer's classification verbatim — do NOT second-guess severity in the orchestration layer):

- `critical` (↔ P0) — artefact is unimplementable / functionally wrong; the next downstream step would build on a broken foundation.
- `major` (↔ P1) — artefact is implementable but the downstream step will have to guess or do significant rework.
- `minor` (↔ P2) — cosmetic / naming / comment / duplicated-but-consistent; does not change downstream behaviour.

The P-tags are this repo's dual annotation (see SKILL.md "Severity dual annotation"); the machine-readable gate lines stay in the critical/major/minor/none vocabulary UNCHANGED. Anti-noise rules (symbol anchors, rubric-not-precedent severity, doc-only ≤ minor) bind every reviewer — single source: [`hard_constraints.md`](../../../common/reference/hard_constraints.md) block C.

**Decision matrix** (orchestrator MUST follow). "Re-spawn" / "another round" below ALWAYS means another full Step 3 round = re-run the per-task batch followed by the overall sweep:

| `round_max_severity` | `round_append_count` | Decision |
|---|---|---|
| `critical` or `major` | (any) | **HARD RULE — mandatory next round.** Re-run the per-task batch against the still-`pending` (and `blocked`) tasks, THEN the overall sweep. The reviewers are also the fixers for plan-level findings (`update_requirement.py` + `append_recommendation` + `blocked → pending` unblock). User options: `proceed-to-next-round` or `revise`. The "stop" / "approve" option is greyed out. |
| `minor` or `none` | `> 0` | **HARD RULE — mandatory next round (recommendation-driven).** Orchestrator commits the recommended tasks (folding per-task + overall recommendations from this round) via `append_task.py`, then re-runs the per-task batch against ONLY the newly-appended task_ids (the prior tasks already passed) followed by the overall sweep against the whole tree. User options: `proceed-to-next-round` or `revise`. No `proceed` option — no plan task may enter Implement without at least one plan-review pass. |
| `minor` | `0` | AI/user discretion. Offer `proceed`, `another-round`, `revise`. Default recommendation: `proceed`, but the user may opt for `another-round` if minors collectively look like systemic drift. |
| `none` | `0` | AI/user discretion. Offer `proceed`, `another-round`, `revise`. Default recommendation: `proceed`. |

**Why the hard rule exists.** A reviewer (per-task OR overall) that finds even one `critical` or `major` defect has proven the artefact is not yet ready. Letting the user "approve" past such a round trains the loop to treat the rubric as advisory and ships broken artefacts. The rubric is binding; the orchestrator enforces it. A false-positive `critical` wastes one round; a false-negative ships a broken artefact. If the user disputes a severity, surface that as a `revise` action (re-spawn the reviewer with the disputed findings flagged), not as silent override. (Suspected false positives additionally have the ONE re-check channel of hard_constraints block C.)

## Per-round procedure

### 0. Per-step parallel mode

The user already chose `parallel` or `sequential` for THIS Plan-Review run when they answered the inter-step approval gate at the boundary between Step 2 and Step 3 (`approve-parallel` / `approve-sequential` / `revise` form — see [`loop_step_gating.md`](../../../common/reference/loop_step_gating.md#loop-step-gating-discipline-shared-by-dev-loop-and-test-loop)). Carry that pick forward as `<step_3_run_mode>` and use it for EVERY round in THIS Plan-Review run; if the user wants to flip mid-loop they can do so via that round's summary `revise` action. The Step 3 OVERALL sweep stays sequential regardless (only ONE subagent per round at the tail by design). Reviewers are read-only on source; parallel spawns are permitted by the single-writer discipline (hard_constraints block D) because their only writes are CLI-serialised artefact mutations.

### 1. Enumerate the per-task batch scope

Build the topological batch list from the dev_plan's `depends_on` graph using `compute_parallel_batches.py`. Re-query after each round finishes — never cache a stale list across rounds. Concurrent reviewers across different tasks are safe because each writes only its own self-review block (and `append_task.py` already serialises via the loop-dir-level lock).

```bash
# Round 1 — only pending tasks (planner never emits blocked):
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id <feature-id> \
    --status pending \
    --max-parallel <task_parallel_count> \
    --output json

# Round 2+ — pending AND blocked, so the reviewer can re-check
# the blocker now that its prior task_requirement rewrites and
# append_recommendation appends have landed:
uv run --with pyyaml python harness/common/script/cli/compute_parallel_batches.py \
    --type dev-plan --feature-id <feature-id> \
    --status pending,blocked \
    --max-parallel <task_parallel_count> \
    --output json
```

When the previous round was triggered by a non-zero `round_append_count` (the recommendation-driven branch), restrict THIS round's per-task batch to ONLY the freshly-appended `task_id` values from `appended_task_refs` — those are the only never-reviewed tasks. Pass `--task-id <T??,T??,...>` instead of the `--status` flag above.

(When `<step_3_run_mode> = sequential`, pass `--max-parallel 1` so each batch is a single task.)

- Exit 0 → parse the `batches` list. Each batch is one set of `task_id` values that may run concurrently (subject to `--max-parallel`); batches run sequentially. The `warnings:` field lists dropped dangling-ref edges (typically deps pointing to tasks already promoted to `done` in a re-run) — surface them to the user but continue.
- Exit 1 → no `pending` (round 1) or `pending`/`blocked` (round 2+) tasks remain. If this is round 1, that means the planner produced no tasks — surface that as a blocker. If this is round 2+, every plan task is now `done` (which Plan-Review never does on its own — surface as an orchestration error and STOP); the loop cannot continue without an in-scope task.
- Exit 3 → cycle detected. STOP — surface the cycle to the user. A cyclic `depends_on` is a plan-quality blocker; ask via the approval gate whether to reroute the reviewer via `revise` (re-spawn with notes that demand a `task_requirement` rewrite to break the cycle) or to abandon the loop.

> The overall sweep (step 4 below) ALWAYS audits the WHOLE dev-plan tree regardless of the per-task scope, and is ALWAYS a single sequential subagent at the tail of the round. The batch logic above governs the per-task batch only.

### 2. Per-task batch: spawn ONE plan-review `reviewer` per `task_id` in each batch

Walk the `batches` list one batch at a time. Inside a batch:

- If `<step_3_run_mode> = parallel`: spawn `len(batch)` reviewers concurrently — one per `task_id` in the batch. Wait for ALL of them to return before advancing.
- If `<step_3_run_mode> = sequential`: spawn the batch's tasks one at a time.

Prompt template (self-contained; used per-task whether spawned in parallel or in sequence):

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/reviewer.md —
Scenario: plan-review, Scope: per-task.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Category: <category-name>
Task: <task_id>
Paths under review: <allowlist prefixes>
Selected solution option: <label or "none — requirement-only review">
Plan-Review round: <plan_review_round>

Plan-review task (task_id=<task_id>; the surrounding category
<category-name> is placement metadata only — see
harness/common/schema/category.schema.yaml) per your reviewer
role definition. Walk through every dimension and every check
item of the multi-dimensional review section — no skipping.
File any plan-level findings into
execution/<feature-id>/dev_self_review/<category-name>/task_<task_id>.yaml
via append_task.py --type dev-self-review --category <category-name>.
Every finding's finding_requirement MUST start with the literal
prefix `[severity: critical|major|minor] — ` per the schema rubric,
followed by the dual-annotation P-tag (`[P0]`/`[P1]`/`[P2]`).
If at least one finding is `critical`, flip the dev-plan task
`status: pending → blocked` via update_status.py.

Your Final Report MUST include the Severity summary section
(per-finding table with the P-tag column + the lines
`max_finding_severity = critical|major|minor|none` and
`append_recommendation_count = N`). The orchestrator greps both
lines verbatim to decide whether another round is mandatory.

After the per-task review, finalise with
git add execution/<feature-id>/dev_self_review/ execution/<feature-id>/dev_plan/
&& git commit (message explains WHY; skip_when_clean if your
review yielded no findings AND no flip). No push — no remote.
```

### 3. Per-task post-checks

After every per-task subagent in a batch returns:

a. Read its Final Report; confirm the multi-dimensional pass/fail table is present.
b. Confirm any new findings appear under `execution/<feature-id>/dev_self_review/<category-name>/task_<task_id>.yaml`.
c. Confirm the subagent's git report shows a SHA (or "nothing to commit"); verify with `git status --porcelain` (trust but verify).
d. **Capture the line** `max_finding_severity = …` (`rg '^max_finding_severity = ' <reply>`). Record it in your per-round tally.
e. **Capture the line** `append_recommendation_count = N` (`rg '^append_recommendation_count = ' <reply>`). If `N > 0`, extract the `append_recommendation:` YAML block (the only YAML code fence whose top-level key is `append_recommendation`) and store it for the orchestrator-side append step below (which folds per-task + overall recommendations). Record `N` in your per-round tally.
f. After ALL subagents in the batch have returned, advance to the next batch. After ALL batches in the round have run, move to step 4 (overall sweep).

### 4. Overall sweep: spawn ONE plan-review `reviewer` (Scope: overall)

After every per-task spawn has returned and steps 3.a-3.f have run for each, spawn ONE overall reviewer against the whole tree.

**Pre-flight check.** Confirm the per-task batch has fully returned for THIS round before spawning the overall reviewer. The overall reviewer's prompt MUST include every per-task reviewer's Final Report severity table (per the role's `Non-Negotiable Inputs`) so it can suppress duplicates. If any per-task spawn is still in flight, STOP and wait.

Sequential — only one overall spawn per round. Prompt template:

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/reviewer.md —
Scenario: plan-review, Scope: overall.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Paths under review: <allowlist prefixes>
Selected solution option: <label or "none — requirement-only review">
Plan-Review round: <plan_review_round>

Per-task reviewers' round summary (verbatim):
<paste every per-task subagent's "Severity summary" section
 + "New plan tasks to append" block, in the order the
 per-task subagents ran. Include the full per-finding table
 + the max_finding_severity / append_recommendation_count
 lines so the overall reviewer can cross-reference and
 suppress duplicates.>

Plan-overall-review the WHOLE dev-plan tree per your reviewer
role definition (Scope: overall). Walk through every dimension
and every check item — no skipping. File any cross-task
plan-level findings into
execution/<feature-id>/dev_self_review/<host_category>/task_<host_task_id>.yaml
via append_task.py --type dev-self-review --category <host_category>
against the most-related EXISTING task_id (no synthetic OVERALL
task). Every finding's finding_requirement MUST start with the
literal prefix `[severity: critical|major|minor] — ` + the P-tag,
identify every involved task_id, and cite the dimension. If
at least one finding is `critical`, flip the affected
dev-plan task(s) `status: pending → blocked` via
update_status.py (no --category flag).

Your Final Report MUST include the Severity summary section
(per-finding table + the lines `max_finding_severity =
critical|major|minor|none` and `append_recommendation_count
= N`). The orchestrator greps both lines verbatim to decide
whether another round is mandatory; both are folded into
the round aggregate alongside the per-task lines.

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
e. **Capture the line** `append_recommendation_count = N` (`rg '^append_recommendation_count = ' <reply>`). If `N > 0`, extract the `append_recommendation:` YAML block. Record as `overall_append_count` and `overall_appendments` for the orchestrator-side append step below.

> The overall reviewer is allowed (and expected when the plan converges) to file zero findings. In that case its Final Report carries `max_finding_severity = none` AND `append_recommendation_count = 0`, and contributes nothing to the round aggregate — the decision gate is then driven by the per-task lines alone.

### 6. Commit recommended new plan tasks (orchestrator-side `append_task.py`)

Subagents NEVER call `append_task.py --type dev-plan` themselves. Recommendations from BOTH the per-task batch AND the overall sweep are appended together in subagent-run order (per-task subagents' recommendations first, in the order they ran; the overall subagent's recommendations last).

For each recommendation, append the plan task into the named category. When the recommendation names a category that does NOT yet exist on disk, ALSO pass `--category-description '<recommendation.category_description>'` so `append_task.py` auto-creates the category before appending the task — the auto-create behaviour is owned by `category.schema.yaml` / `dev-plan.schema.yaml`:

```bash
uv run --with pyyaml python harness/common/script/cli/append_task.py \
    --type dev-plan --feature-id <feature-id> \
    --category <recommendation.category> \
    [--category-description '<recommendation.category_description>'] \
    --task-json '{
      "name": "<recommendation.name>",
      "depends_on": <recommendation.depends_on>,
      "task_requirement": "<recommendation.task_requirement>",
      "what_is_done": "",
      "status": "pending",
      "done": false
    }'
```

- The subagent's `append_recommendation` block includes a `category_description` field whenever it proposes a brand-new category. Pass that field through verbatim. Omit `--category-description` when the category already exists on disk.
- The subagent's `append_recommendation` block ALSO includes a `depends_on:` list on every entry. Forward it verbatim into the `--task-json` payload. If `append_task.py` rejects the call (the script enforces the validation rules `dev-plan.schema.yaml` defines), surface the rejection back to the user and re-spawn the reviewer with `revise` notes to fix the recommendation.
- Discard the recommendation's `motivation` field — it is a reporting-only field. The motivation is preserved in the upstream finding the subagent already filed.
- `append_task.py` serialises concurrent overlapping calls against the same loop dir via a loop-dir-level lock; concurrent recommendations against the same loop dir therefore serialise safely.
- Capture each `append_task.py` call's stdout (it prints `category=<NAME> task_id=<T??>`). Tally these as `appended_task_refs` (list of `task_id` values; the accompanying `category=<NAME>` is informational provenance only, since `task_id` alone is the unique key) for the round summary AND for the next round's review scope.
- After all appends, run `uv run --with pyyaml python harness/common/script/cli/check_plan_quality.py all --type dev-plan --feature-id <feature-id>` and capture stdout — confirm dedupe / renumber / status / yaml still pass with the appended tasks in place.
- Then perform an orchestrator-side `git add execution/<feature-id>/dev_plan/ && git commit -m "<feature-id>: plan-review round <plan_review_round> — appended N recommended task(s) (T??, T??, …) per plan-review reviewer recommendations"` so the appended tasks land before the next round's enumeration. Explicit paths only — never `git add -A` (hard_constraints block D; parallel sessions may share this worktree). No push.

### 7. Compute round aggregates (fold per-task AND overall)

- `round_max_severity` = strongest severity across ALL per-task subagents AND the overall subagent in this round (`critical` > `major` > `minor` > `none`).
- `round_append_count` = sum of `append_recommendation_count` across ALL per-task subagents AND the overall subagent.

### 8. Round summary to user

Tell the user:

- Round number, number of per-task reviews + 1 overall review.
- Per-task tally: `<critical_count> critical (P0), <major_count> major (P1), <minor_count> minor (P2)` (per-task subagents only).
- Overall tally: same shape (overall subagent only).
- Combined `round_max_severity = …`.
- Combined `round_append_count = N` AND, if `N > 0`, the list of newly-appended `task_id` values.
- Tasks now `blocked` in dev_plan (combine per-task + overall flips).
- Tasks the reviewers flipped `blocked → pending` in this round.

## Decision gate after the round (HARD RULE)

Apply the "Multi-round review discipline (HARD RULE)" decision matrix above using BOTH `round_max_severity` and `round_append_count` (folded from per-task AND overall per step 7). **Every "another round" decision below means simply looping Step 3 — re-run the per-task batch followed by the overall sweep against the relevant `pending` tasks.** Plan-Review never re-spawns the planner; the reviewers (per-task and overall) are also the fixers for plan-level findings (they own `update_requirement.py` rewrites and `append_recommendation` for new tasks), so iterating the reviewers alone is sufficient to converge the plan. All options below are offered through the IDE approval gate (structured question when available, else plain-text option list).

- **`round_max_severity ∈ {critical, major}` → mandatory next round.** Options:
  - `proceed-to-next-round` → loop Step 3: increment `plan_review_round` by 1, re-run the per-task batch against ALL still-`pending` AND `blocked` tasks (which include the prior round's blocked-but-then-unblocked tasks AND the orchestrator-appended tasks from step 6 above), then re-run the overall sweep against the whole tree. Each per-task reviewer reads its own prior round's pending findings under `execution/<feature-id>/dev_self_review/<category-name>/task_T<NN>.yaml` and is expected to address them in this round via `update_requirement.py` (rewrite a task's spec) and/or `append_recommendation` (recommend a new task) BEFORE filing fresh findings on the same defect. The overall reviewer does the same against the prior round's overall findings (it files findings against the most-related existing task, so its prior findings live under the same `task_<task_id>.yaml` files).
  - `revise` → free-form correction notes; orchestrator constructs a custom re-spawn prompt for the per-task reviewers AND the overall reviewer — never the planner — that surfaces the user's notes as additional review heuristics for this round.
  - **No `approve` / `proceed-without-re-plan` option.** Per the HARD RULE, the loop cannot exit Plan-Review while any `critical` / `major` finding stands (per-task OR overall).

- **`round_max_severity ∈ {minor, none}` AND `round_append_count > 0` → mandatory next Plan-Review round (recommendation-driven).** The orchestrator already committed the recommended tasks (folding per-task + overall recommendations) via `append_task.py` in step 6 above (which auto-creates any brand-new categories on the same call); those tasks have never been plan-reviewed and MUST be audited before Implement starts. Options:
  - `proceed-to-next-round` → loop Step 3: increment `plan_review_round` by 1, re-run the per-task batch for each `task_id` in `appended_task_refs` (and ONLY those — previously-reviewed tasks already passed this round), then re-run the overall sweep against the whole tree (overall always rescans).
  - `revise` → free-form correction notes; orchestrator constructs a custom re-spawn prompt for the per-task reviewers against the same appended task_ids and for the overall reviewer against the whole tree (e.g. if the user wants the reviewers to drop one of their own recommendations or absorb it into a sibling task via `update_requirement.py`). When `revise` requires deleting an appended task, the reviewer should file a finding flagging the bad append for follow-up rather than hand-editing — the orchestrator and user decide whether to drop the task block in a separate maintenance step.
  - **No `proceed` (skip-review) option.** Per the HARD RULE, no plan task may enter Implement without at least one plan-review pass.

- **`round_max_severity = minor` AND `round_append_count = 0` → AI/user discretion.** Options:
  - `proceed` (recommended) → exit Plan-Review; advance to Step 4 (Implement). Blocked tasks (if any — at `minor` there shouldn't be any) stay blocked until the next Plan-Review run flips them.
  - `another-round` → loop Step 3 (per-task batch + overall sweep) for a polish pass.
  - `revise` → free-form correction notes; orchestrator re-spawns both reviewer scopes with the user's notes layered on top of the standard prompts.

- **`round_max_severity = none` AND `round_append_count = 0` → AI/user discretion.** Options:
  - `proceed` (default) → advance to Step 4 (Implement).
  - `another-round` → loop Step 3 (per-task batch + overall sweep): unusual but allowed if the user wants extra confidence.
  - `revise` → free-form correction notes; orchestrator re-spawns both reviewer scopes with the user's notes.

Each "another round" is just another iteration of Step 3 (per-task batch → overall sweep → decision gate) — the reviewers' own actions (`update_requirement.py` rewrites and `append_recommendation` blocks the orchestrator commits) are how the plan converges round-over-round. There is no separate planner-driven "re-plan" sub-step.

## Mini-loop: re-spawn reviewers for another round

When the user picks `proceed-to-next-round`, `another-round`, or `revise`, increment `plan_review_round` by 1, re-run the per-task batch (one reviewer spawn per task in scope — see the matrix above for which tasks belong to this round's scope) using the standard prompt template (per-round procedure step 2), then re-run the overall sweep (one overall reviewer against the whole tree, prompt template per-round procedure step 4). Append the following to EACH spawn's prompt (per-task and overall) in addition to the standard template:

```
Plan-Review round: <plan_review_round>  (continuation; previous
round ended with max_finding_severity = <critical|major|minor>
and append_recommendation_count = <N>).

Before filing any new finding for THIS task_id, read every
pending / blocked finding already on disk under
execution/<feature-id>/dev_self_review/<category-name>/task_<task_id>.yaml.
For each one whose [severity: …] prefix is `critical` or
`major`:
  - If you can address it by rewriting the task_requirement,
    call update_requirement.py and update the existing finding's
    `what_is_done` to record the rewrite (do NOT hand-edit the
    YAML; let your normal append_task.py / update_status.py
    flow record it).
  - If it requires a brand-new plan task instead, add it to your
    Final Report's `append_recommendation` block — the
    orchestrator will commit it via append_task.py after this
    round.
  - Only file a fresh finding for the same defect if you
    deliberately disagree with the prior round's classification
    AND have evidence; that disagreement is the next round's
    decision-gate input.

<if revise: include the user's free-form correction notes here verbatim>
```

After every per-task reviewer in the round returns, run per-round procedure step 3 (per-task post-checks), then advance to step 4 (overall sweep) and run steps 5-8 (overall post-checks → orchestrator-side appends folding per-task + overall recommendations → compute combined `round_max_severity` / `round_append_count` → round summary), then re-enter this Decision gate.