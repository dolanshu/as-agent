# Step 1. (Optional) Solution

> Part of the [`dev-loop`](../SKILL.md) skill. Read [`../SKILL.md`](../SKILL.md) first for the artefact convention link and the hard-constraints link — this file does NOT repeat them.

Run only if the user opted in during Setup.

Spawn ONE `planner` subagent with `Scenario: solution` (role file: [`harness/agents/planner.md`](../../../agents/planner.md)), dispatched via the IDE Agent/Task mechanism per [`harness/agents/README.md`](../../../agents/README.md). Prompt template (self-contained — appended messages cannot interrupt a running turn):

```
Read harness/common/reference/hard_constraints.md BEFORE any work.
Role definition: harness/agents/planner.md — Scenario: solution.

Feature ID: <feature-id>
Requirement file: <requirement-file>
Paths AI may touch: <allowlist prefixes>

Produce execution/<feature-id>/solution.md per the planner role's
solution-scenario contract:
- Re-read <requirement-file> verbatim (plus docs/requirements/prd.md
  for the REQ-numbered clauses it references).
- Write a mandatory brainstorm-trace section FIRST: divergent
  candidate directions with one-line pros/cons each, before
  converging. (This replaces ntas-ml's external brainstorming skill
  — no external skill dependency in this repo; the trace itself is
  the deliverable that proves divergence happened.)
- Read the allowlisted paths thoroughly — every option must be
  grounded in real symbols and files in THIS repo (src/, testbed/,
  tests/, docs/ as allowlisted).
- Generate at least 3 options, each consistent and complete (covers
  every REQ-numbered clause in the requirement).
- Provide your own judgement on the best option but do NOT pre-pick
  for the user.
- After the artefact is written and verified, finalise with
  git add execution/<feature-id>/solution.md && git commit
  (message explains WHY; skip_when_clean). No push — this repo has
  no remote (hard_constraints block D).
```

After the subagent returns:

1. Show the user the path + a short option summary AND the commit SHA. Verify the working tree is clean (`git status --porcelain`); an uncommitted tree coming back from a subagent is a subagent failure — surface it, do not silently commit for it.
2. Ask the user to pick the final option via the approval gate (single-select, one option per solution label — see [`loop_step_gating.md`](../../../common/reference/loop_step_gating.md)). Record the exact label.
3. Wait for approval before moving to Plan.