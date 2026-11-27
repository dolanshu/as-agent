"""SessionStart hook for as-agent-loop (plan §5.4).

Records one session-meta audit line (with the unpinned-model notice that
backs retro's “model not comparable” note) and runs the audit-log rotation —
Trae has no SessionEnd event, so cleanup can only live at session start.
Never blocks; writes no artifact.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from lib import hookio  # noqa: E402

NOTICE = "本仓不做 model pinning，round_meta 记 ide_model: unpinned"


def main(args):
    payload = hookio.read_event()
    if "_parse_error" in payload:
        sys.stderr.write("as-agent-loop hook: unreadable stdin payload (fail-open): %s\n" % payload["_parse_error"])
        return 0
    root = hookio.find_repo_root()
    # stdin first, Qoder env vars as fallback only (priority per plan §5.4).
    session = hookio.first(payload, "session_id", "sessionId") or os.environ.get("QODER_SESSION_ID") or ""
    cwd = hookio.first(payload, "cwd") or os.environ.get("QODER_CWD") or root
    try:
        hookio.rotate_logs(root)
    except Exception as exc:
        sys.stderr.write("as-agent-loop hook: log rotation failed (continuing): %s\n" % exc)
    hookio.audit(
        root, args.ide, "SessionStart", session, "", "", "allow", "", cwd,
        extra={"unpinned_notice": True},
    )
    if os.environ.get("AS_HOOK_SESSION_NOTICE") == "1":
        # opt-in context injection (default off to avoid per-session spam)
        try:
            sys.stdout.write(json.dumps(
                {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": NOTICE}},
                ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SessionStart meta + log rotation for as-agent-loop")
    parser.add_argument("--ide", choices=["trae", "qoder"], default="trae")
    try:
        # WHY(M2): usage errors must never exit 2 (deny-all); fail open.
        ns = parser.parse_known_args()[0]
    except SystemExit:
        sys.exit(0)
    sys.exit(main(ns))
