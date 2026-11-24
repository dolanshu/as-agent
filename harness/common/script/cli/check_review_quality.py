#!/usr/bin/env python3
"""check_review_quality.py — quality checks on the self-review tree.

INTENDED CALLER: review / review-fix subagents (dev-loop's
dev-task-review-subagent / dev-task-review-fix-subagent, test-loop's
test-case-review-subagent / test-case-review-fix-subagent) and any
orchestrator step that wants to lint the self-review tree.

Layout (one YAML file per task block):

    execution/<feature-id>/<loop>_self_review/<category>/task_T<NN>.yaml

`task_id` is GLOBALLY UNIQUE within one loop dir (loop-dir-wide
contiguous numbering per the self-review schema). Category dirs
are purely organisational; every check operates on the WHOLE loop
dir.

THIS TOOL NEVER RENUMBERS
-------------------------
Self-review `task_id`s are SLAVES to the plan tree: they are only
ever rewritten by `check_plan_quality.py renumber --fix-id-gap`,
which renumbers the plan side and propagates the renames into the
matching self-review files. `check_review_quality.py` therefore
has no renumber/gap-fill capability and accepts no `--fix-id-gap`
flag — it only flags id corruption (see `merge`) so an operator
can repair it on the PLAN side. Renumbering is opt-in there and
NEVER happens as a side effect of a routine quality sweep.

CHECKS
------
1) merge   — historically merged duplicate task blocks that shared
             a `task_id` in the single-file layout. In the per-task-
             file layout this collapses into a sanity check: any
             cross-category duplicate of `(task_id)` is flagged
             but never silently merged (the file system cannot
             have two `task_T01.yaml` files in the same dir, and
             two different categories sharing the same task_id
             is now a corruption — global uniqueness invariant —
             that `check_plan_quality.py renumber --fix-id-gap`
             is the canonical fix for; this tool only surfaces it).
2) status  — enforce status/done invariant on every finding
             (status `done` ⇔ `done: true`; otherwise `done: false`).
3) yaml    — validate every task file under the loop dir as legal YAML.

USAGE
-----
    check_review_quality.py {merge|status|yaml|all} \\
        --type {dev-self-review|test-self-review} --feature-id ID

OUTPUT
------
Plain-text report listing what was changed (one bullet per change).
Exits 0 if the tree is now compliant, 2 on usage / parse / IO
errors.
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from common.cli_utils import add_feature_id, compact_epilog, make_parser
from common.feature_paths import (
    SELF_REVIEW_TYPES,
    iter_category_dirs,
)
from common.generate_summary import regenerate_after_mutation
from common.status_invariant import VALID_STATUSES, normalise_status_done
from common.task_model import iter_findings, iter_tasks
from common.yaml_io import load, save


# --------------------------------------------------------------------- check 1
def merge_sanity(feature_id, type_):
    """Flag (do NOT merge) duplicate task_id task files across the loop dir.

    `task_id` is globally unique loop-dir-wide. The filesystem
    already guarantees a category dir can hold at most one
    `task_T<NN>.yaml`. Across categories, two `task_T<NN>.yaml`
    files sharing the same id is a CORRUPTION (the global-
    uniqueness invariant; `check_plan_quality.py renumber
    --fix-id-gap` is the canonical fix — it renumbers the plan
    side and propagates into the review tree). This check only
    surfaces those duplicates; it never renumbers or merges them.
    """
    seen = {}
    duplicates = []
    for rec in iter_tasks(feature_id, type_):
        key = rec.task_id
        if key in seen:
            duplicates.append({
                "task_id": key,
                "categories": [seen[key][0], rec.category],
                "paths": [seen[key][1], rec.file_path],
            })
        else:
            seen[key] = (rec.category, rec.file_path)
    return {"duplicates": duplicates, "blocks_merged": 0, "findings_merged": 0}


# --------------------------------------------------------------------- check 2
def status_sweep(feature_id, type_):
    """Enforce status/done invariant on every finding under loop_dir."""
    fixes = 0
    invalid = []
    for rec in iter_tasks(feature_id, type_):
        changed = False
        for f, f_idx, _line in iter_findings(rec.node):
            s = f.get("status")
            if s not in VALID_STATUSES:
                invalid.append((rec.category, rec.task_id, f_idx, s))
                continue
            if normalise_status_done(f):
                fixes += 1
                changed = True
        if changed:
            save(rec.file_path, rec.node)
    if invalid:
        details = ", ".join(
            f"{cat}/{tid}/finding[{fi}]={st!r}" for cat, tid, fi, st in invalid
        )
        raise ValueError(f"invalid finding status values found: {details}")
    return {"normalised": fixes}


# --------------------------------------------------------------------- check 3
def yaml_sweep(feature_id, type_):
    errors = []
    n_files = 0
    for _cat_name, cat_path in iter_category_dirs(type_, feature_id):
        if not os.path.isdir(cat_path):
            continue
        for entry in os.listdir(cat_path):
            if not entry.startswith("task_") or not entry.endswith(".yaml"):
                continue
            full = os.path.join(cat_path, entry)
            try:
                load(full)
                n_files += 1
            except Exception as exc:
                errors.append(f"{full}: {exc}")
    if errors:
        raise ValueError("YAML parse errors: " + "; ".join(errors))
    return {"ok": True, "files_checked": n_files}


# --------------------------------------------------------------------- driver
def _run(subcommand, args):
    type_ = args.type_

    try:
        if subcommand == "yaml":
            result = yaml_sweep(args.feature_id, type_)
            sys.stdout.write(
                f"# loop dir checked: {type_} feature={args.feature_id}\n"
                f"# yaml: {result}\n"
            )
            return 0

        if subcommand == "merge":
            result = merge_sanity(args.feature_id, type_)
        elif subcommand == "status":
            result = status_sweep(args.feature_id, type_)
        elif subcommand == "all":
            m = merge_sanity(args.feature_id, type_)
            s = status_sweep(args.feature_id, type_)
            y = yaml_sweep(args.feature_id, type_)
            result = {"merge": m, "status": s, "yaml": y}
        else:
            sys.stderr.write(
                f"check_review_quality.py: unknown subcommand {subcommand!r}\n"
            )
            return 2
    except ValueError as exc:
        sys.stderr.write(f"check_review_quality.py: {exc}\n")
        return 2

    sys.stdout.write(
        f"# loop dir checked: {type_} feature={args.feature_id}\n"
        f"# subcommand: {subcommand}\n"
        f"# result: {result}\n"
    )
    return 0


def _add_review_type(parser):
    parser.add_argument(
        "--type",
        required=True,
        choices=SELF_REVIEW_TYPES,
        dest="type_",
        help=(
            "Self-review kind to lint. dev-self-review → "
            "execution/<feature-id>/dev_self_review/. "
            "test-self-review → "
            "execution/<feature-id>/test_self_review/."
        ),
    )


def _build_parser():
    parser = make_parser(
        prog="check_review_quality.py",
        description=(
            "Lint and normalise the self-review tree (cross-category "
            "duplicate sanity check, status invariant, YAML validity). "
            "Works for both dev-self-review and test-self-review."
        ),
        epilog=compact_epilog(__doc__, "check_review_quality.py"),
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)
    for name in ("merge", "status", "yaml", "all"):
        p = sub.add_parser(name, help=f"run the {name} check")
        _add_review_type(p)
        add_feature_id(p)
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    rc = _run(args.subcommand, args)
    # `merge` (sanity check) and `yaml` (parse-only) are read-only;
    # `status` may have flipped finding-status values. Refresh the
    # derived summaries on both sides — best-effort; never masks rc.
    if rc == 0 and args.subcommand in ("status", "all"):
        regenerate_after_mutation(args.type_, args.feature_id)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
