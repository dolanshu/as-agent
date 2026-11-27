"""Stop hook for as-agent-loop (plan §5.5).

Non-blocking end-of-turn reminders only: uncommitted changes, dev_plan
without a round snapshot, and the constant block-B pointer. Always exit 0
(loop_limit: 3 in the config is a backstop, not the mechanism).
stop_hook_active=true returns silently — required to avoid infinite
Stop-hook recursion. Fail-open everywhere.
"""

import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from lib import hookio  # noqa: E402

BLOCK_B_LINE = "[stop-reminder] status words / VERSION / acceptance matrix write-back stay with the maintainer (block B)"


def _dev_plan_gaps(root):
    gaps = []
    exec_root = os.path.join(root, "execution")
    if not os.path.isdir(exec_root):
        return gaps
    try:
        fids = sorted(os.listdir(exec_root))
    except OSError:
        # WHY(S4): a concurrent removal of the tree must not turn the
        # "always exit 0" Stop hook into a non-zero process exit.
        return gaps
    for fid in fids:
        fdir = os.path.join(exec_root, fid)
        if not os.path.isdir(fdir):
            continue
        if not os.path.isdir(os.path.join(fdir, "dev_plan")):
            continue
        try:
            subdirs = [d for d in os.listdir(fdir) if os.path.isdir(os.path.join(fdir, d))]
        except OSError:
            continue
        if not any(d.startswith("round") for d in subdirs):
            gaps.append(fid)
    return gaps


def main(args):
    payload = hookio.read_event()
    if "_parse_error" in payload:
        return 0  # silent: a Stop hook must never become a turn event itself
    if payload.get("stop_hook_active") in (True, "true", 1, "1"):
        return 0
    root = hookio.hook_repo_root()
    try:
        # WHY toplevel check: `git -C <dir>` discovers a PARENT repo, so a
        # non-git dir inside a repo would silently be treated as tracked —
        # only proceed when root itself is a repo toplevel.
        verify = subprocess.run(
            ["git", "-C", root, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=3,
        )
    except Exception:
        # non-git dir / git missing / 3s timeout: silent fail-open (plan §5.5)
        return 0
    if verify.returncode != 0 or os.path.normpath((verify.stdout or "").strip()) != os.path.normpath(root):
        return 0
    try:
        result = subprocess.run(
            ["git", "-C", root, "status", "--porcelain"],
            capture_output=True, text=True, timeout=3,
        )
    except Exception:
        return 0
    if result.returncode != 0:
        return 0
    dirty = [ln for ln in (result.stdout or "").splitlines() if ln.strip()]
    if dirty:
        sys.stderr.write("[stop-reminder] working tree has uncommitted changes (%d files) — commit or report before handing back\n" % len(dirty))
    for fid in _dev_plan_gaps(root):
        sys.stderr.write("[stop-reminder] dev_plan present but no new round snapshot — archive_round not run yet? (feature: %s)\n" % fid)
    sys.stderr.write(BLOCK_B_LINE + "\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Non-blocking Stop reminders for as-agent-loop")
    parser.add_argument("--ide", choices=["trae", "qoder"], default="trae")
    try:
        # WHY(M2): usage errors must never exit 2; fail open.
        ns = parser.parse_known_args()[0]
    except SystemExit:
        sys.exit(0)
    try:
        # WHY(S4): the module promises "always exit 0" — an unexpected
        # exception (e.g. concurrent tree removal) must not leak exit 1.
        rc = main(ns)
    except Exception:
        rc = 0
    sys.exit(rc)
