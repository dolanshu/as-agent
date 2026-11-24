"""Shared status / done invariant logic.

Both dev-plan tasks and dev-self-review findings carry a `status` field
({pending, done, blocked, disagreed}) and a `done` boolean. The
invariant:

  status == 'done'                                iff  done is True
  status in {'pending','blocked','disagreed'}     iff  done is False

`done` is reserved for "the requested work was completed and
verified". `pending` means "not yet attempted", `blocked` means
"attempted but cannot be completed without external help", and
`disagreed` means "the reviewer's finding was rejected on the
evidence and closed without a fix" — so neither of these three
flips `done` to True.

`check_plan_quality.py status` and `check_review_quality.py status`
normalise files to satisfy the invariant by treating `status` as the
authoritative field and rewriting `done` from it.
"""

from __future__ import annotations

VALID_STATUSES = ("pending", "done", "blocked", "disagreed")


def derived_done(status: str) -> bool:
    """Return the canonical `done` value for a given `status`."""
    if status not in VALID_STATUSES:
        raise ValueError(
            f"invalid status: {status!r}; expected one of {VALID_STATUSES}"
        )
    return status == "done"


def status_done_consistent(node) -> bool:
    """True if node['status'] and node['done'] satisfy the invariant."""
    status = node.get("status")
    done = node.get("done")
    if status not in VALID_STATUSES:
        return False
    if not isinstance(done, bool):
        return False
    return done == derived_done(status)


def normalise_status_done(node) -> bool:
    """Rewrite node['done'] from node['status']. Return True if a change was made.

    Raises ValueError if `status` is missing or not in VALID_STATUSES.
    """
    status = node.get("status")
    expected = derived_done(status)  # raises if status invalid
    if node.get("done") != expected:
        node["done"] = expected
        return True
    return False
