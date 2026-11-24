"""Category-metadata navigation + creation primitives.

Categories group tightly-related plan tasks for one feature-id and
one loop kind (dev or test). The category dir name is the
`name` field (a slug like `config-schema` or `translation-pipeline-wiring`);
the matching `category.yaml` records the auto-assigned `id`
(`C<NN>`), the same `name`, and a free-form `description`.

Schema reference: `harness/common/schema/category.schema.yaml`.
Layout: `execution/<feature-id>/<loop>_plan/<category-name>/category.yaml`.

This module is read-only on the loader side and exposes one
mutator helper (`assign_and_create`) that
`harness/common/script/cli/append_task.py` calls when its
`--category` names a not-yet-existing category and
`--category-description` was supplied — the auto-create then
runs before the task append, inside the same loop-dir-level
`.append_task.lock` critical section that wraps the entire CLI
flow.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Iterator, List, Optional

from .feature_paths import (
    CATEGORY_YAML_BASENAME,
    PLAN_TYPES,
    category_dir,
    category_yaml_path,
    feature_root,
    is_valid_category_name,
    iter_category_dirs,
    loop_dir,
    plan_type_of,
    self_review_type_of,
)
from .yaml_io import LineDict, load, save


_CATEGORY_ID_RE = re.compile(r"^C(\d{2,})$")


@dataclass
class Category:
    """In-memory representation of one category.yaml + its dir.

    Both `dir_path` (the on-disk directory holding category.yaml +
    the task files) and `yaml_path` (the category.yaml itself) are
    captured to keep callers from re-computing them.
    """

    id: str
    name: str
    description: str
    type_: str          # plan-side --type, e.g. "dev-plan" / "test-plan"
    feature_id: str
    dir_path: str
    yaml_path: str


def parse_category_id(cid: str) -> int:
    """Parse 'C01' → 1. Raises ValueError on bad shape."""
    if not isinstance(cid, str):
        raise ValueError(f"bad category id: {cid!r}")
    m = _CATEGORY_ID_RE.match(cid)
    if m is None:
        raise ValueError(f"bad category id: {cid!r}")
    return int(m.group(1))


def format_category_id(n: int, width: int = 2) -> str:
    """Format 1 → 'C01'."""
    return f"C{n:0{width}d}"


def _coerce_plan_type(type_: str) -> str:
    """Categories are addressed by the plan-side --type. Accept either side."""
    if type_ in PLAN_TYPES:
        return type_
    return plan_type_of(type_)


def load_category(feature_id: str, type_: str, name: str) -> Category:
    """Load one category by name. Raises FileNotFoundError if absent."""
    plan_type = _coerce_plan_type(type_)
    if not is_valid_category_name(name):
        raise ValueError(f"invalid category name: {name!r}")
    yaml_path = category_yaml_path(plan_type, feature_id, name)
    if not os.path.exists(yaml_path):
        raise FileNotFoundError(f"category not found: {yaml_path}")
    data = load(yaml_path)
    if not isinstance(data, dict):
        raise ValueError(f"category.yaml at {yaml_path} is not a mapping")
    cid = data.get("id")
    nm = data.get("name")
    desc = data.get("description", "")
    if not isinstance(cid, str) or not _CATEGORY_ID_RE.match(cid):
        raise ValueError(
            f"category.yaml at {yaml_path} has bad id: {cid!r}; "
            "expected `C<NN>`"
        )
    if nm != name:
        raise ValueError(
            f"category.yaml at {yaml_path} has name={nm!r} but lives in dir "
            f"{name!r}; the two MUST match"
        )
    return Category(
        id=cid,
        name=name,
        description=desc if isinstance(desc, str) else "",
        type_=plan_type,
        feature_id=feature_id,
        dir_path=category_dir(plan_type, feature_id, name),
        yaml_path=yaml_path,
    )


def list_categories(feature_id: str, type_: str) -> List[Category]:
    """Return every category under this feature's loop dir, sorted by id (then name)."""
    plan_type = _coerce_plan_type(type_)
    out: List[Category] = []
    for name, dir_path in iter_category_dirs(plan_type, feature_id):
        yaml_path = os.path.join(dir_path, CATEGORY_YAML_BASENAME)
        if not os.path.exists(yaml_path):
            # Plan-side dir without category.yaml is a stray; skip
            # so list-only callers don't crash. Lint commands can
            # surface it.
            continue
        try:
            out.append(load_category(feature_id, plan_type, name))
        except (ValueError, FileNotFoundError):
            # Mal-formed category.yaml — skip; lint commands can
            # surface it.
            continue
    out.sort(key=lambda c: (parse_category_id(c.id), c.name))
    return out


def iter_categories(feature_id: str, type_: str) -> Iterator[Category]:
    """Convenience iterator wrapper around `list_categories`."""
    for c in list_categories(feature_id, type_):
        yield c


def next_category_id(feature_id: str, type_: str) -> str:
    """Return the next auto-assigned `C<NN>` for this feature/loop."""
    plan_type = _coerce_plan_type(type_)
    max_n = 0
    for c in list_categories(feature_id, plan_type):
        try:
            n = parse_category_id(c.id)
        except ValueError:
            continue
        if n > max_n:
            max_n = n
    return format_category_id(max_n + 1)


def category_exists(feature_id: str, type_: str, name: str) -> bool:
    """True iff a category with this name exists on the plan side."""
    plan_type = _coerce_plan_type(type_)
    if not is_valid_category_name(name):
        return False
    return os.path.exists(category_yaml_path(plan_type, feature_id, name))


def id_in_use(feature_id: str, type_: str, cid: str) -> bool:
    """True iff `cid` is already assigned to a category under this feature/loop."""
    plan_type = _coerce_plan_type(type_)
    for c in list_categories(feature_id, plan_type):
        if c.id == cid:
            return True
    return False


def assign_and_create(
    feature_id: str,
    type_: str,
    name: str,
    description: str,
    *,
    explicit_id: Optional[str] = None,
) -> Category:
    """Create the category.yaml + on-disk dirs (plan + mirror review).

    Caller MUST hold the loop-dir-level `.append_task.lock` flock
    before invoking this (`append_task.py`'s `main()` does so as
    its outermost step). Returns the constructed `Category` (with
    the assigned id). Raises ValueError on duplicate name /
    explicit-id collisions.
    """
    plan_type = _coerce_plan_type(type_)
    if not is_valid_category_name(name):
        raise ValueError(
            f"invalid category name {name!r}; must match "
            f"[a-z][a-z0-9_-]{{0,63}}"
        )
    if category_exists(feature_id, plan_type, name):
        raise ValueError(
            f"category {name!r} already exists for feature {feature_id!r} "
            f"on the {plan_type} side"
        )
    if explicit_id is not None:
        if not _CATEGORY_ID_RE.match(explicit_id):
            raise ValueError(
                f"explicit category id {explicit_id!r} must match `C<NN>` (zero-padded)"
            )
        if id_in_use(feature_id, plan_type, explicit_id):
            raise ValueError(
                f"category id {explicit_id!r} already in use for "
                f"feature {feature_id!r} on the {plan_type} side"
            )
        new_id = explicit_id
    else:
        new_id = next_category_id(feature_id, plan_type)

    if not isinstance(description, str) or not description.strip():
        raise ValueError(
            "description must be a non-empty string; categories need a "
            "factual one-paragraph description"
        )

    # Build the plan-side dir + category.yaml.
    plan_dir = category_dir(plan_type, feature_id, name)
    os.makedirs(plan_dir, exist_ok=True)
    yaml_path = category_yaml_path(plan_type, feature_id, name)
    payload = LineDict()
    payload["id"] = new_id
    payload["name"] = name
    payload["description"] = description
    save(yaml_path, payload)

    # Mirror the dir on the self-review side (no category.yaml — it
    # is shared per loop kind).
    review_type = self_review_type_of(plan_type)
    review_dir = category_dir(review_type, feature_id, name)
    os.makedirs(review_dir, exist_ok=True)

    return Category(
        id=new_id,
        name=name,
        description=description,
        type_=plan_type,
        feature_id=feature_id,
        dir_path=plan_dir,
        yaml_path=yaml_path,
    )


def ensure_feature_dirs(feature_id: str, type_: str) -> None:
    """Make sure `execution/<fid>/` and the chosen loop dir exist."""
    plan_type = _coerce_plan_type(type_)
    os.makedirs(feature_root(feature_id), exist_ok=True)
    os.makedirs(loop_dir(plan_type, feature_id), exist_ok=True)
    os.makedirs(loop_dir(self_review_type_of(plan_type), feature_id), exist_ok=True)
