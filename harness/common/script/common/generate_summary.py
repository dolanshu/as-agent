"""generate_summary.py — recompute per-category and per-loop summary stats.

For a given `(feature_id, --type)` pair the helper walks the loop-dir
tree and emits two kinds of summary artefacts:

1. Per-category — only on the plan side. Each
   `execution/<fid>/<loop>_plan/<cat>/category.yaml` gets a `summary:`
   block reflecting THAT category's totals (number of `task_T*.yaml`
   files, plus a status-value -> count map). The self-review side has
   no `category.yaml`; per-category review totals live ONLY inside
   the loop-level `summary.yaml` (see #2).

2. Per-loop-dir — both sides. `execution/<fid>/<loop>_plan/summary.yaml`
   and `execution/<fid>/<loop>_self_review/summary.yaml` carry the
   loop-dir totals (aggregated across every category) plus a
   `by_category:` breakdown.

Summary shape — plan side
-------------------------
Per category (block merged INTO `category.yaml`):

    summary:
      total: <int>            # count of task_T*.yaml files
      status:                 # map of status-value -> count
        pending: <int>
        done: <int>
        blocked: <int>

Loop-dir (written to `<loop>_plan/summary.yaml`):

    feature_id: <fid>
    type: <dev-plan | test-plan>
    total: <int>              # sum across categories
    status: { ... }           # aggregated
    by_category:
      <cat-name>:
        total: <int>
        status: { ... }

Summary shape — self-review side
--------------------------------
Per category — NOT persisted as a file (no `category.yaml` here).
Instead the per-category block lives only inside the loop-level
`summary.yaml`:

    feature_id: <fid>
    type: <dev-self-review | test-self-review>
    total_tasks:    <int>     # sum across categories
    total_findings: <int>     # sum across categories
    status: { ... }           # aggregated FINDING-status -> count
    by_category:
      <cat-name>:
        total_tasks:    <int>
        total_findings: <int>
        status: { ... }

Status keys
-----------
Whatever values appear in the on-disk files are counted as-is. Per
the dev-plan / test-plan / self-review schemas the legal values
are `pending`, `done`, `blocked` (plan side) and additionally
`disagreed` for self-review findings. Any unrecognised value
shows up under the literal key `unknown` (defensive — the lint
commands flag the bad values separately).

Auto-invocation contract
------------------------
Called at the END of every CLI that mutates the plan / self-review
tree:

  - `cli/append_task.py`         — new task / finding appended (and,
                                    when `--category-description`
                                    auto-creates a brand-new
                                    category, that category too).
  - `cli/update_status.py`       — task or finding status flipped.
  - `cli/check_plan_quality.py`  — dedupe / renumber / status sweep.
  - `cli/check_review_quality.py`— status sweep on findings.

Best-effort: any I/O error inside the regen is swallowed (printed
to stderr) so a regen failure NEVER masks the success of the
underlying mutation. The mutation has already been flushed to
disk under its own flock by the time we reach this code.

Concurrency
-----------
No flocks taken. The function reads task / category files
without locking and writes `summary.yaml` / `category.yaml`
with plain truncate-and-write. Two regens overlapping merely
overwrite each other; the LATER one wins, and the state it
persists is correct for the data it observed at scan time.
The summary is eventually-consistent statistics, not a
transactional record. Single-host AI-agent workflow only.
"""

from __future__ import annotations

import os
import sys
from collections import Counter
from typing import Dict

from . import feature_paths as fp
from .yaml_io import load, save

SUMMARY_BASENAME = "summary.yaml"


# ----------------------------------------------------------------- per-side scanners
def _scan_plan_category(cat_dir: str) -> dict:
    """Return {total, status} for one plan-side category dir."""
    statuses: Counter = Counter()
    total = 0
    if not os.path.isdir(cat_dir):
        return {"total": 0, "status": {}}
    for entry in sorted(os.listdir(cat_dir)):
        if not (entry.startswith("task_") and entry.endswith(".yaml")):
            continue
        full = os.path.join(cat_dir, entry)
        try:
            data = load(full)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        total += 1
        s = data.get("status")
        statuses[str(s) if s is not None else "unknown"] += 1
    return {"total": total, "status": dict(statuses)}


def _scan_review_category(cat_dir: str) -> dict:
    """Return {total_tasks, total_findings, status} for one review category dir."""
    finding_statuses: Counter = Counter()
    total_tasks = 0
    total_findings = 0
    if not os.path.isdir(cat_dir):
        return {"total_tasks": 0, "total_findings": 0, "status": {}}
    for entry in sorted(os.listdir(cat_dir)):
        if not (entry.startswith("task_") and entry.endswith(".yaml")):
            continue
        full = os.path.join(cat_dir, entry)
        try:
            data = load(full)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        total_tasks += 1
        findings = data.get("findings") or []
        if not isinstance(findings, list):
            continue
        for finding in findings:
            if not isinstance(finding, dict):
                continue
            total_findings += 1
            s = finding.get("status")
            finding_statuses[str(s) if s is not None else "unknown"] += 1
    return {
        "total_tasks": total_tasks,
        "total_findings": total_findings,
        "status": dict(finding_statuses),
    }


# ----------------------------------------------------------------- writers
def _write_category_summary(cat_yaml_path: str, summary: dict) -> None:
    """Merge `summary:` block into an existing `category.yaml`.

    No-op if the file doesn't exist or doesn't parse to a mapping.
    The original `id`, `name`, `description` (and any other keys
    the author added) are preserved verbatim; only `summary:` is
    rewritten.
    """
    if not os.path.exists(cat_yaml_path):
        return
    try:
        data = load(cat_yaml_path)
    except Exception:
        return
    if not isinstance(data, dict):
        return
    data["summary"] = summary
    save(cat_yaml_path, data)


def _write_loop_summary(loop_dir_path: str, summary: dict) -> None:
    os.makedirs(loop_dir_path, exist_ok=True)
    save(os.path.join(loop_dir_path, SUMMARY_BASENAME), summary)


# ----------------------------------------------------------------- public API
def generate_summary(type_: str, feature_id: str, base_dir: str = fp.EXECUTION_DIR) -> dict:
    """Recompute and persist summaries for ONE loop dir.

    For plan-side types (`dev-plan` / `test-plan`):
      - each `<cat>/category.yaml` is rewritten with an updated
        `summary:` block,
      - `<loop>_plan/summary.yaml` is rewritten with loop-dir totals.

    For self-review types (`dev-self-review` / `test-self-review`):
      - only the loop-dir-level `<loop>_self_review/summary.yaml` is
        rewritten; review side has no `category.yaml` to merge into.

    Returns the loop-level summary dict (also persisted to disk).

    Does NOT raise on partial I/O errors; corrupt task files are
    skipped silently.
    """
    if type_ not in fp.VALID_TYPES:
        raise ValueError(f"unknown --type: {type_!r}")

    loop_dir_path = fp.loop_dir(type_, feature_id, base_dir)
    if not os.path.isdir(loop_dir_path):
        return {}

    per_category: Dict[str, dict] = {}
    aggregate_status: Counter = Counter()

    if type_ in fp.PLAN_TYPES:
        total = 0
        for cat_name, cat_path in fp.iter_category_dirs(type_, feature_id, base_dir):
            cat_summary = _scan_plan_category(cat_path)
            per_category[cat_name] = cat_summary
            total += cat_summary["total"]
            for k, v in cat_summary["status"].items():
                aggregate_status[k] += v
            cat_yaml = os.path.join(cat_path, fp.CATEGORY_YAML_BASENAME)
            _write_category_summary(cat_yaml, cat_summary)
        loop_summary = {
            "feature_id": feature_id,
            "type": type_,
            "total": total,
            "status": dict(aggregate_status),
            "by_category": per_category,
        }
    else:
        total_tasks = 0
        total_findings = 0
        for cat_name, cat_path in fp.iter_category_dirs(type_, feature_id, base_dir):
            cat_summary = _scan_review_category(cat_path)
            per_category[cat_name] = cat_summary
            total_tasks += cat_summary["total_tasks"]
            total_findings += cat_summary["total_findings"]
            for k, v in cat_summary["status"].items():
                aggregate_status[k] += v
        loop_summary = {
            "feature_id": feature_id,
            "type": type_,
            "total_tasks": total_tasks,
            "total_findings": total_findings,
            "status": dict(aggregate_status),
            "by_category": per_category,
        }

    _write_loop_summary(loop_dir_path, loop_summary)
    return loop_summary


def generate_summary_both_sides(
    type_: str, feature_id: str, base_dir: str = fp.EXECUTION_DIR
) -> Dict[str, dict]:
    """Refresh summaries on BOTH plan and self-review sides for a feature.

    Accepts either a plan-side or self-review-side `--type`; the
    matching counterpart is derived via `feature_paths.plan_type_of`
    and `feature_paths.self_review_type_of`.

    Used by every CLI hook so a mutation on one side (which often
    propagates to the other, e.g. plan renumbering rewrites review
    file names + inner `task_id:`) leaves both summary trees in
    sync.

    Returns `{plan_type: summary_dict, review_type: summary_dict}`.
    """
    plan_t = fp.plan_type_of(type_)
    review_t = fp.self_review_type_of(type_)
    return {
        plan_t: generate_summary(plan_t, feature_id, base_dir),
        review_t: generate_summary(review_t, feature_id, base_dir),
    }


def regenerate_after_mutation(
    type_: str,
    feature_id: str,
    base_dir: str = fp.EXECUTION_DIR,
    *,
    stream=sys.stderr,
) -> None:
    """Best-effort regen hook for CLI tools.

    Wraps `generate_summary_both_sides` in a broad try/except so a
    summary-refresh failure NEVER fails the calling CLI (the
    primary mutation has already succeeded by the time we get
    here). On failure prints a one-line warning to `stream`.

    This is the function every mutator CLI calls in `main()`
    immediately before returning success.
    """
    try:
        generate_summary_both_sides(type_, feature_id, base_dir)
    except Exception as exc:
        try:
            stream.write(
                f"# generate_summary: warning — could not refresh summary "
                f"for feature={feature_id!r} type={type_!r}: {exc}\n"
            )
        except Exception:
            pass
