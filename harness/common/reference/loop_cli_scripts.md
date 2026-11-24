# Loop CLI scripts (shared by `dev-loop` and `test-loop`)

Indexes the CLI scripts the loop orchestrators (`harness/skills/*/SKILL.md` + their step files) and subagents may invoke. All loop CLIs live under `harness/common/script/cli/`; their shared modules under `harness/common/script/common/`.

WHY(port): ported from ntas-ml `tas_dev/.cursor/common/reference/loop_cli_scripts.md`; `create_mr.py` is NOT ported (this repo auto-commits per task instead of filing MRs — see `hard_constraints.md` block D), and the index is completed with the mutating/lint scripts the source index omitted.

## Invocation convention

Run from the repo root (`execution/` resolves relative to CWD — see the WHY(port) note in `../script/common/feature_paths.py`):

```
uv run --with pyyaml python harness/common/script/cli/<script>.py -h
```

The canonical FULL contract for each script is its **module docstring** (inputs, outputs, exit codes, lock semantics, schema invariants enforced) — read the top of the `.py` file in full before first use. `-h` prints a compact summary + the exit codes verbatim + a pointer to that docstring. WHY(F3, FEAT-001 retro): the old `epilog=__doc__` help ran 100–300 lines and IDE terminal capture truncated it mid-contract, so agents read PARTIAL contracts believing them complete; a file read never truncates. The read-the-full-contract-before-use discipline is UNCHANGED. Dependencies are stdlib + PyYAML only; PyYAML is injected via `uv run --with pyyaml` (no workspace member depends on it, `pyproject.toml` stays untouched). Full-chain selftest: [`../script/cli/SELFTEST.md`](../script/cli/SELFTEST.md); re-run with `bash harness/common/script/selftest.sh`.

The loop-wide invocation rules (`--type` flag, hand-edit prohibition, mutating-CLI flock model) live in [`hard_constraints.md`](hard_constraints.md). Each subagent definition declares its own additional allowed scripts; those are out of scope for this index.

## Scripts

- `find_task.py` — locate plan tasks or self-review task blocks by id and/or status (exit 0 match / 1 no match / 2 error). Every per-task loop step enumerates its work batch through this script (`--limit 10` convention), never by eyeballing the tree.
- `append_task.py` — append one plan task or one self-review block / finding into a named category. Auto-creates the category (next `C<NN>` id, plan-side dir + `category.yaml`, mirror self-review dir) when `--category` is new and `--category-description '<paragraph>'` is supplied. Plan-side `--task-json` MUST carry `depends_on` (list of sibling `T<NN>` ids, `[]` for none); self-references and duplicates are rejected; a malformed payload never creates a category. test-plan payloads additionally require non-empty `addressed_requirement` / `test_case_reference`; `passed_commit` auto-fills `none`. Whole flow under one loop-dir-level `.append_task.lock`.
- `update_status.py` — surgically update status / done / what_is_done_append / passed_commit of ONE task or ONE finding, keeping the status/done invariant, under a per-task flock. Findings are addressed by `finding_index` XOR `finding_requirement_match`. `passed_commit` requires `--passed-commit-repo` (this repo).
- `update_requirement.py` — rewrite ONE plan task's `task_requirement` in place (plan-review-driven); test-plan also accepts replacement `addressed_requirement` / `test_case_reference` lists. Any other key is rejected.
- `compute_parallel_batches.py` — derive the topological parallel-batch list from every plan task's `depends_on`. **Exit 3 = dependency cycle** (plan-quality blocker: STOP, surface the cycle witness, resolve via plan rewrite + finding). Dangling refs degrade to warnings. `--max-parallel N` slices layers; `--output json` for orchestrators.
- `check_plan_quality.py` — lint / normalise the plan tree (`dedupe`, `renumber`, `status`, `yaml`, `all`). Renumbering is OPT-IN via `--fix-id-gap` and propagates into the matching self-review tree.
- `check_review_quality.py` — lint / normalise the self-review tree (`merge`, `status`, `yaml`, `all`). Never renumbers.
- `count_diff_lines.py` — count changed lines in `git diff <target-ref>..<source-ref>` with UT-file and comment-only classification; returns `total`, `ex_ut`, `ex_ut_ex_comment` for the Summary step table.
- `unwrap_md.py` — undo manual line-wraps in harness markdown (preserves frontmatter, headings, fences, tables, quotes); `--check` exits 1 when a file would change.
- `archive_round.py` — snapshot the committed loop trees into `execution/<fid>/roundNNN/` + `round_meta.yaml` comparability fields (Phase 3; invoked by dev-loop Step 7, audited by the critic skill). **Exit 3 = target round dir already exists** — history preservation, no `--force`. WHY: index completed to match the 10 CLIs actually on disk (the Phase 1 index predated archive_round).