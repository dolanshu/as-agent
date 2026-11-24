# Step 0. Setup (no subagent)

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for the When-to-use, the Inputs-to-collect kickoff prep, the artefact convention link, and the hard-constraints link — this file does NOT repeat them.

Run through this micro-checklist before dispatching anything. Wherever the answer is structured (yes/no, single-choice), use the IDE's structured-question tool when available; fall back to a plain-text option list otherwise (approval semantics identical — see [`loop_step_gating.md`](../../../common/reference/loop_step_gating.md)). Plain text only for genuinely free-form input (allowlist paths, a non-default requirement file path, revision notes).

0. **Pre-flight: run `sdlc-precheck`.** First action of Step 0 — explicitly Read [`harness/skills/sdlc-precheck/SKILL.md`](../../sdlc-precheck/SKILL.md) and run its script with the collected `--feature-id` (add `--req` when the FEAT is not yet registered but a REQ reference exists). Verdict `BLOCKED` → STOP, surface the failing checks, and resolve with the user before continuing. `READY-WITH-WARNINGS` → surface every WARN (notably `execution_state` RESUME vs clean-start) and let the user decide. Record the verdict in the kickoff block.
1. Collect `<feature-id>` as plain text if not yet supplied — a `FEAT-NNN` (or `REQ-*` slug) registered in `docs/requirements/features.md`. Do NOT invent a new number series; if the feature is unregistered, STOP and ask the maintainer to register it (features.md is the only allocator) or proceed with an explicit `REQ-*` reference.
2. Collect the **requirement file path** `<requirement-file>` (workspace-relative). Offer the registered default first (single-select: `default` / `custom`): the default is the `docs/requirements/req-*.md` document linked from the feature's features.md row (read together with `docs/requirements/prd.md` for the REQ-numbered clauses). Requirements are REFERENCED, never copied into `execution/`. If the user picks `custom`, follow up with a plain-text question for the actual path. Verify the file exists with `ls "<requirement-file>"`; on failure surface the error and re-ask — do NOT silently fall back or hallucinate a path. Carry `<requirement-file>` forward; every subsequent step passes it verbatim in spawn prompts as `Requirement file: <requirement-file>`.
3. Collect the **allowlist** — workspace-relative path prefixes the loop may read/modify (e.g. `src/platform/src/as_platform/`, `src/platform/tests/`, `testbed/contracts/`, `docs/handoff/`). Verify each prefix exists at the workspace root. This is a single monorepo: there is no multi-repo list; the allowlist scopes BOTH reads and writes (hard_constraints block A).
4. **Pre-check — does the current branch already implement this feature?** Scan the CURRENT BRANCH for any trace that `<feature-id>` is already implemented (tracked OR untracked), guarding against re-implementing landed work:
   - **Commit history (current branch):** `git log --oneline -i --grep '<feature-id>'`.
   - **Feature-id token in source:** `rg -il '<feature-id>' src/ testbed/ tests/ docs/` (case-insensitive) and `git status --porcelain --untracked-files=all | rg -i '<feature-id>'`. WHY(F1, FEAT-001 retro): `rg` is not installed on every host — when `command -v rg` fails, use the equivalent grep fallback `grep -rilE '<feature-id>' src/ testbed/ tests/ docs/` and `git status --porcelain --untracked-files=all | grep -iE '<feature-id>'` (same case-insensitive file-list / line-filter semantics; the scanned tokens are plain identifiers, so `-E` changes no match).
   - **Distinctive requirement identifiers:** read `<requirement-file>`, extract its 1–3 MOST distinctive NEW identifiers (a new config parameter, API field, enum, function name — never generic words), and `rg -il '<identifier>'` (fallback `grep -rilE '<identifier>'`, same WHY(F1) as above) under the allowlist for each. A pre-existing definition is the strongest signal the feature is already (partly) implemented.
   If ANY scan returns a hit, STOP and surface the concrete matches (file paths / commit subjects + one-line excerpt each) via a structured question (single-select): `inspect-first` (abort this build-new run — re-aim at reviewing/extending what exists), `proceed-anyway` (hits are unrelated or expected scaffolding), or `revise` (different allowlist / branch). Do NOT silently continue past a hit. If every scan is clean, record "pre-check: no existing `<feature-id>` implementation on current branch" for the kickoff block. (Hits inside `docs/requirements/`, `docs/handoff/`, `features.md` are REGISTRATION traces, not implementation — expected, do not stop on them.)
5. Confirm whether the Solution step will run (single-select: `yes` / `no`).
6. Collect `<task_parallel_count>` — max concurrent subagents inside the READ-ONLY review batches (Step 3, Step 5). Single-select `1` / `2` / `4` / `custom` (plain-text follow-up, validate integer ≥ 1; reject 0/negatives). Default suggestion: `2`. This knob NEVER raises writing parallelism: Step 4 (Implement) and Step 6 (Fix) always dispatch one writing subagent at a time (single-writer discipline, hard_constraints block D). Every review batch list is derived via `compute_parallel_batches.py --max-parallel <task_parallel_count>`; the per-step gate re-asks whether THIS review step actually runs in parallel (`approve-parallel` / `approve-sequential`).
7. **Feature branch (optional) + diff base.** Ask (single-select: `stay` / `create-branch`): stay on the current branch (default), or create `feat/<feature-id>` now (`git checkout -b feat/<feature-id>` — allowed per hard_constraints block D; no push, no remote). Then record `loop_base_ref = $(git rev-parse HEAD)` — the diff base Step 7's lines-changed table uses. Carry both forward.
8. Echo the kickoff confirmation block below, then ask for explicit approval (single-select: `approve` / `revise`). On `revise`, collect the correction as plain text and re-echo a fresh block.

Kickoff confirmation block (paste back, filled in):

```
dev-loop kickoff for feature <feature-id>:
- sdlc-precheck verdict: <READY | READY-WITH-WARNINGS — list WARNs>
- Requirement file: <requirement-file> (verified exists; referenced,
    not copied — default = the registered docs/requirements/req-*.md)
- Paths AI may touch: <allowlist prefixes>
- Pre-check (existing <feature-id> implementation on current branch):
    <none found | FOUND — user chose inspect-first / proceed-anyway>
- Run Solution step? <yes / no>
- (If yes, will ask you to pick the final option after Solution
  completes — one option per solution label)
- task_parallel_count: <task_parallel_count>
    (Read-only review batches only — Step 3 / Step 5 per-task
     reviewers, derived via compute_parallel_batches.py
     --max-parallel. Writing steps 4/6 ALWAYS run one writer at
     a time regardless of this knob. Overall sweeps are always
     ONE sequential spawn per round.)
- Branch: <current branch | feat/<feature-id> created>
- loop_base_ref: <SHA> (Step 7 diff base)
- Subagents to be used (role files under harness/agents/, dispatched
  via the IDE Agent/Task mechanism per harness/agents/README.md;
  every spawn prompt self-contained: hard_constraints link +
  allowlist + feature-id + requirement file + role file +
  Scenario/Scope + category/task-id):
    Step 1: planner (Scenario: solution) — optional
    Step 2: planner (Scenario: plan-design)
    Step 3: Plan-Review (MULTI-ROUND — loops itself until
            max_finding_severity ≤ minor AND
            round_append_count == 0; reviewers are also the
            fixers via update_requirement.py and
            append_recommendation, so there is NO designer
            re-plan sub-step). Each round runs:
        - Per-task batch: reviewer (Scenario: plan-review,
          Scope: per-task) — one spawn per plan task
        - Overall sweep: reviewer (Scenario: plan-review,
          Scope: overall) — ONE spawn per round at the tail,
          files findings against the most-related existing
          task block
        The orchestrator folds severities + recommendation
        counts from BOTH parts into the round aggregate
        before applying the HARD-RULE decision gate.
    Step 4: implementer (one spawn per plan task, SEQUENTIAL)
    Step 5: Task-Review (MULTI-ROUND — alternates with Step 6
            until max_finding_severity ≤ minor or the user opts
            to stop). Each round runs:
        - Per-task batch: reviewer (Scenario: task-review,
          Scope: per-task) — one spawn per task in scope
        - Overall sweep: reviewer (Scenario: task-review,
          Scope: overall) — ONE spawn per round at the tail;
          ALWAYS rescans the whole tree regardless of
          per-task scope
        The orchestrator folds severities from BOTH parts
        before applying the HARD-RULE decision gate.
    Step 6: fixer (one spawn per task with pending findings
            from EITHER the Step 5 per-task batch OR the
            overall sweep; SEQUENTIAL; loops back into
            Step 5 round +1)
    Step 7: Summary (no subagent — orchestrator verifies the
            auto-commit trail, writes the lines-changed table
            + final summary per loop_final_summary.md with
            the pending write-back list (待回写清单: 状态词/
            验收矩阵/VERSION 留维护者), and invokes
            archive_round.py for the round snapshot.
            NO MR creation. Only runs when Step 5 chose
            `declare-done`.)
- HARD RULE: any review round whose max_finding_severity is
  `critical` or `major` MANDATES another round. For Step 3
  another round means looping Step 3 itself (per-task batch
  against still-pending tasks, then overall sweep); for Step 5
  it means Step 6 fix + re-review (per-task batch against
  fixer-touched tasks, then overall sweep). Additionally, if a
  Step 3 round's `append_recommendation_count > 0`, the
  orchestrator commits each recommended task via append_task.py
  AND triggers a mandatory next Plan-Review round against the
  newly-appended task_ids (no plan task may enter Implement
  without at least one plan-review pass). The user can pick
  `proceed-to-next-round` or `revise`, but cannot `approve` past
  a critical/major round or past a non-zero
  `append_recommendation_count`. See the HARD-RULE sections in
  steps/step-3-plan-review.md and steps/step-5-task-review.md.
- Approval gate after every big step (structured question when
  the IDE has one, else plain-text option list).
- All artefact mutations go through the CLIs under
  harness/common/script/cli/ (uv run --with pyyaml python …);
  the orchestrator never hand-edits any file under
  execution/<feature-id>/dev_plan/ or dev_self_review/.
- Plan tasks are grouped per category (schemas under
  harness/common/schema/); categories are auto-created by
  append_task.py on first append with --category-description.
- Each subagent finalises its own work with git add <explicit
  paths> / git commit (message explains WHY; skip_when_clean).
  No push — this repo has no remote.
```

When the user approves, proceed to Step 1 (Solution) — or skip straight to Step 2 (Plan) if they declined Solution.