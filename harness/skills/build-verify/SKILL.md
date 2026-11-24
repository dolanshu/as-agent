---
name: build-verify
description: Runs the as-agent-loop verification chain (make gate → gate-strict → chart-check → alert-check → test-e2e → m2-native, plus the integration side-chain) with honest environment prerequisites, known-issue attribution, and the four-layer evidence discipline (verdict-named files, measured environment names, conclusion triples). Use when a task DoD, a loop step, or the user asks to verify a change, produce acceptance evidence, or confirm the gate baseline.
disable-model-invocation: true
---

# build-verify

The verification chain every acceptance conclusion in this repo must ride on. Each step below gives the command, the expected result, the environment prerequisites, and the failure handling. Conclusions are recorded as evidence triples, never as bare prose.

WHY: ported from the 3rdparty-as verification discipline (AGENT.md §9 gate, the four-layer evidence mechanism guarded by `tests/test_evidence_discipline.py`, ADR-0018) into a harness skill so dev-loop implementer/fixer DoDs and orchestrator summaries reference ONE canonical chain instead of re-describing commands per task.

# Iron rules (binding — extend, never replace, the hard constraints)

→ [`hard_constraints.md`](../../common/reference/hard_constraints.md) (blocks A/B/C/D all bind). Loop-specific extras:

1. **Design for failure.** Every verification is designed to be able to FAIL: a check that cannot fail is not a check. Prefer the production-code fix over loosening an assertion; **weakening, deleting, or skipping an assertion to get green is forbidden** (block B). The `make gate` four-step definition is immutable.
2. **Skip is never green.** A skipped test, a missing container, an unreachable tool is recorded as exactly that — with the environment named — never presented as pass. `FAILCLOSED` is the deliberate "refuse rather than guess" verdict, not a pass.
3. **A conclusion covers ONLY what actually ran.** Never present a local re-run as stronger verification than it is (e.g. `make gate` says nothing about e2e or native).
4. **Known issues stay honestly attributed.** The TCP/TLS e2e segfault ([`docs/known-issues/2026-11-03-e2e-tcp-tls-segfault.md`](../../../docs/known-issues/2026-11-03-e2e-tcp-tls-segfault.md), Open, P1, pre-existing) affects ONLY `transport == tcp|tls` e2e cases — never attribute it to the change under test, and never attribute a change's failure to it. UDP e2e, `make gate`, `make gate-native` are unaffected by it.

# Environment naming (measured, not typed)

- Name the machine from [`docs/environments.md`](../../../docs/environments.md) (registered row, e.g. `dev-win03ib7niepf0`). Refresh/measure with `tools/env-probe.sh --markdown` (read-only; ✅ 具备 / ❌ 缺失 / ⚠ 装了但不可用 — installed ≠ working). Anonymous 「本机无 helm/kubectl/kind/promtool」 phrasing is forbidden in live prose (guarded by `tests/test_evidence_discipline.py`).
- helm / kubectl / kind / promtool live in `tools/bin` on the registered dev environment; missing tools are remedied via `tools/bootstrap-infra.sh` (`--dry-run` / `--help` first) — a missing tool is a recorded FAILCLOSED prerequisite, not a silent skip.
- Integration containers (docs/environments.md §7): canonical PG `as-m4b8-dev-postgres-1` on host port **55432** (`deploy/compose/compose.yml`, `make test-integration-compose` → `AS_PG_TEST_DSN`); d10 redis `as-redis-test` on **6379**; 55433/55434 are logical-replication acceptance only. Check container liveness before the integration chain and record the actual state.

# The verification chain (run in this order; each step lands its own evidence)

| # | Step | Command (repo root) | Expected result | Environment prerequisites |
|---|---|---|---|---|
| 1 | gate | `make gate` | lint (`ruff format --check` + `ruff check`) + type (`mypy`) + layer ① (`pytest -m "unit or contract" -q`) all green; **0 failed always**; expected passed/skipped tally is DYNAMIC — take the most recent PASS gate evidence on the current HEAD lineage as baseline and predict the drift per Evidence protocol item 5 (WHY(F9): a hardcoded tally goes stale as evidence files accrue) | uv-managed deps only; no containers, no native |
| 2 | gate-strict | `make gate-strict` | gate green PLUS `scripts/check_adr_annotations.py` clean (REQ-G-3 ADR annotation scan, ADR-0015) | same as gate |
| 3 | chart-check | `make chart-check` | `deploy/helm/scripts/chart-check.sh` — helm lint + template guards pass | helm 3.x (`tools/bin`); missing helm → FAILCLOSED, never skip-as-green |
| 4 | alert-check | `make alert-check` | `promtool check rules deploy/alerts/as-alerts.yaml` → `SUCCESS: N rules found` | promtool (`tools/bin`); the target exits 1 with an explicit message when promtool is absent — record that as FAILCLOSED prerequisite evidence |
| 5 | test-e2e | `make test-e2e` | `uv run pytest -m e2e -q` (`tests/e2e/`) — full call flows over the PRODUCT stack (`_resip_runtime` via `ResipRuntimeListener`, production `decide()` seam) | **native extension REQUIRED**: build first with `make m2-platform-resip-build`. A missing `_resip_runtime` **FAILS, never skips** (A4-2 policy in `tests/e2e/test_sip_first_edition.py`). TCP/TLS cases are subject to the known-issue segfault — record per rule 4 |
| 6 | m2-native | `make m2-native` | `m2-native-restore` → `m2-native-build` → `m2-native-smoke` via `testbed/simulators/resip-probe/scripts/m2-native.sh` — vendor restore, cmake build, probe smoke all green | cmake + C++ toolchain + vendor source prerequisites per the script; record each sub-step's exit code |

Side-chains (run when the task DoD names them; same evidence rules):

- **integration**: `make test-integration` (simulated peers) or `make test-integration-compose` (canonical PG on 55432). d10 redis integration needs `as-redis-test` on 6379. A missing container produces skips — record the skip count AND the container state honestly; "integration green" may only be claimed for what actually ran against live containers.
- **gate-native**: `make gate-native` = `m2-platform-resip-build` then `AS_REQUIRE_NATIVE_EXTENSIONS=1 make gate` — layer ① with the native extension REQUIRED (`src/platform/tests/native_extensions.py` flips skip→fail under that env var). Use when the change touches the native seam.
- **perf**: `make test-perf` is NEVER part of the commit gate.

Stop-or-continue policy: step 1 red blocks every later step's *pass claim* (fix the source first — iron rule 1); steps 3–6 are independent of each other, so a FAIL in one does not excuse skipping the others — run the whole chain the DoD names and record each verdict separately.

# Evidence protocol (four-layer mechanism — guarded by tests/test_evidence_discipline.py)

1. **The file name is the verdict.** Every evidence file lands under `docs/acceptance/artifacts/<批次>/<日期>/` named per the guarded regex:

   ```
   ^(PASS|FAILCLOSED|FAIL)-[a-z0-9-]+(-sample)?-\d{4}-\d{2}-\d{2}\.txt$
   ```

   - `PASS-` — a green run (record the command, the environment name, the full relevant stdout incl. the tally).
   - `FAIL-` — the command ran and exited non-zero (record exit code + actual error output).
   - `FAILCLOSED-` — deliberate refusal rather than guessing (missing prerequisite, unreachable tool; record what was refused and why).
   - **FAIL/FAILCLOSED bodies MUST be non-empty actual transcripts** — an empty verdict file is a claim, not evidence (guarded).
   - `-sample` suffix marks a sampled/partial run; never let a sample stand in for the full chain.
2. **A machine has a name.** Every transcript header names the environment from `docs/environments.md` (measured via `tools/env-probe.sh --markdown`), plus the date and the exact command.
3. **A status claim is a triple**: (conclusion, evidence file, date). Every "verified/pass/blocked" sentence in a report, DoD check, or loop summary names its evidence file and date. A conclusion without its evidence file is not a conclusion.
4. **Index honesty.** Any index/README listing evidence files must label every `FAIL-`/`FAILCLOSED-` row **"Not pass evidence"** in the same table row (guarded for the m5 index; apply the convention to every batch index you write).
5. **Tally self-reference — land evidence FIRST, predict the count, then run gate.** WHY(F7/F13): `tests/test_evidence_discipline.py` parametrizes 2 cases per evidence file, so the act of landing new evidence itself changes the gate tally — a tally quoted before landing is always stale. Procedure: ① land the evidence file(s) first (verdict name + measured environment header + body per items 1–2, with the PREDICTED tally: baseline from the latest PASS gate evidence on the current HEAD lineage + 2 × number of evidence files added since that baseline); ② run `make gate`; ③ append the measured tally to the evidence body and compare against the prediction — any mismatch must be explained (extra/removed evidence files, genuinely new tests), never ignored. **0 failed is mandatory regardless of the passed count**; a green gate with an unexplained drift is not a clean PASS.

Historical evidence under `docs/acceptance/**`, `docs/handoff/**`, `docs/reviews/**` is append-only — never delete, move, or rewrite it (block B); corrections are new dated files/appendices.

# Procedure (per invocation)

1. Read the task DoD / orchestrator request; determine which chain steps + side-chains are in scope. Do NOT silently narrow the chain.
2. Measure the environment: `tools/env-probe.sh --markdown`; check container liveness if integration is in scope. Record prerequisites actually present/missing.
3. Run each in-scope step from the repo root, capturing full stdout/stderr + exit code. On failure: diagnose; fix the underlying source when the failure is on the active change's scope (never weaken assertions); re-run. Out-of-scope/pre-existing failures → record FAIL with honest attribution (known issue or base-commit breakage) and surface as a blocker.
4. Land one evidence file per step per verdict under `docs/acceptance/artifacts/<批次>/<日期>/` (batch = the feature/acceptance batch id, e.g. `e18`; date = run date). Update the batch index with the triple + "Not pass evidence" labels where required.
5. Commit the evidence with explicit paths (`git add docs/acceptance/artifacts/<批次>/<日期>/ …`), message explaining WHY; no push (block D). Source fixes follow the implementer/fixer commit discipline.
6. Report the chain table: step / verdict (PASS|FAIL|FAILCLOSED) / evidence file / date / environment / one-line note. State explicitly which steps were NOT run and why — the conclusion covers only what ran (iron rule 3).

# Strict Forbiddens

- Weakening/deleting assertions, reordering gate steps, or editing the Makefile gate definition to get green.
- Presenting skips, samples, missing-prerequisite refusals, or known-issue failures as pass — or blaming them on the change under test.
- Bare "verified" prose without the (conclusion, evidence file, date) triple; anonymous 「本机」 machine claims; hand-typed environment rows.
- Empty FAIL/FAILCLOSED files; PASS-prefixed files recording failures; rewriting historical evidence.
- Running perf as a commit gate; claiming e2e coverage from a run without the native product stack.