# HARD-RULE dry-run verification note

- **Date**: 2026-11-24
- **Environment**: `dev-win03ib7niepf0` (registered row in [`docs/environments.md`](../../../docs/environments.md); hostname measured `WIN-03IB7NIEPF0`)
- **Script**: [`scripts/hard_rule_dryrun.py`](scripts/hard_rule_dryrun.py)
- **Command** (repo root): `uv run --with pyyaml python harness/skills/dev-loop/scripts/hard_rule_dryrun.py`
- **Result**: **48 passed, 0 failed** (exit 0). Sandbox `tmp/hard-rule-dryrun.<pid>` removed on exit (verified: no fixture residue under `tmp/`; the real `execution/` tree was never touched).

## What was proven

1. **CLI-only fixture tree** — a mini `FEAT-999` dev-plan (3 tasks, auto-created category, `depends_on` chain) and dev-self-review tree built entirely through `append_task.py` / `update_status.py` inside a throwaway sandbox (CWD-relative `execution/`, same pattern as `harness/common/script/selftest.sh`), including the Step 5 **critical flip `done → blocked`** with the status/done invariant intact.
2. **Severity capture ↔ disk truth** — reviewer Final Report samples carrying the plain-text machine line were captured with the anchored pattern `^max_finding_severity = ` (exactly one hit per report, no code fence); the captured value and the `critical_count/major_count/minor_count` lines matched the severity prefixes (`[severity: …] — ` + P-tag dual annotation) actually filed on disk via the CLI, per the schema rubric.
3. **Step 5 matrix, all three branches** — `critical`/`major` → mandatory Fix → Re-Review, options exactly `proceed-to-fix`/`revise`, approve/declare-done greyed out; `minor` → discretion with `declare-done` offered (default `proceed-to-fix` when minors span ≥2 tasks, else `declare-done`); `none` → discretion, default `declare-done`, `another-round` offered. Round aggregate folds per-task AND overall lines (quiet per-task + overall `critical` still hard-gates). Re-assignment guard: `none` + re-opened owner still `blocked` → no `declare-done`.
4. **Step 3 matrix, all four rows** — `critical`/`major` + any append count → mandatory next round; `minor`/`none` + `append_recommendation_count > 0` → mandatory recommendation-driven round (no `proceed`); `minor`/`none` + 0 → discretion, default `proceed`.
5. **Doc consistency** — the decision tables encoded in the script were checked row-by-row against the markdown matrices in [`steps/step-5-task-review.md`](steps/step-5-task-review.md) and [`steps/step-3-plan-review.md`](steps/step-3-plan-review.md) (mandatory/greyed-out wording, discretion options, ≥2-task default, anchored grep patterns, re-assignment guard).

## Environment note (honest reporting)

This environment has **no `rg` binary on PATH** (measured 2026-11-24, `which rg` empty — consistent with `selftest.sh`, which uses `grep`). The step files prescribe `rg '^max_finding_severity = '` for the orchestrator; the script prefers `rg` when present and falls back to `grep -E` with the identical anchored pattern, so the capture semantics verified here are the same. Orchestrating IDE sessions use the built-in ripgrep-backed search tool, which satisfies the prescription directly.

## Re-run

The script is idempotent and self-cleaning (sandbox removed in `finally`, even on failure); re-run it after any edit to the step-3/step-5 decision matrices or the machine-line contract — section 6 fails if the documents and the encoded gate drift apart.