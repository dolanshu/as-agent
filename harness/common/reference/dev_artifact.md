# dev-loop artifact convention (everything lives under `execution/`)

Canonical reference for the on-disk shape of every artifact `dev-loop` reads or writes. `harness/skills/dev-loop/SKILL.md` and every dev-loop subagent link here instead of duplicating this layout.

WHY(port): ported from ntas-ml `tas_dev/.cursor/common/reference/dev_artifact.md`; changes are path remapping (`.cursor/common/` → `harness/common/`), neutral category examples, and the test-loop counterpart note (test_artifact.md lands with Phase 2 test-loop). The layout itself is UNCHANGED — it already matches this repo's `execution/<FEAT-NNN>/` convention.

## Tree layout

```
execution/requirement/<feature-id>-req.md                            # input, user-provided. CONVENTIONAL default location; the
                                                                     # orchestrator collects the actual path as <requirement-file>
                                                                     # in Step 0 and passes it to every subagent. The user may point
                                                                     # at a different path (e.g. a versioned variant such as
                                                                     # `<feature-id>-req_v3.md`, or a REQ-* reference registered in
                                                                     # docs/requirements/features.md); the convention is a
                                                                     # recommendation, not an enforced filename.
execution/<feature-id>/                                              # per-feature subtree — everything dev-loop writes lives here
    solution.md                                                      # output of Solution step (optional)
    dev_plan/
      .append_task.lock                                              # loop-dir-level flock sidecar held by `append_task.py` end-to-end
                                                                     # (one lock per loop dir; serialises category auto-create + task
                                                                     # append + summary refresh)
      <category-name-1>/                                             # category dir = organisational grouping only
        category.yaml                                                # metadata: {id: C01, name, description}
        task_T01.yaml                                                # one plan task per file; task_id loop-dir-wide global
        task_T01.yaml.lock                                           # per-task flock for in-place updates
        task_T02.yaml
      <category-name-2>/
        category.yaml                                                # metadata: {id: C02, name, description}
        task_T03.yaml                                                # global counter continues — does NOT reset to T01
        task_T04.yaml
    dev_self_review/
      .append_task.lock                                              # loop-dir-level flock sidecar (independent of dev_plan's lock;
                                                                     # same end-to-end semantics)
      <category-name-1>/                                             # mirrors dev_plan dir names; NO category.yaml
        task_T01.yaml                                                # one self-review block per file (findings: [...])
      <category-name-2>/
        task_T03.yaml                                                # task_id matches its dev_plan twin (loop-dir-wide global)
```

Round snapshots (`roundNNN/`, Phase 3 `archive_round.py`) and per-task audit reports may also live under `execution/<feature-id>/`; they are additive and never replace the trees above.

Lock sidecars (`.append_task.lock`, `task_T<NN>.yaml.lock`) are 0-byte flock anchors created on demand by the mutating CLIs and never deleted. WHY(F2, FEAT-001 retro): they carry no audit value and are gitignored (`execution/**/*.lock` in the repo-root `.gitignore`) — present on disk, never committed. The repo-root `uv.lock` is a real dependency lockfile and stays tracked (the ignore rule is scoped to `execution/` only).

## Categories

A **category** groups tightly-related plan tasks for one feature (e.g. `config-schema`, `translation-pipeline-wiring`, `validation-and-errors`, `build-and-verify`). Every plan task belongs to exactly one category. The category dir name is the slug-shaped `name`; the `id` is auto-assigned (`C01`, `C02`, …) by `append_task.py`'s auto-create path the first time a task is appended into a not-yet-existing category (the caller passes `--category-description '<paragraph>'` on that first append). Category dirs are PURELY ORGANISATIONAL — they group tasks for human readability but do NOT scope the `task_id` namespace. Category metadata lives only on the plan side; `dev_self_review/<cat>/` mirrors the dir without `category.yaml`.

## Schemas

The single sources of truth for every artifact's shape are the schema files. Re-read these BEFORE generating, mutating, or auditing any artifact:

- `harness/common/schema/category.schema.yaml` — shape of one `<category-name>/category.yaml`.
- `harness/common/schema/dev-plan.schema.yaml` — shape of one `dev_plan/<cat>/task_T<NN>.yaml` (dev-loop only — test-loop uses its own `test-plan.schema.yaml`).
- `harness/common/schema/self-review.schema.yaml` — shape of one `dev_self_review/<cat>/task_T<NN>.yaml` (shared with test-loop; includes the finding severity-prefix contract).