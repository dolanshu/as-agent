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

# ADR-0030 — CANCEL branch ② forwarding and the exactly-once late-487 mapping

- **Status**: accepted (E15 batch E; review record signed 2026-11-02 — O-1 proxy-signed by AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature; PRD / M8-matrix registration O-4 still gated on separate authorisation)
- **Date**: 2026-11-01
- **Decides**: a CANCEL received on the inbound leg is forwarded downstream whenever the outbound INVITE transaction is alive and the leg mapping exists — regardless of what the downstream leg has produced, including nothing — and the late downstream 487 maps upstream exactly once
- **Responds to REQ**: [REQ-F-11](../../requirements/req-f-11-cancel-branch2-forward.md) (registration: [`../../next-release-v1.1-plan.md`](../../next-release-v1.1-plan.md) §3-4, "CANCEL preceding any downstream response", v1.1 defect fix)

## Context

A caller's CANCEL can arrive in three observable shapes relative to the
outbound leg ("branches"). The product's behavior differs per branch, and one
branch is broken. Evidence:

- **Branch ① — CANCEL after downstream 18x**: works. The E14 S11 corpus shows
  the downstream CANCEL forward
  (`testbed/contracts/sip-baseline/S11-cancel-race/cancel-while-proceeding-08-out-core-cancel.txt`)
  with correct upstream convergence (200-for-CANCEL, one 487, ACKs). Recorded
  by E14; preserved as regression baseline.
- **Branch ② — CANCEL with zero downstream responses** (the registered defect,
  `next-release-v1.1-plan.md` §3-4): **nothing is forwarded**. The E15 probe
  (`probe-d-cancel-silent`, observation record
  [`../../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md))
  held the core peer completely silent, delivered the caller's CANCEL in exact
  race wire form, and observed: the AS answered the CANCEL `200 OK` and the
  INVITE `487` locally (caller side converges correctly), **and no CANCEL — and
  no other request — ever left the AS toward the core**
  (`probe-d-cancel-silent-04-in-trunk-cancel.txt` … `09-out-core-ack.txt`). The
  outbound INVITE kept retransmitting until the core peer's late 487. The
  outbound leg's teardown is an observably unresolved path.
- **The late-487 path is silent and duplicated in bookkeeping**: the single
  late downstream 487 was ACK'd correctly downstream and produced no extra
  upstream traffic (transaction-correct, Observed), but the console logged
  **`RESIP_RUNTIME_UAC_FAILURE status=487` twice** for it, with **neither**
  `UAS_FAILURE_MAPPED` **nor** `UAC_CORRELATION_MISS`, and genuinely empty
  stderr (`probe-d-cancel-silent-native-stdout.txt` / `-native-stderr.txt`).
  One terminal protocol event, two silent failure lines, zero correlation
  outcome.
- **Branch ③ — CANCEL after the downstream 200 was relayed**: a separate,
  already-adjudicated defect (outbound-leg teardown leak after
  cancel-after-200, plus per-call state leak on the shared handler) — the E14
  S11 review adjudicated it a real product defect to be tracked/scheduled on
  its own ([`../../reviews/review-e14/S11.md`](../../reviews/review-e14/S11.md)
  problems 1–2). This ADR does not re-adjudicate branch ③.

Inference (mechanism hypothesis, not wire-proven, per the NOTE): the only
CANCEL-forward path in the handler runs from
`onTerminated(..., RemoteCancel, ...)` guarded by the shared `mForwardActive`
boolean (`runtime_module.cxx` L1157–1176); in the branch-② shape the guard
chain did not result in a downstream CANCEL even though
`UAC_NEW_SESSION` had fired. `onFailure`'s correlation → `reject()` →
`UAS_FAILURE_MAPPED` path (L1105–1121) operates on a `ServerInviteSessionHandle`
whose session the CANCEL already terminated; a swallowed handler exception
(logging suppressed via `Log::None`) would explain the doubled `UAC_FAILURE`
and the missing MAPPED line. DUM exposes no `onCancel` virtual (source-verified
in lld §5.1), so "the CANCEL arrived" reaches the handler only through
termination bookkeeping today. These hypotheses are for implementation to
confirm; the wire and console facts above are the authoritative baseline.

## Decision

1. **The forward condition is the CANCEL event plus mapping liveness — not
   termination bookkeeping alone.** As long as (a) the outbound INVITE
   transaction is still alive (no final response received and processed
   downstream) and (b) the inbound↔outbound mapping exists, an inbound CANCEL
   is forwarded downstream on the outbound INVITE transaction — **regardless of
   the downstream response state, including zero responses**. The forward must
   not depend on incidental state such as whether a provisional happened to be
   relayed, and must not be reached only as a side effect of a session
   termination reason.
2. **Exactly-once terminal correlation.** The call's teardown produces exactly
   one terminal correlation outcome: the late downstream 487 maps upstream
   exactly once — one mapped/terminal event on the REQ-F-8 event surface, no
   duplicated `UAC_FAILURE` pair, no silent unmapped path. The wire-level facts
   that are already correct (one upstream 487, one ACK, late 487 ACK'd
   downstream, no extra upstream traffic) are pinned as the regression
   baseline.
3. **Branch ① behavior is preserved**, not redesigned: the existing
   cancel-while-proceeding forward and its corpus remain the regression
   baseline.
4. **Branch ③ is out of scope** — its defect stays tracked by the E14 S11
   review; this ADR neither fixes nor re-adjudicates it.
5. **Toggle: none.** This is a registered defect fix (§3-4 categorizes F-11 as
   "v1.1 defect fix"); the off-state would be the defect itself. Full rationale
   in REQ-F-11 §Toggle adjudication.

Root-cause confirmation of why today's `RemoteCancel` branch did not forward
(probe-d shape) is implementation-phase work; this ADR fixes the required
behavior and its acceptance is on the wire. The implementation landing design
is [`../../architecture/lld.md`](../../architecture/lld.md) §6.2.

## Consequences

### Positive

- The called side stops ringing when the caller gives up, in every branch
  shape; the outbound leg no longer retransmits a cancelled INVITE.
- Teardown becomes observable: exactly one terminal correlation outcome per
  call instead of the silent doubled-failure line.
- One behavioral rule covers all three branch shapes ("forward while the
  transaction is alive and the mapping exists"), instead of per-shape special
  cases.

### Negative / accepted

- **The current mechanism hypothesis is unconfirmed.** This ADR requires the
  behavior; the code-level root cause (guard chain vs. DUM early-dialog
  `end()` semantics vs. swallowed exception) is confirmed during
  implementation. If confirmation overturns the hypothesis, the required
  behavior does not change — but the fix location may, and that finding must be
  recorded in the batch's review record.
- **Branch ③'s teardown leak remains** (tracked by the E14 S11 review) — after
  a 200 was relayed, a caller's late CANCEL still leaves the outbound leg
  un-torn-down until that separately-tracked fix lands. This ADR accepts the
  gap rather than expanding scope across an adjudicated boundary.
- **No fork coverage.** Forked outbound INVITEs and CANCEL-for-fork remain
  unprobed and out of scope.
- **CANCEL with a dead/missing mapping keeps fail-closed behavior** — the
  existing correlation-miss path is unchanged; this ADR only governs the
  mapped, live-transaction case.
- **No toggle means no runtime kill switch**; mitigation is revert. Accepted
  because the pre-change state is the registered defect for the same traffic.

## Alternatives considered

| Option | Why not |
|---|---|
| Forward CANCEL only when a provisional was relayed (branch-①-shaped condition) | codifies exactly the branch-② bug; the caller's intent does not depend on what the downstream leg happened to emit. |
| Keep forwarding derived from `onTerminated(RemoteCancel)` but widen the guards | keeps the forward coupled to termination bookkeeping — the shape that failed to fire in probe-d; the decision instead drives the forward from the CANCEL event plus liveness, with termination handling as a backstop. |
| Also fix branch ③'s teardown leak in this change | branch ③ is an adjudicated, separately-tracked defect (E14 S11 review problems 1–2) with its own per-call-state rework; folding it in would couple two fixes and blur both acceptance baselines. |
| Introduce a runtime toggle | the off-state is the registered defect; no user wants it. See Decision 5. |

## Evidence

- E15 probe: `probe-d-cancel-silent-01..09` wire captures + `*-native-stdout.txt` / `*-native-stderr.txt`; observation record probe-d section (facts cited above).
- E14 S11 corpus: `testbed/contracts/sip-baseline/S11-cancel-race/cancel-while-proceeding-*` (branch ①), `cancel-after-200-*` (branch ③); capture script `capture_cancel_race.py`.
- E14 S11 review: `docs/reviews/review-e14/S11.md` (branch ③ defect; guard-chain code citations L1133–1176, L1224).
- M8-era baseline: `FAILCLOSED-s11-cancel-before-any-downstream-response-2026-10-12.txt` (defect registration).

## Related

- [ADR-0022](0022-resiprocate-b2bua-control.md) — CANCEL/final-response coordination belongs to the controller/bridge; unchanged.
- [ADR-0031](0031-native-structured-event-callback.md) — carries the exactly-once terminal event and the three-branch parity records.
- [REQ-F-8](../../requirements/req-f-8-native-event-callback-parity.md) — three-branch real-stack parity evidence duty.
- [`../system-architecture.md`](../system-architecture.md) — **no sync required**: implements ADR-0022's assigned CANCEL coordination; overturns no §0 ledger line.
