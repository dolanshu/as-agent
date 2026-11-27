"""Shared I/O helpers for as-agent-loop IDE hooks (Trae / Qoder).

WHY: hooks must be stdlib-only, fast (<=100 ms target), and fail-open — any
crash in these helpers must never block the tool call (plan §5.0). Callers
wrap risky paths in try/except and exit 0 on unexpected errors.
"""

import datetime
import fcntl
import json
import os
import re
import sys
import time

AUDIT_PREFIX = "audit-"
AUDIT_MAX_BYTES = 50 * 1024 * 1024
AUDIT_MAX_AGE_DAYS = 30
# WHY(M4, review 2026-11-27): raw-*.json are P0 forensic payloads carrying
# FULL tool inputs and session text — they must rotate too, with a shorter
# retention than audit lines (they are never read after same-day debugging).
RAW_PREFIX = "raw-"
RAW_MAX_AGE_DAYS = 7
AUDIT_FIELDS = ("ts", "ide", "event", "session", "tool", "arg_digest", "decision", "rule", "cwd")
# WHY(M3, review 2026-11-27): the old regex required "=" or ":" right after the
# key, so the three most common credential shapes leaked: `Authorization:
# Bearer <tok>` (only "Bearer" was eaten), space-separated `--token <tok>`,
# and URL userinfo. The optional separator + optional bearer prefix covers the
# first two; USERINFO_RE covers the third. Over-redaction of prose (e.g.
# "secret recipe") is an accepted cost — digests are human hints only.
REDACT_RE = re.compile(
    r"(?i)(token|password|passwd|secret|authorization|cookie|api[_-]?key|private[_-]?key)"
    r"['\"]?\s*[=:]?\s*(?:bearer\s+)?[^\s'\"]+"
)
USERINFO_RE = re.compile(r"(://[^/\s:@]+:)[^@\s]+@")


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_event():
    """Parse hook stdin JSON. Tolerant: never raises; on failure returns a
    dict carrying _parse_error so callers can fail open silently."""
    try:
        raw = sys.stdin.read()
    except Exception as exc:  # stdin closed / binary garbage
        return {"_parse_error": str(exc)}
    try:
        data = json.loads(raw)
    except Exception as exc:
        return {"_parse_error": str(exc)}
    if not isinstance(data, dict):
        return {"_parse_error": "stdin JSON is not an object"}
    return data


def first(payload, *keys):
    """Candidate-key tolerant field read (plan §5.0: field names may drift
    across IDE versions; missing fields must never crash the hook)."""
    for key in keys:
        val = payload.get(key)
        if val:
            return val
    return None


def tool_name_candidates(payload):
    names = set()
    for key in ("tool_name", "toolName", "tool", "llm_tool_name"):
        val = payload.get(key)
        if isinstance(val, str) and val:
            names.add(val)
    return names


def tool_label(payload):
    """Human-facing tool name for audit lines: standardized name first."""
    return first(payload, "tool_name", "toolName", "tool") or payload.get("llm_tool_name") or ""


def find_repo_root():
    """Strict repo-root resolution from this file's location (plan §5.0):
    walk up until a directory contains both harness/ and pyproject.toml.
    Never trusts cwd, never reads env — rule enforcement must not depend on
    the hook process environment. Fallback: this file's parent chain head."""
    cur = os.path.dirname(os.path.realpath(__file__))
    for _ in range(10):
        if os.path.isdir(os.path.join(cur, "harness")) and os.path.isfile(os.path.join(cur, "pyproject.toml")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.dirname(os.path.realpath(__file__))


def hook_repo_root():
    """Root used only by non-enforcement hooks (stop.py reminders).
    AS_HOOK_REPO_ROOT is a selftest seam (plan §7.1 sandbox); production never
    sets it, and rules.py never consults it — weakening rules via env is not
    possible by design."""
    env = os.environ.get("AS_HOOK_REPO_ROOT")
    if env:
        return env
    return find_repo_root()


def log_dir(root=None):
    env = os.environ.get("AS_HOOK_LOG_DIR")
    if env:
        return env
    base = root if root else find_repo_root()
    return os.path.join(base, "harness", "hooks", "logs")


def redact(text):
    if not isinstance(text, str):
        text = str(text)
    # WHY(M3): userinfo first — otherwise REDACT_RE's case-insensitive key
    # match (e.g. "secret" inside the password) eats part of the URL tail and
    # leaves the actual password standing before the marker.
    out = USERINFO_RE.sub(r"\1<redacted>@", text)
    return REDACT_RE.sub(r"\1=<redacted>", out)


def digest(text, limit=200):
    if text is None:
        return ""
    out = redact(text)
    if len(out) > limit:
        out = out[:limit]
    return out


def audit(root, ide, event, session, tool, arg_digest, decision, rule="", cwd="", extra=None):
    """Append one JSONL decision line under an exclusive flock (plan §5.0:
    single-line append so concurrent hooks never interleave). Fail-open: a
    lost audit line is acceptable, a blocked tool call is not."""
    try:
        target = log_dir(root)
        os.makedirs(target, exist_ok=True)
        line = {
            "ts": now_iso(),
            "ide": ide or "",
            "event": event,
            "session": session or "",
            "tool": tool or "",
            "arg_digest": digest(arg_digest),
            "decision": decision,
            "rule": rule,
            "cwd": cwd or "",
        }
        if extra:
            line.update(extra)
        name = AUDIT_PREFIX + datetime.datetime.now().strftime("%Y-%m-%d") + ".jsonl"
        with open(os.path.join(target, name), "a", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
                fh.flush()
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
    except Exception as exc:
        try:
            sys.stderr.write("as-agent-loop hook: audit write failed (continuing): %s\n" % exc)
        except Exception:
            pass


def emit_deny(rule, message):
    """Deny with dual expression (plan §5.0): exit 2 is the primary machine
    channel; the stdout JSON is a best-effort readable supplement. The schema
    is identical for Trae and Qoder, so --ide does not change the payload."""
    sys.stderr.write("BLOCKED by as-agent-loop hook %s: %s\n" % (rule, message))
    try:
        out = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": message,
            }
        }
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except Exception:
        pass
    sys.exit(2)


def rotate_logs(root=None):
    """Plan §5.3 + review M4: delete audit-*.jsonl older than 30 days and
    raw-*.json older than 7 days (raw payloads carry full tool inputs and
    session text — they are same-day debugging material, not archives);
    cap the combined size at 50 MB deleting oldest first."""
    try:
        target = log_dir(root)
        if not os.path.isdir(target):
            return
        audit_cutoff = time.time() - AUDIT_MAX_AGE_DAYS * 86400
        raw_cutoff = time.time() - RAW_MAX_AGE_DAYS * 86400
        for name in os.listdir(target):
            path = os.path.join(target, name)
            is_audit = name.startswith(AUDIT_PREFIX) and name.endswith(".jsonl")
            is_raw = name.startswith(RAW_PREFIX) and name.endswith(".json")
            if not (is_audit or is_raw):
                continue
            try:
                cutoff = audit_cutoff if is_audit else raw_cutoff
                if os.path.getmtime(path) < cutoff:
                    os.unlink(path)
            except OSError:
                pass
        sized = []
        total = 0
        for name in os.listdir(target):
            if not ((name.startswith(AUDIT_PREFIX) and name.endswith(".jsonl"))
                    or (name.startswith(RAW_PREFIX) and name.endswith(".json"))):
                continue
            path = os.path.join(target, name)
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            sized.append((os.path.getmtime(path), path, size))
            total += size
        if total > AUDIT_MAX_BYTES:
            for _mtime, path, size in sorted(sized):
                if total <= AUDIT_MAX_BYTES:
                    break
                try:
                    os.unlink(path)
                    total -= size
                except OSError:
                    pass
    except Exception:
        pass  # WHY: housekeeping is best-effort; it must never block a session.


def maybe_rotate(root=None):
    """WHY(M5, review 2026-11-27): Trae 3.4.25 never fired SessionStart in
    production (0 audit lines all day), so rotation must not depend on it.
    Cheap daily-first trigger: when today's audit file does not exist yet,
    run the rotation once (idempotent; races just duplicate the sweep)."""
    try:
        target = log_dir(root)
        name = AUDIT_PREFIX + datetime.datetime.now().strftime("%Y-%m-%d") + ".jsonl"
        if os.path.exists(os.path.join(target, name)):
            return
        rotate_logs(root)
    except Exception:
        pass
