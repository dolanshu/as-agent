"""task_updates.py — shared mutation primitives for the YAML-mutating CLIs.

Both `cli/update_status.py` (which sets status / done / appends to
`what_is_done` / records `passed_commit`) and `cli/update_requirement.py`
(which rewrites a plan task's `task_requirement` field) need to do
the same lookup work first: resolve the task, optionally find a
specific finding inside its block, then mutate exactly the named
field(s) without disturbing anything else. This module concentrates
that logic so the two CLIs stay tiny and consistent.

What lives here
---------------
- `validate_keys(payload, allowed, label)` — reject unknown keys.
- `apply_status(node, status)` — set `status` and rewrite `done` to
  match the invariant.
- `append_what_is_done(node, addition)` — append-only with a
  newline guard; auto-inserts the `--- round N (YYYY-MM-DD) ---`
  separator when the addition lacks a `--- … ---` first line (F4).
- `rewrite_task_requirement(node, new_text)` — overwrite the
  `task_requirement` field. Used by `update_requirement.py`. Refuses
  to silently delete content when `new_text` is empty.
- `apply_passed_commit(node, new_sha, *, repo_dir)` — apply the
  `passed_commit` 4-step decision (see test-plan schema):
    1. write if existing is `none` / absent / empty.
    2. overwrite if existing is a SHA but no longer a valid commit.
    3. otherwise pick the newer of the two commits.
    4. ALWAYS treat the input SHA as the commit whose tree carries
       the just-PASSed test-case source code; the caller passes
       that in, this helper does NOT re-derive it.
  Returns a `PassedCommitOutcome` describing what happened. The
  literal string `"none"` is treated as the planner's initial
  value (semantically equivalent to absent) — rule 1 fires.
- `find_review_finding_index(task_node, *, finding_index, finding_requirement_match)`
  — resolve which finding to mutate; raises ValueError on ambiguity
  or no-match.

This module is import-only; it does not touch sys.argv or stdout.
The CLIs handle argument parsing and reporting.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass
from typing import Optional

from .status_invariant import VALID_STATUSES, derived_done


# ---------------------------------------------------------------- key validation
def validate_keys(payload: dict, allowed: set, label: str) -> None:
    """Reject unknown keys in a CLI --update-data payload."""
    extra = set(payload.keys()) - set(allowed)
    if extra:
        raise ValueError(
            f"{label}: unsupported keys in --update-data: {sorted(extra)}; "
            f"allowed keys are {sorted(allowed)}"
        )


# ---------------------------------------------------------------- string-list normalisation
def normalise_str_list(field_name: str, value, *, allow_empty: bool = False) -> list:
    """Validate + normalise a REQUIRED string-list field (e.g. test-plan's
    `addressed_requirement` / `test_case_reference`).

    Shared by `append_task.py` (creation-time validation) and
    `update_requirement.py` (in-place rewrite by a plan reviewer) so
    both CLIs enforce the SAME invariants the test-plan schema defines
    for these two feature-test traceability lists:
      * value MUST be a list (YAML/JSON array);
      * every entry MUST be a non-empty string (after stripping);
      * no duplicate entries (after stripping);
      * when `allow_empty` is False (the default for these two
        fields), the list MUST contain at least one entry.

    Returns a fresh list with each entry stripped, so the saved file
    carries clean values regardless of incidental whitespace.
    """
    if not isinstance(value, list):
        raise ValueError(
            f"{field_name} must be a list (got {type(value).__name__}); "
            f'use e.g. ["FEAT-001.RQ0010"] style.'
        )
    seen: set = set()
    out: list = []
    for entry in value:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(
                f"{field_name} entries must be non-empty strings; got {entry!r}"
            )
        stripped = entry.strip()
        if stripped in seen:
            raise ValueError(
                f"{field_name} contains duplicate entry {stripped!r}"
            )
        seen.add(stripped)
        out.append(stripped)
    if not allow_empty and not out:
        raise ValueError(
            f"{field_name} must be a non-empty list (at least one entry); "
            "every feature-test task MUST name the requirement clause(s) it "
            "addresses and the existing pytest test(s) it adapts."
        )
    return out


# ---------------------------------------------------------------- status / done
def apply_status(node, status: str) -> None:
    """Set `status` on `node` and keep `done` in lockstep (status==done ⇔ done True)."""
    if status not in VALID_STATUSES:
        raise ValueError(
            f"status must be one of {VALID_STATUSES}, got {status!r}"
        )
    node["status"] = status
    node["done"] = derived_done(status)


# ---------------------------------------------------------------- append-only what_is_done
# WHY(F4, FEAT-001 retro): callers repeatedly forgot the mandatory
# `--- round N (YYYY-MM-DD) ---` first line, producing unseparated audit
# trails. The CLI now auto-inserts the separator when the addition's first
# line is not already a `--- … ---` header. Backward compatible: an explicit
# first-line header (round N, plan-review-block/unblock, review-fix round N,
# re-assignment, …) passes through byte-identical, so existing callers,
# selftests and the dryrun fixtures are unaffected.
_ANY_SEPARATOR = re.compile(r"^--- .+ ---\s*$")
_ROUND_SEPARATOR = re.compile(r"^--- round \d+ \(", re.MULTILINE)


def append_what_is_done(node, addition: Optional[str]) -> None:
    """Append `addition` to node['what_is_done'] with a newline guard.

    Auto-separator (F4): when the addition's first line is not already a
    `--- … ---` header, prepend `--- round N (YYYY-MM-DD) ---` where
    N = existing `--- round <digit> (` separator count + 1 and the date is
    today (local, same convention as archive_round's `date +%F`). An
    explicit header is kept verbatim (backward compatible). An empty
    addition stays a no-op.
    """
    if addition is None:
        return
    if not isinstance(addition, str):
        raise ValueError("what_is_done_append must be a string")
    if addition == "":
        return
    current = node.get("what_is_done", "") or ""
    if current and not current.endswith("\n"):
        current = current + "\n"
    first_line = addition.split("\n", 1)[0]
    if not _ANY_SEPARATOR.match(first_line):
        round_no = len(_ROUND_SEPARATOR.findall(current)) + 1
        header = f"--- round {round_no} ({time.strftime('%Y-%m-%d')}) ---"
        addition = header + "\n" + addition
    node["what_is_done"] = current + addition


# ---------------------------------------------------------------- task_requirement rewrite
def rewrite_task_requirement(node, new_text: str) -> None:
    """Overwrite a plan task's `task_requirement` field.

    Refuses an empty / whitespace-only new value — the planner's
    spec must always be present. Use a real revision rather than
    silently blanking the field.
    """
    if not isinstance(new_text, str):
        raise ValueError("task_requirement must be a string")
    if not new_text.strip():
        raise ValueError(
            "refusing to rewrite task_requirement to an empty string; "
            "pass the full revised spec, not an empty value"
        )
    node["task_requirement"] = new_text


# ---------------------------------------------------------------- passed_commit
@dataclass
class PassedCommitOutcome:
    action: str          # "written" / "overwritten_invalid" / "overwritten_newer"
                         # / "kept_existing_newer" / "kept_existing_equal"
    old_sha: Optional[str]
    new_sha: str
    note: str            # human-readable one-line explanation


_HEX40 = set("0123456789abcdefABCDEF")


def _is_hex40(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return len(value) == 40 and all(c in _HEX40 for c in value)


def _commit_exists(repo_dir: str, sha: str) -> bool:
    """Return True iff `sha^{commit}` resolves inside `repo_dir`."""
    if not _is_hex40(sha):
        return False
    if not os.path.isdir(repo_dir):
        return False
    try:
        proc = subprocess.run(
            ["git", "-C", repo_dir, "cat-file", "-e", f"{sha}^{{commit}}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (FileNotFoundError, OSError):
        return False
    return proc.returncode == 0


def _commit_committer_epoch(repo_dir: str, sha: str) -> Optional[int]:
    """Return the committer-date epoch of `sha` in `repo_dir`, or None on error.

    We use committer date rather than author date because the
    committer date moves forward on rebase / cherry-pick, which is
    the correct ordering for "which commit is newer in this
    branch's history".
    """
    if not _is_hex40(sha):
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", repo_dir, "log", "-1", "--format=%ct", sha],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            text=True,
        )
    except (FileNotFoundError, OSError):
        return None
    if proc.returncode != 0:
        return None
    out = (proc.stdout or "").strip()
    if not out:
        return None
    try:
        return int(out)
    except ValueError:
        return None


def apply_passed_commit(node, new_sha: str, *, repo_dir: str) -> PassedCommitOutcome:
    """Apply the 4-step `passed_commit` decision documented in test-plan.schema.yaml.

    `new_sha` MUST already be the repo commit whose tree
    contains the test source that just PASSed (the caller is
    responsible for that — see the schema's rule 4).

    `repo_dir` is the workspace path of the repo against
    which both the existing and the new SHA are validated.
    """
    if not _is_hex40(new_sha):
        raise ValueError(
            "passed_commit must be a 40-char hex SHA; "
            "abbreviated forms are rejected"
        )
    if not _commit_exists(repo_dir, new_sha):
        raise ValueError(
            f"passed_commit {new_sha!r} does not resolve inside "
            f"{repo_dir!r}; refusing to write a SHA that the test-case "
            f"repo cannot find"
        )

    existing = node.get("passed_commit")
    # `"none"` is the planner's initial value (per the test-plan
    # schema) and is semantically equivalent to absent / empty
    # for the purposes of rule 1.
    if not existing or existing == "none":
        node["passed_commit"] = new_sha
        old_label = existing if existing == "none" else None
        note = (
            "first PASS for this task; replaced planner default 'none' "
            "with new SHA"
            if existing == "none"
            else "no prior passed_commit; wrote new SHA"
        )
        return PassedCommitOutcome(
            action="written",
            old_sha=old_label,
            new_sha=new_sha,
            note=note,
        )

    if not _is_hex40(existing) or not _commit_exists(repo_dir, existing):
        node["passed_commit"] = new_sha
        return PassedCommitOutcome(
            action="overwritten_invalid",
            old_sha=existing if isinstance(existing, str) else None,
            new_sha=new_sha,
            note=(
                f"existing passed_commit {existing!r} is not a valid commit "
                f"in {repo_dir!r}; overwrote with new SHA"
            ),
        )

    # Both SHAs are valid commits — keep the newer one (committer-date
    # ordering). On equal timestamps, leave the existing SHA untouched
    # to avoid no-op churn in the YAML.
    new_epoch = _commit_committer_epoch(repo_dir, new_sha)
    old_epoch = _commit_committer_epoch(repo_dir, existing)
    if new_epoch is None or old_epoch is None:
        # Should not happen — both commits exist — but degrade safely.
        node["passed_commit"] = new_sha
        return PassedCommitOutcome(
            action="overwritten_invalid",
            old_sha=existing,
            new_sha=new_sha,
            note=(
                "could not read committer-date for one of the SHAs; "
                "overwrote with new SHA as a safe default"
            ),
        )
    if new_epoch > old_epoch:
        node["passed_commit"] = new_sha
        return PassedCommitOutcome(
            action="overwritten_newer",
            old_sha=existing,
            new_sha=new_sha,
            note=(
                f"new SHA committer-date ({new_epoch}) is newer than "
                f"existing ({old_epoch}); overwrote with new SHA"
            ),
        )
    if new_epoch < old_epoch:
        return PassedCommitOutcome(
            action="kept_existing_newer",
            old_sha=existing,
            new_sha=new_sha,
            note=(
                f"existing SHA committer-date ({old_epoch}) is newer than "
                f"new ({new_epoch}); kept existing"
            ),
        )
    return PassedCommitOutcome(
        action="kept_existing_equal",
        old_sha=existing,
        new_sha=new_sha,
        note=(
            f"both SHAs share committer-date epoch {old_epoch}; "
            "kept existing to avoid YAML churn"
        ),
    )


def find_review_finding_index(
    task_node,
    *,
    finding_index: Optional[int] = None,
    finding_requirement_match: Optional[str] = None,
) -> int:
    """Resolve which finding inside `task_node['findings']` the caller wants.

    Pass exactly ONE of `finding_index` (0-based int) or
    `finding_requirement_match` (exact-match string against
    `finding_requirement`). Returns the resolved 0-based index.
    """
    has_idx = finding_index is not None
    has_match = finding_requirement_match is not None
    if has_idx == has_match:
        raise ValueError(
            "exactly one of finding_index / finding_requirement_match is required."
        )
    findings = task_node.get("findings") or []
    if has_idx:
        if (
            not isinstance(finding_index, int)
            or finding_index < 0
            or finding_index >= len(findings)
        ):
            raise ValueError(
                f"finding_index {finding_index} out of range "
                f"[0, {len(findings)})"
            )
        return finding_index
    for i, f in enumerate(findings):
        if f.get("finding_requirement") == finding_requirement_match:
            return i
    raise ValueError(
        "no finding matched finding_requirement_match in this task block"
    )
