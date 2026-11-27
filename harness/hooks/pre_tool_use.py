"""PreToolUse guard for as-agent-loop (plan §5.1 / §5.2).

Dispatches on tool-name candidates: shell-like tools go through
check_bash, write-like tools through check_write. Everything else exits 0
(matcher is a coarse ".*" at the config layer; the exact judgment lives
here so tool-name drift cannot silently disable the rules).
Fail-open on any error (plan §5.0); invalid JSON exits 0 with no audit
line (nothing in the payload can be trusted).
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from lib import hookio, rules  # noqa: E402


def main(args):
    payload = hookio.read_event()
    if "_parse_error" in payload:
        sys.stderr.write("as-agent-loop hook: unreadable stdin payload (fail-open): %s\n" % payload["_parse_error"])
        return 0
    names = {n.lower() for n in hookio.tool_name_candidates(payload)}
    root = hookio.find_repo_root()
    cwd = hookio.first(payload, "cwd") or root
    tool_input = payload.get("tool_input") or payload.get("toolInput") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    session = hookio.first(payload, "session_id", "sessionId") or ""
    tool = hookio.tool_label(payload)
    if names & rules.SHELL_TOOLS:
        command = hookio.first(tool_input, "command", "cmd", "commandLine")
        if not command:
            return 0
        try:
            rule, message = rules.check_bash(command, repo_root=root, cwd=cwd)
        except Exception as exc:  # fail-open: enforcement never blocks on its own bug
            hookio.audit(root, args.ide, "PreToolUse", session, tool, command, "error", "", cwd)
            sys.stderr.write("as-agent-loop hook: internal error (fail-open): %s\n" % exc)
            return 0
        if rule:
            hookio.audit(root, args.ide, "PreToolUse", session, tool, command, "deny", rule, cwd)
            hookio.emit_deny(rule, message)
        return 0
    if names & rules.WRITE_TOOLS:
        path = hookio.first(tool_input, "file_path", "filePath", "path", "target_file")
        if not path:
            return 0
        try:
            rule, message = rules.check_write(path, cwd=cwd, repo_root=root)
        except Exception as exc:
            hookio.audit(root, args.ide, "PreToolUse", session, tool, path, "error", "", cwd)
            sys.stderr.write("as-agent-loop hook: internal error (fail-open): %s\n" % exc)
            return 0
        if rule:
            hookio.audit(root, args.ide, "PreToolUse", session, tool, path, "deny", rule, cwd)
            hookio.emit_deny(rule, message)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PreToolUse guard for as-agent-loop (bash/write rules)")
    parser.add_argument("--ide", choices=["trae", "qoder"], default="trae")
    ns = parser.parse_args()
    sys.exit(main(ns))
