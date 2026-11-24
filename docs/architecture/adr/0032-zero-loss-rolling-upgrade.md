<!--
Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-->

# ADR-0032 — Zero-call-loss rolling upgrade: process-level drain correction + instance stickiness

- **Status**: draft — written, not reviewed; **pending maintainer review**. Drafted by the FEAT-001 Pilot A automated doc-only loop (2026-11-24); every Decision item below is a **proposal**, not an adjudicated decision. The candidate direction (①+③ combined) was adjudicated by the maintainer on 2026-11-03 (REQ-NF-19 Status line); this draft carries that direction into a reviewable mechanism design and does not re-open it.
- **Date**: 2026-11-24
- **Decides**: (proposed) the REQ-NF-19 zero-call-loss rolling-upgrade mechanism — candidate ① process-level drain correction + candidate ③ instance stickiness, combined inside the [ADR-0009](0009-issu-draining.md) draining framework; the commitment-boundary value and the toggle shape are proposed here for maintainer adjudication
- **Responds to REQ**: [REQ-NF-19](../../requirements/req-nf-19-zero-loss-rolling-upgrade.md) (registration: [`../../next-release-v1.1-plan.md`](../../next-release-v1.1-plan.md) §3 row 8, referenced as §3-8; batch definition: E17 of [`../../handoff/2026-10-29-r2612-cont-execution-plan.md`](../../handoff/2026-10-29-r2612-cont-execution-plan.md) §6). Upstream REQ-NF-4's 2026-10-12 signed-pass basis ("accepted measured call loss") is **not** re-adjudicated.

## Context

REQ-NF-4 was signed pass on 2026-10-12 on the basis of **accepted measured call
loss**, not "zero loss achieved" (maintainer ruling recorded in
[`../../acceptance/artifacts/m5/2026-10-12/PASS-nf4-rolling-upgrade-accepted-loss-2026-10-12.txt`](../../acceptance/artifacts/m5/2026-10-12/PASS-nf4-rolling-upgrade-accepted-loss-2026-10-12.txt)
and [`../../plan.md`](../../plan.md) §0 decision record 2026-10-12). The measured
facts this ADR builds on (all from that PASS artifact, two independent rounds,
kind cluster `kind-as-m71`, UDP, 5cps × 70s = 350 calls/round, hold 2s, rollout
restart at t≈12s):

1. **Structural in-flight loss of 3.7%–4.0%** — 13/350 and 14/350 calls affected;
   the ~10 in-flight dialogs at switch time are damaged as a whole window
   (5cps × 2s hold ≈ 10 steady-state dialogs), not a random packet-loss rate.
2. **Silent INVITE black hole** (`timeout_invite`, 3 and 4 per round): INVITEs
   issued in the endpoint-removal propagation window (headless DNS A-record TTL
   vs. EndpointSlice removal) reach a dead IP over UDP with no ICMP feedback and
   time out silently; the new replica answers new INVITEs fine (dialog creation
   needs no history), so there is no 5xx.
3. **In-flight dialog teardown loss** (`bye_sip_481` 6/7 + `timeout_bye` 4/3,
   10 unresolved per round): reSIProcate DUM dialog state is process-local with
   no serialize/deserialize API (the long-registered native gap), and the lab
   S-SBC routes per-request by service name with **no dialog affinity** — a BYE
   never reaches the terminating replica that owns the dialog, even while that
   replica is still alive inside the preStop window.
4. **The mechanism gap**: today `preStop` is an opaque `sleep 5`
   (`draining.preStopSleepSeconds`); the process does not know it is draining,
   does not set not-ready, and keeps accepting new dialogs during the
   surge-overlap window. `terminationGracePeriodSeconds=300` only bounds SIGKILL;
   it does not migrate dialog state. Observed switch sequence: new Pod Ready
   ≈3s → old Pod Terminating, endpoint removal concurrent with preStop (no
   ordering guarantee) → SIGTERM ≈8s+.

[ADR-0009](0009-issu-draining.md) already decided that ISSU is **draining, not
in-flight state migration** (stop accepting → in-flight calls complete on the
original process → exit at `active_calls` zero; hard timeout must alert). The
PASS evidence shows the lab deployment does not actually realise the first half
of that semantics at shutdown initiation. REQ-NF-19 (direction adjudicated
2026-11-03: candidates **① + ③ combined**) is the zero-loss enhancement feature
that closes this gap; per §3-8's start-up flow nothing may be implemented before
this carried ADR lands.

## Decision (draft proposals — pending maintainer review)

1. **Candidate ① — process-level drain correction.** On shutdown initiation the
   process first enters not-ready / stops accepting new dialogs, then waits for
   in-flight dialogs to complete; the drain wait window must be ≥ the longest
   tolerated call duration (the commitment boundary, item 4). The opaque
   `preStop sleep` is replaced by a process-aware sequence: preStop notifies the
   process to start draining (not-ready + refuse new dialogs) **before** the
   endpoint-removal propagation wait, so no new dialog lands on the terminating
   replica during the surge-overlap window. This stays inside ADR-0009's two-half
   mechanism: orchestration (`preStop` + `terminationGracePeriodSeconds`) gives
   the time window; the kernel (`ProcessShell.request_terminate()` /
   `run_until_drained()`, `ShellConfig.drain_timeout_seconds`) gives the draining
   behavior. No new state-migration path is introduced.
2. **Candidate ③ — instance stickiness.** In-dialog requests of a dialog owned
   by the terminating instance are routed back to that instance until it exits:
   the instance carries an instance identifier in Contact/Record-Route (or an
   equivalent mechanism to be detailed in HLD/LLD after this ADR is accepted).
   **Required upstream cooperation (explicit)**: the routing element must route
   in-dialog requests by the instance identifier (Contact/Record-Route host)
   rather than re-resolving the service name per request. The lab S-SBC routes
   per-request by service name with no dialog affinity — a recorded boundary of
   the 2026-10-12 evidence — so the lab harness must be taught the affinity rule
   for verification, and real-operator S-SBC affinity behavior remains an
   external unknown (see §Evidence boundary and external unknowns).
3. **Framework preserved.** No dialog-state serialization or migration between
   processes (ADR-0009; REQ-NF-19 acceptance criterion 6). [ADR-0023](0023-redis-call-state-checkpoint.md)
   remains `proposed` and is unaffected; any future move to state externalization
   goes through ADR-0009 Decision ⑤'s re-review clause (new ADR, never silent).
4. **Commitment boundary — proposed value, pending maintainer adjudication.**
   REQ-NF-19 §Commitment boundary deliberately leaves the concrete value to the
   maintainer in this carried ADR. This draft **proposes** max drain wait =
   **300 s**, aligned with the current `terminationGracePeriodSeconds=300`
   (PASS-nf4 measured topology), as a **per-deployment-configurable** value
   (REQ-NF-19 acceptance criterion 4) delivered through the
   [ADR-0006](0006-config-governance.md) versioned-config pipeline that
   [ADR-0020](0020-feature-capability-gating.md) reuses (proposed config surface:
   the existing `draining.*` values family / `ShellConfig.drain_timeout_seconds`
   binding — exact key to be fixed in HLD/LLD). A "long call" whose remaining
   lifetime exceeds this bound still terminates when the instance exits —
   outside the zero-loss commitment, exactly as REQ-NF-19 defines. **The value
   and its configurability are proposals; the maintainer adjudicates them before
   implementation.**
5. **Drain-expiry failure mode is observable, never silent.** When the drain
   window expires with a call still alive, the forced exit emits a structured
   event / log record identifying the abandoned dialog(s) and raises an alert
   (ADR-0009 Decision ④: forced exit on timeout must be alerted; REQ-NF-19
   acceptance criterion 7).
6. **Toggle adjudication (ADR-0020 four questions — draft proposal).**
   - *Is a switch needed?* Yes — the capability changes shutdown and routing
     behavior; start/stop/canary/rollback at the customer site requires a gate.
   - *Default state*: **default off** (proposal). Off takes the existing
     ADR-0009 default path (today's draining behavior); no new off-state
     external behavior branch.
   - *Canary plan* (proposal): the switch is a class of versioned config in the
     ADR-0006 change pipeline (change-order → approval → write PG → canary
     distribution → rollback); first canary in the kind lab harness reproducing
     the M5 topology, then per-deployment rollout.
   - *Removal condition* (proposal): the release in which zero-loss
     drain+stickiness becomes the only supported upgrade path and the legacy
     opaque-sleep path is deleted; the switch is removed in that same release
     (guard against switch debt).
   - Both on/off states are tested (REQ-NF-19 acceptance criterion 5; AGENT.md
     §3.4/§6).

### REQ-NF-19 acceptance-criteria mapping (criteria are draft until this ADR is finalised)

| REQ-NF-19 criterion | Carried by |
|---|---|
| 1 — 0 affected calls within boundary, ≥2 independent rounds, M5 topology | Decision 1+2 (mechanism); verification design lands in HLD/LLD + acceptance items after adjudication |
| 2 — no new dialogs on terminating replica after shutdown initiation | Decision 1 (process-aware not-ready before propagation wait) |
| 3 — teardown completes on the owning replica (BYE answered 200 there) | Decision 2 (instance stickiness + upstream cooperation) |
| 4 — boundary is a decided, per-deployment-configurable value in this ADR | Decision 4 (proposed 300 s, configurable via ADR-0006 pipeline; pending adjudication) |
| 5 — toggle-adjudicated under ADR-0020, all three parts, on/off tested | Decision 6 |
| 6 — ADR-0009 framework preserved, no serialization/migration | Decision 3 |
| 7 — drain-expiry failure mode defined and observable | Decision 5 |

## Consequences

### Positive

- The two measured loss mechanisms are each closed by a named mechanism: the
  INVITE black hole by process-aware not-ready at shutdown initiation (①), the
  teardown loss by instance stickiness during the drain window (③).
- The design stays inside the accepted ADR-0009 framework — no serialization
  format, no version-compatibility matrix, no state-movement consistency window.
- The commitment boundary becomes an explicit, configurable, adjudicated value
  instead of an implicit property of `preStop sleep 5`.

### Negative / accepted (draft — for maintainer review)

- **Release window lengthens**: the drain wait lower bound is the longest
  remaining in-flight call duration (ADR-0009 consequence, unchanged).
- **Capacity dips during drain**: draining replicas hold slots without accepting
  new traffic (ADR-0009 consequence, unchanged; no capacity figures claimed).
- **Upstream cooperation is a hard dependency**: without an affinity-honoring
  routing element, stickiness cannot deliver criterion 3; the lab S-SBC must be
  taught the rule, and real-operator behavior is unverified (§Evidence boundary).
- **Calls beyond the boundary still terminate at forced exit** — outside the
  zero-loss commitment by REQ definition; made observable and alerted (Decision 5),
  never silent.

## Evidence boundary and external unknowns

The 2026-10-12 evidence base is **UDP-only, kind single-node, test CA (not
operator PKI), simulated S-SBC** (PASS-nf4 §当前 release 接受的范围与边界;
REQ-NF-19 §Explicitly not selected / not claimed). TCP/TLS failure modes
(connection RST) are **not extrapolated**. Real-operator S-SBC dialog-affinity /
failure-rerouting behavior is an **external unknown** (X1/D-1 class of external
dependencies): the production effectiveness of Decision 2 is conditional on that
external cooperation and must be re-verified against the actual routing element
before any zero-loss claim is signed. Call counts in the evidence are run values,
not capacity figures or SLA.

## Alternatives considered

| Option | Why not |
|---|---|
| Candidate ② — S-SBC transparent bridge + StateStore dialog-state externalization | **Not selected by the maintainer adjudication 2026-11-03** (REQ-NF-19 §Explicitly not selected); [ADR-0023](0023-redis-call-state-checkpoint.md) remains `proposed` and unaffected. Largest engineering surface; requires the reSIProcate serialize/deserialize gap to be closed and re-opens ADR-0009 via its Decision ⑤ — not this feature's path. Not re-litigated here. |
| Candidate ④ — maintenance window / quiesce | **Not selected as the mechanism** by the same adjudication; may remain an operations-documentation note outside REQ-NF-19. Avoids the loss by avoiding traffic, not by upgrading in service. |
| Drain-only (① without ③) | Residual teardown loss: the PASS evidence shows BYEs fail even while the old process is alive inside preStop, because the S-SBC re-routes by name. Without stickiness, criterion 3 cannot hold. |
| Stickiness-only (③ without ①) | Residual INVITE black hole: without process-aware not-ready at shutdown initiation, new dialogs still land on the terminating replica during the surge-overlap window and the propagation-window UDP black hole remains; criterion 2 cannot hold. |

## Evidence

- PASS artifact (maintainer adjudication 2026-10-12, loss mechanisms, candidates A–D):
  [`../../acceptance/artifacts/m5/2026-10-12/PASS-nf4-rolling-upgrade-accepted-loss-2026-10-12.txt`](../../acceptance/artifacts/m5/2026-10-12/PASS-nf4-rolling-upgrade-accepted-loss-2026-10-12.txt)
- Original failure drill (FAILCLOSED, two rounds, raw harness records — not pass evidence):
  [`../../acceptance/artifacts/m5/2026-10-12/FAILCLOSED-nf4-rolling-restart-inflight-loss-2026-10-12.txt`](../../acceptance/artifacts/m5/2026-10-12/FAILCLOSED-nf4-rolling-restart-inflight-loss-2026-10-12.txt)
- Review finding B3-02: [`../../reviews/m8-batch3-kind-sim-evidence-review-2026-10-12.md`](../../reviews/m8-batch3-kind-sim-evidence-review-2026-10-12.md)
- REQ-NF-4 signed-pass decision record: [`../../plan.md`](../../plan.md) §0 (2026-10-12)
- v1.1 registration row: [`../../next-release-v1.1-plan.md`](../../next-release-v1.1-plan.md) §3 row 8 (§3-8)
- Execution-plan batch definition: [`../../handoff/2026-10-29-r2612-cont-execution-plan.md`](../../handoff/2026-10-29-r2612-cont-execution-plan.md) §6 E17
- Pilot A execution record: [`../../handoff/2026-11-24-feat-001-adr-0032-pilot-a.md`](../../handoff/2026-11-24-feat-001-adr-0032-pilot-a.md)
  (forward reference within this pilot: the handoff is landed by task T03 later in
  the same loop; link resolution is re-verified there before the round is archived)

## Related

- [ADR-0009](0009-issu-draining.md) — framework preserved (draining, not migration); this ADR supplies the shutdown-initiation correction and the routing affinity its lab deployment lacked; Decision ⑤ re-review clause untouched.
- [ADR-0020](0020-feature-capability-gating.md) — toggle discipline (Decision 6 proposal follows its four questions).
- [ADR-0006](0006-config-governance.md) — versioned-config pipeline reused for the boundary value and the toggle (proposal).
- [ADR-0023](0023-redis-call-state-checkpoint.md) — remains `proposed`, unaffected (candidate ② not selected).
- [ADR-0002](0002-per-usecase-process-state-redis.md) / [ADR-0010](0010-autoscaling-hpa-downscale-guard.md) — runtime model and downscale guard; unchanged (downscaling stays subject to the same draining constraint).
- [ADR-0019](0019-sip-stack-selection.md) §4 E5 / §7 K6 — the state-serializability re-review trigger; untouched by this draft.
- [`../system-architecture.md`](../system-architecture.md) §6.2 — **no sync performed by this draft**: §0 ledger registration and any architecture-doc update wait for maintainer acceptance of this ADR (pending write-back list in the Pilot A handoff).