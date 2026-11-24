#!/usr/bin/env python3
"""find_task.py — locate tasks (or self-review task blocks) by id or status.

INTENDED CALLER: an LLM subagent that needs to inspect a task or a
self-review task block before deciding what to do next. The output
always cites the file and the 1-indexed source line where each
match begins, AND the category the task lives under, so the caller
can quote provenance back to the user.

Layout (one YAML file per task):

    execution/<feature-id>/<loop>_plan/<category>/task_T<NN>.yaml
    execution/<feature-id>/<loop>_self_review/<category>/task_T<NN>.yaml

INPUT
-----
- --type {dev-plan,dev-self-review,test-plan,test-self-review} REQUIRED
- --feature-id ID                     REQUIRED
- --category NAME                     OPTIONAL
    If given, restrict the walk to one category dir (used as a
    pure filter, e.g. "show me all pending tasks in `config-schema`").
    `task_id` is GLOBALLY UNIQUE within the loop dir, so the flag
    is NEVER needed for disambiguation. If omitted, walk every
    category under the chosen loop dir.
- --task-id T01,T02,...               OPTIONAL
    Comma-separated list of task_ids to retrieve. Matched against
    the `task_id` value (= filename stem) of every task file in
    scope. Since `task_id` is globally unique loop-dir-wide, a
    bare `--task-id T01` returns at most one match per healthy
    tree.
- --status pending,done,blocked,disagreed   OPTIONAL
    Comma-separated status filter. For plan types: filters by the
    task's own `status` field. For self-review types: matches a
    task block when AT LEAST ONE of its findings carries one of
    the listed statuses.
- --limit N                           OPTIONAL
    Maximum number of matches to return (in walk order). Defaults
    to -1 (unlimited). The dev-loop / test-loop skill convention
    is `--limit 10` for batched processing.
- --no-body                           OPTIONAL
    Suppress the YAML body of each match — print only the
    file/line header.

At least one of --task-id / --status MUST be provided. If both are
given, the result is the intersection (matches BOTH the id list AND
the status list).

OUTPUT
------
Plain text. For each match, one stanza of this exact shape:

    # <relative-path>:<line>  category=<NAME> task_id=<T??>
    <yaml body, two-space indented as authored>

If --no-body is set, only the `# …` header is printed.

EXIT CODES
----------
0 — at least one match found (after --limit truncation).
1 — no matches (either nothing matched at all, or --limit 0).
2 — usage / runtime error (bad YAML, missing file, bad --limit
    value, etc.).
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from common.cli_utils import (
    add_category,
    add_feature_id,
    add_type,
    compact_epilog,
    csv_list,
    make_parser,
)
from common.feature_paths import PLAN_TYPES
from common.task_model import TaskRecord, iter_tasks
from common.yaml_io import format_node


def _build_parser():
    parser = make_parser(
        prog="find_task.py",
        description=(
            "Locate tasks / self-review task blocks by task_id and/or status, "
            "and print each match with file+line+category provenance."
        ),
        epilog=compact_epilog(__doc__, "find_task.py"),
    )
    add_type(parser)
    add_feature_id(parser)
    add_category(parser, required=False)
    parser.add_argument(
        "--task-id",
        default="",
        metavar="T01,T02,...",
        help="Comma-separated task_ids to match. Optional.",
    )
    parser.add_argument(
        "--status",
        default="",
        metavar="pending,done,blocked,disagreed",
        help="Comma-separated status filter. Optional.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=-1,
        metavar="N",
        help=(
            "Maximum number of matches to return. -1 (default) = no "
            "limit; positive integer caps at the first N matches in "
            "walk order. The dev-loop / test-loop skill convention is "
            "--limit 10 for batched processing."
        ),
    )
    parser.add_argument(
        "--no-body",
        action="store_true",
        help="Suppress the YAML body of each match (header only).",
    )
    return parser


def _matches(rec: TaskRecord, type_: str, want_ids, want_statuses) -> bool:
    if want_ids and rec.task_id not in want_ids:
        return False
    if not want_statuses:
        return True
    if type_ in PLAN_TYPES:
        return rec.node.get("status") in want_statuses
    findings = rec.node.get("findings") or []
    return any(f.get("status") in want_statuses for f in findings)


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    want_ids = set(csv_list(args.task_id))
    want_statuses = set(csv_list(args.status))
    if not want_ids and not want_statuses:
        sys.stderr.write(
            "find_task.py: at least one of --task-id / --status is required.\n"
        )
        return 2
    if args.limit < -1:
        sys.stderr.write(
            f"find_task.py: --limit must be -1 or a non-negative integer "
            f"(got {args.limit}).\n"
        )
        return 2

    try:
        records = list(
            iter_tasks(args.feature_id, args.type_, category=args.category)
        )
    except FileNotFoundError as exc:
        sys.stderr.write(f"find_task.py: {exc}\n")
        return 2
    except ValueError as exc:
        sys.stderr.write(f"find_task.py: YAML parse error: {exc}\n")
        return 2

    matches = [rec for rec in records if _matches(rec, args.type_, want_ids, want_statuses)]

    total_before_limit = len(matches)
    if args.limit >= 0:
        matches = matches[: args.limit]

    if not matches:
        return 1

    for rec in matches:
        line_str = str(rec.line) if rec.line is not None else "?"
        sys.stdout.write(
            f"# {rec.file_path}:{line_str}  category={rec.category} "
            f"task_id={rec.task_id}\n"
        )
        if not args.no_body:
            sys.stdout.write(format_node(rec.node))
            sys.stdout.write("\n")

    if args.limit >= 0 and total_before_limit > args.limit:
        sys.stdout.write(
            f"# --- truncated by --limit {args.limit}; "
            f"{total_before_limit - args.limit} more match(es) not shown ---\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
