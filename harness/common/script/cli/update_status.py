#!/usr/bin/env python3
"""update_status.py — surgically update a task or finding.

INTENDED CALLER: an LLM subagent that has just finished a piece of
work (implement, review-fix) and needs to record the lifecycle
state on the relevant entry without disturbing any other field.

Layout (one YAML file per task):

    execution/<feature-id>/dev_plan/<category>/task_T<NN>.yaml
    execution/<feature-id>/dev_self_review/<category>/task_T<NN>.yaml
    execution/<feature-id>/test_plan/<category>/task_T<NN>.yaml
    execution/<feature-id>/test_self_review/<category>/task_T<NN>.yaml

The script keeps `status` and `done` consistent (status `done`
⇔ `done: true`; otherwise `done: false`) and never reorders or
rewrites unrelated fields.

The whole load → mutate → save sequence runs under an exclusive
single-host advisory file lock on the task file's own `.lock`
sidecar (see `harness/common/script/common/file_lock.py`), so two
concurrent agents touching the same task file serialise cleanly
instead of clobbering each other's edits.

INPUT
-----
- --type {dev-plan,dev-self-review,test-plan,test-self-review} REQUIRED
- --feature-id ID                     REQUIRED
- --update-data JSON                  REQUIRED

`--category` is NOT accepted — `task_id` is globally unique
within one loop dir, so the script scans the category dirs to
find the matching `task_T<NN>.yaml` file.
    JSON object describing the update. Schema:

    For plan types (dev-plan / test-plan; updates ONE plan task):
      task_id              REQUIRED string, e.g. "T03"
      status               REQUIRED string, one of
                           pending/done/blocked/disagreed
      what_is_done_append  OPTIONAL string; appended to the task's
                           `what_is_done` (with a leading newline if
                           the field is non-empty). Use this to record
                           a new round under R3.1. SEPARATOR (F4): if the
                           appended text's first line is already a
                           `--- … ---` header (e.g.
                           `--- round N (YYYY-MM-DD) ---`,
                           `--- plan-review-block (…) ---`), it is kept
                           verbatim (backward compatible). Otherwise the
                           script auto-inserts
                           `--- round N (YYYY-MM-DD) ---` as the first
                           line — N = existing round-separator count + 1,
                           date = today. WHY(F4, FEAT-001 retro): callers
                           repeatedly forgot the header, producing
                           unseparated audit trails.
      passed_commit        OPTIONAL string; ONLY accepted when
                           --type=test-plan. Full 40-char SHA from
                           the repo whose tree contains
                           the test source that just PASSed
                           end-to-end via `uv run pytest -m <layer>`.
                           Apply rules per
                           `harness/common/schema/test-plan.schema.yaml`:
                             1. write if existing is `none` /
                                absent / empty (the planner's
                                initial value)
                             2. overwrite if existing SHA is no
                                longer a valid commit
                             3. otherwise pick the newer SHA
                                (committer-date)
                             4. caller MUST pass the SHA whose
                                tree contains the PASS-bearing
                                test source — even if their
                                commit got bundled into a later
                                commit. Identify it via
                                `git log -n 1 --format=%H -- <test file>`,
                                NOT `git rev-parse HEAD`.
                           Requires --passed-commit-repo.

    For self-review types (dev-self-review / test-self-review;
    updates ONE finding under ONE task):
      task_id              REQUIRED string
      finding_index        REQUIRED non-negative integer (0-based)
                           OR
      finding_requirement_match  REQUIRED string (exact-match against
                                  the finding's `finding_requirement`).
                           Pass exactly ONE of these two.
      status               REQUIRED string, one of
                           pending/done/blocked/disagreed.
                           `disagreed` is reserved for the
                           review-fix subagents and means the finding
                           was rejected on the evidence and closed
                           without a code fix — see the relevant
                           review-fix subagent prompts for the
                           required round-N evidence shape.
      what_is_done_append  OPTIONAL string; appended to the finding's
                           `what_is_done` (same semantics as for plan).

Whatever you pass for `status`, the script also rewrites `done` to keep
the invariant. Any other key in --update-data is rejected (so you can't
accidentally clobber `task_requirement`, `name`, or `finding_requirement`).

- --passed-commit-repo PATH           OPTIONAL (REQUIRED iff
                                       --update-data carries
                                       `passed_commit`)
    Filesystem path to the repo (the one whose test file
    was just PASSed). Used to validate that both the new SHA and any
    pre-existing `passed_commit` resolve to real commits, and to
    pick the newer of the two. The path is consulted only when
    `passed_commit` is in --update-data; ignored otherwise.

OUTPUT
------
Plain text, one or two lines:

    # <path>:<line>  task_id=<T??>[ finding_index=<n>]  status=<…> done=<…>
    # passed_commit: <action> old=<sha-or-none> new=<sha>  (note)
        ← only when --update-data carries `passed_commit`.

The `<path>` segment includes the category dir component, so
auditors can still see which organisational group the touched
file belongs to.

EXIT CODES
----------
0 — applied successfully.
2 — usage / runtime error (bad JSON, no such task / finding, file
    missing, lock timeout, invalid passed_commit, etc.).
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from common.cli_utils import (
    add_feature_id,
    add_type,
    compact_epilog,
    make_parser,
)
from common.feature_paths import PLAN_TYPES
from common.file_lock import LockTimeoutError, locked_yaml_edit
from common.generate_summary import regenerate_after_mutation
from common.status_invariant import derived_done
from common.task_model import find_task
from common.task_updates import (
    PassedCommitOutcome,
    apply_passed_commit,
    apply_status,
    append_what_is_done,
    find_review_finding_index,
    validate_keys,
)
from common.yaml_io import line_of, load


_PLAN_ALLOWED_KEYS = {
    "task_id",
    "status",
    "what_is_done_append",
    "passed_commit",
}
_REVIEW_ALLOWED_KEYS = {
    "task_id",
    "finding_index",
    "finding_requirement_match",
    "status",
    "what_is_done_append",
}


def _build_parser():
    parser = make_parser(
        prog="update_status.py",
        description=(
            "Update the status / done / what_is_done / passed_commit of "
            "ONE plan task or ONE finding inside a self-review task block, "
            "keeping the status/done invariant. Runs under an exclusive "
            "advisory file lock so concurrent updaters serialise."
        ),
        epilog=compact_epilog(__doc__, "update_status.py"),
    )
    add_type(parser)
    add_feature_id(parser)
    parser.add_argument(
        "--update-data",
        required=True,
        metavar="JSON",
        help="JSON object describing the update (see -h for shape).",
    )
    parser.add_argument(
        "--passed-commit-repo",
        required=False,
        metavar="PATH",
        help=(
            "Filesystem path to the repo whose test file just PASSed. Required iff "
            "--update-data carries `passed_commit`."
        ),
    )
    return parser


def _update_plan_task(node, payload, type_, *, passed_commit_repo):
    validate_keys(payload, _PLAN_ALLOWED_KEYS, f"{type_} update")
    if "task_id" not in payload or "status" not in payload:
        raise ValueError(f"{type_} update requires task_id and status.")
    if "passed_commit" in payload and type_ != "test-plan":
        raise ValueError(
            "passed_commit is only accepted for --type test-plan; "
            f"got --type {type_!r}"
        )
    if node.get("task_id") != payload["task_id"]:
        raise ValueError(
            f"task file's inner task_id={node.get('task_id')!r} does not "
            f"match --update-data task_id={payload['task_id']!r}"
        )
    apply_status(node, payload["status"])
    append_what_is_done(node, payload.get("what_is_done_append"))
    pc_outcome: PassedCommitOutcome | None = None
    if "passed_commit" in payload:
        if not passed_commit_repo:
            raise ValueError(
                "passed_commit in --update-data requires --passed-commit-repo "
                "to point at the repo whose test file just PASSed."
            )
        pc_outcome = apply_passed_commit(
            node,
            payload["passed_commit"],
            repo_dir=passed_commit_repo,
        )
    return pc_outcome


def _update_review_finding(node, payload, type_):
    validate_keys(payload, _REVIEW_ALLOWED_KEYS, f"{type_} update")
    if "task_id" not in payload or "status" not in payload:
        raise ValueError(f"{type_} update requires task_id and status.")
    if node.get("task_id") != payload["task_id"]:
        raise ValueError(
            f"task file's inner task_id={node.get('task_id')!r} does not "
            f"match --update-data task_id={payload['task_id']!r}"
        )
    target_idx = find_review_finding_index(
        node,
        finding_index=payload.get("finding_index"),
        finding_requirement_match=payload.get("finding_requirement_match"),
    )
    finding_node = node["findings"][target_idx]
    apply_status(finding_node, payload["status"])
    append_what_is_done(finding_node, payload.get("what_is_done_append"))
    return target_idx


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        payload = json.loads(args.update_data)
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"update_status.py: invalid --update-data: {exc}\n")
        return 2

    task_id = payload.get("task_id")
    if not task_id:
        sys.stderr.write("update_status.py: --update-data must carry task_id\n")
        return 2

    try:
        rec = find_task(args.feature_id, args.type_, task_id)
    except ValueError as exc:
        sys.stderr.write(f"update_status.py: {exc}\n")
        return 2
    if rec is None:
        sys.stderr.write(
            f"update_status.py: no task file for task_id={task_id!r} under "
            f"feature={args.feature_id!r} type={args.type_!r}\n"
        )
        return 2
    path = rec.file_path

    pc_outcome_holder = {"value": None}
    target_finding_idx_holder = {"value": None}

    def _mutate(data):
        if data is None:
            raise ValueError(f"empty / null YAML in {path}")
        if args.type_ in PLAN_TYPES:
            pc_outcome_holder["value"] = _update_plan_task(
                data,
                payload,
                args.type_,
                passed_commit_repo=args.passed_commit_repo,
            )
        else:
            target_finding_idx_holder["value"] = _update_review_finding(
                data, payload, args.type_
            )
        return None

    try:
        locked_yaml_edit(path, mutate=_mutate)
    except LockTimeoutError as exc:
        sys.stderr.write(f"update_status.py: {exc}\n")
        return 2
    except ValueError as exc:
        sys.stderr.write(f"update_status.py: {exc}\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"update_status.py: {exc}\n")
        return 2

    pc_outcome = pc_outcome_holder["value"]
    target_finding_idx = target_finding_idx_holder["value"]

    # Re-load (no lock) to report the post-write line.
    try:
        data2 = load(path)
    except Exception:
        data2 = None
    target_line = "?"
    finding_part = ""
    if data2 is not None:
        if args.type_ in PLAN_TYPES:
            line = line_of(data2)
            target_line = str(line) if line is not None else "?"
        else:
            findings = data2.get("findings") or []
            fi = target_finding_idx
            if fi is None and "finding_index" in payload:
                fi = payload["finding_index"]
            if fi is None:
                fi = next(
                    (
                        i
                        for i, f in enumerate(findings)
                        if f.get("finding_requirement")
                        == payload.get("finding_requirement_match")
                    ),
                    None,
                )
            finding_part = f" finding_index={fi}"
            if fi is not None and 0 <= fi < len(findings):
                fl = line_of(findings[fi])
                target_line = str(fl) if fl is not None else "?"

    sys.stdout.write(
        f"# {path}:{target_line}  "
        f"task_id={task_id}{finding_part}  "
        f"status={payload['status']} done={derived_done(payload['status'])}\n"
    )
    if pc_outcome is not None:
        old = pc_outcome.old_sha if pc_outcome.old_sha else "none"
        sys.stdout.write(
            f"# passed_commit: {pc_outcome.action}  old={old}  "
            f"new={pc_outcome.new_sha}  ({pc_outcome.note})\n"
        )
    # Status flips are the main signal the summary tracks, so refresh
    # `<loop>_plan/<cat>/category.yaml` and `<loop>_*/summary.yaml`
    # (both plan and self-review sides). Best-effort; never fails the
    # CLI.
    regenerate_after_mutation(args.type_, args.feature_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
