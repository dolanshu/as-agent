# Loop step timing tracking (shared by `dev-loop` and `test-loop`; mandatory — feeds the Final summary)

The orchestrator MUST record start and end timestamps for every big step it actually enters AND for every individual round of every multi-round step. The Final summary at end-of-loop tables every captured timestamp; nothing else may persist them.

Each calling skill's `SKILL.md` links here instead of duplicating these rules. The rules are written in skill-agnostic terms — they refer to "big step `<N>`" without naming any specific step number, because the same discipline applies to whatever big-step sequence the calling skill defines.

WHY(port): ported verbatim from ntas-ml `tas_dev/.cursor/common/reference/loop_step_timing.md`; the only change is wording — "AskQuestion" becomes "approval gate" (IDE-neutral, see `loop_step_gating.md`). All capture rules are unchanged.

## Capture rules

1. **Step start timestamp.** The first action upon entering a big step (BEFORE any subagent spawn, BEFORE any approval gate, BEFORE any work-batch enumeration) is to capture the current UTC time as `step_<N>_start = <ISO 8601 UTC>` (e.g. `2026-05-15T04:21:00Z`). Use `date -u +%Y-%m-%dT%H:%M:%SZ` to obtain it; do not paraphrase the time, do not round to the minute.
2. **Step end timestamp.** The last action before showing the per-step summary + approval gate is to capture `step_<N>_end = <ISO 8601 UTC>` the same way. End time is the moment work for the step finished (just before the gating question); waiting on the user's approve / revise answer is NOT counted as step time.
3. **Multi-round steps (mandatory per-round timing).** For any step the orchestrator enters more than once in a single overall pass — e.g. a review step that loops several rounds before its decision gate permits exit — record BOTH the outer step bookends AND every individual round:
    - Outer: `step_<N>_start` (the FIRST time the orchestrator enters that step in the whole loop) and `step_<N>_end` (the LAST time the orchestrator leaves that step before advancing to the next big step).
    - Inner: for round `M` of step `N` (where `M` starts at 1 and increments per round, never resets), capture `step_<N>_round_<M>_start` at the moment the round entry work begins (work-batch enumeration / subagent dispatch) and `step_<N>_round_<M>_end` the moment that round's decision gate closes (just before deciding whether to loop again or exit). Every round MUST have both timestamps; no round may be omitted from the record. The Final summary lists outer bookends as the main row for that step and per-round bookends as additional sub-rows under it (`<N>.round.<M>`).
4. **Skipped steps.** If a step is unconditionally skipped (e.g. a loop has no Solution step) or the user opts out of an optional step, record `step_<N>_start = step_<N>_end = (skipped)` and put a one-line reason in the Notes column — keep the row in the Final summary table so the timing record stays complete.
5. **Revise loops.** If the user picks `revise` and the orchestrator loops back to an earlier step, do NOT overwrite that earlier step's existing start / end timestamps. Instead, record `step_<N>_revise_<K>_start` / `step_<N>_revise_<K>_end` for the K-th revise pass (`K` starts at 1 and increments per revise pass); the Final summary lists them as additional sub-rows under the same step (`<N>.revise.<K>`). If a revise pass itself contains rounds (rare), nest them as `step_<N>_revise_<K>_round_<M>_start` / `_end`.
6. **Loop bookends.** Capture `loop_start` (the very first timestamp captured in this loop, i.e. the first big step's `_start`) and `loop_end` (the moment after the last big step the orchestrator actually runs, before writing the Final summary file). The Final summary's filename uses the `loop_start` timestamp in compact ISO 8601 UTC form (`YYYYMMDDTHHMMSSZ`).

## Persistence

These timestamps are scratchpad state owned by the orchestrator only. Do NOT persist them anywhere except in the Final summary file the orchestrator writes at end-of-loop (see [`loop_final_summary.md`](loop_final_summary.md)). Do NOT pass them into subagent prompts.