#!/usr/bin/env python3
"""append_task.py — append a new task / self-review task block.

INTENDED CALLER: an LLM subagent that needs to add a new entry to a
plan (dev-plan / test-plan) or self-review (dev-self-review /
test-self-review) artefact, under a specific category.

Layout (one YAML file per task):

    execution/<feature-id>/dev_plan/<category>/task_T<NN>.yaml
    execution/<feature-id>/dev_self_review/<category>/task_T<NN>.yaml
    execution/<feature-id>/test_plan/<category>/task_T<NN>.yaml
    execution/<feature-id>/test_self_review/<category>/task_T<NN>.yaml

The script finds the largest existing `task_id` ACROSS the whole
loop dir (every category combined), assigns the next contiguous
global `T<NN>`, and writes the new task file under the requested
`--category` dir. It does NOT mutate any existing task file — for
that, use update_status.py (status / done / what_is_done /
passed_commit) or update_requirement.py (task_requirement).

`task_id` is GLOBALLY UNIQUE within one loop dir (loop-dir-wide
contiguous numbering per
`harness/common/schema/dev-plan.schema.yaml` and
`harness/common/schema/test-plan.schema.yaml`). `--category` is
required so the planner can place the new task under the right
organisational group, but it does NOT scope the `task_id`
counter.

Auto category creation
----------------------
If `--category <slug>` names a category that does not yet exist on
the plan side, this script auto-creates it before appending the
task — but ONLY when:
  * `--type` is a plan type (`dev-plan` / `test-plan`).
  * `--category-description '<paragraph>'` was passed.

The auto-create assigns the next contiguous `C<NN>` id and
produces both the plan-side dir + `category.yaml` and the
mirror self-review dir. After the category exists, the normal
`--task-json` append continues in the same critical section.

If the category does not exist and `--category-description` is
absent, the script errors out — the planner / reviewer must
either pre-create the category (by re-running with
`--category-description`) or pick a category that already
exists.

For self-review types (`dev-self-review` / `test-self-review`),
the plan-side category MUST already exist (self-review dirs are
mirrors of the plan side and are created by the plan-side
auto-create above); a missing plan-side category is an error,
no auto-create on the self-review side.

Concurrency model
-----------------
The ENTIRE main flow — optional category auto-create + task
append (id assignment, task file write) + post-write
`summary.yaml` regeneration — runs under a single exclusive
loop-dir-level advisory file lock at
`execution/<feature-id>/<loop_dir>/.append_task.lock` (see
`harness/common/script/common/file_lock.py`). One lock per loop
dir: `dev_plan`, `dev_self_review`, `test_plan`,
`test_self_review`. Two concurrent agents targeting the SAME
loop dir serialise from start to end, so a second appender
always sees the first appender's full output (the category, the
new task file, AND the refreshed summaries on its side) —
never a stale intermediate state.

Two appenders targeting DIFFERENT loop dirs of the same
feature run concurrently. The primary writes they perform
(`category.yaml`, `task_T<NN>.yaml`) target disjoint
directories, so they never race on authoritative state. The
plan-side auto-create's only cross-side write — the mkdir of
the self-review mirror dir — is idempotent. The post-write
`regenerate_after_mutation` step does refresh summaries on
both sides (the helper is `generate_summary_both_sides` by
design, so newly-mirrored categories show up in the
self-review summary too); a cross-loop-dir race there can
leave a momentarily stale `summary.yaml` value, but the
authoritative task / category files are always consistent,
and the next mutation on either side rewrites the summary
from disk truth. Tightening that cross-side regenerate race
is intentionally out of scope of this per-loop-dir lock.

INPUT
-----
- --type {dev-plan,dev-self-review,test-plan,test-self-review} REQUIRED
- --feature-id ID                     REQUIRED
- --category NAME                     REQUIRED
    Category slug. If the category does not yet exist AND `--type` is
    a plan type, this script auto-creates it provided
    `--category-description` was also passed.
- --category-description TEXT         OPTIONAL (becomes REQUIRED when
    the named `--category` does not yet exist for a plan type, so the
    auto-creator has a description to write into the new
    `category.yaml`).
    Free-form one-paragraph description of what concerns the
    category groups. Pass via shell heredoc / single-quoted string
    for multi-line text. Silently ignored when the category already
    exists.
- --task-json JSON                    REQUIRED
    JSON string describing the entry to append. The accepted shape
    depends on --type:

    For plan types (dev-plan / test-plan), the JSON MUST be a single
    object matching the plan task schema (see
    `harness/common/schema/dev-plan.schema.yaml` for dev-plan and
    `harness/common/schema/test-plan.schema.yaml` for test-plan).
    The `task_id` field is OPTIONAL — if absent, the script
    auto-assigns T<max+1> across the WHOLE loop dir (global
    counter). If provided, it MUST equal T<max+1> (mismatches
    are an error, to keep ids contiguous loop-dir-wide).

    The `depends_on` field is REQUIRED for plan types — pass a
    YAML/JSON list of `T<NN>` strings (one entry per HARD backward
    dependency; pass `[]` for tasks with no dependencies). The
    script validates that:
      * every entry has the `T<NN>` shape (zero-padded numeric);
      * the list contains no self-reference and no duplicates.
    The list is written verbatim into the new task file under the
    `depends_on:` key (between `name` and `task_requirement`,
    matching the schema field order). Cross-task / cycle validation
    (and the recommended ordering — entries strictly less than the
    new task's id, which keeps the topological order trivial) lives
    in `compute_parallel_batches.py` and `check_plan_quality.py`,
    NOT in this script: documentation-only "subsumed by later task"
    references (e.g. a doc-only T05 that points at functional T09)
    are allowed in the data model and are surfaced in the
    parallel-batch report rather than rejected at append time.
    Used by `compute_parallel_batches.py` to derive a topological
    batch list for parallel execution.

    For --type=test-plan ONLY, two extra feature-test traceability
    fields are REQUIRED on every task (see
    `harness/common/schema/test-plan.schema.yaml`):
      * `addressed_requirement` — a NON-EMPTY list of requirement
        clause id(s) from the user-supplied requirement file
        (<requirement-file>) that this test case verifies (e.g.
        ["FEAT-001.RQ0010"]).
      * `test_case_reference` — a NON-EMPTY list of existing pytest
        test(s) from the user-supplied existing test set
        (<existing-test-set>) that this test case is adapted from
        (e.g. ["tests/unit/test_config_loader.py"]). The
        loop is for FEATURE TEST: a verbatim copy of a referenced
        case is forbidden — cite provenance, then ADAPT.
    Both are validated up front (present, a list, non-empty, every
    entry a non-empty string, no duplicates) and folded back into
    the saved task file stripped + dedup'd. dev-plan tasks do NOT
    carry these fields.

    Also for --type=test-plan ONLY: if the JSON omits
    `passed_commit`, the script auto-fills `passed_commit: "none"`
    (the planner's REQUIRED initial value per
    `harness/common/schema/test-plan.schema.yaml`). Callers MAY
    pass `passed_commit` explicitly; only `"none"` or a 40-char
    hex SHA is accepted (the script does not validate SHA
    existence here — that happens later in `update_status.py`).

      dev-plan example (depends_on=[] for foundation tasks):
        '{"name":"...","depends_on":[],"task_requirement":"...",
          "what_is_done":"","status":"pending","done":false}'

      dev-plan example (depends_on with prior tasks):
        '{"name":"...","depends_on":["T01","T02"],"task_requirement":"...",
          "what_is_done":"","status":"pending","done":false}'

      test-plan example (addressed_requirement + test_case_reference
      REQUIRED; passed_commit auto-filled):
        '{"name":"...","depends_on":[],
          "addressed_requirement":["FEAT-001.RQ0010"],
          "test_case_reference":["tests/unit/test_config_loader.py"],
          "task_requirement":"...",
          "what_is_done":"","status":"pending","done":false}'
        → appended file carries `passed_commit: none`.

    For self-review types (dev-self-review / test-self-review), the
    JSON shape depends on whether you're appending a new task block
    or a finding to an existing task block under the chosen
    category:
      a) new task block — JSON has `task_id` (or omits it) and a
         `findings` list (possibly empty). Same auto-id rules as
         the plan side; `findings: []` is written when the key is
         absent. Loop-dir-wide contiguity is enforced (task_id
         must match T<max+1> across the whole self-review tree
         if given). EXCEPTION (self-review back-fill): if the given
         task_id names an EXISTING plan task that has no review
         block yet, it is accepted even when it is not the tail
         T<max+1> — this lets a per-task reviewer create the one
         missing block for a plan task that was appended-then-
         renumbered into the middle of the id space (see
         `_review_backfill_id`).
      b) finding to existing task — JSON has `task_id` (REQUIRED,
         must match an existing task file under this category)
         and a `finding` object matching the finding schema (no
         findings list — a single finding). The script appends
         that single finding to the existing task file's
         `findings` list.

OUTPUT
------
Plain text. One header line of the form:

    # <relative-path>:<line>  category=<NAME> task_id=<T??>  appended

(line points at the first line of the new/updated task file).

EXIT CODES
----------
0 — appended successfully.
2 — usage / runtime error (bad JSON, contiguity violation, file
    missing, lock timeout, etc.).
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from common.category_model import (
    assign_and_create,
    category_exists,
    ensure_feature_dirs,
)
from common.cli_utils import (
    add_category,
    add_feature_id,
    add_type,
    compact_epilog,
    make_parser,
)
from common.feature_paths import (
    PLAN_TYPES,
    SELF_REVIEW_TYPES,
    append_task_lock_path,
    category_dir,
    is_valid_task_id,
    plan_type_of,
    task_file_path,
)
from common.file_lock import LockTimeoutError, acquire_lock
from common.generate_summary import regenerate_after_mutation
from common.task_model import (
    find_task,
    format_task_id,
    load_task_file,
    max_task_id_in_loop,
    parse_task_id,
)
from common.task_updates import normalise_str_list
from common.yaml_io import LineDict, LineList, load, save, line_of


# Feature-test traceability fields REQUIRED on every TEST-PLAN task
# (see `harness/common/schema/test-plan.schema.yaml`). Each is a
# non-empty list of strings. dev-plan tasks do NOT carry these, so
# every validation that touches them is gated on `type_ == "test-plan"`.
_TEST_PLAN_REF_FIELDS = ("addressed_requirement", "test_case_reference")


def _to_line_node(obj):
    """Recursively convert plain dict/list to LineDict/LineList so the
    appended block dumps the same way as authored entries (preserving
    insertion order, no flow style)."""
    if isinstance(obj, dict):
        m = LineDict()
        for k, v in obj.items():
            m[k] = _to_line_node(v)
        return m
    if isinstance(obj, list):
        s = LineList()
        for v in obj:
            s.append(_to_line_node(v))
        return s
    return obj


def _build_parser():
    parser = make_parser(
        prog="append_task.py",
        description=(
            "Append a new task / self-review entry to a plan or "
            "self-review artefact under a specific category, "
            "auto-assigning the next loop-dir-wide task_id. "
            "If the named --category does not yet exist for a plan "
            "type and --category-description was supplied, the "
            "script auto-creates the category (assigning the next "
            "C<NN> id) BEFORE appending the task. The entire flow "
            "(optional category auto-create, task append, summary "
            "refresh) runs under one exclusive loop-dir-level "
            "advisory file lock (`.append_task.lock`) so concurrent "
            "appenders against the same loop dir are fully "
            "serialised from start to end."
        ),
        epilog=compact_epilog(__doc__, "append_task.py"),
    )
    add_type(parser)
    add_feature_id(parser)
    add_category(parser, required=True)
    parser.add_argument(
        "--category-description",
        required=False,
        default=None,
        metavar="TEXT",
        help=(
            "Optional one-paragraph description of the category. "
            "REQUIRED when --category names a category that does not "
            "yet exist for a plan type (--type dev-plan / test-plan): "
            "the script auto-creates the category dir + category.yaml "
            "before appending the task. Silently ignored when the "
            "category already exists."
        ),
    )
    parser.add_argument(
        "--task-json",
        required=True,
        metavar="JSON",
        help="JSON string for the entry to append (see -h for shape).",
    )
    return parser


def _next_id_check(feature_id, type_, payload):
    """Return the assigned task_id (str). Validates contiguity if user passed one.

    Counter is GLOBAL within the loop dir — every category shares
    one T01..T<N> namespace.
    """
    expected_n = max_task_id_in_loop(feature_id, type_) + 1
    expected_id = format_task_id(expected_n)
    given = payload.get("task_id")
    if given is None:
        return expected_id
    try:
        given_n = parse_task_id(given)
    except ValueError as exc:
        raise ValueError(f"invalid task_id in --task-json: {exc}")
    if given_n != expected_n:
        raise ValueError(
            f"task_id {given} breaks loop-dir-wide contiguity; "
            f"next must be {expected_id}"
        )
    return given


def _review_backfill_id(feature_id, type_, payload):
    """Self-review back-fill: allow creating a review block for an
    EXISTING plan task that has no review block yet, even when its
    task_id is not the loop-dir-wide tail (`T<max+1>`).

    Why this exists: the tail-contiguity rule in `_next_id_check` is
    correct for the PLAN side (genuinely new tasks are always
    appended at the tail) and for the normal self-review flow
    (per-task reviewers create review blocks in task_id order as the
    plan tree is first reviewed). But when the overall sweep appends
    new plan tasks and the orchestrator then runs
    `check_plan_quality.py renumber --fix-id-gap`, those appended tasks can be
    renumbered INTO THE MIDDLE of the id space while the existing
    review blocks (already created up to a higher id) are renamed
    alongside — `renumber` propagates plan renames to the review
    tree but never CREATES a block for a never-reviewed task. The
    appended task then sits at a mid-range id with no review block,
    and strict tail-contiguity would demand the impossible
    `T<max+1>`. This helper lets the per-task reviewer create that
    one missing block.

    Returns the task_id to use (str) when the payload names an
    EXISTING plan task that has no review block yet; otherwise None,
    so the caller falls back to the strict `_next_id_check` (which
    preserves the original error for genuinely bad ids, orphan
    review blocks with no plan task, etc.). Only ever active for
    SELF_REVIEW_TYPES — plan-side appends are untouched.
    """
    if type_ not in SELF_REVIEW_TYPES:
        return None
    given = payload.get("task_id")
    if given is None or not is_valid_task_id(given):
        return None
    # The plan-side task this review block mirrors MUST exist; never
    # back-fill a review block for a non-existent plan task (that
    # would leak an orphan review file the renumber cannot reconcile).
    if find_task(feature_id, plan_type_of(type_), given) is None:
        return None
    # And the review block must NOT already exist — this path only
    # CREATES a first block; re-creation falls through to the strict
    # check (and the caller's overwrite guard).
    if find_task(feature_id, type_, given) is not None:
        return None
    return given


def _build_with_task_id_first(payload, new_id):
    """Build a LineDict with `task_id` as the first key, then every
    other key from the user's payload in its original order. Drops any
    user-provided `task_id` key (we override with `new_id`)."""
    body = {k: v for k, v in payload.items() if k != "task_id"}
    return _to_line_node({"task_id": new_id, **body})


def _validate_depends_on(payload, new_id):
    """Validate the REQUIRED `depends_on` field on a plan-type append.

    Rules (mirrored from the schema field semantics):
      * Key MUST be present (even if empty); plan tasks have no
        implicit "no deps" inference — the planner declares the
        list explicitly.
      * Value MUST be a list (YAML/JSON array); strings,
        comma-separated forms, etc. are rejected.
      * Every entry MUST be a `T<NN>` string (per
        `feature_paths.is_valid_task_id`).
      * No self-reference (`depends_on` cannot include
        `new_id`) — a task may not depend on itself.
      * No duplicates.

    NOTE: this script does NOT enforce "every depends_on entry is
    strictly less than new_id" or "every entry refers to an existing
    task on disk". The first rule would reject documentation-only
    tasks that legitimately point at a later-numbered functional
    task ("T05 is SUBSUMED by T09" style notes — see
    `harness/common/schema/dev-plan.schema.yaml` field semantics);
    the second is enforced (with cycle detection) by
    `compute_parallel_batches.py` and `check_plan_quality.py`, which
    audit the WHOLE plan tree after every append round and surface
    dangling refs / cycles in their reports.

    Returns the normalised list (a fresh list with each entry as a
    plain str) so the caller can reuse it without re-parsing.
    """
    if "depends_on" not in payload:
        raise ValueError(
            "plan task --task-json must carry `depends_on` (a YAML "
            "list of `T<NN>` ids this task depends on; pass `[]` for "
            "tasks with no dependencies). See "
            "`harness/common/schema/dev-plan.schema.yaml` / "
            "`harness/common/schema/test-plan.schema.yaml`."
        )
    raw = payload["depends_on"]
    if not isinstance(raw, list):
        raise ValueError(
            f"depends_on must be a list (got {type(raw).__name__}); "
            "use `[]` for no deps, or `[\"T01\", \"T03\"]` style."
        )
    seen: set = set()
    normalised = []
    for entry in raw:
        if not isinstance(entry, str) or not is_valid_task_id(entry):
            raise ValueError(
                f"depends_on entries must be `T<NN>` strings; got "
                f"{entry!r}"
            )
        if entry == new_id:
            raise ValueError(
                f"depends_on may not reference the new task itself "
                f"(self-loop on {new_id!r})"
            )
        if entry in seen:
            raise ValueError(
                f"depends_on contains duplicate entry {entry!r}"
            )
        seen.add(entry)
        normalised.append(entry)
    return normalised


def _normalise_test_plan_refs(payload):
    """Validate presence + shape of the two REQUIRED test-plan
    feature-test traceability lists (`addressed_requirement`,
    `test_case_reference`) and return a dict of normalised
    `{field: [str, ...]}` updates.

    Each field MUST be present and a non-empty list of non-empty,
    duplicate-free strings (see `test-plan.schema.yaml`). The
    normalisation is shared by the early shape check (which discards
    the result, validating only) and `_append_plan_task` (which folds
    the normalised values back into the payload so the saved file
    carries clean lists). Raises ValueError on any violation.
    """
    out = {}
    for field in _TEST_PLAN_REF_FIELDS:
        if field not in payload:
            raise ValueError(
                f"test-plan task --task-json must carry `{field}` (a "
                "non-empty YAML list of strings). `addressed_requirement` "
                "names the requirement clause(s) from <requirement-file> "
                "this test case verifies; `test_case_reference` names the "
                "existing pytest test(s) from <existing-test-set> it is adapted "
                "from (never copied verbatim — feature test only). See "
                "`harness/common/schema/test-plan.schema.yaml`."
            )
        out[field] = normalise_str_list(field, payload[field], allow_empty=False)
    return out


_HEX40 = set("0123456789abcdefABCDEF")


def _is_passed_commit_value(value) -> bool:
    """True iff `value` is the literal string `none` or a 40-char hex SHA."""
    if not isinstance(value, str):
        return False
    if value == "none":
        return True
    return len(value) == 40 and all(c in _HEX40 for c in value)


def _ensure_category(
    feature_id: str,
    type_: str,
    category: str,
    category_description: str | None,
) -> None:
    """Make sure the named category exists before the task append.

    For PLAN types: if the category does not yet exist AND
    `category_description` was provided, auto-create it
    (assigning the next contiguous `C<NN>` id, plus mirroring the
    dir on the self-review side). If `category_description` was
    NOT provided, raise — callers must supply a description to
    create a brand-new category.

    For SELF-REVIEW types: the plan-side category MUST already
    exist; the self-review side is a mirror created by the
    plan-side auto-create above. No auto-create on the self-review
    side.

    Concurrency: the caller (`main()`) already holds the
    loop-dir-level `.append_task.lock`, so the read-then-write
    sequence here does NOT need a separate inner flock. The
    previous design used a per-loop-dir `.categories.lock` that
    was released BEFORE the task-append critical section; that
    gap allowed a second appender to observe an intermediate
    state (category created but no task yet, or vice versa).
    The single outer lock removes that window entirely.
    """
    plan_type = plan_type_of(type_) if type_ in SELF_REVIEW_TYPES else type_
    if not category_exists(feature_id, plan_type, category):
        # Self-review side: refuse — plan side must lead.
        if type_ in SELF_REVIEW_TYPES:
            raise ValueError(
                f"category {category!r} does not exist on the {plan_type} side "
                f"for feature {feature_id!r}; append a plan-side task first "
                "(re-run with --type dev-plan / test-plan and "
                "--category-description '<paragraph>')"
            )
        # Plan side: auto-create when a description was supplied.
        if not category_description or not category_description.strip():
            raise ValueError(
                f"category {category!r} does not yet exist on the {plan_type} "
                f"side for feature {feature_id!r}; pass --category-description "
                "'<paragraph>' so the script can auto-create it"
            )
        assign_and_create(
            feature_id=feature_id,
            type_=plan_type,
            name=category,
            description=category_description,
        )
    # For self-review side, make sure the mirror dir exists (it
    # should, but guard against hand-deletions).
    cat_dir = category_dir(type_, feature_id, category)
    if not os.path.isdir(cat_dir):
        os.makedirs(cat_dir, exist_ok=True)


def _append_plan_task(feature_id, type_, category, payload):
    new_id = _next_id_check(feature_id, type_, payload)
    # `depends_on` is REQUIRED for plan types — validate before any
    # other JSON shape work so errors surface early. Re-write the
    # payload's value with the normalised list so the saved file
    # carries a clean list (in case the planner passed entries with
    # incidental whitespace etc.).
    normalised_deps = _validate_depends_on(payload, new_id)
    payload = {**payload, "depends_on": normalised_deps}
    if type_ == "test-plan":
        # Fold the normalised feature-test traceability lists back in so
        # the saved task file carries clean, stripped, dedup'd values.
        payload = {**payload, **_normalise_test_plan_refs(payload)}
        if "passed_commit" not in payload:
            payload = {**payload, "passed_commit": "none"}
        elif not _is_passed_commit_value(payload["passed_commit"]):
            raise ValueError(
                "test-plan passed_commit must be the literal string 'none' "
                "or a 40-char hex SHA; "
                f"got {payload['passed_commit']!r}"
            )
    node = _build_with_task_id_first(payload, new_id)
    file_path = task_file_path(type_, feature_id, category, new_id)
    if os.path.exists(file_path):
        raise ValueError(
            f"refusing to overwrite existing task file {file_path}; "
            "use update_status.py / update_requirement.py to mutate it"
        )
    save(file_path, node)
    return new_id, file_path


def _append_review_block_or_finding(feature_id, type_, category, payload):
    if "finding" in payload:
        if "task_id" not in payload:
            raise ValueError(
                "self-review finding-append requires task_id of the existing task."
            )
        task_id = payload["task_id"]
        file_path = task_file_path(type_, feature_id, category, task_id)
        if not os.path.exists(file_path):
            raise ValueError(
                f"self-review has no task file at {file_path}; "
                "append a new task block first."
            )
        node, _line = load_task_file(file_path)
        findings = node.setdefault("findings", LineList())
        findings.append(_to_line_node(payload["finding"]))
        save(file_path, node)
        return task_id, file_path

    new_id = _review_backfill_id(feature_id, type_, payload) or _next_id_check(
        feature_id, type_, payload
    )
    node = _build_with_task_id_first(payload, new_id)
    if "findings" not in node:
        node["findings"] = LineList()
    file_path = task_file_path(type_, feature_id, category, new_id)
    if os.path.exists(file_path):
        raise ValueError(
            f"refusing to overwrite existing review file {file_path}; "
            "pass `finding` to add a finding to the existing block."
        )
    save(file_path, node)
    return new_id, file_path


def _early_depends_on_shape_check(payload, type_):
    """Cheap JSON-shape check for `depends_on`, runnable BEFORE the
    loop-dir lock + before category auto-create so a malformed plan
    payload never leaks a category dir to disk.

    Skips the "no self-loop" rule (that one needs the auto-assigned
    `new_id`, which only becomes available inside the lock) and the
    "task_id contiguity" rule (likewise).  All other depends_on
    rules — key present, value is list, every entry is a valid
    `T<NN>` string, no duplicates — fire here so invalid plan-side
    payloads are rejected up front.
    """
    if type_ not in PLAN_TYPES:
        return
    if "depends_on" not in payload:
        raise ValueError(
            "plan task --task-json must carry `depends_on` (a YAML "
            "list of `T<NN>` ids this task depends on; pass `[]` for "
            "tasks with no dependencies). See "
            "`harness/common/schema/dev-plan.schema.yaml` / "
            "`harness/common/schema/test-plan.schema.yaml`."
        )
    raw = payload["depends_on"]
    if not isinstance(raw, list):
        raise ValueError(
            f"depends_on must be a list (got {type(raw).__name__}); "
            "use `[]` for no deps, or `[\"T01\", \"T03\"]` style."
        )
    seen: set = set()
    for entry in raw:
        if not isinstance(entry, str) or not is_valid_task_id(entry):
            raise ValueError(
                f"depends_on entries must be `T<NN>` strings; got "
                f"{entry!r}"
            )
        if entry in seen:
            raise ValueError(
                f"depends_on contains duplicate entry {entry!r}"
            )
        seen.add(entry)


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        payload = json.loads(args.task_json)
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"append_task.py: invalid --task-json: {exc}\n")
        return 2

    # Validate plan-side depends_on shape upfront so a missing /
    # malformed `depends_on` never leaks an auto-created category
    # dir to disk via the post-lock `_ensure_category` step.
    try:
        _early_depends_on_shape_check(payload, args.type_)
    except ValueError as exc:
        sys.stderr.write(f"append_task.py: {exc}\n")
        return 2

    # Same upfront guard for the test-plan-only feature-test
    # traceability lists (`addressed_requirement` /
    # `test_case_reference`), so a malformed test-plan payload also
    # never leaks an auto-created category dir to disk.
    if args.type_ == "test-plan":
        try:
            _normalise_test_plan_refs(payload)
        except ValueError as exc:
            sys.stderr.write(f"append_task.py: {exc}\n")
            return 2

    # `ensure_feature_dirs` must precede the lock so the loop dir
    # (where the `.append_task.lock` sidecar lives) exists before we
    # try to flock it.
    try:
        ensure_feature_dirs(args.feature_id, args.type_)
    except ValueError as exc:
        sys.stderr.write(f"append_task.py: {exc}\n")
        return 2

    lock_path = append_task_lock_path(args.type_, args.feature_id)
    try:
        with acquire_lock(lock_path):
            _ensure_category(
                args.feature_id,
                args.type_,
                args.category,
                args.category_description,
            )
            if args.type_ in PLAN_TYPES:
                tid, file_path = _append_plan_task(
                    args.feature_id, args.type_, args.category, payload
                )
            else:
                tid, file_path = _append_review_block_or_finding(
                    args.feature_id, args.type_, args.category, payload
                )
            # Re-load (still inside the lock so no concurrent appender
            # can mutate the file between save and re-load) to compute
            # the line number for the human-readable header.
            try:
                data2 = load(file_path)
                line_no = line_of(data2) if data2 is not None else None
            except Exception:
                line_no = None
            # Refresh derived stats in both the per-category
            # `category.yaml` and the loop-dir-level `summary.yaml` on
            # BOTH plan and self-review sides. Held under the same
            # lock so two concurrent appenders can never interleave
            # their summary writes against the same loop dir. Best-
            # effort: `regenerate_after_mutation` swallows its own
            # errors and never fails the CLI.
            regenerate_after_mutation(args.type_, args.feature_id)
    except LockTimeoutError as exc:
        sys.stderr.write(f"append_task.py: {exc}\n")
        return 2
    except ValueError as exc:
        sys.stderr.write(f"append_task.py: {exc}\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"append_task.py: {exc}\n")
        return 2

    line_str = str(line_no) if line_no is not None else "?"
    sys.stdout.write(
        f"# {file_path}:{line_str}  category={args.category} "
        f"task_id={tid}  appended\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
