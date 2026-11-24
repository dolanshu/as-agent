"""Tiny argparse-helper module so CLI tools share boilerplate.

Each tool builds its parser via `make_parser(...)` so help formatting
stays consistent. The CLI tools live in
`harness/common/script/cli/*.py`; they import this module via the
`bootstrap_path()` helper which re-exports `sys.path` so siblings
under `harness/common/script/common/` are importable from any working
directory.
"""

from __future__ import annotations

import argparse
import os
import sys


def bootstrap_path() -> None:
    """Insert the parent script/ dir into sys.path so `from common import …` works.

    Call this at the very top of every cli/*.py before importing
    anything from common/.
    """
    here = os.path.dirname(os.path.abspath(sys.argv[0]))
    parent = os.path.dirname(here)
    if parent not in sys.path:
        sys.path.insert(0, parent)


def make_parser(prog: str, description: str, epilog: str) -> argparse.ArgumentParser:
    """Return an argparse.ArgumentParser with consistent -h formatting.

    Uses `RawDescriptionHelpFormatter` so the description and epilog
    keep their authored line breaks (essential for an LLM reader).
    Pass `compact_epilog(__doc__, prog)` as the epilog — see below.
    """
    return argparse.ArgumentParser(
        prog=prog,
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def _doc_section(lines: list[str], header: str) -> list[str]:
    """Return one ALL-CAPS docstring section verbatim (header + dash rule + body).

    A section runs from its `HEADER` / `------` pair to the next such
    pair (or end of docstring). Empty list when the header is absent.
    """
    for i, line in enumerate(lines):
        if (
            line.strip() == header
            and i + 1 < len(lines)
            and lines[i + 1].strip()
            and set(lines[i + 1].strip()) == {"-"}
        ):
            body = [line, lines[i + 1]]
            j = i + 2
            while j < len(lines):
                if (
                    lines[j].strip()
                    and j + 1 < len(lines)
                    and lines[j + 1].strip()
                    and set(lines[j + 1].strip()) == {"-"}
                ):
                    break
                body.append(lines[j])
                j += 1
            return body
    return []


def compact_epilog(doc: str, prog: str) -> str:
    """Build a truncation-resistant -h epilog from a CLI's module docstring.

    WHY(F3, FEAT-001 retro): `epilog=__doc__` made -h run 100–300 lines;
    IDE terminal capture truncated it mid-contract, so an agent could
    read a PARTIAL contract believing it complete. The epilog now shows
    only (1) the one-line summary, (2) the exit-code contract verbatim
    (EXIT CODES section, or OUTPUT when the tool documents exits there —
    selftests assert on this text), and (3) a pointer to the module
    docstring, which stays the FULL canonical contract, single-sourced
    in the .py file and read via a file read that never truncates.
    The read-the-full-contract-before-use discipline is UNCHANGED — see
    the invocation convention in
    harness/common/reference/loop_cli_scripts.md.
    """
    lines = (doc or "").strip("\n").splitlines()
    summary = lines[0].strip() if lines else prog
    parts = [summary, ""]
    section = _doc_section(lines, "EXIT CODES") or _doc_section(lines, "OUTPUT")
    if section:
        parts.extend(section)
        parts.append("")
    parts.append(
        "FULL CONTRACT (inputs, outputs, lock semantics, schema invariants):\n"
        f"read the module docstring at the top of harness/common/script/cli/{prog}\n"
        "before first use — a file read is never truncated. -h intentionally\n"
        "shows only this summary + exit codes (WHY(F3): long -h output was\n"
        "truncated by IDE terminal capture in Pilot A; the full contract must\n"
        "still be read in full, from the file)."
    )
    return "\n".join(parts)


def add_feature_id(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--feature-id",
        required=True,
        metavar="ID",
        help=(
            "Short feature identifier (e.g. FEAT-001). The on-disk root is "
            "resolved as execution/<feature-id>/<loop>_plan/<category>/ "
            "task_T<NN>.yaml or execution/<feature-id>/<loop>_self_review/ "
            "<category>/task_T<NN>.yaml depending on --type, where "
            "<loop> is `dev` for dev-loop artefacts and `test` for "
            "test-loop artefacts."
        ),
    )


def add_type(
    parser: argparse.ArgumentParser,
    choices=("dev-plan", "dev-self-review", "test-plan", "test-self-review"),
) -> None:
    parser.add_argument(
        "--type",
        required=True,
        choices=choices,
        dest="type_",
        help=(
            "Artefact kind to operate on. "
            "dev-plan → execution/<feature-id>/dev_plan/<category>/task_T<NN>.yaml; "
            "dev-self-review → execution/<feature-id>/dev_self_review/<category>/task_T<NN>.yaml; "
            "test-plan → execution/<feature-id>/test_plan/<category>/task_T<NN>.yaml; "
            "test-self-review → execution/<feature-id>/test_self_review/<category>/task_T<NN>.yaml."
        ),
    )


def add_category(
    parser: argparse.ArgumentParser, *, required: bool = True
) -> None:
    """Add the `--category <name>` flag.

    `name` is the slug-style human-readable identifier that doubles
    as the category directory name under
    `execution/<feature-id>/<loop>_plan/`.

    Used by:
      - `append_task.py` (REQUIRED) — the planner picks which
        organisational group the new task belongs to. The flag does
        NOT scope the loop-dir-wide global `task_id` counter; it
        only chooses which dir to write the file into.
      - `find_task.py` (OPTIONAL) — pure filter, e.g. "show me all
        pending tasks under `config-schema`".

    Not used by `update_status.py` / `update_requirement.py` —
    `task_id` is globally unique within one loop dir, so those
    tools auto-resolve the category from the task_id.
    """
    parser.add_argument(
        "--category",
        required=required,
        default=None,
        metavar="NAME",
        help=(
            "Category slug (matches the dir name under "
            "execution/<feature-id>/<loop>_plan/). REQUIRED on "
            "append_task.py (placement decision); OPTIONAL on "
            "find_task.py (pure filter). Never needed for "
            "disambiguation — task_id is globally unique."
        ),
    )


def csv_list(value: str):
    """Split a comma-separated CLI value into a stripped list (drops empties)."""
    if not value:
        return []
    return [v.strip() for v in value.split(",") if v.strip()]
