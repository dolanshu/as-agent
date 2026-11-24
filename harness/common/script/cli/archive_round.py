#!/usr/bin/env python3
"""archive_round.py — snapshot one completed loop round into execution/<FEAT>/roundNNN/.

INTENDED CALLER: the loop orchestrator, IMMEDIATELY AFTER the dev-loop
(or test-loop) Summary step and BEFORE the critic skill runs
(`harness/skills/critic/SKILL.md`). WHY: ntas-ml archived rounds by
hand-copying artifacts across repos and lost rounds in transit; this
repo is single-repo integrated — one CLI call freezes the exact
plan/self-review state a critic round audits, plus comparability
metadata so rounds remain comparable across requirement revisions,
harness commits, and IDE models.

WHAT IT DOES
------------
1. Resolves `execution/<feature-id>/` relative to CWD (same convention
   as every other loop CLI — run from the repo root, or from a sandbox
   root that contains its own `execution/` tree; see
   `../common/feature_paths.py` WHY(port)).
2. Requires `dev_plan/` AND `dev_self_review/` to exist (a round
   without both is not a complete loop round). `test_plan/` and
   `test_self_review/` are snapshotted IF present (test-loop rounds);
   absent optional dirs are recorded as skipped, never faked.
3. Picks the round number: `--round N` when given, else auto-increment
   (max existing `round<NNN>` dir + 1, starting at 1).
4. REFUSES to overwrite an existing round dir (history is append-only,
   hard_constraints block B). There is deliberately NO --force flag.
5. Copies each source dir verbatim into `roundNNN/<dir>/`, excluding
   hidden entries and `*.lock` sidecars (flock artifacts are process
   state, not round content) and `__pycache__`.
6. Writes `roundNNN/round_meta.yaml` with the comparability fields:
   feature_id, round, requirement_version (--req-version), harness_commit
   (`git rev-parse --short HEAD`, auto), ide_model (--model, or the
   literal `unpinned` — this repo does no model pinning, recorded
   honestly), date (YYYY-MM-DD), source_paths, file_counts.

The whole scan → copy → meta sequence runs under ONE feature-level
flock (`execution/<feature-id>/.archive_round.lock`, via
`common.file_lock.acquire_lock`), so two concurrent archivers against
the same feature serialise: the second sees the first's round dir and
either auto-increments past it or is refused. Same flock conventions
as the mutating CLIs (50 ms exponential backoff, 30 s timeout,
lockfile never removed).

INPUT
-----
- --feature-id ID            REQUIRED (e.g. FEAT-001)
- --req-version VER          REQUIRED
    Requirement version identifier for comparability, e.g. `req-v3`,
    a requirement file path, or `<path>@<commit>`. Free-form string;
    the orchestrator passes whatever the Setup step captured.
- --round N                  OPTIONAL
    Explicit round number (positive integer). Rendered zero-padded
    to >= 3 digits (`round001`). If the dir already exists → exit 3.
    Omitted → auto-increment.
- --model NAME               OPTIONAL
    IDE/model identifier string. Omitted → recorded as `unpinned`
    (no model pinning in this repo — see harness/agents/README.md §3).

OUTPUT
------
Plain text on success:

    archived round001 -> execution/FEAT-001/round001
    meta: execution/FEAT-001/round001/round_meta.yaml
    copied: dev_plan (N files), dev_self_review (N files)
    skipped (absent): test_plan, test_self_review
    harness_commit=<sha> ide_model=<name>

`round_meta.yaml` shape (insertion order preserved):

    feature_id: FEAT-001
    round: 1
    requirement_version: req-v3
    harness_commit: abc1234
    ide_model: unpinned
    date: '2026-11-24'
    source_paths:
      - execution/FEAT-001/dev_plan
      - execution/FEAT-001/dev_self_review
    file_counts:
      dev_plan: 3
      dev_self_review: 1

EXIT CODES
----------
0 — round archived successfully.
2 — usage / runtime error: missing feature dir or required dev_plan /
    dev_self_review, bad --round value, git rev-parse failure (not a
    git repo / no HEAD), lock timeout, I/O error.
3 — target round dir already exists; REFUSED (history preservation).
    No --force exists. Re-run without --round to auto-increment, or
    pick a free number.
"""

from __future__ import annotations

import datetime
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from common.cli_utils import add_feature_id, compact_epilog, make_parser
from common.feature_paths import (
    DEV_PLAN_DIR,
    DEV_SELF_REVIEW_DIR,
    TEST_PLAN_DIR,
    TEST_SELF_REVIEW_DIR,
    feature_root,
)
from common.file_lock import LockTimeoutError, acquire_lock
from common.yaml_io import save as yaml_save

REQUIRED_DIRS = (DEV_PLAN_DIR, DEV_SELF_REVIEW_DIR)
OPTIONAL_DIRS = (TEST_PLAN_DIR, TEST_SELF_REVIEW_DIR)
ROUND_DIR_RE = re.compile(r"^round(\d{3,})$")
META_BASENAME = "round_meta.yaml"
# Feature-level lock stem; acquire_lock appends `.lock`, so the on-disk
# sidecar is execution/<feature-id>/.archive_round.lock (same naming
# convention as the loop dirs' .append_task.lock).
ARCHIVE_LOCK_BASENAME = ".archive_round"
# Process state, not round content: flock sidecars, hidden entries,
# bytecode caches. Everything else is copied byte-for-byte.
COPY_IGNORE = shutil.ignore_patterns(".*", "*.lock", "__pycache__")


def _build_parser():
    parser = make_parser(
        prog="archive_round.py",
        description=(
            "Snapshot dev_plan/ + dev_self_review/ (and test_plan/ + "
            "test_self_review/ if present) of one feature into "
            "execution/<feature-id>/roundNNN/ with comparability metadata. "
            "Run AFTER the loop Summary step, BEFORE the critic skill. "
            "Existing round dirs are never overwritten (no --force)."
        ),
        epilog=compact_epilog(__doc__, "archive_round.py"),
    )
    add_feature_id(parser)
    parser.add_argument(
        "--req-version",
        required=True,
        metavar="VER",
        help=(
            "Requirement version identifier recorded in round_meta.yaml "
            "(e.g. req-v3, a requirement file path, or <path>@<commit>). "
            "Pass whatever the loop Setup step captured."
        ),
    )
    parser.add_argument(
        "--round",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Explicit round number (positive integer, rendered as "
            "round<NNN>, zero-padded to >= 3 digits). Omitted → "
            "auto-increment past the highest existing round dir. "
            "If the target dir already exists the call is REFUSED "
            "(exit 3); there is no --force."
        ),
    )
    parser.add_argument(
        "--model",
        default=None,
        metavar="NAME",
        help=(
            "IDE/model identifier string for comparability. Omitted → "
            "recorded as the literal 'unpinned' (this repo does no model "
            "pinning; recorded honestly, see harness/agents/README.md §3)."
        ),
    )
    return parser


def _next_round_number(feat_root: str) -> int:
    """Max existing round<NNN> dir number + 1 (1 when none exist)."""
    highest = 0
    if os.path.isdir(feat_root):
        for entry in os.listdir(feat_root):
            m = ROUND_DIR_RE.match(entry)
            if m and os.path.isdir(os.path.join(feat_root, entry)):
                highest = max(highest, int(m.group(1)))
    return highest + 1


def _harness_commit() -> str:
    """`git rev-parse --short HEAD` from CWD; raises on failure."""
    proc = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "git rev-parse --short HEAD failed "
            f"(exit {proc.returncode}): {proc.stderr.strip()}"
        )
    return proc.stdout.strip()


def _count_files(root: str) -> int:
    total = 0
    for _dirpath, _dirnames, filenames in os.walk(root):
        total += len(filenames)
    return total


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    if args.round is not None and args.round < 1:
        sys.stderr.write(
            f"archive_round.py: --round must be a positive integer "
            f"(got {args.round}).\n"
        )
        return 2

    feat_root = feature_root(args.feature_id)
    if not os.path.isdir(feat_root):
        sys.stderr.write(
            f"archive_round.py: feature dir not found: {feat_root}/ "
            f"(run from the repo root — execution/ resolves relative to CWD).\n"
        )
        return 2
    for name in REQUIRED_DIRS:
        src = os.path.join(feat_root, name)
        if not os.path.isdir(src):
            sys.stderr.write(
                f"archive_round.py: required source dir missing: {src}/ "
                f"(a complete round needs both dev_plan and dev_self_review).\n"
            )
            return 2

    try:
        harness_commit = _harness_commit()
    except (RuntimeError, OSError) as exc:
        sys.stderr.write(f"archive_round.py: {exc}\n")
        return 2

    lock_stem = os.path.join(feat_root, ARCHIVE_LOCK_BASENAME)
    try:
        with acquire_lock(lock_stem):
            number = args.round if args.round is not None else _next_round_number(feat_root)
            round_name = f"round{number:03d}"
            round_dir = os.path.join(feat_root, round_name)
            if os.path.exists(round_dir):
                sys.stderr.write(
                    f"archive_round.py: REFUSED — {round_dir}/ already exists. "
                    f"Round history is append-only; there is no --force. "
                    f"Re-run without --round to auto-increment.\n"
                )
                return 3

            source_paths = []
            file_counts = {}
            copied = []
            skipped = []
            for name in REQUIRED_DIRS + OPTIONAL_DIRS:
                src = os.path.join(feat_root, name)
                if not os.path.isdir(src):
                    skipped.append(name)
                    continue
                dst = os.path.join(round_dir, name)
                shutil.copytree(src, dst, ignore=COPY_IGNORE)
                n = _count_files(dst)
                source_paths.append(os.path.join(feat_root, name))
                file_counts[name] = n
                copied.append(f"{name} ({n} files)")

            meta = {
                "feature_id": args.feature_id,
                "round": number,
                "requirement_version": args.req_version,
                "harness_commit": harness_commit,
                "ide_model": args.model if args.model else "unpinned",
                "date": datetime.date.today().isoformat(),
                "source_paths": source_paths,
                "file_counts": file_counts,
            }
            yaml_save(os.path.join(round_dir, META_BASENAME), meta)
    except LockTimeoutError as exc:
        sys.stderr.write(f"archive_round.py: {exc}\n")
        return 2
    except OSError as exc:
        sys.stderr.write(f"archive_round.py: I/O error: {exc}\n")
        return 2

    sys.stdout.write(f"archived {round_name} -> {round_dir}\n")
    sys.stdout.write(f"meta: {os.path.join(round_dir, META_BASENAME)}\n")
    sys.stdout.write(f"copied: {', '.join(copied)}\n")
    if skipped:
        sys.stdout.write(f"skipped (absent): {', '.join(skipped)}\n")
    sys.stdout.write(
        f"harness_commit={harness_commit} ide_model={meta['ide_model']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())