#!/usr/bin/env python3
"""unwrap_md.py — undo manual line-wraps in markdown files.

INTENDED CALLER: a maintenance LLM agent (or human) that wants to convert a
markdown file from "hard-wrapped at ~70 columns" to "one logical paragraph =
one physical line", so the rendering editor handles soft-wrap and diffs read
as semantic-unit-per-line. Targeted at `harness/agents/*.md`,
`harness/skills/**/*.md`, and `harness/common/reference/*.md`.

WHAT IT PRESERVES VERBATIM
--------------------------
- YAML frontmatter (the leading `---`...`---` block, if present at line 1).
- Headings (`# ` ... `###### `).
- Fenced code blocks (` ``` ` and ` ~~~ `), INCLUDING any blank lines AND any
  textually-list-looking lines INSIDE the fence (so prompt templates and
  shell snippets are not corrupted).
- Tables (any line whose first non-whitespace character is `|`).
- Block quotes (any line whose first non-whitespace character is `>`).
- Indented code blocks (lines indented 4+ spaces at the start of a block —
  approximated; we treat them as plain prose IF they are immediately after
  another prose line, since that pattern is "continuation indent" not "code".
  Pure standalone 4-space-indent code blocks are rare in this repo.).
- Blank lines (one blank stays one blank — paragraph separator).

WHAT IT JOINS
-------------
- Plain-paragraph prose: consecutive non-empty plain-text lines are joined
  with a single space into one long line.
- List item continuations: lines indented at-or-past the marker's content
  column are joined onto the list item (also with single spaces). A new
  marker line (or a blank line, or a fence opener, or a heading) ends the
  current list item.

WHAT IT DOES NOT TRY TO HANDLE
------------------------------
- Nested lists with mixed marker types and inline fenced code blocks at
  multiple indent levels. The pragmatic compromise: when a fence opens
  while we are accumulating a list item, the script flushes the list-item
  text first, then treats the fence as top-level. The resulting markdown
  still renders correctly because the fence stays at its original
  indentation; what changes is only that the fence is no longer
  parser-attached to the list item. Eyeball-check large lists with inner
  code blocks after running.

INPUT
-----
- One or more file paths. Each is rewritten in place (unless --check).

OUTPUT
------
For each changed file, prints:

    rewrote  <path>

Or with --check:

    CHANGED  <path>

EXIT CODES
----------
0 — success (or, with --check, no files would change).
1 — with --check, at least one file would change.
2 — usage / IO error.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional

RE_FENCE = re.compile(r'^(\s*)(```|~~~)(.*)$')
RE_HEADING = re.compile(r'^#{1,6}(\s|$)')
RE_LIST_ITEM = re.compile(r'^(\s*)([-*+]|\d+\.|[a-z]\.)\s')
RE_TABLE_ROW = re.compile(r'^\s*\|')
RE_BLOCKQUOTE = re.compile(r'^\s*>')
RE_BLANK = re.compile(r'^\s*$')


def _emit_list_item(out: List[str], item: dict) -> None:
    """Flush an in-progress list item as a single joined line."""
    joined = ' '.join(part for part in item['lines'] if part != '')
    prefix = ' ' * item['indent'] + item['marker'] + ' '
    out.append(prefix + joined)


def _emit_paragraph(out: List[str], lines: List[str]) -> None:
    """Flush an in-progress plain-paragraph as a single joined line."""
    if lines:
        out.append(' '.join(line.strip() for line in lines))


def unwrap(text: str) -> str:
    """Return ``text`` with manual line-wraps joined per the rules above."""

    ends_with_newline = text.endswith('\n')
    raw = text.split('\n')
    if ends_with_newline:
        raw = raw[:-1]
    n = len(raw)

    out: List[str] = []
    i = 0

    # 1. Frontmatter passthrough (only at line 1).
    if n > 0 and raw[0].strip() == '---':
        out.append(raw[0])
        i = 1
        while i < n and raw[i].strip() != '---':
            out.append(raw[i])
            i += 1
        if i < n:
            out.append(raw[i])  # closing ---
            i += 1

    # 2. Body walk.
    para: List[str] = []
    list_item: Optional[dict] = None

    def flush_para() -> None:
        nonlocal para
        if para:
            _emit_paragraph(out, para)
            para = []

    def flush_list_item() -> None:
        nonlocal list_item
        if list_item is not None:
            _emit_list_item(out, list_item)
            list_item = None

    while i < n:
        line = raw[i]

        # Fenced code block — preserve verbatim until matching closer.
        m = RE_FENCE.match(line)
        if m:
            flush_para()
            flush_list_item()
            fence_chars = m.group(2)
            out.append(line)
            i += 1
            while i < n:
                inner = raw[i]
                out.append(inner)
                m_close = RE_FENCE.match(inner)
                if m_close and m_close.group(2) == fence_chars:
                    i += 1
                    break
                i += 1
            continue

        # Heading — single line, flush prior accumulators.
        if RE_HEADING.match(line):
            flush_para()
            flush_list_item()
            out.append(line)
            i += 1
            continue

        # Blank line — paragraph separator, ends current list item.
        if RE_BLANK.match(line):
            flush_para()
            flush_list_item()
            out.append('')
            i += 1
            continue

        # Table row — preserve verbatim, one row per line.
        if RE_TABLE_ROW.match(line):
            flush_para()
            flush_list_item()
            out.append(line)
            i += 1
            continue

        # Block quote — preserve verbatim (rare in this repo, safer to leave).
        if RE_BLOCKQUOTE.match(line):
            flush_para()
            flush_list_item()
            out.append(line)
            i += 1
            continue

        # List item header — open a new list item.
        m_li = RE_LIST_ITEM.match(line)
        if m_li:
            flush_para()
            flush_list_item()
            indent = len(m_li.group(1))
            marker = m_li.group(2)
            content_indent = m_li.end()
            content = line[content_indent:]
            list_item = {
                'indent': indent,
                'marker': marker,
                'content_indent': content_indent,
                'lines': [content.strip()],
            }
            i += 1
            continue

        # Continuation of an open list item?
        if list_item is not None:
            stripped_lead = len(line) - len(line.lstrip())
            if stripped_lead >= list_item['content_indent']:
                list_item['lines'].append(line[list_item['content_indent']:].strip())
                i += 1
                continue
            # Otherwise the list item ends — fall through to paragraph.
            flush_list_item()

        # Plain paragraph line.
        para.append(line)
        i += 1

    flush_para()
    flush_list_item()

    result = '\n'.join(out)
    if ends_with_newline and not result.endswith('\n'):
        result += '\n'
    return result


def main() -> None:
    p = argparse.ArgumentParser(
        description=(
            'Unwrap manual line-wraps in markdown files. Joins paragraph and '
            'list-item continuations into one line each, preserving '
            'frontmatter, headings, fenced code blocks, tables, and block '
            'quotes verbatim.'
        )
    )
    p.add_argument('paths', nargs='+', help='Markdown files to rewrite in place.')
    p.add_argument(
        '--check',
        action='store_true',
        help='Do not modify; print files that WOULD change and exit 1 if any.',
    )
    args = p.parse_args()

    changed = 0
    for sp in args.paths:
        path = Path(sp)
        try:
            text = path.read_text()
        except OSError as exc:
            print(f'error  {path}: {exc}', file=sys.stderr)
            sys.exit(2)
        new = unwrap(text)
        if new != text:
            changed += 1
            if args.check:
                print(f'CHANGED  {path}')
            else:
                path.write_text(new)
                print(f'rewrote  {path}')
        else:
            if not args.check:
                print(f'unchanged  {path}')

    if args.check:
        sys.exit(0 if changed == 0 else 1)


if __name__ == '__main__':
    main()
