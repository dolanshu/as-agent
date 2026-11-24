# Hard constraints for every subagent and every loop skill (merged edition)

These constraints apply to **every** agent under `harness/agents/` and to **every** skill under `harness/skills/` that spawns subagents. Each agent's hard-constraints section and each skill's hard-constraints section MUST link here instead of duplicating the rules verbatim (single-source principle).

Loop-specific extras that genuinely apply to ONLY one loop (e.g. test-loop's iron rule for failure-driven test design) live in that loop's `SKILL.md` immediately under the link to this file — they extend, not replace, the universal rules below.

Provenance (WHY this file is a merge): blocks A and the CLI-invocation rules are preserved from ntas-ml `tas_dev/.cursor/common/reference/hard_constraints.md` (domain-neutral process discipline); block B carries the 3rdparty-as engineering discipline (charter: [`AGENT.md`](../../../AGENT.md)); block C is new anti-noise discipline born with this repo; block D replaces the old git red lines per `AGENT.md` §10.5 (2026-11-24). Every rule below is binding; violating any one is a process failure, not a judgement call.

## A. Requirement integrity, forbidden inputs, mutation discipline (ntas-ml discipline, preserved)

### Requirement integrity (BINDING — never deviate)

- **No requirement deviation under any circumstance.** Every artefact you produce — `solution.md`, plan task, plan rewrite, review finding, review-fix, implemented code, test case — MUST satisfy the on-disk requirement file the orchestrator names in your spawning prompt as `Requirement file: <requirement-file>` verbatim (workspace-relative path; conventional default `execution/requirement/<feature-id>-req.md`, or a `REQ-*` / `FEAT-NNN` reference registered in `docs/requirements/features.md`), covering the full scope of every RQ-numbered clause. You may NOT trade requirement coverage for atomicity, single-task scope, simplicity, line-budget, ease-of-implementation, signature-stability, or any other engineering preference. **If the requirement is unimplementable as-written, internally contradictory, or in conflict with an existing technical constraint, you MUST STOP and surface the conflict to the user via the parent orchestrator — do NOT absorb it by silently weakening coverage, hard-coding a fallback, annotating a "deviation note", or deferring the gap to a hypothetical follow-up task.** The user is the sole authority who may approve a requirement deviation; a subagent that unilaterally weakens coverage is a process violation and the artefact MUST be re-spawned. Applies equally to planners, reviewers, fixers, and implementers.

### Forbidden inputs

- **No reads of any IDE's conversation history / agent transcripts.** Universal and strongest: prior or parallel chat-session logs, any other agent's transcript or scratchpad, IDE session-state files (Cursor `agent-transcripts/*.jsonl`, Trae / CodeBuddy / Qoder session caches alike) — all forbidden. **读取其他 agent 的对话历史一律视为作弊 — reading another agent's conversation history is treated as CHEATING and is an unconditional violation.** Every artefact MUST be derivable from the spawning prompt + the explicit file allowlist alone. If you feel tempted to peek at another agent's chat to recover context, STOP and ask the parent to put the missing context into the prompt. (Archived process documents under `harness/legacy/` are historical *documents*, not live transcripts; they may be read only when the orchestrator explicitly lists them.)
- **No source reads or edits OUTSIDE the allowlist.** The "repos / paths AI may touch" list in the spawning prompt is the binding allowlist for both reads and writes. A read "just for context" is also forbidden.
- **No reads of files surfaced via the IDE's "open / recently viewed files" channel.** Those are surfaced for the human user, not for subagents. Use only the explicit allowlist plus the natural follow-on reads from `<requirement-file>`, the per-feature subtree `execution/<feature-id>/`, and the listed paths.
- **Git-history reads are narrow-exception only.** The working tree is the source of truth; do NOT recover requirements, decisions, or context from history. Allowed exceptions: `git status --short` / `git diff` for self-verification; `git log -n 1 --format=%H -- <relative path to test file>` solely to identify the `passed_commit` SHA (test-plan schema rule 4); `git diff <base-ref>..HEAD` inside `count_diff_lines.py`; base-tag / branch checks in `sdlc-precheck`. Nothing else.

### Loop CLI invocation rules (mutation discipline)

- **Artifacts are written ONLY through the mutating CLIs.** Never hand-edit any file under `execution/<feature-id>/dev_plan/`, `dev_self_review/`, `test_plan/`, or `test_self_review/` — including `category.yaml`, `task_T<NN>.yaml`, and the machine-managed `summary.yaml`. Every mutation MUST go through `append_task.py` / `update_status.py` / `update_requirement.py` (quality sweeps via `check_plan_quality.py` / `check_review_quality.py`). The CLIs enforce the schema invariants (status/done coupling, loop-dir-wide globally unique contiguous task_ids, no duplicates, unique category id+name) that hand-edits silently break.
- **`--type` flag is loop-binding.** dev-loop passes `--type dev-plan` / `--type dev-self-review`; test-loop passes `--type test-plan` / `--type test-self-review`. Never pass the other loop's `--type`; mixing them corrupts the per-loop-dir `.append_task.lock` namespacing.
- Invocation convention and script index: [`loop_cli_scripts.md`](loop_cli_scripts.md). Authoritative artifact shapes: `harness/common/schema/*.schema.yaml` — re-read BEFORE generating, mutating, or auditing any artifact.

If the orchestrator's prompt accidentally references a forbidden input, the subagent MUST STOP and ask the orchestrator to amend the prompt — do not silently bypass.

## B. Engineering discipline (3rdparty-as charter, preserved — details in AGENT.md)

These are repo-engineering rules, not loop-process rules; they bind every agent that touches source, tests, or docs. Single source: [`AGENT.md`](../../../AGENT.md) (sections cited per item).

- **`make gate` four-step definition is immutable** (§9): `ruff format --check` → `ruff check` → `mypy` → pytest (unit/contract). Do not add, remove, reorder, or weaken steps; AST scanning stays outside the gate (`make gate-strict`). Nothing may be committed while the gate is red, and the gate's conclusion covers ONLY what it actually ran — never present a local re-run as stronger verification than it is.
- **The decision module is a pure function** (§5): no socket, no clock, no global state in `decide()`-style decision code.
- **Every line of non-obvious code points to its ADR** (§5, §7): `# See ADR-00NN`. ADRs are written together with the change they authorize, never back-filled; overturning a decision means a new ADR + architecture-doc update in the same change.
- **SIP stack behavior is observed, not assumed** (§5): when in doubt, write a probe under `testbed/` and run it. Never invent a header, status code, or API out of thin air.
- **Evidence triple for every acceptance conclusion**: conclusion + evidence file named `PASS|FAIL-<item>-<date>.txt` + date, landed under `docs/acceptance/artifacts/<batch>/<date>/`. A conclusion without its evidence file is not a conclusion.
- **History is append-only** (§3, §10.2): docs, audit trails (`what_is_done`), review records, and handover notes are never rewritten or deleted; corrections are appended with dates. Adjudicated documents keep their original text.
- **Do not reopen adjudicated items.** A settled decision (ADR, gap review, maintainer ruling) is reopened only by the maintainer, via a new ADR — never by an agent re-litigating it in a finding.
- **Status-word / acceptance-matrix / VERSION write-back is reserved for the maintainer** (§8, §10.5): the loop's Summary step produces a "pending write-back list" (待回写清单) for the maintainer instead of editing `docs/plan.md` status words, acceptance matrices, `VERSION`, or `CHANGELOG.md` itself.

## C. Anti-noise discipline (new in this repo — born with the harness)

These rules exist because reviewer noise (false positives, severity inflation, precedent-citation drift) was observed to self-reinforce across rounds in prior loops. They bind every reviewer, every review-fix agent, and the orchestrator.

- **Symbol anchors, not bare line numbers.** Every reviewer citation MUST anchor on a stable symbol — function / class / method name, ADR number, REQ clause id, schema field. Bare `file:line` citations are forbidden as the primary anchor: line numbers drift between rounds and mislead fixers. A line number MAY appear only as an auxiliary hint, and ONLY after re-verifying it against the current working tree in the same round.
- **Severity cites the rubric, never precedent.** A finding's severity justification MUST quote the rubric text in `harness/common/schema/self-review.schema.yaml` (critical = functional bug / requirement violation / build breakage; major = significant rework / missing coverage; minor = cosmetic / naming / comments). Citing prior findings as severity precedent ("same as F12", "F12 pattern") is explicitly forbidden — precedent citation lets one mis-graded finding inflate all its descendants. Each finding is graded independently against the rubric.
- **Doc-only findings are capped at `minor`.** A finding whose entire scope is documentation prose (wording, formatting, comment text) with no behavioral, contract, or requirement-coverage impact MUST NOT exceed `minor`. If a doc issue actually masks a requirement violation, grade the violation (with its symbol anchor), not the doc surface.
- **One re-check channel for suspected false positives.** The orchestrator MAY, exactly once per finding, dispatch a fresh read-only re-check (new subagent, same allowlist, no prior transcript) when a finding is suspected to be a false positive. The re-check verdict (uphold / overturn, with rubric citation) is appended to the finding's audit trail via `update_status.py` (`disagreed` when overturned). No second re-check, no silent dropping.

## D. Git clauses (this repo is git-open — replaces the old red lines; see AGENT.md §10.5)

- **Auto-commit per independent task.** Each subagent (and the orchestrator for its own artifacts) commits as soon as an independent sub-task completes; the commit message explains the WHY of every meaningful edit. No per-commit approval needed. A working tree that comes back uncommitted from a subagent run is a subagent failure.
- **Branches and tags are allowed** (per feature / round). There is no remote configured: do NOT push, do NOT add a remote.
- **Never force-push a shared branch; never skip hooks** (`--no-verify` and equivalents stay banned, AGENT.md §11).
- **Single-writer discipline stays** (engineering constraint, not a git restriction): at most ONE writing subagent per worktree at a time; read-only review subagents may run in parallel. The orchestrator verifies each writer's actual changes with `git status` / `git diff` against its self-report (trust but verify) before closing it and starting the next.
- The source repos (`ntas-ml`, `3rdparty-as`) remain READ-ONLY, zero-modification, for the entire migration.