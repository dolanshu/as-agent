#!/usr/bin/env python3
"""hard_rule_dryrun.py — dry-run verification of the dev-loop HARD-RULE gates.

WHY: the Step 3 / Step 5 decision matrices are the loop's only convergence
guarantee (critical/major can never be approved past). Before any real loop
run relies on them, this script proves — against the REAL artifact CLIs and
the REAL step documents — that:

  1. a mini plan/self-review tree can be built through the CLI-only write
     channel (append_task / update_status), including the critical flip
     done -> blocked;
  2. the machine-readable line `max_finding_severity = ...` is greppable
     with the anchored pattern `^max_finding_severity = ` exactly as the
     step files prescribe (rg when available, grep -E as the equivalent
     fallback — same anchored semantics), and the value agrees with the
     severity prefixes actually filed on disk (schema rubric);
  3. the orchestrator decision table encoded here matches the step-3 /
     step-5 markdown matrices row by row (critical/major mandatory loop,
     minor discretion, none convergence, recommendation-driven Step 3
     round, re-assignment guard).

Runs in a throwaway sandbox under <repo>/tmp/ (cleaned on exit, even on
failure); the real execution/ tree is never touched. Re-run any time:

    uv run --with pyyaml python harness/skills/dev-loop/scripts/hard_rule_dryrun.py

Exit 0 = all checks passed; 1 = at least one failure (details printed).
Verification record: harness/skills/dev-loop/dryrun-verification.md.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent  # harness/skills/dev-loop/scripts
SKILL = HERE.parent  # harness/skills/dev-loop
ROOT = HERE.parents[3]  # repo root
CLI = ROOT / "harness" / "common" / "script" / "cli"
SANDBOX = ROOT / "tmp" / f"hard-rule-dryrun.{os.getpid()}"
FEATURE = "FEAT-999"  # dry-run only; lives and dies inside the sandbox
CATEGORY = "dryrun-core"
TODAY = "2026-11-24"

SEV_ORDER = {"none": 0, "minor": 1, "major": 2, "critical": 3}
SEV_PREFIX = re.compile(r"^\[severity: (critical|major|minor)\] — ")

PASS = 0
FAIL = 0


def ok(label: str) -> None:
    global PASS
    PASS += 1
    print(f"PASS: {label}")


def bad(label: str, detail: str = "") -> None:
    global FAIL
    FAIL += 1
    print(f"FAIL: {label}" + (f" — {detail}" if detail else ""))


def check(label: str, cond: bool, detail: str = "") -> None:
    ok(label) if cond else bad(label, detail)


def eq(label: str, got: object, want: object) -> None:
    check(label, got == want, f"got {got!r}, want {want!r}")


def run_cli(script: str, *args: str) -> str:
    """Run a real artifact CLI inside the sandbox; abort the dry-run on error."""
    proc = subprocess.run(
        [sys.executable, str(CLI / f"{script}.py"), *args],
        cwd=SANDBOX,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print(proc.stdout + proc.stderr)
        raise SystemExit(f"ABORT: {script}.py exited {proc.returncode}")
    return proc.stdout


def grep_lines(pattern: str, path: Path) -> list[str]:
    """Anchored capture exactly as the step files prescribe: rg first,
    grep -E fallback (this dev environment has no rg binary; semantics
    are identical for these line-anchored patterns)."""
    tool = [shutil.which("rg") or "grep"]
    if tool[0] == "grep":
        tool = ["grep", "-E"]
    proc = subprocess.run([*tool, pattern, str(path)], capture_output=True, text=True)
    return [line for line in proc.stdout.splitlines() if line]


def capture_severity(report: Path) -> str:
    lines = grep_lines("^max_finding_severity = ", report)
    if len(lines) != 1:
        raise AssertionError(f"{report.name}: expected exactly 1 gate line, got {lines!r}")
    return lines[0].split(" = ", 1)[1].strip()


def capture_append_count(report: Path) -> int:
    lines = grep_lines("^append_recommendation_count = ", report)
    if len(lines) != 1:
        raise AssertionError(f"{report.name}: expected exactly 1 count line, got {lines!r}")
    return int(lines[0].split(" = ", 1)[1].strip())


def fold(severities: list[str]) -> str:
    """round_max_severity = strongest across per-task AND overall (step-5 §6)."""
    return max(severities, key=lambda s: SEV_ORDER[s])


def disk_max_severity(task_file: Path) -> tuple[str, dict[str, int]]:
    """Derive the max severity + per-severity counts from the findings the
    CLI actually wrote, per the schema prefix rubric."""
    data = yaml.safe_load(task_file.read_text(encoding="utf-8"))
    counts = {"critical": 0, "major": 0, "minor": 0}
    for finding in data.get("findings", []):
        match = SEV_PREFIX.match(finding["finding_requirement"])
        if not match:
            raise AssertionError(f"{task_file}: finding without severity prefix")
        counts[match.group(1)] += 1
    for sev in ("critical", "major", "minor"):
        if counts[sev]:
            return sev, counts
    return "none", counts


# --- orchestrator decision tables (transcribed from the step documents;
# --- the doc-consistency checks below prove the transcription matches) ---


def step5_gate(round_max: str, minor_task_count: int = 0, reopened_blocked: bool = False) -> dict:
    if reopened_blocked:  # re-assignment guard precedes everything
        return {"decision": "open-work", "options": ["proceed-to-fix", "revise"],
                "default": "proceed-to-fix", "declare_done_allowed": False}
    if round_max in ("critical", "major"):
        return {"decision": "mandatory-fix", "options": ["proceed-to-fix", "revise"],
                "default": "proceed-to-fix", "declare_done_allowed": False}
    if round_max == "minor":
        default = "proceed-to-fix" if minor_task_count >= 2 else "declare-done"
        return {"decision": "discretion", "options": ["declare-done", "proceed-to-fix", "revise"],
                "default": default, "declare_done_allowed": True}
    return {"decision": "discretion", "options": ["declare-done", "another-round", "revise"],
            "default": "declare-done", "declare_done_allowed": True}


def step3_gate(round_max: str, round_append_count: int) -> dict:
    if round_max in ("critical", "major"):
        return {"decision": "mandatory-next-round", "options": ["proceed-to-next-round", "revise"],
                "default": "proceed-to-next-round", "proceed_allowed": False}
    if round_append_count > 0:
        return {"decision": "mandatory-recommendation-driven",
                "options": ["proceed-to-next-round", "revise"],
                "default": "proceed-to-next-round", "proceed_allowed": False}
    return {"decision": "discretion", "options": ["proceed", "another-round", "revise"],
            "default": "proceed", "proceed_allowed": True}


def write_report(name: str, counts: dict[str, int], max_sev: str, append_count: int | None = None) -> Path:
    """A reviewer Final Report tail sample: plain-text machine lines, no
    code fence, lowercase vocabulary, no trailing punctuation."""
    total = sum(counts.values())
    body = (
        "## Severity summary\n"
        "| finding | severity | P-tag |\n|---|---|---|\n"
        f"| sample | {max_sev} | {{'critical':'P0','major':'P1','minor':'P2'}} |\n\n"
        f"critical_count = {counts['critical']}\n"
        f"major_count    = {counts['major']}\n"
        f"minor_count    = {counts['minor']}\n"
        f"total_findings = {total}\n"
        f"max_finding_severity = {max_sev}\n"
    )
    if append_count is not None:
        body += f"append_recommendation_count = {append_count}\n"
    path = SANDBOX / name
    path.write_text(body, encoding="utf-8")
    return path


def main() -> int:
    SANDBOX.mkdir(parents=True)
    (SANDBOX / "execution").mkdir()

    # == 1. Build the mini dev-plan tree via the CLI-only write channel ==
    print("== 1. mini plan/self-review tree (real CLIs, sandbox CWD) ==")
    for name, dep in (("foundation", []), ("second", ["T01"]), ("third", ["T01"])):
        run_cli("append_task", "--type", "dev-plan", "--feature-id", FEATURE,
                "--category", CATEGORY, "--category-description", "Dry-run fixture category.",
                "--task-json", json.dumps({
                    "name": name, "depends_on": dep,
                    "task_requirement": f"Dry-run fixture task {name}.",
                    "what_is_done": "", "status": "pending", "done": False}))
    ok("append_task dev-plan T01..T03 (auto-create category)")
    for tid in ("T01", "T02", "T03"):
        run_cli("update_status", "--type", "dev-plan", "--feature-id", FEATURE,
                "--update-data", json.dumps({
                    "task_id": tid, "status": "done",
                    "what_is_done_append": f"--- round 1 ({TODAY}) ---\nfixture implement round\n"}))
    ok("update_status dev-plan T01..T03 -> done (Step 4 simulated)")

    listing = run_cli("find_task", "--type", "dev-plan", "--feature-id", FEATURE, "--status", "done")
    check("find_task lists T01/T02/T03", all(t in listing for t in ("T01", "T02", "T03")))

    # == 2. File findings per severity branch, incl. the critical flip ==
    print("== 2. findings on disk + critical flip done -> blocked ==")
    fixtures = {
        "T01": ("critical", "P0", "decide() returns wrong verdict for toggle OFF"),
        "T02": ("minor", "P2", "log message naming drift"),
        "T03": ("minor", "P2", "comment wording drift"),
    }
    for tid, (sev, ptag, what) in fixtures.items():
        run_cli("append_task", "--type", "dev-self-review", "--feature-id", FEATURE,
                "--category", CATEGORY, "--task-json",
                json.dumps({"task_id": tid, "findings": []}))
        run_cli("append_task", "--type", "dev-self-review", "--feature-id", FEATURE,
                "--category", CATEGORY, "--task-json",
                json.dumps({"task_id": tid, "finding": {
                    "finding_requirement": f"[severity: {sev}] — [{ptag}] {what} (dry-run fixture).",
                    "what_is_done": "", "status": "pending", "done": False}}))
    ok("append_task dev-self-review blocks + findings (critical/minor/minor)")
    run_cli("update_status", "--type", "dev-plan", "--feature-id", FEATURE,
            "--update-data", json.dumps({
                "task_id": "T01", "status": "blocked",
                "what_is_done_append": f"--- review round 1 ({TODAY}) ---\ncritical finding filed; flipped done -> blocked\n"}))
    plan_t01 = yaml.safe_load((SANDBOX / "execution" / FEATURE / "dev_plan" / CATEGORY / "task_T01.yaml").read_text())
    eq("critical flip: T01 dev-plan status", plan_t01["status"], "blocked")
    eq("critical flip: T01 done invariant", plan_t01["done"], False)

    # == 3. Machine-line capture == disk truth (rg/grep -E anchored) ==
    print("== 3. severity capture (^max_finding_severity = ) vs disk findings ==")
    reports = {}
    for tid, (sev, _ptag, _what) in fixtures.items():
        task_file = SANDBOX / "execution" / FEATURE / "dev_self_review" / CATEGORY / f"task_{tid}.yaml"
        derived, counts = disk_max_severity(task_file)
        report = write_report(f"report_{tid}.txt", counts, derived)
        reports[tid] = report
        captured = capture_severity(report)
        eq(f"{tid}: captured gate line == disk-derived severity", captured, derived)
        eq(f"{tid}: severity prefix rubric round-trip", derived, sev)
        cap_counts = {s: int(grep_lines(f"^{s}_count\\s*= ", report)[0].split("= ")[1])
                      for s in ("critical", "major", "minor")}
        eq(f"{tid}: report counts == disk finding counts", cap_counts, counts)
    check("gate line is plain text (no fence, anchored, single hit)",
          all(len(grep_lines("^max_finding_severity = ", r)) == 1 for r in reports.values()))

    # == 4. Step 5 decision matrix — three branches + fold + guard ==
    print("== 4. Step 5 HARD-RULE decision matrix ==")
    overall_none = write_report("report_overall_none.txt", {"critical": 0, "major": 0, "minor": 0}, "none")
    overall_crit = write_report("report_overall_crit.txt", {"critical": 1, "major": 0, "minor": 0}, "critical")

    round1 = fold([capture_severity(reports[t]) for t in ("T01", "T02", "T03")] + [capture_severity(overall_none)])
    eq("round 1 aggregate folds per-task + overall", round1, "critical")
    gate = step5_gate(round1)
    eq("critical -> mandatory-fix", gate["decision"], "mandatory-fix")
    check("critical: approve/declare-done greyed out", not gate["declare_done_allowed"]
          and "declare-done" not in gate["options"] and "approve" not in gate["options"])
    eq("critical: options exactly proceed-to-fix/revise", gate["options"], ["proceed-to-fix", "revise"])

    major_report = write_report("report_major.txt", {"critical": 0, "major": 1, "minor": 0}, "major")
    gate = step5_gate(capture_severity(major_report))
    eq("major -> mandatory-fix (same hard branch)", gate["decision"], "mandatory-fix")
    check("major: declare-done greyed out", not gate["declare_done_allowed"])

    minor_two = fold([capture_severity(reports["T02"]), capture_severity(reports["T03"]), capture_severity(overall_none)])
    gate = step5_gate(minor_two, minor_task_count=2)
    eq("minor in >=2 tasks -> discretion, default proceed-to-fix", (gate["decision"], gate["default"]), ("discretion", "proceed-to-fix"))
    check("minor: declare-done offered (human discretion)", gate["declare_done_allowed"])
    gate = step5_gate("minor", minor_task_count=1)
    eq("minor in 1 task -> default declare-done", gate["default"], "declare-done")

    gate = step5_gate(capture_severity(overall_none))
    eq("none -> discretion, default declare-done", (gate["decision"], gate["default"]), ("discretion", "declare-done"))
    check("none: another-round offered", "another-round" in gate["options"])

    folded = fold(["none", "minor", capture_severity(overall_crit)])
    eq("overall critical dominates quiet per-task lines", folded, "critical")
    check("fold result still hard-gated", not step5_gate(folded)["declare_done_allowed"])

    gate = step5_gate("none", reopened_blocked=True)
    check("re-assignment guard: none + reopened owner blocked -> no declare-done",
          not gate["declare_done_allowed"] and "declare-done" not in gate["options"])

    # == 5. Step 3 decision matrix — four rows ==
    print("== 5. Step 3 HARD-RULE decision matrix (severity x append_count) ==")
    pr_crit = write_report("report_pr_crit.txt", {"critical": 1, "major": 0, "minor": 0}, "critical", append_count=2)
    pr_minor_append = write_report("report_pr_minor_append.txt", {"critical": 0, "major": 0, "minor": 1}, "minor", append_count=1)
    pr_none_append = write_report("report_pr_none_append.txt", {"critical": 0, "major": 0, "minor": 0}, "none", append_count=1)
    pr_none_zero = write_report("report_pr_none_zero.txt", {"critical": 0, "major": 0, "minor": 0}, "none", append_count=0)
    pr_minor_zero = write_report("report_pr_minor_zero.txt", {"critical": 0, "major": 0, "minor": 1}, "minor", append_count=0)

    gate = step3_gate(capture_severity(pr_crit), capture_append_count(pr_crit))
    eq("step3 critical + any append -> mandatory", gate["decision"], "mandatory-next-round")
    check("step3 critical: proceed greyed out", not gate["proceed_allowed"])
    gate = step3_gate(capture_severity(pr_minor_append), capture_append_count(pr_minor_append))
    eq("step3 minor + append>0 -> recommendation-driven mandatory", gate["decision"], "mandatory-recommendation-driven")
    gate = step3_gate(capture_severity(pr_none_append), capture_append_count(pr_none_append))
    eq("step3 none + append>0 -> recommendation-driven mandatory", gate["decision"], "mandatory-recommendation-driven")
    check("step3 recommendation-driven: no proceed option", not gate["proceed_allowed"])
    gate = step3_gate(capture_severity(pr_minor_zero), capture_append_count(pr_minor_zero))
    eq("step3 minor + 0 -> discretion proceed", (gate["decision"], gate["default"]), ("discretion", "proceed"))
    gate = step3_gate(capture_severity(pr_none_zero), capture_append_count(pr_none_zero))
    eq("step3 none + 0 -> discretion proceed", (gate["decision"], gate["default"]), ("discretion", "proceed"))
    check("step3 none+0: proceed allowed", gate["proceed_allowed"])

    # == 6. Doc consistency: the encoded tables match the step files ==
    print("== 6. decision tables vs step-3/step-5 markdown (single source) ==")
    step5 = (SKILL / "steps" / "step-5-task-review.md").read_text(encoding="utf-8")
    step3 = (SKILL / "steps" / "step-3-plan-review.md").read_text(encoding="utf-8")

    def matrix_row(text: str, cell: str) -> str:
        rows = [ln for ln in text.splitlines() if ln.startswith(f"| {cell}")]
        if len(rows) != 1:
            raise AssertionError(f"matrix row {cell!r}: {len(rows)} hits")
        return rows[0]

    row = matrix_row(step5, "`critical` or `major` |")
    check("step5 doc: critical/major row = mandatory + greyed out",
          "mandatory next round" in row and "greyed out" in row and "proceed-to-fix" in row)
    row = matrix_row(step5, "`minor` |")
    check("step5 doc: minor row = discretion + declare-done + >=2-task default",
          "discretion" in row and "declare-done" in row and "≥2 tasks" in row)
    row = matrix_row(step5, "`none` |")
    check("step5 doc: none row = discretion + default declare-done + another-round",
          "discretion" in row and "declare-done" in row and "another-round" in row)
    check("step5 doc: anchored capture pattern prescribed", "rg '^max_finding_severity = '" in step5)
    check("step5 doc: re-assignment guard blocks declare-done", "Re-assignment guard" in step5)

    row = matrix_row(step3, "`critical` or `major` |")
    check("step3 doc: critical/major row = mandatory + greyed out",
          "mandatory next round" in row and "greyed out" in row)
    row = matrix_row(step3, "`minor` or `none` |")
    check("step3 doc: minor/none + append>0 row = recommendation-driven",
          "recommendation-driven" in row and "`> 0`" in row)
    for cell in ("`minor` |", "`none` |"):
        row = matrix_row(step3, cell)
        check(f"step3 doc: {cell.strip('| ')} + 0 row = discretion proceed",
              "discretion" in row and "proceed" in row)
    check("step3 doc: anchored count pattern prescribed", "rg '^append_recommendation_count = '" in step3)

    print(f"\nDRYRUN: {PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(SANDBOX, ignore_errors=True)
        print(f"sandbox cleaned: {SANDBOX}")
    sys.exit(code)