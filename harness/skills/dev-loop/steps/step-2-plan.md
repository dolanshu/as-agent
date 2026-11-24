# Step 2. Plan

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for the artefact convention link and the hard-constraints link — this file does NOT repeat them.

Spawn ONE `planner` subagent with `Scenario: plan-design` (role file: [`harness/agents/planner.md`](../../../agents/planner.md)). Prompt template (self-contained):

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/planner.md — Scenario: plan-design.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Paths AI may touch: <allowlist prefixes>
Selected solution option: <label or "none — requirement-only plan">

Produce the dev-plan tree under
execution/<feature-id>/dev_plan/<category>/task_T<NN>.yaml per
your role contract. The on-disk shapes for category.yaml and
task_T<NN>.yaml are single-sourced at
harness/common/schema/category.schema.yaml and
harness/common/schema/dev-plan.schema.yaml — re-read those for
field semantics; this prompt does NOT recapitulate them.

- Re-read <requirement-file> verbatim (plus docs/requirements/prd.md
  for the REQ-numbered clauses).
- IF a selected option was named: re-read just that option in
  execution/<feature-id>/solution.md and stay strictly aligned with
  its DIRECTION; details are illustrative and you MUST re-derive
  them from on-disk reality.
  IF no selected option was named: stay strictly on the requirement
  alone — do NOT invent design choices.
- Read the allowlisted paths thoroughly enough to enumerate every
  file, function, and up-layer caller each task touches.
- Group tasks into a small number of categories (typical: 2-6 per
  feature; one category per component / domain / layer). Emit one
  plan task per atomic unit of work, into the right category, via
  `uv run --with pyyaml python harness/common/script/cli/append_task.py
  --type dev-plan --feature-id <feature-id>
  --category <slug> --category-description '<one-paragraph>'
  --task-json '<payload>'` (run from the repo root; the
  `--category-description` flag is required on the FIRST append
  into a brand-new category). The `--task-json` payload MUST follow
  `dev-plan.schema.yaml`, including a `depends_on` field listing
  the sibling `T<NN>` ids the new task hard-depends on (use `[]`
  for foundation tasks). `compute_parallel_batches.py` reads
  `depends_on` to derive the topological batch list, so author the
  list narrowly and correctly.
- Each `task_requirement` is a block scalar following THIS repo's
  task-spec template, modelled on
  docs/handoff/2026-11-03-e18-work-plan.md (re-read it as the
  exemplar). Required sections, scaled to the task's size:
    1. Defect/gap list — id, severity (dual-annotated
       critical/major/minor ↔ P0/P1/P2), title, symbol anchor
       (file + function/class, never bare line numbers), current
       behaviour. For new-feature tasks: the requirement clauses
       being realised, with their REQ ids.
    2. Design — fix/change points: current state → target state →
       implementation logic; concurrency-safety notes where the
       task touches shared state.
    3. Synchronised-update list — every doc / test / contract that
       must move in the SAME task (incl. the assertion-flip
       convention: a test asserting the OLD behaviour must be
       updated, e.g. `assert not X` → `assert X`, never deleted).
    4. Execution step table — step / action / output / acceptance
       criterion per row.
    5. DoD — verifiable done-criteria table (commands + expected
       results, e.g. `make gate` green at baseline).
    6. Toggle adjudication (MANDATORY whenever the task adds or
       changes a feature/capability gate, per ADR-0020 —
       docs/architecture/adr/0020-feature-capability-gating.md):
       default state, canary plan, removal condition. Omit the
       section only when the task touches no capability gating,
       and say so in one line.
- Cover every REQ-numbered clause; add a final build/test
  verification task (typically in a dedicated `build-and-verify`
  category) whose DoD names the verification chain commands
  (see harness/skills/build-verify/SKILL.md).
- Run `uv run --with pyyaml python harness/common/script/cli/check_plan_quality.py
  all --type dev-plan --feature-id <feature-id>` AFTER every
  category + task has been committed and BEFORE the final git
  commit. Capture its stdout for the Final Report.
- After the artefact tree is written and verified, finalise with
  git add execution/<feature-id>/dev_plan/ && git commit (message
  explains WHY). No push — no remote (hard_constraints block D).
```

After the subagent returns:

1. Read the produced tree and verify every task file parses.
2. Show the user the category + task list (category, task_id + name) AND the commit SHA.
3. Ask the user for approval to move to Plan-Review (Step 3 = per-task batch + overall sweep) via the approval gate. Step 3's per-task batch is a read-only parallelizable step, so the gate offers `approve-parallel` / `approve-sequential` / `revise` (see [`loop_step_gating.md`](../../../common/reference/loop_step_gating.md)).
4. If revisions, re-spawn the `planner` (Scenario: plan-design) with correction notes.