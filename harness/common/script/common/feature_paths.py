"""Feature-id → artefact path resolution.

Single source of truth for the on-disk layout of plan / self-review
artefacts under execution/. Two loop kinds share this resolver:

  - dev-loop:
      execution/<feature-id>/dev_plan/<category-name>/category.yaml
      execution/<feature-id>/dev_plan/<category-name>/task_T<NN>.yaml
      execution/<feature-id>/dev_self_review/<category-name>/task_T<NN>.yaml
  - test-loop:
      execution/<feature-id>/test_plan/<category-name>/category.yaml
      execution/<feature-id>/test_plan/<category-name>/task_T<NN>.yaml
      execution/<feature-id>/test_self_review/<category-name>/task_T<NN>.yaml

`<category-name>` is the slug-style human-readable identifier the
planner / reviewer / implementer references in CLI calls
(`--category <name>`). The matching `category.yaml` (only on the
plan side) holds the auto-assigned `id`, the `name` (= directory
name), and a `description`. The self-review side mirrors the
category directory names but holds no `category.yaml` — its
metadata is shared with the plan side.

Every CLI tool MUST resolve paths through here so a future layout
change only touches this file.

WHY(port): EXECUTION_DIR is CWD-relative, kept verbatim from the
ntas source. Convention in this repo: invoke every CLI from the
repo root (so `execution/` resolves to <repo>/execution/), or from
a sandbox root that contains its own `execution/` tree (selftest).
See harness/common/reference/loop_cli_scripts.md.
"""

from __future__ import annotations

import os
import re
from typing import Iterator, Tuple

EXECUTION_DIR = "execution"

# Directory names below `execution/<feature-id>/`. Spelled with
# underscores to match the user-facing layout (`dev_plan`, not
# `dev-plan`); the `--type` flag stays hyphenated.
DEV_PLAN_DIR = "dev_plan"
DEV_SELF_REVIEW_DIR = "dev_self_review"
TEST_PLAN_DIR = "test_plan"
TEST_SELF_REVIEW_DIR = "test_self_review"

VALID_TYPES = ("dev-plan", "dev-self-review", "test-plan", "test-self-review")
PLAN_TYPES = ("dev-plan", "test-plan")
SELF_REVIEW_TYPES = ("dev-self-review", "test-self-review")

CATEGORY_YAML_BASENAME = "category.yaml"
# The lock-path resolver returns an artefact-style stem; `file_lock.acquire_lock`
# always appends `.lock`, so the on-disk sidecar is `.append_task.lock`. Do NOT
# change this to already end in `.lock` — the suffix would double up.
#
# One lock per loop dir (dev_plan / dev_self_review / test_plan /
# test_self_review per feature). `append_task.py` acquires it once at the start
# and holds it through category auto-create + task append + summary refresh, so
# concurrent appenders against the same loop dir are fully serialised — the
# previous two-flock model (`.categories.lock` + `.tasks.lock`, taken
# sequentially) left a window between the two locks during which a second
# appender could observe an inconsistent intermediate state.
APPEND_TASK_LOCK_BASENAME = ".append_task"

# Slug rule for category names. Lowercase ASCII letters / digits /
# hyphens / underscores; must start with a letter; 1..64 chars.
_CATEGORY_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")

# Task-id rule.
_TASK_ID_RE = re.compile(r"^T(\d{2,})$")


def is_valid_category_name(name: str) -> bool:
    """True iff `name` is a legal category slug (also used as dir name)."""
    return isinstance(name, str) and bool(_CATEGORY_NAME_RE.match(name))


def is_valid_task_id(task_id: str) -> bool:
    """True iff `task_id` matches `T<NN>` (zero-padded, >= 2 digits)."""
    return isinstance(task_id, str) and bool(_TASK_ID_RE.match(task_id))


# ---------------------------------------------------------------- feature / loop dirs
def feature_root(feature_id: str, base_dir: str = EXECUTION_DIR) -> str:
    """Return `execution/<feature-id>/`."""
    return os.path.join(base_dir, feature_id)


def _loop_subdir(type_: str) -> str:
    if type_ == "dev-plan":
        return DEV_PLAN_DIR
    if type_ == "dev-self-review":
        return DEV_SELF_REVIEW_DIR
    if type_ == "test-plan":
        return TEST_PLAN_DIR
    if type_ == "test-self-review":
        return TEST_SELF_REVIEW_DIR
    raise ValueError(f"unknown --type: {type_!r}")


def loop_dir(type_: str, feature_id: str, base_dir: str = EXECUTION_DIR) -> str:
    """Return e.g. `execution/<feature-id>/dev_plan/`."""
    return os.path.join(feature_root(feature_id, base_dir), _loop_subdir(type_))


def category_dir(
    type_: str, feature_id: str, category: str, base_dir: str = EXECUTION_DIR
) -> str:
    """Return e.g. `execution/<feature-id>/dev_plan/<category>/`."""
    if not is_valid_category_name(category):
        raise ValueError(
            f"invalid category name {category!r}; must match "
            f"[a-z][a-z0-9_-]{{0,63}}"
        )
    return os.path.join(loop_dir(type_, feature_id, base_dir), category)


def category_yaml_path(
    type_: str, feature_id: str, category: str, base_dir: str = EXECUTION_DIR
) -> str:
    """Return e.g. `execution/<feature-id>/dev_plan/<category>/category.yaml`.

    Refuses to compute a path for self-review types — category
    metadata lives only on the plan side per the schema.
    """
    if type_ not in PLAN_TYPES:
        raise ValueError(
            f"category.yaml only exists on plan-side dirs; got --type {type_!r}"
        )
    return os.path.join(
        category_dir(type_, feature_id, category, base_dir),
        CATEGORY_YAML_BASENAME,
    )


def task_file_path(
    type_: str,
    feature_id: str,
    category: str,
    task_id: str,
    base_dir: str = EXECUTION_DIR,
) -> str:
    """Return e.g. `execution/<feature-id>/dev_plan/<category>/task_T01.yaml`."""
    if not is_valid_task_id(task_id):
        raise ValueError(
            f"invalid task_id {task_id!r}; must match `T<NN>` (zero-padded)"
        )
    return os.path.join(
        category_dir(type_, feature_id, category, base_dir),
        f"task_{task_id}.yaml",
    )


def append_task_lock_path(
    type_: str, feature_id: str, base_dir: str = EXECUTION_DIR
) -> str:
    """Single loop-dir-level flock used by `append_task.py` to serialise
    every concurrent append against ONE of the four loop dirs
    (`dev_plan`, `dev_self_review`, `test_plan`, `test_self_review`)
    of a feature.

    `append_task.py` acquires this lock once at the top of `main()`
    and holds it through:
      1. optional category auto-create (writing the plan-side
         `category.yaml` plus the self-review mirror dir),
      2. the loop-dir-wide `task_id` assignment + the actual
         `task_<T??>.yaml` write,
      3. the post-write `regenerate_after_mutation` (category-level
         and loop-level `summary.yaml` refresh on BOTH sides).

    Holding one lock across all three phases means a second
    appender against the same loop dir always sees the previous
    appender's full output — never a half-created category, a
    stale `task_id` counter, or a partially-refreshed summary.

    `file_lock.acquire_lock` appends `.lock` to the returned path,
    so the on-disk sidecar is `<loop>_*/.append_task.lock`. Two
    appenders against DIFFERENT loop dirs (e.g. one on `dev_plan`,
    one on `dev_self_review`) do NOT contend on this lock — they
    each hold their own loop dir's `.append_task.lock`. Authoritative
    cross-side writes (the plan-side auto-create mkdir-ing the
    self-review mirror dir) are idempotent and safe to race. The
    `generate_summary_both_sides` step inside
    `regenerate_after_mutation` also touches the other side's
    `summary.yaml`, which is a derived artefact (a cross-loop-dir
    race there can leave a momentarily stale value but never
    diverges the underlying task / category files); tightening
    that is out of scope of this per-loop-dir lock — see the CLI
    docstring's `Concurrency model` section for the full picture.
    """
    return os.path.join(
        loop_dir(type_, feature_id, base_dir), APPEND_TASK_LOCK_BASENAME
    )


# ---------------------------------------------------------------- iterators
def iter_category_dirs(
    type_: str, feature_id: str, base_dir: str = EXECUTION_DIR
) -> Iterator[Tuple[str, str]]:
    """Yield (category_name, abs_dir_path) for every category dir under loop_dir.

    Skips hidden entries (e.g. the `.append_task.lock` sidecar) and
    non-directory entries (e.g. `summary.yaml`). The order is sorted
    by name for deterministic iteration.
    """
    root = loop_dir(type_, feature_id, base_dir)
    if not os.path.isdir(root):
        return
    for entry in sorted(os.listdir(root)):
        if entry.startswith("."):
            continue
        full = os.path.join(root, entry)
        if not os.path.isdir(full):
            continue
        if not is_valid_category_name(entry):
            # silently skip; CLI lint commands can flag stray dirs.
            continue
        yield entry, full


def iter_category_dirs_by_cid(
    type_: str, feature_id: str, base_dir: str = EXECUTION_DIR
):
    """Like `iter_category_dirs` but ordered by the `id:` field of each
    `category.yaml` (C01, C02, …) — i.e. creation order, NOT name order.

    Used by the global-renumber path (`renumber.py`) to assign task_ids
    deterministically across categories. Categories missing a parseable
    `id` are sorted LAST (within themselves, by name) so renumber still
    completes on a partially-broken tree; the lint commands flag the
    offender separately.

    Plan-side only — the only side where `category.yaml` exists.
    For self-review we walk the parallel category dirs by name and rely
    on `propagate_to_review` to apply the plan-side rename map.
    """
    if type_ not in PLAN_TYPES:
        raise ValueError(
            f"iter_category_dirs_by_cid only valid for plan-side --type; got {type_!r}"
        )
    # Local import to avoid a cycle: category_model imports feature_paths.
    from .yaml_io import load as _yaml_load

    pairs = []
    for name, path in iter_category_dirs(type_, feature_id, base_dir):
        cyaml = os.path.join(path, CATEGORY_YAML_BASENAME)
        cid_n = 10**9
        if os.path.exists(cyaml):
            try:
                meta = _yaml_load(cyaml)
                cid = meta.get("id") if isinstance(meta, dict) else None
                if isinstance(cid, str) and cid.startswith("C"):
                    cid_n = int(cid[1:])
            except Exception:
                pass
        pairs.append((cid_n, name, path))
    pairs.sort(key=lambda t: (t[0], t[1]))
    for _cid, name, path in pairs:
        yield name, path


def iter_task_files(
    type_: str,
    feature_id: str,
    category: str | None = None,
    base_dir: str = EXECUTION_DIR,
) -> Iterator[Tuple[str, str, str]]:
    """Yield (category_name, task_id, abs_file_path) for every task file.

    If `category` is given, restrict to that category; otherwise
    iterate all categories under loop_dir, in (category, task_id)
    sorted order.
    """
    if category is not None:
        cats = [(category, category_dir(type_, feature_id, category, base_dir))]
    else:
        cats = list(iter_category_dirs(type_, feature_id, base_dir))
    for cat_name, cat_path in cats:
        if not os.path.isdir(cat_path):
            continue
        entries = []
        for entry in os.listdir(cat_path):
            if not entry.startswith("task_") or not entry.endswith(".yaml"):
                continue
            stem = entry[len("task_") : -len(".yaml")]
            if not is_valid_task_id(stem):
                continue
            entries.append((stem, os.path.join(cat_path, entry)))
        entries.sort(key=lambda kv: kv[0])
        for task_id, full_path in entries:
            yield cat_name, task_id, full_path


# ---------------------------------------------------------------- back-compat helpers
def loop_kind_of(type_: str) -> str:
    """Return 'dev' or 'test' for a given --type value."""
    if type_ in ("dev-plan", "dev-self-review"):
        return "dev"
    if type_ in ("test-plan", "test-self-review"):
        return "test"
    raise ValueError(f"unknown --type: {type_!r}")


def plan_type_of(type_: str) -> str:
    """Return the plan-side --type for a plan-or-self-review type."""
    if type_ in ("dev-plan", "dev-self-review"):
        return "dev-plan"
    if type_ in ("test-plan", "test-self-review"):
        return "test-plan"
    raise ValueError(f"unknown --type: {type_!r}")


def self_review_type_of(type_: str) -> str:
    """Return the self-review-side --type for a plan-or-self-review type."""
    if type_ in ("dev-plan", "dev-self-review"):
        return "dev-self-review"
    if type_ in ("test-plan", "test-self-review"):
        return "test-self-review"
    raise ValueError(f"unknown --type: {type_!r}")
