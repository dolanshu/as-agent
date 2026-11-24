# Step 7. Summary (no subagent — orchestrator writes the file directly)

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for the artefact convention link, the hard-constraints link, and the step-timing rules — this file does NOT repeat them.

Step 7 is the loop's closeout. It runs ONCE, after Step 5's decision gate has chosen `declare-done` (clean review round; the loop exits Task-Review) — i.e. only on a successful end-of-loop, never on a `revise → stop` short-circuit. The orchestrator does the work directly; there is NO subagent for this step.

WHY(port): ntas-ml's Step 7 created one GitLab MR per repo. This repo has NO remote and NO MR flow — `create_mr.py` is REMOVED. Step 7 instead (1) verifies the auto-commit trail every subagent already produced (hard_constraints block D), (2) writes the final summary per the shared [`loop_final_summary.md`](../../../common/reference/loop_final_summary.md) mechanism INCLUDING the pending write-back list (待回写清单 — status words / acceptance matrix / VERSION stay maintainer-reserved, hard_constraints block B), and (3) freezes the round via `archive_round.py` so the critic skill can audit a snapshot.

Step 7 produces TWO things:

1. A single Markdown summary file at `output/dev-loop_<feature-id>_<loop-start-timestamp>_summary.md` (path shape and discipline single-sourced at [`loop_final_summary.md`](../../../common/reference/loop_final_summary.md); `output/` is `.gitignore`d, so the file lives only on the user's machine and is never staged or committed).
2. One round snapshot at `execution/<feature-id>/round<NNN>/` via `archive_round.py`, committed to git (the snapshot IS history — unlike the throwaway summary).

## When this step runs

Step 7 ONLY runs when Step 5's decision gate chose `declare-done` (a clean review round, with `round_max_severity ∈ {none, minor}`, where the user explicitly closed the loop). On any other exit path (user-terminated-early, user-revised-to-stop), the loop ends WITHOUT Step 7 — no summary file, no snapshot. The orchestrator surfaces a short "loop ended early; no Step 7 summary written" message in that case.

## Inputs

No new user input is needed. Carry forward (already collected):

- `<feature-id>`, `<requirement-file>`, allowlist, selected solution option from Step 0/1.
- `loop_base_ref` (the kickoff HEAD SHA recorded in Step 0) — the diff base for the lines-changed table.
- `loop_start` / `loop_end` and per-step bookends from [`loop_step_timing.md`](../../../common/reference/loop_step_timing.md) tracking.
- The exit label that Step 5 emitted under "Final summary contribution" (`step-5-clean-no-fix-needed` or `step-6-then-step-5-clean`).

## Procedure

### 1. Capture `step_7_start`

`step_7_start = $(date -u +%Y-%m-%dT%H:%M:%SZ)` per [`loop_step_timing.md`](../../../common/reference/loop_step_timing.md).

### 2. Verify the auto-commit trail

Every subagent committed its own work (hard_constraints block D). Verify, do not re-do:

```bash
git status --porcelain          # MUST be empty — any leftover is an unreported subagent failure; STOP and surface
git log --oneline <loop_base_ref>..HEAD   # the loop's commit trail; every commit message should explain WHY
```

If the working tree is dirty, STOP and surface the leftover paths to the user — do NOT silently sweep them into a summary commit. If the user confirms the leftovers belong to the loop, commit them with explicit paths and a message naming the owning step.

### 3. Compute lines-changed metrics

Single monorepo — one call against the loop's diff base:

```bash
uv run --with pyyaml python harness/common/script/cli/count_diff_lines.py \
    --repo . \
    --target-branch <loop_base_ref> \
    --json
```

Capture the JSON. The three headline numbers are `total`, `ex_ut`, `ex_ut_ex_comment`; the script also returns `additions`, `deletions`, `files`, `ut_files`, `blank_lines`, `comment_lines` — surface these in the table for context. If `total == 0` (the loop produced no diff — e.g. plan-only pass), record `(no changes)` and continue.

Optionally add `--emit-detail` for a per-file breakdown when the user wants to inspect where the lines went.

### 4. Preview + approval gate

Show the user a preview block:

```
Step 7 — Summary preview for <feature-id>:

Commit trail (<loop_base_ref>..HEAD): <N> commits
Lines-changed (source-ref=HEAD, base=<loop_base_ref>):
| Total | Ex-UT | Ex-UT&comment | Files | UT files | +adds | -dels |
|-------|-------|---------------|-------|----------|-------|-------|
| …     | …     | …             | …     | …        | …     | …     |

Pending write-back list (待回写清单 — maintainer-reserved, NOT applied by the loop):
- <status-word updates in docs/plan.md, acceptance-matrix rows,
   VERSION / CHANGELOG entries — or "(none)">

Summary file path: output/dev-loop_<feature-id>_<loop-start-timestamp>_summary.md
Round snapshot: execution/<feature-id>/round<NNN>/ (archive_round.py, auto-increment)
```

Then ask via the approval gate (single-select):

- `approve` — write the summary file and archive the round.
- `skip-archive` — write the summary file only; surface a clear note that the round was NOT archived (the critic skill cannot run without a snapshot).
- `revise` — collect a free-form correction (e.g. wrong write-back item, missing follow-up) and re-run from step 3 with the correction.

### 5. Capture `step_7_end` and `loop_end`

`step_7_end = $(date -u +%Y-%m-%dT%H:%M:%SZ)`. `loop_end` = `step_7_end` (Step 7 IS the last big step on the success path).

### 6. Write the summary file (on `approve` or `skip-archive`)

Path and required shape: [`loop_final_summary.md`](../../../common/reference/loop_final_summary.md) (`mkdir -p output` first). dev-loop declares these fillings:

- **Header bullets (Step-0 inputs surfaced verbatim):** feature-id, requirement file, allowlist prefixes, solution option (label or "(skipped)"), branch + `loop_base_ref`, task_parallel_count.
- **Code-changes table (extra section, after the header bullets):** the step-3 metrics table with the definitions of Total / Excluding UT / Excluding UT & comments as documented in the `count_diff_lines.py` module docstring (single source — do not paraphrase the classification rules from memory; `-h` carries only the summary + exit codes since F3).
- **Big-step timing rows:** Steps 0–7 per the SKILL.md index; Notes counters — Step 2: `tasks_planned=<N>`; Step 3: `rounds_run=<N>`; Step 4: `tasks_implemented=<N>`; Step 5: `rounds_run=<N>`; Step 6: `rounds_run=<N>`; Step 7: `summary=<path>, round=<roundNNN or "(skipped)">`.
- **Outcome bullets:**
  - `Final exit reason` — carried from Step 5's "Final summary contribution".
  - Open follow-ups (if any).
  - New plan tasks recommended in Step 5 overall sweep but not appended (re-enter Step 3 next pass), or "(none)".
  - **Pending write-back list (待回写清单)** — every status-word / acceptance-matrix / VERSION / CHANGELOG change the maintainer must apply. The loop NEVER applies those edits itself (hard_constraints block B).

### 7. Archive the round (only on `approve`)

`archive_round.py` is landed (Phase 3); its module docstring is the canonical contract (`-h` shows the compact summary + exit codes — F3) — re-read it before calling. From the repo root:

```bash
uv run --with pyyaml python harness/common/script/cli/archive_round.py \
    --feature-id <feature-id> \
    --req-version <requirement-file>
```

- `--req-version` takes whatever Setup captured — the `<requirement-file>` path itself is accepted (a version tag like `req-v3` or `<path>@<commit>` is equally valid when the user tracks requirement versions explicitly).
- `--round` omitted → auto-increment past the highest existing `round<NNN>` dir. An existing target dir is REFUSED (exit 3, no `--force`) — history is append-only; surface the refusal, never work around it.
- `--model` omitted → recorded as the literal `unpinned` (this repo does no model pinning — recorded honestly, see `harness/agents/README.md` §3).
- Requires BOTH `dev_plan/` and `dev_self_review/` to exist; a plan-only pass with no self-review tree cannot be archived — surface that instead of faking a tree.

Then commit the snapshot (it is tracked history, unlike `output/`):

```bash
git add execution/<feature-id>/round<NNN>/
git commit -m "<feature-id>: archive loop round <NNN> — frozen plan/self-review snapshot for critic audit"
```

The snapshot is the audit object for the [`critic`](../../critic/SKILL.md) skill (Summary → archive → critic, per its SKILL.md §一). Dispatching critic is OUTSIDE dev-loop — surface the round path so the user can start it.

### 8. Final user message

Surface the summary path verbatim in the very last user-facing message:

```
dev-loop completed. Summary written to
`output/dev-loop_<feature-id>_<loop-start-timestamp>_summary.md`.
Round snapshot: execution/<feature-id>/round<NNN>/ (committed).
Pending write-back list for the maintainer:
- <item> …
```

If `skip-archive` was chosen, replace the snapshot line with: "Round archiving skipped per user choice; run archive_round.py manually before starting critic."

## Discipline

- Step 7 is orchestrator-only; do NOT spawn a subagent for this. The orchestrator writes the summary file directly.
- The summary file is a one-shot artifact: never edit it after the loop ends, never roll subsequent runs into the same file (each loop's `loop_start` timestamp yields a fresh filename — see `loop_final_summary.md`).
- Round archiving is gated behind `approve`; the snapshot itself is append-only (no overwrite, no `--force`).
- `output/` is `.gitignore`d, so the summary file is local-only and never committed. The round snapshot under `execution/` IS committed (explicit paths).
- No push, no MR, no remote — the commit trail verified in step 2 is the loop's complete git output (hard_constraints block D).
- Status-word / acceptance-matrix / VERSION write-back stays with the maintainer: the loop only LISTS the pending edits (hard_constraints block B).

## Final summary contribution

Step 7 IS the final summary. Its `Notes` column records `summary=<path>` and `round=<roundNNN or "(skipped)">`. The `Final exit reason` label is carried forward from Step 5's "Final summary contribution" — Step 7 does NOT introduce its own exit label.