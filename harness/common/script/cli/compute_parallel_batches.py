#!/usr/bin/env python3
"""compute_parallel_batches.py — derive parallel-task batches from `depends_on`.

INTENDED CALLER: the dev-loop / test-loop orchestrator (or any
human / agent inspecting a plan tree) that wants to know which
plan tasks can run in parallel given the `depends_on` graph
authored by the planner.

Layout (one YAML file per task; `depends_on` is REQUIRED on every
plan task per the schemas):

    execution/<feature-id>/dev_plan/<category>/task_T<NN>.yaml
    execution/<feature-id>/test_plan/<category>/task_T<NN>.yaml

Algorithm
---------
1. Load every plan task under the chosen loop dir (or the subset
   selected by `--task-id` / `--status`).
2. Build the directed graph "<task> depends on <other-task>".
3. Validate every `depends_on` entry refers to a task that exists
   in the loaded set — surface dangling refs as findings.
4. Compute the topological "layers" via Kahn's algorithm:
     * Layer 0 = every task whose `depends_on` is empty (after
       restricting to the loaded set).
     * Layer N+1 = every task whose `depends_on` are all in
       layers 0..N.
   Tasks within the same layer are independent and can run in
   parallel; layers run sequentially.
5. If a cycle is detected (Kahn cannot drain the graph), report
   the cycle and exit non-zero — the loop orchestrator MUST treat
   this as a plan-quality blocker and ask the planner / reviewer
   to break the cycle before any parallel run can start.
6. Optionally cap each layer at `--max-parallel N`: a single
   logical layer that exceeds the cap is split into multiple
   sequential SLICES of up to N tasks each, so the orchestrator
   can simply walk the printed batch list one batch at a time
   and never exceed its `task_parallel_count` budget.

INPUT
-----
- --type {dev-plan,test-plan}                      REQUIRED
    Self-review types are rejected — the depends_on graph is
    plan-side only.
- --feature-id ID                                  REQUIRED
- --task-id T01,T02,...                            OPTIONAL
    Restrict the input set to these task_ids (and only their
    intra-set dependencies). Useful for "give me the parallel
    plan for the freshly-appended T??,T??,T?? tasks only" after
    a Plan-Review recommendation-driven append. Edges that point
    OUTSIDE this filtered set are silently dropped (treated as
    already-satisfied) — those out-of-set tasks are assumed to
    be `done` (or otherwise not in scope for this run).
- --status pending,done,blocked,disagreed          OPTIONAL
    Restrict the input set to tasks whose `status` field is in
    this list. Combined with `--task-id` the result is the
    intersection. Edges that point OUTSIDE the filtered set are
    treated the same as for `--task-id` (silently dropped).
- --max-parallel N                                 OPTIONAL
    Maximum number of tasks per emitted batch. -1 (default) =
    no cap (each topological layer becomes one batch verbatim).
    Positive integer N caps each layer at N entries; when a
    logical layer has more than N ready-to-run tasks, the script
    emits ceil(layer_size / N) sequential slices, each with up
    to N tasks. The orchestrator's `task_parallel_count` knob
    typically maps to this value.
- --output {text,json}                             OPTIONAL
    Output format. `text` (default) is human-readable; `json`
    is a machine-parseable structure the orchestrator can fold
    into its own prompts.

OUTPUT
------
For `--output text` (default):

    # compute_parallel_batches  feature=<fid>  type=<plan-type>  total_tasks=<N>  layers=<L>  batches=<B>  max_parallel=<-1|N>
    batch 1:  T01
    batch 2:  T02  T10
    batch 3:  T03
    ...
    # all <N> task(s) scheduled across <B> batch(es).

If a dangling depends_on entry is found (refers to a task not in
the loaded set AND `--task-id` was not used to silently drop it),
the script writes a `# warning: ...` line per dangling entry and
exits 0 (the dangling refs are dropped from the graph, treated as
already-satisfied — same semantics as the `--task-id` filter
case).

If a cycle is detected, the script exits 3 and prints:

    # error: cycle detected in depends_on graph
    cycle: T?? -> T?? -> ... -> T??

For `--output json`, the body is one JSON object on stdout:

    {
      "feature_id": "<fid>",
      "type": "<plan-type>",
      "total_tasks": <N>,
      "max_parallel": <-1 | N>,
      "batches": [
        ["T01"],
        ["T02", "T10"],
        ...
      ],
      "warnings": ["<dangling-ref message>", ...]
    }

A cycle in `--output json` writes a single object with
`"error": "cycle"`, `"cycle": [...]` and exits 3.

EXIT CODES
----------
0 — at least one batch emitted (graph drained cleanly).
1 — no tasks matched the filters; nothing to schedule.
2 — usage / runtime error (bad JSON, missing file, etc.).
3 — cycle detected in the depends_on graph.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Dict, List, Optional, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from common.cli_utils import (
    add_feature_id,
    add_type,
    compact_epilog,
    csv_list,
    make_parser,
)
from common.feature_paths import PLAN_TYPES, is_valid_task_id
from common.task_model import iter_tasks, parse_task_id


def _build_parser():
    parser = make_parser(
        prog="compute_parallel_batches.py",
        description=(
            "Compute the topological-layer parallel batch list from "
            "every plan task's `depends_on` field. Each batch is a "
            "set of independent tasks that can run concurrently; "
            "batches run sequentially. Cycles are surfaced as a "
            "plan-quality blocker (exit 3)."
        ),
        epilog=compact_epilog(__doc__, "compute_parallel_batches.py"),
    )
    add_type(parser, choices=PLAN_TYPES)
    add_feature_id(parser)
    parser.add_argument(
        "--task-id",
        default="",
        metavar="T01,T02,...",
        help=(
            "Comma-separated task_ids to restrict the input set. "
            "Optional. Edges pointing outside the filtered set are "
            "silently dropped (treated as already-satisfied)."
        ),
    )
    parser.add_argument(
        "--status",
        default="",
        metavar="pending,done,blocked,disagreed",
        help=(
            "Comma-separated status filter. Optional. Combined "
            "with --task-id by intersection."
        ),
    )
    parser.add_argument(
        "--max-parallel",
        type=int,
        default=-1,
        metavar="N",
        help=(
            "Maximum number of tasks per emitted batch. -1 (default) "
            "= no cap; positive integer N slices any logical layer "
            "of size > N into multiple sequential batches of up to N "
            "tasks each. Maps to the orchestrator's "
            "`task_parallel_count` knob."
        ),
    )
    parser.add_argument(
        "--output",
        choices=("text", "json"),
        default="text",
        help="Output format (text or json). Default: text.",
    )
    return parser


def _load_tasks(
    feature_id: str,
    type_: str,
    *,
    want_ids: Set[str],
    want_statuses: Set[str],
) -> Tuple[Dict[str, List[str]], List[str]]:
    """Walk the loop dir and return (graph, walk_order).

    `graph[task_id] = list_of_dependency_task_ids` — the raw deps
    as authored by the planner (NOT yet filtered against the
    loaded set).

    `walk_order` is the on-disk walk order (numeric ascending),
    used as the deterministic tiebreaker when several tasks land
    in the same topological layer.
    """
    graph: Dict[str, List[str]] = {}
    walk_order: List[str] = []
    for rec in iter_tasks(feature_id, type_):
        tid = rec.task_id
        if want_ids and tid not in want_ids:
            continue
        if want_statuses and rec.node.get("status") not in want_statuses:
            continue
        deps = rec.node.get("depends_on")
        if deps is None:
            # Schema breach: every plan task MUST carry depends_on
            # (an empty list is allowed, but the key MUST be
            # present). Surface as a usage error so the planner
            # knows to add the field via append_task.py.
            raise ValueError(
                f"task {tid} (file {rec.file_path}) is missing the "
                "REQUIRED `depends_on` field; every plan task must "
                "carry one (use `[]` for tasks with no dependencies)"
            )
        if not isinstance(deps, list):
            raise ValueError(
                f"task {tid} (file {rec.file_path}) has a "
                f"non-list depends_on: {deps!r}"
            )
        clean: List[str] = []
        for dep in deps:
            if not isinstance(dep, str) or not is_valid_task_id(dep):
                raise ValueError(
                    f"task {tid} (file {rec.file_path}) has "
                    f"malformed depends_on entry: {dep!r}"
                )
            clean.append(dep)
        graph[tid] = clean
        walk_order.append(tid)
    walk_order.sort(key=parse_task_id)
    return graph, walk_order


def _compute_batches(
    graph: Dict[str, List[str]],
    walk_order: List[str],
) -> Tuple[List[List[str]], List[str], Optional[List[str]]]:
    """Return (batches, warnings, cycle).

    `batches` is the topological-layer list (each layer is one
    list of task_ids that can run in parallel; layers run
    sequentially).

    `warnings` is a list of human-readable warning strings (e.g.
    dangling depends_on entries that were silently dropped from
    the graph).

    `cycle` is `None` on success or a list of task_ids forming the
    cycle on failure (in which case `batches` is the partial set
    of layers Kahn drained before getting stuck).
    """
    in_set = set(graph.keys())
    warnings: List[str] = []

    indeg: Dict[str, int] = {}
    children: Dict[str, List[str]] = {tid: [] for tid in graph}
    for tid, deps in graph.items():
        live_deps: List[str] = []
        for dep in deps:
            if dep == tid:
                # _validate_depends_on at append time already
                # rejects self-loops; surface defensively.
                warnings.append(
                    f"task {tid} self-references {dep} in depends_on "
                    "(self-loops are forbidden); dropping the entry"
                )
                continue
            if dep not in in_set:
                warnings.append(
                    f"task {tid} depends_on={dep} is not in the "
                    "loaded set (dangling ref or out-of-scope "
                    "after filtering); treating as already-satisfied"
                )
                continue
            live_deps.append(dep)
            children[dep].append(tid)
        indeg[tid] = len(live_deps)

    batches: List[List[str]] = []
    pending = set(in_set)
    while pending:
        layer = sorted(
            (tid for tid in pending if indeg[tid] == 0),
            key=parse_task_id,
        )
        if not layer:
            # Kahn stuck — every remaining task has at least one
            # unsatisfied dep among the surviving pending set =>
            # cycle. Build a witness path so the user can diagnose.
            cycle = _find_cycle_witness(pending, graph)
            return batches, warnings, cycle
        batches.append(layer)
        for tid in layer:
            pending.discard(tid)
            for child in children[tid]:
                indeg[child] -= 1
    return batches, warnings, None


def _find_cycle_witness(
    pending: Set[str], graph: Dict[str, List[str]]
) -> List[str]:
    """Walk the pending subgraph DFS to recover ONE concrete cycle path."""
    pending_set = set(pending)
    visited: Set[str] = set()

    def dfs(node: str, stack: List[str], stack_set: Set[str]) -> Optional[List[str]]:
        if node in stack_set:
            cut = stack.index(node)
            return stack[cut:] + [node]
        if node in visited:
            return None
        visited.add(node)
        stack.append(node)
        stack_set.add(node)
        for dep in graph.get(node, []):
            if dep not in pending_set:
                continue
            found = dfs(dep, stack, stack_set)
            if found is not None:
                return found
        stack.pop()
        stack_set.discard(node)
        return None

    for start in sorted(pending_set, key=parse_task_id):
        result = dfs(start, [], set())
        if result is not None:
            return result
    # Fallback: surface the pending set itself.
    return sorted(pending_set, key=parse_task_id)


def _slice_layers(
    batches: List[List[str]], max_parallel: int
) -> List[List[str]]:
    """Cap each layer at `max_parallel` by emitting sequential slices."""
    if max_parallel <= 0:
        return batches
    out: List[List[str]] = []
    for layer in batches:
        for i in range(0, len(layer), max_parallel):
            out.append(layer[i : i + max_parallel])
    return out


def _format_text(
    feature_id: str,
    type_: str,
    total: int,
    layer_count: int,
    batches: List[List[str]],
    max_parallel: int,
    warnings: List[str],
) -> str:
    lines: List[str] = []
    cap = "no-cap" if max_parallel <= 0 else str(max_parallel)
    lines.append(
        f"# compute_parallel_batches  feature={feature_id}  "
        f"type={type_}  total_tasks={total}  layers={layer_count}  "
        f"batches={len(batches)}  max_parallel={cap}"
    )
    for w in warnings:
        lines.append(f"# warning: {w}")
    for idx, layer in enumerate(batches, 1):
        lines.append(f"batch {idx}:  " + "  ".join(layer))
    lines.append(
        f"# all {total} task(s) scheduled across {len(batches)} batch(es)."
    )
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    want_ids = set(csv_list(args.task_id))
    want_statuses = set(csv_list(args.status))
    if args.max_parallel < -1:
        sys.stderr.write(
            "compute_parallel_batches.py: --max-parallel must be -1 "
            "(no cap) or a positive integer; "
            f"got {args.max_parallel}.\n"
        )
        return 2
    if args.max_parallel == 0:
        sys.stderr.write(
            "compute_parallel_batches.py: --max-parallel=0 is not "
            "useful (would emit zero-task batches); use -1 for no "
            "cap or 1 to force fully-sequential execution.\n"
        )
        return 2

    try:
        graph, walk_order = _load_tasks(
            args.feature_id,
            args.type_,
            want_ids=want_ids,
            want_statuses=want_statuses,
        )
    except FileNotFoundError as exc:
        sys.stderr.write(f"compute_parallel_batches.py: {exc}\n")
        return 2
    except ValueError as exc:
        sys.stderr.write(f"compute_parallel_batches.py: {exc}\n")
        return 2

    if not graph:
        if args.output == "json":
            payload = {
                "feature_id": args.feature_id,
                "type": args.type_,
                "total_tasks": 0,
                "max_parallel": args.max_parallel,
                "batches": [],
                "warnings": [
                    "no tasks matched the filters; nothing to schedule"
                ],
            }
            sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        else:
            sys.stdout.write(
                "# compute_parallel_batches  no tasks matched the "
                "filters; nothing to schedule.\n"
            )
        return 1

    layers, warnings, cycle = _compute_batches(graph, walk_order)
    layer_count = len(layers)
    batches = _slice_layers(layers, args.max_parallel)
    total = len(graph)

    if cycle is not None:
        if args.output == "json":
            payload = {
                "feature_id": args.feature_id,
                "type": args.type_,
                "total_tasks": total,
                "max_parallel": args.max_parallel,
                "error": "cycle",
                "cycle": cycle,
                "warnings": warnings,
                "batches_drained_before_stuck": batches,
            }
            sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        else:
            sys.stdout.write(
                "# error: cycle detected in depends_on graph\n"
                f"cycle: {' -> '.join(cycle)}\n"
            )
            for w in warnings:
                sys.stdout.write(f"# warning: {w}\n")
        return 3

    if args.output == "json":
        payload = {
            "feature_id": args.feature_id,
            "type": args.type_,
            "total_tasks": total,
            "max_parallel": args.max_parallel,
            "batches": batches,
            "warnings": warnings,
        }
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    else:
        sys.stdout.write(
            _format_text(
                args.feature_id,
                args.type_,
                total,
                layer_count,
                batches,
                args.max_parallel,
                warnings,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
