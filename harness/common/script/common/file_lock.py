"""file_lock.py — single-host advisory file lock for the YAML mutators.

Three CLI tools mutate the dev-plan / test-plan / self-review YAML
artefacts:
  - cli/append_task.py
  - cli/update_status.py
  - cli/update_requirement.py

When two parent agents (or two subagent runs in the same session)
hit the same artefact at the same time, the YAML is loaded twice
into separate processes and one writer's edits overwrite the
other's. To prevent that we wrap every load → mutate → save
sequence in an exclusive `flock(2)` on a sidecar lockfile next to
the artefact.

API
---
- `locked_yaml_edit(path, *, mutate, timeout=30.0)`
    Acquires an exclusive lock on `<path>.lock`, then calls
    `mutate(data)` exactly once with the YAML tree loaded from
    `path` (already through `common.yaml_io.load`). On normal
    return the tree is persisted back to `path` via
    `common.yaml_io.save` BEFORE the lock is released — so any
    subsequent reader either sees the pre-write or the post-write
    state, never an interleaved one. The function returns whatever
    `mutate(...)` returned (which can be any shape, including a
    tuple — there is NO `(result, save_flag)` overload).
    To abort the save (e.g. on validation failure), `mutate(...)`
    should `raise`; the exception propagates and the file is left
    untouched.

- `acquire_lock(path, *, timeout=30.0)`
    Lower-level helper: returns a context manager that yields the
    open lockfile descriptor, with a flock(LOCK_EX) held until
    the `with` block exits. Use this when the call site needs to
    do a non-trivial sequence (e.g. read-without-mutate-then-modify
    spanning two YAML files).

Lockfile naming
---------------
`<artefact-path>.lock` lives next to the artefact. The lockfile is
created (mode 0o600) on first acquire and never removed — the
empty file is cheap to leave on disk and removing it would create
a TOCTOU race during contention. Lockfile contents are unused;
only the inode's BSD-flock state matters.

Backoff
-------
`flock(LOCK_EX | LOCK_NB)` is retried with 50 ms exponential
backoff (capped at 500 ms) until either the lock is acquired or
`timeout` seconds elapse. On timeout the function raises
`LockTimeoutError` so the calling CLI can surface a clean error
to the LLM caller (and the parent orchestrator can retry).

Concurrency model
-----------------
- read-only readers (find_task.py, check_*.py) do NOT take this
  lock. Their reads are atomic at the kernel level for the size
  of these YAML artefacts; even an interleaved read sees a
  consistent pre- or post-write copy because writers always do
  `open(path, "w")` (truncate + write) inside the lock, which
  publishes the new bytes atomically on POSIX.
- writers (append_task.py / update_status.py /
  update_requirement.py) MUST take this lock. The write itself is
  done via `common.yaml_io.save`, which truncates and rewrites the
  file; combined with the flock that guards the read+modify+write
  sequence, this is sufficient for single-host AI agents.
- distributed concurrency (multiple hosts hitting an NFS share)
  is OUT OF SCOPE — `flock` is single-host only. The current
  workflow has all agents on the same host.
"""

from __future__ import annotations

import errno
import fcntl
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

from .yaml_io import load, save


class LockTimeoutError(RuntimeError):
    """Raised when an exclusive flock cannot be acquired within `timeout`."""


_BACKOFF_INITIAL_S = 0.050
_BACKOFF_CAP_S = 0.500


def _lockfile_path(target: str) -> str:
    return f"{target}.lock"


@contextmanager
def acquire_lock(path: str, *, timeout: float = 30.0) -> Iterator[int]:
    """Hold an exclusive flock on `<path>.lock` for the duration of the with-block.

    The lockfile is created on demand with mode 0o600. The yielded
    file descriptor is for the lockfile, NOT the artefact — callers
    should not write to it.
    """
    lockpath = _lockfile_path(path)
    Path(os.path.dirname(lockpath) or ".").mkdir(parents=True, exist_ok=True)
    fd = os.open(lockpath, os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + max(0.0, timeout)
    backoff = _BACKOFF_INITIAL_S
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EWOULDBLOCK, errno.EAGAIN):
                    raise
                if time.monotonic() >= deadline:
                    raise LockTimeoutError(
                        f"could not acquire exclusive lock on {lockpath} "
                        f"within {timeout:.1f}s"
                    )
                time.sleep(backoff)
                backoff = min(_BACKOFF_CAP_S, backoff * 2)
        try:
            yield fd
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        os.close(fd)


def locked_yaml_edit(
    path: str,
    *,
    mutate: Callable[[object], object],
    timeout: float = 30.0,
):
    """Load `path`, run `mutate(data)`, save back, all under flock.

    `mutate(data)` may return any value (including a tuple, e.g.
    `(idx, line)`); the return value is passed through unchanged.
    There is intentionally NO `(result, save_flag)` overload — that
    convention silently mis-interprets ordinary tuple returns and
    the YAGNI "don't save" branch is better expressed by raising
    from inside `mutate`.

    The mutation runs exactly once. If `mutate` raises, the file
    is NOT saved (the prior contents are preserved) and the
    exception propagates. The lock is held across load + mutate +
    save so other writers see no interleaving.
    """
    with acquire_lock(path, timeout=timeout):
        data = load(path)
        result = mutate(data)
        save(path, data)
        return result
