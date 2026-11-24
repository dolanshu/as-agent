#!/usr/bin/env python3
"""check_plan_quality.py — quality checks on the plan tree.

INTENDED CALLER: plan / plan-review subagents (dev-loop's
dev-plan-design-subagent / dev-plan-review-subagent, test-loop's
test-case-plan-design-subagent / test-plan-review-subagent) and any
orchestrator step that wants to lint the plan tree.

Layout (one YAML file per task; one category.yaml per category dir):

    execution/<feature-id>/<loop>_plan/<category>/category.yaml
    execution/<feature-id>/<loop>_plan/<category>/task_T<NN>.yaml

`task_id` is GLOBALLY UNIQUE within one loop dir (loop-dir-wide
contiguous numbering per the plan schemas). Category dirs are
purely organisational. Every check operates on the WHOLE loop
dir — there is no `--category` filter; that would create dead
configuration surface area now that ids are global.

RENUMBERING IS OPT-IN
---------------------
Renumbering task_ids (gap-filling them to be loop-dir-wide
contiguous) is NEVER done by default, because it changes task
IDENTITIES (and propagates those renames into the self-review
tree), which invalidates any reference humans or other tasks hold
to a given `task_id`. It runs ONLY when the caller passes the
explicit `--fix-id-gap` flag. Without that flag the `renumber`
check is a no-op, `dedupe` drops duplicates but leaves any
resulting id gap untouched, and `all` skips the renumber step.
Pass `--fix-id-gap` only when you deliberately want ids closed up.

CHECKS
------
1) dedupe   — find tasks where every field (task_id excluded) is
              structurally equal to another task's, across the WHOLE
              loop dir. The LATER-numbered file is dropped (keeps
              the earlier `task_id`). With `--fix-id-gap` it then
              renumbers + propagates to self-review; without it the
              drop is performed but ids are left as-is (a gap may
              remain).
2) renumber — make task_ids loop-dir-wide contiguous starting at T01.
              Walks categories in `category.yaml` `id` order
              (C01, C02, …); within each category in current task_id
              order. The global id counter never resets. Propagates
              every per-category rename map into the matching
              self-review tree. REQUIRES `--fix-id-gap`; it is a
              reported no-op without that flag.
3) status   — enforce status/done invariant
              (status `done` ⇔ `done: true`; otherwise
              `done: false`). Rewrites `done` from `status` in
              every task file under the loop dir.
4) yaml     — validate every task file + every category.yaml
              under the loop dir as legal YAML; do NOT modify
              anything.
5) all      — runs all four in order: dedupe → renumber → status → yaml.
              The renumber step (and dedupe's gap-fill) only fire
              when `--fix-id-gap` is passed.

USAGE
-----
    check_plan_quality.py {dedupe|renumber|status|yaml|all} \\
        --type {dev-plan|test-plan} --feature-id ID [--fix-id-gap]

OUTPUT
------
Plain-text report listing what was changed (one bullet per
change). On no-op runs the report says so. Exits 0 if the tree is
now compliant, 2 on usage / parse / IO errors.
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
    CATEGORY_YAML_BASENAME,
    PLAN_TYPES,
    iter_category_dirs,
)
from common.generate_summary import regenerate_after_mutation
from common.renumber import propagate_to_review, renumber_contiguous_globally
from common.status_invariant import VALID_STATUSES, normalise_status_done
from common.task_model import iter_tasks, parse_task_id
from common.yaml_io import load, save


# --------------------------------------------------------------------- check 1
def dedupe_loop(feature_id: str, type_: str, *, fix_id_gap: bool = False):
    """Drop fully-equal duplicate task files anywhere in the loop dir.

    Two task files are 'fully equal' iff every field (task_id
    excluded) is structurally equal once normalised through
    `_to_plain`. The LATER-numbered file is dropped (keeps the
    earlier `task_id`). The drop itself is always performed.

    Renumbering, however, is OPT-IN: only when `fix_id_gap` is True
    does this run the global renumber + self-review propagation so
    the resulting tree is contiguous. With `fix_id_gap` False the
    drop is performed but any id gap it leaves behind is preserved
    (task identities stay stable).
    """
    records = sorted(
        iter_tasks(feature_id, type_),
        key=lambda r: parse_task_id(r.task_id),
    )
    seen = []  # list of (signature, kept_task_id, kept_category, kept_file_path)
    dropped = []  # list of (old_task_id, old_category, kept_task_id, kept_category)
    for rec in records:
        sig = _signature_excluding(rec.node, ("task_id",))
        match = next((kept for s, *kept in seen if s == sig), None)
        if match is None:
            seen.append((sig, rec.task_id, rec.category, rec.file_path))
            continue
        kept_id, kept_cat, _kept_path = match
        os.remove(rec.file_path)
        # also drop the matching self-review file (if present) so we
        # don't leak orphan review files; subsequent renumber+propagate
        # would otherwise try to rename a missing file.
        review_path = rec.file_path.replace(
            f"/{_loop_subdir_for(type_)}/", f"/{_loop_subdir_for_review(type_)}/", 1
        )
        if os.path.exists(review_path):
            os.remove(review_path)
        dropped.append((rec.task_id, rec.category, kept_id, kept_cat))

    if fix_id_gap:
        rename_map = renumber_contiguous_globally(feature_id, type_)
        propagated = propagate_to_review(feature_id, type_, rename_map)
        renumber = "applied"
    else:
        rename_map = {}
        propagated = 0
        renumber = "skipped (pass --fix-id-gap to gap-fill task ids)"
    return {
        "dropped": [
            {"old": old, "category": cat, "kept": kept, "kept_category": kc}
            for old, cat, kept, kc in dropped
        ],
        "renamed": {cat: dict(m) for cat, m in rename_map.items()},
        "propagated_to_review": propagated,
        "renumber": renumber,
    }


def _loop_subdir_for(type_: str) -> str:
    return {
        "dev-plan": "dev_plan",
        "test-plan": "test_plan",
    }[type_]


def _loop_subdir_for_review(type_: str) -> str:
    return {
        "dev-plan": "dev_self_review",
        "test-plan": "test_self_review",
    }[type_]


def _signature_excluding(node, excluded_keys):
    """Return a hashable signature of a YAML mapping, ignoring the listed keys."""
    items = []
    for k, v in node.items():
        if k in excluded_keys:
            continue
        items.append((k, _to_plain(v)))
    items.sort()
    return tuple(items)


def _to_plain(v):
    if isinstance(v, dict):
        return tuple(sorted((k, _to_plain(x)) for k, x in v.items()))
    if isinstance(v, list):
        return tuple(_to_plain(x) for x in v)
    return v


# --------------------------------------------------------------------- check 2
def renumber_loop(feature_id: str, type_: str, *, fix_id_gap: bool = False):
    """Make task_ids loop-dir-wide contiguous from T01; propagate to review.

    OPT-IN: renumbering changes task identities, so it only runs
    when `fix_id_gap` is True. Without the flag this is a reported
    no-op — task_ids (and any gaps in them) are left exactly as-is.
    """
    if not fix_id_gap:
        return {
            "renamed": {},
            "propagated_to_review": 0,
            "renumber": (
                "skipped (pass --fix-id-gap to renumber / gap-fill task ids)"
            ),
        }
    rename_map = renumber_contiguous_globally(feature_id, type_)
    propagated = propagate_to_review(feature_id, type_, rename_map)
    return {
        "renamed": {cat: dict(m) for cat, m in rename_map.items()},
        "propagated_to_review": propagated,
        "renumber": "applied",
    }


# --------------------------------------------------------------------- check 3
def status_sweep(feature_id: str, type_: str):
    """Enforce status/done invariant for every plan task under loop_dir."""
    fixes = 0
    invalid = []
    for rec in iter_tasks(feature_id, type_):
        s = rec.node.get("status")
        if s not in VALID_STATUSES:
            invalid.append((rec.category, rec.task_id, s))
            continue
        if normalise_status_done(rec.node):
            save(rec.file_path, rec.node)
            fixes += 1
    if invalid:
        details = ", ".join(
            f"{cat}/{tid}={st!r}" for cat, tid, st in invalid
        )
        raise ValueError(f"invalid status values found: {details}")
    return {"normalised": fixes}


# --------------------------------------------------------------------- check 4
def yaml_sweep(feature_id: str, type_: str):
    """Validate every category.yaml and task file under loop_dir."""
    errors = []
    n_files = 0
    for _cat_name, cat_path in iter_category_dirs(type_, feature_id):
        cyaml = os.path.join(cat_path, CATEGORY_YAML_BASENAME)
        if os.path.exists(cyaml):
            try:
                load(cyaml)
                n_files += 1
            except Exception as exc:
                errors.append(f"{cyaml}: {exc}")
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

        if subcommand == "status":
            result = status_sweep(args.feature_id, type_)
            sys.stdout.write(
                f"# loop dir checked: {type_} feature={args.feature_id}\n"
                f"# status: {result}\n"
            )
            return 0

        fix_id_gap = getattr(args, "fix_id_gap", False)
        if subcommand == "dedupe":
            result = dedupe_loop(args.feature_id, type_, fix_id_gap=fix_id_gap)
        elif subcommand == "renumber":
            result = renumber_loop(args.feature_id, type_, fix_id_gap=fix_id_gap)
        elif subcommand == "all":
            d = dedupe_loop(args.feature_id, type_, fix_id_gap=fix_id_gap)
            r = renumber_loop(args.feature_id, type_, fix_id_gap=fix_id_gap)
            s = status_sweep(args.feature_id, type_)
            y = yaml_sweep(args.feature_id, type_)
            result = {"dedupe": d, "renumber": r, "status": s, "yaml": y}
        else:
            sys.stderr.write(
                f"check_plan_quality.py: unknown subcommand {subcommand!r}\n"
            )
            return 2
    except ValueError as exc:
        sys.stderr.write(f"check_plan_quality.py: {exc}\n")
        return 2

    sys.stdout.write(
        f"# loop dir checked: {type_} feature={args.feature_id}\n"
        f"# subcommand: {subcommand}\n"
        f"# result: {result}\n"
    )
    return 0


def _add_plan_type(parser):
    """Plan-only --type argument (omits self-review choices)."""
    parser.add_argument(
        "--type",
        required=True,
        choices=PLAN_TYPES,
        dest="type_",
        help=(
            "Plan kind to lint. dev-plan → "
            "execution/<feature-id>/dev_plan/ (renumber map "
            "propagated into <feature-id>/dev_self_review/). "
            "test-plan → execution/<feature-id>/test_plan/ "
            "(renumber map propagated into "
            "<feature-id>/test_self_review/)."
        ),
    )


def _add_fix_id_gap(parser):
    """Opt-in flag that enables task_id renumbering (gap-fill).

    OFF by default on every subcommand that can renumber
    (`dedupe`, `renumber`, `all`). Renumbering changes task
    IDENTITIES and propagates the renames into the self-review
    tree, so it must be requested explicitly — never as a silent
    side effect of a routine quality sweep.
    """
    parser.add_argument(
        "--fix-id-gap",
        action="store_true",
        dest="fix_id_gap",
        help=(
            "Opt in to renumbering task_ids to be loop-dir-wide "
            "contiguous (close up any gaps). OFF by default: task_ids "
            "are left stable even when dedupe (or an earlier drop) "
            "leaves a gap. Set this ONLY when you deliberately want "
            "ids renumbered — it changes task identities and rewrites "
            "the matching self-review files."
        ),
    )


def _build_parser():
    parser = make_parser(
        prog="check_plan_quality.py",
        description=(
            "Lint and normalise the plan tree (loop-dir-wide dedupe, "
            "loop-dir-wide renumber, status invariant, YAML validity). "
            "Works for both dev-plan and test-plan."
        ),
        epilog=compact_epilog(__doc__, "check_plan_quality.py"),
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)
    for name in ("dedupe", "renumber", "status", "yaml", "all"):
        p = sub.add_parser(name, help=f"run the {name} check")
        _add_plan_type(p)
        add_feature_id(p)
        if name in ("dedupe", "renumber", "all"):
            _add_fix_id_gap(p)
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    rc = _run(args.subcommand, args)
    # `yaml` is read-only; everything else may have changed counts /
    # ids / status, so refresh derived summaries on both sides. Best-
    # effort; never masks rc.
    if rc == 0 and args.subcommand != "yaml":
        regenerate_after_mutation(args.type_, args.feature_id)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
