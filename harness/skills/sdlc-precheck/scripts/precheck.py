#!/usr/bin/env python3
"""precheck.py — read-only sdlc-precheck for the as-agent-loop harness.

WHY: before any loop starts we must know the ground is safe — branch /
base tag, uv workspace sync state, execution/<feature> cleanliness or
explicit resume state, gate runnability, and feature registration.
This script ONLY reads (git read commands, `uv sync --check`,
`make -n gate` dry-run, file reads); it never writes, syncs, or runs
the gate itself.

Invocation (from the repo root):
    uv run --with pyyaml python harness/skills/sdlc-precheck/scripts/precheck.py \
        --feature-id FEAT-NNN [--req REQ-XX] [--base-tag TAG] [--json]

Checks (each PASS / WARN / FAIL):
  1. branch            current git branch (detached HEAD = WARN)
  2. base_tag          base tag exists and is an ancestor of HEAD
  3. workspace         every declared uv workspace member has a
                       pyproject.toml; `uv sync --check` clean
  4. execution_state   execution/<feature-id>/ absent (clean start) or
                       present with machine-written summary.yaml
                       (resume state surfaced with totals); present
                       without summary = WARN (state unclear)
  5. gate_runnable     `make -n gate` dry-run resolves (NOT executed)
  6. feature_registered  feature-id appears in
                       docs/requirements/features.md, or an explicit
                       --req REQ-* reference is registered there

Exit codes: 0 = READY (warnings allowed), 1 = BLOCKED (any FAIL),
2 = usage error. Structured report on stdout (text or --json).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

DEFAULT_BASE_TAG = "base-r2612-e254292"
FEATURES_FILE = os.path.join("docs", "requirements", "features.md")


def run(cmd: list[str]) -> tuple[int, str]:
    """Run a read-only command, return (exit_code, combined output)."""
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


class Report:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, check: str, status: str, detail: str) -> None:
        self.rows.append({"check": check, "status": status, "detail": detail})

    @property
    def verdict(self) -> str:
        statuses = {r["status"] for r in self.rows}
        if "FAIL" in statuses:
            return "BLOCKED"
        if "WARN" in statuses:
            return "READY-WITH-WARNINGS"
        return "READY"


def check_branch(rep: Report) -> None:
    rc, out = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    if rc != 0:
        rep.add("branch", "FAIL", f"not a git repository? {out}")
    elif out == "HEAD":
        rep.add("branch", "WARN", "detached HEAD — confirm the intended branch with the maintainer")
    else:
        rep.add("branch", "PASS", out)


def check_base_tag(rep: Report, tag: str) -> None:
    rc, _ = run(["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"])
    if rc != 0:
        rep.add("base_tag", "FAIL", f"tag {tag!r} does not exist")
        return
    rc, _ = run(["git", "merge-base", "--is-ancestor", tag, "HEAD"])
    if rc == 0:
        rep.add("base_tag", "PASS", f"{tag} exists and is an ancestor of HEAD")
    else:
        rep.add("base_tag", "WARN", f"{tag} exists but is NOT an ancestor of HEAD — history diverged from the baseline")


def check_workspace(rep: Report) -> None:
    try:
        text = open("pyproject.toml", encoding="utf-8").read()
    except OSError as exc:
        rep.add("workspace", "FAIL", f"cannot read root pyproject.toml: {exc}")
        return
    # Python 3.10 has no tomllib; the members array is a simple quoted
    # string list under [tool.uv.workspace] — regex is sufficient and
    # guarded by tests/test_workspace_layout.py upstream.
    m = re.search(r"\[tool\.uv\.workspace\][^\[]*?members\s*=\s*\[(.*?)\]", text, re.S)
    if not m:
        rep.add("workspace", "FAIL", "no [tool.uv.workspace] members found in root pyproject.toml")
        return
    members = re.findall(r'"([^"]+)"', m.group(1))
    missing = [w for w in members if not os.path.isfile(os.path.join(w, "pyproject.toml"))]
    if missing:
        rep.add("workspace", "FAIL", f"{len(members)} members declared; missing pyproject.toml: {missing}")
        return
    rc, out = run(["uv", "sync", "--check"])
    if rc == 0:
        rep.add("workspace", "PASS", f"{len(members)} members present; uv sync --check clean")
    else:
        rep.add("workspace", "FAIL", f"{len(members)} members present but uv sync --check failed: {out.splitlines()[-1] if out else rc}")


def check_execution_state(rep: Report, feature_id: str) -> None:
    import yaml  # provided via uv run --with pyyaml

    root = os.path.join("execution", feature_id)
    if not os.path.isdir(root):
        rep.add("execution_state", "PASS", f"{root}/ absent — clean start")
        return
    summaries = []
    for loop in ("dev_plan", "test_plan"):
        path = os.path.join(root, loop, "summary.yaml")
        if os.path.isfile(path):
            try:
                data = yaml.safe_load(open(path, encoding="utf-8")) or {}
                summaries.append(f"{loop}: total={data.get('total', '?')} status={data.get('status', {})}")
            except Exception as exc:
                summaries.append(f"{loop}: summary.yaml unreadable ({exc})")
    if summaries:
        rep.add("execution_state", "WARN", "RESUME state — existing artifacts: " + "; ".join(summaries) + ". Confirm continuation with the user before the loop starts.")
    else:
        rep.add("execution_state", "WARN", f"{root}/ exists but no machine-written summary.yaml found — state unclear; inspect before continuing")


def check_gate_runnable(rep: Report) -> None:
    rc, out = run(["make", "-n", "gate"])
    if rc == 0:
        rep.add("gate_runnable", "PASS", "make -n gate dry-run resolves (gate NOT executed by precheck)")
    else:
        rep.add("gate_runnable", "FAIL", f"make -n gate failed: {out.splitlines()[-1] if out else rc}")


def check_feature_registered(rep: Report, feature_id: str, req: str | None) -> None:
    try:
        text = open(FEATURES_FILE, encoding="utf-8").read()
    except OSError as exc:
        rep.add("feature_registered", "FAIL", f"cannot read {FEATURES_FILE}: {exc}")
        return
    if re.search(rf"\b{re.escape(feature_id)}\b", text):
        rep.add("feature_registered", "PASS", f"{feature_id} found in {FEATURES_FILE}")
    elif req and re.search(rf"\b{re.escape(req)}\b", text):
        rep.add("feature_registered", "PASS", f"{feature_id} not listed, but explicit REQ reference {req} is registered in {FEATURES_FILE}")
    else:
        hint = f" (nor is --req {req})" if req else ""
        rep.add("feature_registered", "FAIL", f"{feature_id}{hint} not registered in {FEATURES_FILE} — register the FEAT entry or pass an explicit --req reference")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--feature-id", required=True, metavar="FEAT-NNN")
    ap.add_argument("--req", default=None, metavar="REQ-XX", help="explicit REQ-* reference when the FEAT id is not yet registered")
    ap.add_argument("--base-tag", default=DEFAULT_BASE_TAG)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile("pyproject.toml") or not os.path.isdir("harness"):
        print("error: run from the repo root (pyproject.toml + harness/ expected)", file=sys.stderr)
        return 2

    rep = Report()
    check_branch(rep)
    check_base_tag(rep, args.base_tag)
    check_workspace(rep)
    check_execution_state(rep, args.feature_id)
    check_gate_runnable(rep)
    check_feature_registered(rep, args.feature_id, args.req)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if args.json:
        print(json.dumps({"feature_id": args.feature_id, "timestamp": now,
                          "verdict": rep.verdict, "checks": rep.rows}, ensure_ascii=False, indent=2))
    else:
        print(f"# sdlc-precheck report — {args.feature_id} @ {now}")
        for r in rep.rows:
            print(f"[{r['status']}] {r['check']}: {r['detail']}")
        print(f"verdict: {rep.verdict}")
    return 1 if rep.verdict == "BLOCKED" else 0


if __name__ == "__main__":
    sys.exit(main())