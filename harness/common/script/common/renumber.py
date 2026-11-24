"""Plan-task renumbering + cross-tree propagation.

Plan task_ids are required to be loop-dir-wide contiguous and
monotonically increasing within ONE loop dir (T01, T02, …, T<N>
across every category). Dedupe and gap-fill operations can change
ids; whenever they do, the change MUST propagate into the matching
self-review tree so its task files stay in sync. The same shape
applies to both loop kinds:
  - dev-loop:  execution/<fid>/dev_plan/  ↔ execution/<fid>/dev_self_review/
  - test-loop: execution/<fid>/test_plan/ ↔ execution/<fid>/test_self_review/

Both renumber and propagation rename the on-disk files
(`task_T<NN>.yaml`) AND rewrite the in-file `task_id:` field to
match.

Walk order (deterministic, stable across runs):
  - categories in `category.yaml` `id` order (C01, C02, …);
    categories with missing / unparseable `id` sort LAST and are
    deterministically named-sorted within themselves.
  - within each category, task files in their current `task_id`
    sort order.
  - global id counter restarts at T01 at the very top of the walk
    and never resets — so the FIRST category gets T01..T<n1>, the
    SECOND gets T<n1+1>..T<n1+n2>, and so on.

Public API:
- `renumber_contiguous_globally(feature_id, type_)`:
  walk every category in C-id order and assign contiguous T01..T<N>
  globally across the whole loop dir. Returns a per-category
  `{category_name: {old_id: new_id}}` map (entries that did not
  change are omitted; categories with no changes are omitted too).
- `propagate_to_review(feature_id, plan_type, rename_map)`:
  apply the per-category rename map onto the matching self-review
  category dirs.
"""

from __future__ import annotations

import os
from typing import Dict, List

from .feature_paths import (
    PLAN_TYPES,
    SELF_REVIEW_TYPES,
    category_dir,
    iter_category_dirs_by_cid,
    self_review_type_of,
)
from .task_model import format_task_id, iter_tasks, parse_task_id
from .yaml_io import load, save

PerCategoryRename = Dict[str, Dict[str, str]]


def _rename_atomic(src: str, dst: str) -> None:
    """os.rename with parent-dir mkdir and a guard against clobber."""
    if src == dst:
        return
    if os.path.exists(dst):
        raise ValueError(
            f"refusing to rename {src!r} → {dst!r}: destination already exists"
        )
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.rename(src, dst)


def _rewrite_task_id(file_path: str, new_id: str) -> None:
    """Load the YAML, set `task_id: <new_id>`, save back."""
    data = load(file_path)
    if data is None or not isinstance(data, dict):
        raise ValueError(f"cannot rewrite task_id in malformed file: {file_path}")
    data["task_id"] = new_id
    save(file_path, data)


def renumber_contiguous_globally(
    feature_id: str,
    type_: str,
    *,
    width: int = 2,
) -> PerCategoryRename:
    """Renumber every plan task across the entire loop dir to T01..T<N>.

    Walks categories in `category.yaml` `id` order (C01, C02, …);
    within each category in current `task_id` sort order. The
    global id counter starts at T01 at the top and advances by one
    per task encountered. Categories appear in the returned map only
    if at least one task inside them was renamed.

    Two-pass rename (per category) avoids clobbering live files:
      Pass 1: rename every file that needs to change to a unique
              temporary name `task_T<old>.yaml.renumber.tmp.<g>` where
              `<g>` is the global new-id counter.
      Pass 2: rename each temporary back to its final
              `task_T<new>.yaml` name and rewrite the inner `task_id:`.
    """
    if type_ not in PLAN_TYPES:
        raise ValueError(f"renumber expects a plan type; got {type_!r}")

    result: PerCategoryRename = {}
    pending_all: List[tuple] = []  # (tmp_path, final_path, old_id, new_id, cat_name)
    global_n = 0

    for cat_name, cat_path in iter_category_dirs_by_cid(type_, feature_id):
        records = sorted(
            iter_tasks(feature_id, type_, category=cat_name),
            key=lambda r: parse_task_id(r.task_id),
        )
        cat_map: Dict[str, str] = {}
        for rec in records:
            global_n += 1
            new_id = format_task_id(global_n, width=width)
            old_id = rec.task_id
            if old_id == new_id:
                continue
            cat_map[old_id] = new_id
            tmp_path = os.path.join(
                cat_path, f"task_{old_id}.yaml.renumber.tmp.{global_n}"
            )
            final_path = os.path.join(cat_path, f"task_{new_id}.yaml")
            _rename_atomic(rec.file_path, tmp_path)
            pending_all.append((tmp_path, final_path, old_id, new_id, cat_name))
        if cat_map:
            result[cat_name] = cat_map

    for tmp_path, final_path, _old_id, new_id, _cat_name in pending_all:
        _rename_atomic(tmp_path, final_path)
        _rewrite_task_id(final_path, new_id)

    return result


def propagate_to_review(
    feature_id: str,
    plan_type: str,
    rename_map: PerCategoryRename,
) -> int:
    """Apply a plan-side per-category rename_map onto the matching self-review
    category dirs.

    Renames `task_T<old>.yaml` → `task_T<new>.yaml` in each review
    category dir AND rewrites the inner `task_id:` value. Returns
    the total count of task files actually renamed (across every
    category).

    `rename_map` is the dict returned by
    `renumber_contiguous_globally`, of shape
    `{category_name: {old_id: new_id, …}, …}`.
    """
    if plan_type not in PLAN_TYPES:
        raise ValueError(f"expected a plan type; got {plan_type!r}")
    if not rename_map:
        return 0

    review_type = self_review_type_of(plan_type)
    total_n = 0
    pending_all: List[tuple] = []  # (tmp, final, new_id)
    counter = 0
    for cat_name, cat_renames in rename_map.items():
        review_cat = category_dir(review_type, feature_id, cat_name)
        if not os.path.isdir(review_cat):
            continue
        for old_id, new_id in sorted(cat_renames.items()):
            src = os.path.join(review_cat, f"task_{old_id}.yaml")
            if not os.path.exists(src):
                continue
            tmp = os.path.join(review_cat, f"task_{old_id}.yaml.renumber.tmp.{counter}")
            final = os.path.join(review_cat, f"task_{new_id}.yaml")
            _rename_atomic(src, tmp)
            pending_all.append((tmp, final, new_id))
            counter += 1

    for tmp, final, new_id in pending_all:
        _rename_atomic(tmp, final)
        _rewrite_task_id(final, new_id)
        total_n += 1
    return total_n
