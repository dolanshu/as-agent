# Loop final summary (shared by `dev-loop` and `test-loop`; mandatory — written by the orchestrator at end-of-loop)

After the loop concludes (clean review round, user terminates early, or user revises out of any earlier step into "stop"), the orchestrator MUST write a single Markdown summary file. This is the orchestrator's last action of the loop, performed BEFORE the very last user-facing message.

Each calling skill's `SKILL.md` links here instead of duplicating these rules. The shape below is written in skill-agnostic terms — no specific big-step number is named; the orchestrator reads its own skill's `# Big steps` section and the relevant step files to discover what rows / bullets / labels go into the summary.

WHY(port): ported from ntas-ml `tas_dev/.cursor/common/reference/loop_final_summary.md`. Changes: `output/` stays workspace-local and gitignored (never staged or committed — this repo has no remote); the Outcome section additionally carries a "pending write-back list" for the maintainer, because status-word / acceptance-matrix / VERSION write-back is maintainer-reserved in this repo (`hard_constraints.md` block B).

## Output path

`output/<skill-name>_<feature-id>_<loop-start-timestamp>_summary.md`, where:

- `<skill-name>` is the calling skill's directory name (the immediate parent of its `SKILL.md`).
- `<feature-id>` is the feature identifier collected at the Setup step.
- `<loop-start-timestamp>` is the `loop_start` value captured per [`loop_step_timing.md`](loop_step_timing.md), in compact ISO 8601 UTC form (e.g. `20260515T042100Z`).

Create the `output/` directory if it does not exist (`mkdir -p output`); `output/` is workspace-local and `.gitignore`d, so the summary file lives only on the user's machine and is never staged or committed.

## Required shape

```markdown
# <skill-name> summary for <feature-id>

- Loop started: <loop_start ISO 8601 UTC>
- Loop ended:   <loop_end ISO 8601 UTC>
- Total elapsed: <human-readable, e.g. "4h 21m 13s">
- <one bullet per Step-0-collected input the calling skill's Setup step file declared as "must surface in Final summary" — verbatim values>

## Big-step timings

| Step | Name | Start (UTC) | End (UTC) | Duration | Notes |
|------|------|-------------|-----------|----------|-------|
| <N>  | <step name from the calling skill's `# Big steps` index> | … | … | … | <metric the step file declared, or "(skipped — <reason>)"> |

## Outcome

- Final exit reason: <label declared by the relevant step file's "Final summary contribution" section>
- Open follow-ups (if any): <bulleted list, or "(none)">
- Pending write-back list (待回写清单): <status words / acceptance-matrix rows / VERSION / CHANGELOG entries the maintainer must apply, or "(none)">
- <any extra outcome bullets the calling skill's step files declared>
```

## How the orchestrator fills the summary

1. **Header bullets.** `loop_started` / `loop_ended` / `total_elapsed` come from [`loop_step_timing.md`](loop_step_timing.md). Step-0-input bullets are taken verbatim from the orchestrator's Setup capture; the calling skill's Setup step file (e.g. `steps/step-0-setup.md`) is the source of truth for which Setup inputs surface in the summary.
2. **Big-step timing rows.** One main row per big step the calling skill's `# Big steps` index declares, in step-number order, with bookends from `step_<N>_start` / `step_<N>_end`. For multi-round steps, append one sub-row per round named `<N>.round.<M>` reusing the column shape and showing `step_<N>_round_<M>_start/end`. For revise passes, append one sub-row per revise named `<N>.revise.<K>` reusing the column shape and showing `step_<N>_revise_<K>_start/end`. If a revise pass itself contains rounds, nest as `<N>.revise.<K>.round.<M>`. A skipped step gets `(skipped)` in both Start and End and `0s` in Duration with the one-line reason in Notes.
3. **Notes column.** Each step file MAY declare what natural counter belongs in its Notes column (e.g. `rounds_run=N`, `tasks_implemented=N`). In the absence of an explicit declaration, leave Notes blank for that step.
4. **Outcome bullets.** Every label / extra outcome bullet (including `Final exit reason`) is declared by the relevant step file in its own `## Final summary contribution` section. The orchestrator collects them when assembling. The pending write-back list is collected from every step that produced a maintainer-reserved change (status words, acceptance matrix, VERSION, CHANGELOG) — the loop NEVER applies those edits itself.

## Discipline

- Do NOT spawn a subagent for this — the orchestrator writes the file directly.
- The file is a one-shot artifact: never edit it after the loop ends, never roll subsequent runs into the same file. A re-entered loop creates a new file with its own `loop_start` timestamp.
- After writing the file, surface its path in the very last user message (e.g. `Loop summary written to output/<skill-name>_<feature-id>_<loop-start-timestamp>_summary.md.`).