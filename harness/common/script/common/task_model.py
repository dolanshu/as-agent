"""Task / finding navigation primitives shared by every CLI tool.

The post-refactor layout is one YAML file per task. Each plan task
file at `execution/<fid>/<loop>_plan/<cat>/task_T<NN>.yaml` is a
single YAML mapping; each self-review task file at the matching
`<loop>_self_review/<cat>/task_T<NN>.yaml` is also a single
mapping, with a `findings: [...]` list inside.

`task_id` is GLOBALLY UNIQUE within one loop dir (loop-dir-wide
contiguous numbering per the plan schemas). Category dirs are
purely organisational; they do NOT create a separate id namespace.

This module exposes the navigation primitives every CLI uses:

- `load_task_file(path)` → (node, line) reading one task file.
- `iter_tasks(feature_id, type_, category=None)` → walks the
  on-disk directory tree and yields one record per task file:
  `(node, category, task_id, file_path, line)`. The `category`
  argument is supported as an opt-in filter (e.g. "list all tasks
  in this category"); the standard walks omit it.
- `find_task(feature_id, type_, task_id)` → resolve exactly one
  task, walking every category dir. Returns the match or None.
  Since `task_id` is globally unique, no ambiguity is possible
  on a healthy tree.
- `iter_findings(task_node)` → yields finding entries from a
  self-review task block.
- Numeric helpers `parse_task_id`, `format_task_id`,
  `max_task_id_in_loop`.

Both loop kinds (dev-loop / test-loop) share the same on-disk
shape and therefore the same navigation primitives; the `type_`
string only selects which loop dir to descend through.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from .feature_paths import (
    PLAN_TYPES,
    SELF_REVIEW_TYPES,
    is_valid_task_id,
    iter_category_dirs,
    iter_task_files,
    task_file_path,
)
from .yaml_io import line_of, load


@dataclass
class TaskRecord:
    """In-memory record of one on-disk task file."""

    node: object        # LineDict — the parsed mapping
    category: str       # category name (= category dir name)
    task_id: str        # "T<NN>"
    file_path: str      # absolute or workspace-relative path
    line: Optional[int] # 1-indexed line of the mapping (always 1 for one-doc files)


# ------------------------------------------------------------- single-file loaders
def load_task_file(file_path: str) -> Tuple[object, Optional[int]]:
    """Load one task YAML file; return (node, line).

    Raises FileNotFoundError if the file is missing, ValueError if
    the file is empty or not a mapping.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"task file not found: {file_path}")
    data = load(file_path)
    if data is None:
        raise ValueError(f"task file is empty: {file_path}")
    if not isinstance(data, dict):
        raise ValueError(
            f"task file at {file_path} is not a mapping; got {type(data).__name__}"
        )
    return data, line_of(data)


# ------------------------------------------------------------- iterators
def iter_tasks(
    feature_id: str,
    type_: str,
    category: Optional[str] = None,
) -> Iterable[TaskRecord]:
    """Yield one TaskRecord per task file under the chosen loop / category.

    When `category` is None, walks every category dir in
    name-sorted order; within each, walks task files in task_id
    order.
    """
    for cat_name, task_id, file_path in iter_task_files(
        type_, feature_id, category=category
    ):
        try:
            node, line = load_task_file(file_path)
        except (FileNotFoundError, ValueError):
            continue
        if node.get("task_id") != task_id:
            # The on-disk filename is the source of truth for
            # task_id; this is a self-inconsistency we surface to
            # callers via a warning-like ValueError. The CLI lint
            # commands can fix it.
            raise ValueError(
                f"task file {file_path} has inner task_id={node.get('task_id')!r} "
                f"but its filename encodes {task_id!r}"
            )
        yield TaskRecord(
            node=node,
            category=cat_name,
            task_id=task_id,
            file_path=file_path,
            line=line,
        )


# ------------------------------------------------------------- lookup
def find_task(
    feature_id: str,
    type_: str,
    task_id: str,
) -> Optional[TaskRecord]:
    """Return the matching task record, or None.

    Walks every category dir under the loop dir, looking for the
    unique file holding `task_id`. Since `task_id` is globally
    unique within one loop dir (loop-dir-wide contiguity per the
    plan schema), at most ONE match is expected on a healthy tree.
    If two task files somehow carry the same `task_id` (e.g. the
    tree was hand-edited or a renumber half-ran), raises
    `ValueError` so the caller can surface the corruption to the
    user — `check_plan_quality.py renumber` will then fix it.
    """
    if not is_valid_task_id(task_id):
        raise ValueError(
            f"invalid task_id {task_id!r}; must match `T<NN>` (zero-padded)"
        )

    matches: List[TaskRecord] = []
    for rec in iter_tasks(feature_id, type_):
        if rec.task_id == task_id:
            matches.append(rec)
    if not matches:
        return None
    if len(matches) > 1:
        cats = ", ".join(sorted(m.category for m in matches))
        raise ValueError(
            f"task_id {task_id!r} appears in multiple category dirs ({cats}); "
            "the tree is corrupt — run `check_plan_quality.py renumber` to fix"
        )
    return matches[0]


def find_all_with_task_id(
    feature_id: str,
    type_: str,
    task_id: str,
) -> List[TaskRecord]:
    """Return every task record matching `task_id` across all categories.

    On a healthy tree this returns at most ONE record (task_id is
    globally unique). Used by lint commands to detect duplicates.
    """
    if not is_valid_task_id(task_id):
        raise ValueError(
            f"invalid task_id {task_id!r}; must match `T<NN>` (zero-padded)"
        )
    return [rec for rec in iter_tasks(feature_id, type_) if rec.task_id == task_id]


def iter_findings(task_node) -> Iterable[Tuple[object, int, Optional[int]]]:
    """Yield (finding_node, idx, line_no) for each finding under a self-review task."""
    findings = task_node.get("findings")
    if findings is None:
        return
    for idx, fnode in enumerate(findings):
        yield fnode, idx, line_of(fnode)


# ------------------------------------------------------------- id helpers
def parse_task_id(task_id: str) -> int:
    """Parse 'T01' → 1. Raises ValueError on bad shape."""
    if not isinstance(task_id, str) or not task_id.startswith("T"):
        raise ValueError(f"bad task_id: {task_id!r}")
    try:
        return int(task_id[1:])
    except ValueError:
        raise ValueError(f"bad task_id: {task_id!r}")


def format_task_id(n: int, width: int = 2) -> str:
    """Format 1 → 'T01' (or 'T1' if width=1)."""
    return f"T{n:0{width}d}"


def max_task_id_in_loop(feature_id: str, type_: str) -> int:
    """Return the largest numeric task_id across ALL category dirs under one
    loop dir, or 0 if the tree is empty.

    Used by `append_task.py` to assign the next contiguous global
    `T<NN>` id; the loop-dir-level lock at
    `<loop>_*/.append_task.lock` serialises concurrent appenders
    end-to-end so this read+assign is race-free.
    """
    nums: List[int] = []
    for _cat, task_id, _path in iter_task_files(type_, feature_id, category=None):
        try:
            nums.append(parse_task_id(task_id))
        except ValueError:
            continue
    return max(nums) if nums else 0


# ------------------------------------------------------------- type-safety
def assert_plan_type(type_: str) -> None:
    if type_ not in PLAN_TYPES:
        raise ValueError(f"expected a plan --type; got {type_!r}")


def assert_review_type(type_: str) -> None:
    if type_ not in SELF_REVIEW_TYPES:
        raise ValueError(f"expected a self-review --type; got {type_!r}")
