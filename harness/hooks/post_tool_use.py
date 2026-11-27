"""PostToolUse audit for as-agent-loop (plan §5.3).

Appends one JSONL allow line for side-effect tools (shell / write / edit /
delete); read-only tools are skipped for noise reduction. Never blocks.
Deny decisions never reach this event — the PreToolUse hook records them
itself — so a "deny" here would be a protocol bug.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from lib import hookio, rules  # noqa: E402

AUDIT_TOOLS = rules.SHELL_TOOLS | rules.WRITE_TOOLS | {"delete_file", "delete_files"}


def _arg_digest(names, tool_input):
    if names & rules.SHELL_TOOLS:
        return hookio.first(tool_input, "command", "cmd", "commandLine") or ""
    if names & rules.WRITE_TOOLS:
        # WHY: file content is never logged (plan §5.0 去敏) — path only.
        p = hookio.first(tool_input, "file_path", "filePath", "path", "target_file")
        if p:
            return p
        # WHY(M7): delete tools carry a list of paths.
        val = tool_input.get("file_paths")
        if isinstance(val, list):
            return " ".join(str(v) for v in val)
        return ""
    val = tool_input.get("file_paths")
    if isinstance(val, list):
        return " ".join(str(v) for v in val)
    return ""


def _tool_error(payload):
    response = payload.get("tool_response")
    if not isinstance(response, dict):
        return False
    if response.get("error"):
        return True
    return response.get("status") in ("failed", "error")


def main(args):
    payload = hookio.read_event()
    if "_parse_error" in payload:
        sys.stderr.write("as-agent-loop hook: unreadable stdin payload (fail-open): %s\n" % payload["_parse_error"])
        return 0
    names = {n.lower() for n in hookio.tool_name_candidates(payload)}
    if not (names & AUDIT_TOOLS):
        return 0  # read-only tools (Read/Glob/Grep/TodoWrite/...) are skipped
    root = hookio.find_repo_root()
    hookio.maybe_rotate(root)
    cwd = hookio.first(payload, "cwd") or root
    session = hookio.first(payload, "session_id", "sessionId") or ""
    tool = hookio.tool_label(payload)
    tool_input = payload.get("tool_input") or payload.get("toolInput") or {}
    if isinstance(tool_input, str):
        # WHY(M6b): string-delivered tool_input must not degrade the digest
        # to empty silently (same parse-tolerance as pre_tool_use).
        try:
            tool_input = json.loads(tool_input)
        except Exception:
            tool_input = {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    hookio.audit(
        root, args.ide, "PostToolUse", session, tool,
        _arg_digest(names, tool_input), "allow", "", cwd,
        extra={"tool_error": _tool_error(payload)},
    )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PostToolUse audit for as-agent-loop")
    parser.add_argument("--ide", choices=["trae", "qoder"], default="trae")
    try:
        # WHY(M2): usage errors must never exit 2 (deny-all); fail open.
        ns = parser.parse_known_args()[0]
    except SystemExit:
        sys.exit(0)
    sys.exit(main(ns))
