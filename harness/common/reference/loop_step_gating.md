# Loop step gating discipline (shared by `dev-loop` and `test-loop`)

The orchestrator MUST honour these rules at the boundary between EVERY two consecutive big steps in either loop. Each calling skill's `SKILL.md` links here instead of duplicating them.

WHY(port): ported from ntas-ml `tas_dev/.cursor/common/reference/loop_step_gating.md` with two adaptations: (1) Cursor's `AskQuestion` tool is replaced by an IDE-neutral approval gate (use the IDE's structured-question tool when available, else a plain-text option list — the approval semantics are identical); (2) the ntas parallel-writer model is replaced by this repo's single-writer discipline (`hard_constraints.md` block D, `AGENT.md` §10.1): steps whose subagents WRITE source run strictly one writer at a time; only read-only review batches may run in parallel.

After EVERY big step, the orchestrator MUST:

1. Summarise outcomes in a short message (artifact paths + verdicts).
2. Ask the user for explicit approval to proceed to the next big step. Prefer the IDE's structured-question tool so the answer is unambiguous; use a plain-text question only when the user needs to supply free-form revision notes. Do NOT auto-advance. The shape of the question depends on whether the next step is parallelizable:
   - **Non-parallelizable next step** (e.g. Solution, Plan, Summary): single-select `approve` / `revise`.
   - **Parallelizable next step** (read-only per-task review batches): single-select `approve-parallel` / `approve-sequential` / `revise`. The two `approve-*` options carry the user's parallel/sequential pick into the next step in a single click. The default highlighted option is `approve-parallel` when the Step-0-collected `<task_parallel_count> > 1`, else `approve-sequential`. The orchestrator records the pick (`<step_N_run_mode> ∈ {parallel, sequential}`) and uses it inside that step. When that step is multi-round, the pick gates EVERY round of the run; a mid-loop flip goes through that round's `revise` action.
   - **Writing steps** (Implement, Fix): no parallel option is offered — the single-writer discipline forces sequential dispatch regardless of `<task_parallel_count>`. The gate is plain `approve` / `revise`.
3. If the user wants to revise the previous step, loop back to it with the user's correction; do not silently skip.

## Parallel-execution gate (read-only parallelizable big steps only)

Per-task Plan-Review and Task-Review batches are parallelizable because their subagents are read-only (they file findings via the mutating CLIs, which serialise via flock, but do not write source). The orchestrator derives a topological batch list from each plan task's `depends_on` via `compute_parallel_batches.py --max-parallel <task_parallel_count>` and may spawn up to `<task_parallel_count>` review subagents concurrently per batch. The overall sweep at the tail of each round is always a single sequential subagent.

Writing steps (Implement / Fix) walk the SAME batch list but ALWAYS with effective parallelism 1: one writing subagent in flight per worktree, verified (`git status` / `git diff` against its self-report) and closed before the next is spawned.

Inside each parallelizable step, the orchestrator MUST:

a. Run `compute_parallel_batches.py --type <plan-type> --feature-id <feature-id> [--task-id <comma-list>] [--status pending,blocked] --max-parallel <max-parallel> --output json`, where `<max-parallel>` is `<task_parallel_count>` when `<step_N_run_mode> = parallel` (read-only steps only) and `1` otherwise.
b. If the script exits 3 (cycle detected), STOP and surface the cycle to the user — a cyclic `depends_on` is a plan-quality blocker that the planner / reviewer must resolve via `update_requirement.py` rewrite + a finding before the loop can continue.
c. Walk the `batches` list one batch at a time. Inside each batch:
   - Read-only step, `parallel` mode: spawn `len(batch)` subagents concurrently (one per task_id) using the per-step prompt template. Wait for ALL of them to return before advancing.
   - Otherwise: spawn the batch's tasks one at a time.
   - Capture each subagent's Final Report; merge severity / append-recommendation tallies if the step is a review step.
d. After every batch has run, run the per-step "round close" actions (e.g. orchestrator-side `append_task.py` for recommendations + the overall sweep; the review decision gate).

The git commit at the end of each subagent run is performed by the subagent itself, NOT by the orchestrator (no push — this repo has no remote; see `hard_constraints.md` block D). Treat each subagent's report as the boundary: the subagent owns its artifacts + its commit; the orchestrator owns the user-facing summary + the next-step approval gate. `append_task.py` / `update_status.py` / `update_requirement.py` serialise via the loop-dir-level `.append_task.lock` and per-task `task_T<NN>.yaml.lock`, so concurrent review-side artifact writes are safe — but if any subagent in a batch reports a commit failure or an uncommitted working tree, STOP at the batch boundary and surface the failure before starting the next batch.