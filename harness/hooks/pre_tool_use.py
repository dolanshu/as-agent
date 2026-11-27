"""PreToolUse guard for as-agent-loop (plan §5.1 / §5.2).

Dispatches on tool-name candidates: shell-like tools go through
check_bash, write-like tools through check_write. Everything else exits 0
(matcher is a coarse ".*" at the config layer; the exact judgment lives
here so tool-name drift cannot silently disable the rules).
Fail-open on any error (plan §5.0); invalid JSON exits 0 with no audit
line (nothing in the payload can be trusted).

2026-11-27 review batch: M2 (argparse usage errors must never exit 2 —
exit 2 means deny-all in both IDEs), M6b (string-delivered tool_input is
JSON-parsed, not silently dropped), M5 (a matched tool whose arguments
cannot be extracted writes an "unparsed" audit line — "hook ran but
could not read the payload" must be distinguishable from "hook never
ran"), and M4/M5 housekeeping via hookio.maybe_rotate.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from lib import hookio, rules  # noqa: E402


def _extract_paths(tool_input):
    p = hookio.first(tool_input, "file_path", "filePath", "path", "target_file")
    if p:
        return [p]
    # WHY(M7): DeleteFile-style payloads carry a list.
    fp = tool_input.get("file_paths")
    if isinstance(fp, list):
        return [str(x) for x in fp]
    return []


def main(args):
    payload = hookio.read_event()
    if "_parse_error" in payload:
        sys.stderr.write("as-agent-loop hook: unreadable stdin payload (fail-open): %s\n" % payload["_parse_error"])
        return 0
    root = hookio.find_repo_root()
    hookio.maybe_rotate(root)
    names = {n.lower() for n in hookio.tool_name_candidates(payload)}
    cwd = hookio.first(payload, "cwd") or root
    session = hookio.first(payload, "session_id", "sessionId") or ""
    tool = hookio.tool_label(payload)
    tool_input = payload.get("tool_input") or payload.get("toolInput") or {}
    if isinstance(tool_input, str):
        # WHY(M6b): some IDEs deliver tool_input as a JSON string; dropping it
        # silently would disable every rule for that call without a trace.
        try:
            tool_input = json.loads(tool_input)
        except Exception:
            hookio.audit(root, args.ide, "PreToolUse", session, tool, tool_input, "unparsed", "", cwd)
            return 0
    if not isinstance(tool_input, dict):
        tool_input = {}
    if names & rules.SHELL_TOOLS:
        command = hookio.first(tool_input, "command", "cmd", "commandLine")
        if not command:
            hookio.audit(root, args.ide, "PreToolUse", session, tool, "", "unparsed", "", cwd)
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
        paths = _extract_paths(tool_input)
        if not paths:
            hookio.audit(root, args.ide, "PreToolUse", session, tool, "", "unparsed", "", cwd)
            return 0
        for path in paths:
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
    try:
        # WHY(M2): unknown args are ignored and usage errors must never
        # surface as exit 2 — in both IDEs exit 2 blocks the tool call, so
        # one config typo would deny every tool invocation (deny-all), the
        # exact opposite of the fail-open contract.
        ns = parser.parse_known_args()[0]
    except SystemExit:
        sys.exit(0)
    sys.exit(main(ns))
