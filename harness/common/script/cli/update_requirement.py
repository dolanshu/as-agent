#!/usr/bin/env python3
"""update_requirement.py — surgically rewrite a plan task's `task_requirement`.

INTENDED CALLER: a plan-review subagent (`dev-plan-review-subagent`,
`test-plan-review-subagent`) that has decided a specific plan task's
`task_requirement` field needs to be revised in place rather than (a)
having a separate finding filed against an implementer or (b)
appending a brand-new task.

Layout (one YAML file per task):

    execution/<feature-id>/dev_plan/<category>/task_T<NN>.yaml
    execution/<feature-id>/test_plan/<category>/task_T<NN>.yaml

This script is the ONLY sanctioned way to mutate a plan task's
`task_requirement` field after planning (and, for test-plan, the
two feature-test traceability lists `addressed_requirement` /
`test_case_reference`). It refuses to touch any other field (no
`status`, no `done`, no `what_is_done`, no renumbering — use
`update_status.py` / `check_plan_quality.py` for those). The whole
load → mutate → save sequence runs under an exclusive single-host
advisory file lock on the task file's own `.lock` sidecar.

INPUT
-----
- --type {dev-plan,test-plan}                                  REQUIRED
    Self-review types are rejected — `task_requirement` lives on
    plan tasks only.
- --feature-id ID                                              REQUIRED
- --update-data JSON                                           REQUIRED
    JSON object describing the rewrite. Schema:
      task_id           REQUIRED string, e.g. "T03"
      task_requirement  REQUIRED string (the FULL replacement spec
                        for this task — multi-line is fine; do NOT
                        pass an empty value to "blank" the field).
      addressed_requirement  OPTIONAL, --type=test-plan ONLY. A
                        NON-EMPTY list of requirement clause id(s)
                        the task verifies; when supplied it REPLACES
                        the on-disk list. Same invariants as at
                        creation (non-empty, no dupes, non-empty
                        strings — see `test-plan.schema.yaml`).
      test_case_reference  OPTIONAL, --type=test-plan ONLY. A
                        NON-EMPTY list of existing pytest test(s) the
                        task is adapted from; when supplied it
                        REPLACES the on-disk list. Same invariants.

`--category` is NOT accepted — `task_id` is globally unique
within one loop dir, so the script scans the category dirs to
find the matching `task_T<NN>.yaml` file.

Any other key in --update-data is rejected so a careless caller
cannot accidentally bundle a status flip or a what_is_done append
into a requirement-only edit. For dev-plan, only `task_id` /
`task_requirement` are accepted (the two test-plan extras are
rejected).

OUTPUT
------
Plain text, one line:

    # <path>:<line>  task_id=<T??>  task_requirement_rewritten

EXIT CODES
----------
0 — applied successfully.
2 — usage / runtime error (bad JSON, no such task, file missing,
    type=self-review, empty task_requirement, lock timeout, etc.).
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
from common.task_model import find_task
from common.task_updates import (
    normalise_str_list,
    rewrite_task_requirement,
    validate_keys,
)
from common.yaml_io import line_of, load


_ALLOWED_KEYS = {"task_id", "task_requirement"}
# test-plan tasks additionally carry the two feature-test
# traceability lists (see `test-plan.schema.yaml`). A plan-review
# subagent may correct them in place here (paired with a finding),
# the same way it corrects `task_requirement`. dev-plan tasks do NOT
# have these fields, so the extras are accepted ONLY for test-plan.
_TEST_PLAN_EXTRA_KEYS = {"addressed_requirement", "test_case_reference"}


def _build_parser():
    parser = make_parser(
        prog="update_requirement.py",
        description=(
            "Rewrite ONE plan task's `task_requirement` field in place. "
            "Plan-review subagents call this when a finding requires "
            "revising the spec rather than filing a finding against the "
            "implementer or appending a new task. Runs under an "
            "exclusive advisory file lock so concurrent updaters serialise."
        ),
        epilog=compact_epilog(__doc__, "update_requirement.py"),
    )
    add_type(parser, choices=PLAN_TYPES)
    add_feature_id(parser)
    parser.add_argument(
        "--update-data",
        required=True,
        metavar="JSON",
        help=(
            "JSON object with `task_id` (string) and `task_requirement` "
            "(non-empty string). For --type test-plan, the optional "
            "`addressed_requirement` / `test_case_reference` non-empty "
            "string lists are also accepted (each REPLACES the on-disk "
            "list). Any other key is rejected."
        ),
    )
    return parser


def _update_plan_requirement(node, payload, type_):
    allowed = set(_ALLOWED_KEYS)
    if type_ == "test-plan":
        allowed |= _TEST_PLAN_EXTRA_KEYS
    validate_keys(payload, allowed, f"{type_} update_requirement")
    if "task_id" not in payload or "task_requirement" not in payload:
        raise ValueError(
            f"{type_} update_requirement requires task_id and task_requirement."
        )
    if node.get("task_id") != payload["task_id"]:
        raise ValueError(
            f"task file's inner task_id={node.get('task_id')!r} does not "
            f"match --update-data task_id={payload['task_id']!r}"
        )
    rewrite_task_requirement(node, payload["task_requirement"])
    # Optional in-place rewrite of the two feature-test traceability
    # lists (test-plan only). Each, when supplied, must satisfy the
    # same non-empty / no-duplicate / non-empty-string invariants
    # `append_task.py` enforced at creation time.
    if type_ == "test-plan":
        for field in ("addressed_requirement", "test_case_reference"):
            if field in payload:
                node[field] = normalise_str_list(
                    field, payload[field], allow_empty=False
                )


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        payload = json.loads(args.update_data)
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"update_requirement.py: invalid --update-data: {exc}\n")
        return 2

    task_id = payload.get("task_id")
    if not task_id:
        sys.stderr.write(
            "update_requirement.py: --update-data must carry task_id\n"
        )
        return 2

    try:
        rec = find_task(args.feature_id, args.type_, task_id)
    except ValueError as exc:
        sys.stderr.write(f"update_requirement.py: {exc}\n")
        return 2
    if rec is None:
        sys.stderr.write(
            f"update_requirement.py: no task file for task_id={task_id!r} "
            f"under feature={args.feature_id!r} type={args.type_!r}\n"
        )
        return 2
    path = rec.file_path

    def _mutate(data):
        if data is None:
            raise ValueError(f"empty / null YAML in {path}")
        _update_plan_requirement(data, payload, args.type_)
        return None

    try:
        locked_yaml_edit(path, mutate=_mutate)
    except LockTimeoutError as exc:
        sys.stderr.write(f"update_requirement.py: {exc}\n")
        return 2
    except ValueError as exc:
        sys.stderr.write(f"update_requirement.py: {exc}\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"update_requirement.py: {exc}\n")
        return 2

    # Re-load (no lock) to report the post-write line.
    try:
        data2 = load(path)
        target_line = line_of(data2) if data2 is not None else None
    except Exception:
        target_line = None
    line_str = str(target_line) if target_line is not None else "?"
    sys.stdout.write(
        f"# {path}:{line_str}  "
        f"task_id={task_id}  task_requirement_rewritten\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
