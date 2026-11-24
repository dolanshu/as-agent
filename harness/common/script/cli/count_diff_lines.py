#!/usr/bin/env python3
"""count_diff_lines.py — count changed lines in a git diff with UT/comment classification.

INTENDED CALLER: an orchestrator step (dev-loop's Step 7 — Summary,
see `harness/skills/dev-loop/steps/step-7-summary.md`) that needs
to populate a summary table with three rolling totals:

  1. ``total``              — every changed line (additions + deletions).
  2. ``ex_ut``              — total minus changes inside unit-test files.
  3. ``ex_ut_ex_comment``   — ``ex_ut`` minus comment-only changed lines.

All three numbers are derived from
``git diff --numstat <target-ref>..<source-ref>`` (for the per-file
addition / deletion counts) plus a per-non-UT-file pass of
``git diff -U0 -- <file>`` (for the comment-line count). The diff
is read against the local working tree only — no remote / history
reads beyond what ``git diff`` itself touches.

Classification heuristics
-------------------------

A file is classified as a UT (unit-test) file when its path matches
EITHER:

  * a directory token: ``/test/``, ``/tests/``, ``/ut/``,
    ``/unit_tests/``, ``/__tests__/``, ``/cm-test/``, ``/ft/``
    (case-insensitive), OR
  * a basename pattern: ``*_test.*``, ``*_tests.*``, ``test_*.*``,
    ``*Test.*`` (PascalCase), ``*_unittest.*``, ``*.test.*``,
    ``*.spec.*``, ``*UT.*``, or any ``*.robot`` file.

A changed line is classified as a comment-only line based on the
file extension:

  * C-family (``.c .cpp .cc .cxx .h .hpp .hh .hxx .java .js .jsx
    .ts .tsx .go .rs .scala .swift .kt``) — line stripped of
    leading whitespace starts with ``//`` (line comment), or
    ``/*`` / ``*/`` (block-comment opener / closer), or ``* ``
    / lone ``*`` (block-comment continuation).
  * Hash-family (``.py .pyx .yaml .yml .toml .sh .bash .zsh
    .fish .rb .pl .robot .cfg .conf .ini .mk .makefile
    .dockerfile .r``) — line starts with ``#``.
  * Anything else — never classified as a comment.

Blank / whitespace-only changed lines are NOT classified as
comments; they count toward ``total`` and ``ex_ut`` but not
toward the comment subtraction in ``ex_ut_ex_comment`` (consistent
with the user's spec "去除UT和comment的行数" — "exclude UT and
comments", which does not name blanks).

INPUT
-----
- --repo PATH               REQUIRED
    Filesystem path to the local git repo.
- --target-branch REF       REQUIRED
    The base ref the diff is computed against (e.g.
    ``main``, ``base-r2612-e254292``). Use whichever
    ref the team's branch workflow targets — the script does NOT
    auto-detect.
- --source-ref REF          OPTIONAL (default: ``HEAD``)
    Override the right-hand side of the diff (rarely needed —
    Step 7 always runs against the working branch's tip).
- --json                    OPTIONAL FLAG
    Emit a JSON object instead of plain text.
- --emit-detail             OPTIONAL FLAG
    Include a per-file breakdown in the JSON output. Suppressed
    in plain-text mode.

OUTPUT
------
Plain text (default):

    total=<N> ex_ut=<N> ex_ut_ex_comment=<N> additions=<N> deletions=<N> files=<N> ut_files=<N>

JSON (with ``--json``):

    {
      "total": N,
      "ex_ut": N,
      "ex_ut_ex_comment": N,
      "additions": N,
      "deletions": N,
      "files": N,
      "ut_files": N,
      "blank_lines": N,
      "comment_lines": N,
      "files_detail": [...]    # only with --emit-detail
    }

EXIT CODES
----------
0 — counted successfully (any total >= 0).
2 — usage / runtime error (bad path, git diff failed, etc.).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# WHY(F3): same sys.path bootstrap as the sibling CLIs so the shared
# compact-epilog helper is importable from any working directory.
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from common.cli_utils import compact_epilog

UT_DIR_TOKENS = (
    "/test/", "/tests/", "/ut/", "/unit_tests/", "/__tests__/",
    "/cm-test/", "/ft/",
)
UT_BASENAME_PATTERNS = [
    re.compile(r".*_test\.[^/]+$", re.IGNORECASE),
    re.compile(r".*_tests\.[^/]+$", re.IGNORECASE),
    re.compile(r"^test_.*\.[^/]+$", re.IGNORECASE),
    re.compile(r".*Test\.[a-zA-Z0-9]+$"),
    re.compile(r".*_unittest\.[^/]+$", re.IGNORECASE),
    re.compile(r".*\.test\.[^/]+$", re.IGNORECASE),
    re.compile(r".*\.spec\.[^/]+$", re.IGNORECASE),
    re.compile(r".*UT\.[a-zA-Z0-9]+$"),
    re.compile(r".*\.robot$", re.IGNORECASE),
]

CSTYLE_EXTS = {
    ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh", ".hxx",
    ".java", ".js", ".jsx", ".ts", ".tsx",
    ".go", ".rs", ".scala", ".swift", ".kt",
}
HASH_EXTS = {
    ".py", ".pyx", ".yaml", ".yml", ".toml",
    ".sh", ".bash", ".zsh", ".fish",
    ".rb", ".pl", ".robot",
    ".cfg", ".conf", ".ini",
    ".mk", ".makefile", ".dockerfile",
    ".r",
}


def _is_ut_path(path: str) -> bool:
    p = "/" + path.replace("\\", "/").lower().lstrip("/") + "/"
    if any(tok in p for tok in UT_DIR_TOKENS):
        return True
    base = os.path.basename(path)
    return any(rx.match(base) for rx in UT_BASENAME_PATTERNS)


def _ext_for(path: str) -> str:
    base = os.path.basename(path).lower()
    if base == "dockerfile" or base.endswith(".dockerfile"):
        return ".dockerfile"
    if base == "makefile" or base.endswith(".mk") or base == "gnumakefile":
        return ".mk"
    return os.path.splitext(path)[1].lower()


def _is_comment_line(path: str, text: str) -> bool:
    stripped = text.lstrip()
    if not stripped:
        return False
    ext = _ext_for(path)
    if ext in CSTYLE_EXTS:
        if stripped.startswith("//"):
            return True
        if stripped.startswith("/*") or stripped.startswith("*/"):
            return True
        if stripped.startswith("* "):
            return True
        if stripped == "*":
            return True
        return False
    if ext in HASH_EXTS:
        return stripped.startswith("#")
    return False


def _is_blank(text: str) -> bool:
    return text.strip() == ""


_RENAME_RE_BRACE = re.compile(r"\{([^{}]*=>[^{}]*)\}")


def _resolve_rename_path(path: str) -> str:
    """Pick the post-image path out of ``--numstat``'s rename syntax.

    ``git diff --numstat`` represents renames as either
    ``"<old> => <new>"`` or ``"<prefix>{<old> => <new>}<suffix>"``;
    we always pick the post-image (RHS) side.
    """
    m = _RENAME_RE_BRACE.search(path)
    if m:
        inner = m.group(1)
        _, rhs = inner.split("=>", 1)
        return path[: m.start()] + rhs.strip() + path[m.end():]
    if "=>" in path:
        _, rhs = path.split("=>", 1)
        return rhs.strip()
    return path


def _git_numstat(repo: Path, target: str, source: str):
    cmd = [
        "git", "-C", str(repo), "diff", "--numstat",
        f"{target}..{source}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"git diff --numstat failed in {repo}: rc={proc.returncode}\n"
            f"{proc.stderr}"
        )
    files = {}
    for raw in proc.stdout.splitlines():
        if not raw.strip():
            continue
        parts = raw.split("\t")
        if len(parts) < 3:
            continue
        adds_s, dels_s, path = parts[0], parts[1], parts[2]
        path = _resolve_rename_path(path)
        try:
            adds = int(adds_s) if adds_s != "-" else 0
        except ValueError:
            adds = 0
        try:
            dels = int(dels_s) if dels_s != "-" else 0
        except ValueError:
            dels = 0
        files[path] = {
            "is_ut": _is_ut_path(path),
            "additions": adds,
            "deletions": dels,
            "comment_lines": 0,
            "blank_lines": 0,
        }
    return files


def _git_file_diff(repo: Path, target: str, source: str, path: str):
    cmd = [
        "git", "-C", str(repo), "diff", "--no-color", "-U0",
        f"{target}..{source}", "--", path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return ""
    return proc.stdout


def _classify_file_diff(stat: dict, path: str, diff_text: str) -> None:
    for raw in diff_text.splitlines():
        if not raw:
            continue
        head = raw[:4]
        if head.startswith("+++") or head.startswith("---"):
            continue
        if raw.startswith("@@") or raw.startswith("diff "):
            continue
        if raw.startswith("index ") or raw.startswith("new file") or raw.startswith("deleted file"):
            continue
        if raw.startswith("rename ") or raw.startswith("similarity ") or raw.startswith("dissimilarity "):
            continue
        if raw[0] not in "+-":
            continue
        content = raw[1:]
        if _is_blank(content):
            stat["blank_lines"] += 1
        elif _is_comment_line(path, content):
            stat["comment_lines"] += 1


def _aggregate(files: dict) -> dict:
    totals = {
        "total": 0,
        "ex_ut": 0,
        "ex_ut_ex_comment": 0,
        "additions": 0,
        "deletions": 0,
        "blank_lines": 0,
        "comment_lines": 0,
        "ut_files": 0,
        "files": len(files),
        "files_detail": [],
    }
    for path, st in files.items():
        if st["is_ut"]:
            totals["ut_files"] += 1
        totals["additions"] += st["additions"]
        totals["deletions"] += st["deletions"]
        totals["blank_lines"] += st["blank_lines"]
        totals["comment_lines"] += st["comment_lines"]
        changed = st["additions"] + st["deletions"]
        totals["total"] += changed
        if not st["is_ut"]:
            totals["ex_ut"] += changed
            totals["ex_ut_ex_comment"] += max(0, changed - st["comment_lines"])
        totals["files_detail"].append({"path": path, **st})
    return totals


def _count(repo: Path, target: str, source: str) -> dict:
    files = _git_numstat(repo, target, source)
    for path, st in files.items():
        if st["is_ut"]:
            continue
        if (st["additions"] + st["deletions"]) == 0:
            continue
        diff_text = _git_file_diff(repo, target, source, path)
        if diff_text:
            _classify_file_diff(st, path, diff_text)
    return _aggregate(files)


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="count_diff_lines.py",
        description=(
            "Count changed lines in a git diff and classify each "
            "line by whether it lives in a unit-test file and "
            "whether it is a comment-only line, so a summary "
            "report can show three rolling totals (total, "
            "excluding-UT, excluding-UT-and-comment)."
        ),
        epilog=compact_epilog(__doc__, "count_diff_lines.py"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--repo", required=True, metavar="PATH",
        help="Filesystem path to the local git repo.",
    )
    parser.add_argument(
        "--target-branch", required=True, metavar="REF",
        help="The base ref the diff is computed against.",
    )
    parser.add_argument(
        "--source-ref", default="HEAD", metavar="REF",
        help="Override the right-hand side of the diff (default: HEAD).",
    )
    parser.add_argument(
        "--json", dest="emit_json", action="store_true",
        help="Emit a JSON object instead of plain text.",
    )
    parser.add_argument(
        "--emit-detail", action="store_true",
        help="Include a per-file breakdown in the JSON output.",
    )
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        sys.stderr.write(f"count_diff_lines.py: --repo path not a directory: {repo}\n")
        return 2

    try:
        result = _count(repo, args.target_branch, args.source_ref)
    except RuntimeError as exc:
        sys.stderr.write(f"count_diff_lines.py: {exc}\n")
        return 2

    if not args.emit_detail:
        result.pop("files_detail", None)

    if args.emit_json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"total={result['total']} "
            f"ex_ut={result['ex_ut']} "
            f"ex_ut_ex_comment={result['ex_ut_ex_comment']} "
            f"additions={result['additions']} "
            f"deletions={result['deletions']} "
            f"files={result['files']} "
            f"ut_files={result['ut_files']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
