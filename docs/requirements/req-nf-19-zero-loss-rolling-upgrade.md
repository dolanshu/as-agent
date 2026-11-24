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

# REQ-NF-19: zero-call-loss rolling upgrade (drain + instance stickiness)

> **Status:** direction adjudicated by the maintainer 2026-11-03 — candidates **① (process-level drain correction) + ③ (instance stickiness)** combined; **implementation NOT started** (maintainer instruction: create the feature document first); this REQ is the acceptance target, criteria are draft until the carried ADR finalises them
> **Feature ID:** FEAT-001 — first entry of the FEAT-NNN feature pipeline (registered in [features.md](features.md) of this directory); a new namespace, distinct from the exhausted M8/v1.1 `F-NN` series (F-1 … F-16)
> **Carried ADR:** to be drafted (planned number ADR-0032; nothing may be implemented before it lands per the start-up flow of [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3-8)
> **Source:** [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3-8 (v1.1 project-initiation class); E17 of [`../handoff/2026-10-29-r2612-cont-execution-plan.md`](../handoff/2026-10-29-r2612-cont-execution-plan.md) §6
> **PRD index:** not yet registered — declaring REQ-NF-19 in `prd.md` requires a row in `m8-test-plan-matrix.md` (frozen M8 counts); left to the maintainer to authorise
> **Upstream REQ:** REQ-NF-4 (ISSU support) — this is its zero-loss enhancement feature, not a re-adjudication of REQ-NF-4's signed-pass basis

## Business description

REQ-NF-4 was signed pass on 2026-10-12 on the basis of "accepted measured call loss":
structural in-flight loss of **3.7%–4.0%** across the rollout-restart window (UDP, kind,
two independent rounds, 13/350 and 14/350 calls affected; each round a structurally
damaged whole window — the ~10 in-flight dialogs at switch time — not a random packet
loss rate). Two loss mechanisms were recorded in the evidence:

1. **Silent INVITE black hole** (`timeout_invite`, 3 and 4 per round): INVITEs issued in
   the endpoint-removal propagation window (headless DNS A-record TTL vs. EndpointSlice
   removal) reach a dead IP over UDP with no ICMP feedback and time out silently; the
   new replica answers new INVITEs fine (dialog creation needs no history), so there is
   no 5xx — the loss is silent.
2. **In-flight dialog teardown loss** (`bye_sip_481` 6/7 + `timeout_bye` 4/3, 10
   unresolved per round): reSIProcate DUM dialog state is process-local with no
   serialize/deserialize API (the long-registered native gap), so a dialog established
   on the terminating replica cannot be served by the new replica, and the lab S-SBC —
   which routes per-request by service name with no dialog affinity — never sends the
   BYE back to the replica that owns the dialog.

This REQ defines the enhancement feature that targets **zero call loss** during rolling
upgrades. Direction adjudicated 2026-11-03: **candidates ① + ③ combined**, which stays
inside the [ADR-0009](../architecture/adr/0009-issu-draining.md) framework ("ISSU is
draining, not in-flight state migration") — no dialog-state externalization, no
process-state migration.

## Direction scope (adjudicated)

### Candidate ① — process-level drain correction

On shutdown initiation, the process first enters not-ready / stops accepting new
dialogs, then waits for in-flight dialogs to complete; the drain wait window must be
≥ the longest tolerated call duration. This eliminates the INVITE black hole and the
short-call teardown loss. Note the mechanism gap recorded in the PASS evidence: today
`preStop` is an opaque `sleep 5` — the process does not know it is draining, does not
set not-ready, and keeps accepting new dialogs during the surge-overlap window.

### Candidate ③ — instance stickiness

In-dialog requests of a dialog owned by the terminating instance are routed back to
that instance until it exits (candidate mechanism: an instance identifier in
Contact/Record-Route or equivalent), covering teardown loss during the drain window.
The design must state explicitly what cooperation is required from the upstream routing
element, given that the lab S-SBC routes per-request by service name with no dialog
affinity (a recorded boundary of the 2026-10-12 evidence).

## Commitment boundary (decided value to be adjudicated)

"长呼叫" (a long call) is defined here as a call whose remaining lifetime exceeds the
drain wait upper bound; such calls still terminate when the instance exits — they are
outside the zero-loss commitment. The concrete boundary value (max drain wait / max
tolerated call duration) is **deliberately not fixed by this REQ** and must be
adjudicated by the maintainer in the carried ADR before implementation (same pattern as
the RPO/RTO gating of REQ-NF-18).

## Explicitly not selected / not claimed

- Candidate ② (S-SBC transparent bridge + StateStore dialog-state externalization) is
  **not selected**; [ADR-0023](../architecture/adr/0023-redis-call-state-checkpoint.md)
  remains `proposed` and is unaffected by this REQ.
- Candidate ④ (maintenance window / quiesce) is not selected as the mechanism; it may
  remain an operations-documentation note outside this REQ.
- Calls longer than the commitment boundary are **not** covered.
- The 2026-10-12 evidence is UDP-only, kind single-node, test CA, simulated S-SBC;
  TCP/TLS failure modes (connection RST) are not extrapolated, and real-operator S-SBC
  affinity behavior is an external unknown (ties to the X1/D-1 class of external
  dependencies).

## Acceptance criteria (draft — finalised with the carried ADR)

1. Rolling upgrade under sustained SIP traffic reproducing the M5 topology (kind
   harness of E14; call-load 5cps, hold, rollout restart; ≥2 independent rounds):
   **0 affected calls** within the commitment boundary — 0 `timeout_invite`,
   0 `bye_sip_481`, 0 `timeout_bye` for calls within the boundary.
2. During drain, the terminating replica receives **no new dialogs** after shutdown
   initiation and before endpoint removal (observable: new INVITEs land only on
   new-version replicas during the overlap window).
3. Teardown of in-flight dialogs owned by the terminating replica completes **on that
   replica** (instance stickiness observable: BYE reaches the terminating instance
   during the drain window and is answered 200).
4. The commitment boundary (max drain wait / max tolerated call duration) is a decided,
   per-deployment-configurable value recorded in the carried ADR.
5. Drain and stickiness behavior is toggle-adjudicated under
   [ADR-0020](../architecture/adr/0020-feature-capability-gating.md) with all three
   parts (default state, canary, removal condition); both on/off states are tested
   (`AGENT.md` §3.4/§6).
6. The implementation preserves the [ADR-0009](../architecture/adr/0009-issu-draining.md)
   framework: **no dialog-state serialization or migration** between processes; any
   deviation requires a new ADR.
7. The failure mode when the drain window expires (a call still alive at forced exit)
   is defined and **observable** (structured event or log), never silent.

## Evidence and reports

- PASS artifact (maintainer adjudication 2026-10-12, loss mechanisms, candidates A–D):
  [`../acceptance/artifacts/m5/2026-10-12/PASS-nf4-rolling-upgrade-accepted-loss-2026-10-12.txt`](../acceptance/artifacts/m5/2026-10-12/PASS-nf4-rolling-upgrade-accepted-loss-2026-10-12.txt)
- Original failure drill (FAILCLOSED, two rounds, raw harness records):
  [`../acceptance/artifacts/m5/2026-10-12/FAILCLOSED-nf4-rolling-restart-inflight-loss-2026-10-12.txt`](../acceptance/artifacts/m5/2026-10-12/FAILCLOSED-nf4-rolling-restart-inflight-loss-2026-10-12.txt)
- Review finding B3-02: [`../reviews/m8-batch3-kind-sim-evidence-review-2026-10-12.md`](../reviews/m8-batch3-kind-sim-evidence-review-2026-10-12.md)
- `plan.md` §0 decision record 2026-10-12 "REQ-NF-4 signed pass on the basis of
  'accepting measured call loss'": [`../plan.md`](../plan.md)
- v1.1 registration row: [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3-8
- Execution-plan batch definition: [`../handoff/2026-10-29-r2612-cont-execution-plan.md`](../handoff/2026-10-29-r2612-cont-execution-plan.md) §6 E17
- Status index row: [`../handoff/2026-10-30-remaining-work-master-list.md`](../handoff/2026-10-30-remaining-work-master-list.md) §1 E17

Direction adjudication: **2026-11-03, by the maintainer — candidates ① + ③ combined.**
