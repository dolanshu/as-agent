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

# REQ-F-11: CANCEL branch ② — forward before any downstream response

> **Status:** drafted 2026-11-01 (E15 batch E, document-chain front half: requirement → ADR → design); implementation landed 2026-11-01 (E15 — the branch-② forward with zero downstream responses + the exactly-once late-487 mapping); all review findings D1–D11 closed 2026-11-02 (the E15 closing batch filled D4's plain-486 `UAS_FAILURE_MAPPED` case, D9's declarative contract replay, and D10's zero-retransmission assertion) — review record signature (O-1) proxy-signed 2026-11-02 (AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature; only O-4, the PRD / M8-matrix registration, remains, awaiting separate authorisation)
> **Carried ADR:** [ADR-0030](../architecture/adr/0030-cancel-branch2-forward.md)
> **Registration:** [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3 row 4 (**F-11** — "CANCEL preceding any downstream response", v1.1 defect fix); acceptance-matrix row `REQ-F-11` in [`../acceptance/m8-test-plan-matrix.md`](../acceptance/m8-test-plan-matrix.md) (`defer`, v1.1). The matrix row's M7-era wording is "final-response race, two branches"; **this requirement's scope follows the v1.1 registration line** (CANCEL before any downstream response), which is the adjudicated defect for this batch.
> **Evidence basis:** the E15 probe scenario `probe-d-cancel-silent` — [`../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md) with captures [`../../testbed/contracts/sip-baseline/E15-in-dialog-probe/probe-d-cancel-silent-*.txt`](../../testbed/contracts/sip-baseline/E15-in-dialog-probe/) — plus the E14 S11 corpus for the other two branches ([`../../testbed/contracts/sip-baseline/S11-cancel-race/`](../../testbed/contracts/sip-baseline/S11-cancel-race/)). **Observed** vs **Inference** is distinguished per statement.

## Business description

When a caller cancels a call that the AS is still trying downstream, the AS
must propagate the cancellation across the B2BUA so the called side stops
ringing and the outbound leg is torn down. SIP names three observable shapes of
this race ("branches"), distinguished by what the outbound leg has produced
when the inbound CANCEL arrives:

| Branch | Shape | Today's behavior (evidence) |
|---|---|---|
| ① | CANCEL after downstream already answered early (18x) | **CANCEL is forwarded downstream** (`S11-cancel-race/cancel-while-proceeding-08-out-core-cancel.txt`; upstream 200/487/ACK converges — files 05–07, 12) |
| ② | CANCEL with **zero** downstream responses | **Nothing is forwarded** — the outbound leg never learns of the cancellation (`probe-d-cancel-silent-04-in-trunk-cancel.txt` answered 200 locally at 05; no CANCEL and no other request ever left toward the core) |
| ③ | CANCEL after the downstream 200 was relayed upstream | Out of this requirement's fix scope; known outbound-teardown defect tracked by the E14 review (see Explicitly not claimed); parity-evidence duty sits with REQ-F-8 |

**The requirement (branch ②, the defect this batch fixes):** as long as (a) the
outbound INVITE transaction is still alive — no final response has been
received and processed downstream — and (b) the inbound↔outbound leg mapping
exists, a CANCEL received on the inbound leg **must** be forwarded downstream,
**regardless of what the downstream leg has produced so far, including
nothing**. The forward condition must not depend on incidental state such as
whether a provisional happened to be relayed, and must not be inferred from
session-termination bookkeeping alone.

**Caller-side convergence is preserved as the regression baseline** (all
**Observed**, probe-d): the caller's CANCEL is answered `200 OK`
(`probe-d-cancel-silent-05-out-trunk-200.txt`), the inbound INVITE is answered
`487 Request Terminated` exactly once (`06-out-trunk-487`), the caller's
non-2xx ACK closes the inbound transaction cleanly (`07-in-trunk-ack`).

**Late downstream 487 — exactly-once mapping.** After the local teardown, the
late downstream `487` is ACK'd by the AS on the core side (transaction-correct;
`probe-d-cancel-silent-08-in-core-487.txt`, `09-out-core-ack`) and produces no
additional upstream traffic (Observed — no second 487, no BYE; this stays a
regression baseline). What is broken is the **correlation record**: the single
late 487 produced **two** `RESIP_RUNTIME_UAC_FAILURE status=487` console lines
and **no** `UAS_FAILURE_MAPPED` / `UAC_CORRELATION_MISS` event, with stderr
genuinely empty (Observed, `probe-d-cancel-silent-native-stdout.txt` /
`-native-stderr.txt`). The requirement: the late-487 path yields **exactly
one** terminal correlation outcome for the call — one mapped event, not a
duplicated silent failure pair. (The wire facts were already correct; the
bookkeeping and observability were not.)

Inference (mechanism hypothesis, not wire-proven, per the NOTE): the existing
forward branch only runs from `onTerminated(..., RemoteCancel, ...)` guarded by
`mForwardActive` (`runtime_module.cxx` L1157–1176), and `onFailure`'s
correlation → `reject()` → `UAS_FAILURE_MAPPED` path (L1105–1121) operates on a
`ServerInviteSessionHandle` whose session the CANCEL already terminated; a
swallowed handler exception with logging suppressed would explain both the
missing MAPPED line and the duplicated UAC_FAILURE. This ADR/requirement fixes
the **required behavior**; root-cause confirmation happens in implementation.

## Acceptance criteria

Wire assertions use the probe-d wiring (`testbed/contracts/sip-baseline/probe_e15_in_dialog.py` scenario d / its post-fix recapture); branch ① uses the E14 S11 corpus shape.

1. **Branch ② forward (the flip).** In the exact probe-d shape (outbound INVITE
   sent, zero responses, caller CANCELs in race wire form), a **CANCEL leaves
   the AS toward the core peer** on the outbound INVITE transaction (today:
   zero downstream traffic after the CANCEL — `probe-d-cancel-silent-04..09`).
2. **Downstream teardown completes.** The downstream CANCEL is answered and the
   outbound INVITE terminated (200-for-CANCEL / 487-for-INVITE or the
   transaction-equivalent per the core peer's behavior); the outbound leg does
   not keep retransmitting an already-cancelled INVITE (today it retransmits
   until the late 487 — Observed, collapsed ×2).
3. **Caller-side regression.** CANCEL→200, one inbound 487, one non-2xx ACK
   upstream — unchanged from the observed baseline.
4. **Exactly-once late-487 mapping.** The late downstream 487 is ACK'd
   downstream and produces **exactly one** terminal correlation outcome on the
   event surface (REQ-F-8 structured event or, until F-8 lands, its observable
   successor): no duplicated UAC_FAILURE pair, no silent unmapped path (today:
   two `UAC_FAILURE` lines, zero mapped events — `probe-d-cancel-silent-native-stdout.txt`).
5. **No spurious upstream traffic.** The late downstream 487 produces no second
   upstream 487 and no BYE (regression — Observed).
6. **Branch ① regression.** The cancel-while-proceeding shape is unchanged:
   downstream CANCEL forward still happens, single 487 mapped upstream, single
   ACK per leg (`S11-cancel-race/cancel-while-proceeding-*` corpus and its
   contract cases remain green in meaning; a capture refresh may renumber
   files but not behavior).
7. **Worker survival.** The listener process survives the branch-② race and
   continues serving (regression — the probe-d worker stayed alive after the
   failure events, Observed).
8. **No toggle.** See Toggle adjudication.

## Toggle adjudication (AGENT.md §3.4 / ADR-0020)

**No runtime toggle is introduced.** Rationale: F-11 branch ② is a registered
**defect fix** (`next-release-v1.1-plan.md` §3-4 categorizes it as "v1.1
defect fix"); the pre-change behavior — the outbound leg never learns of the
cancellation and its teardown is an unresolved path — is not a fallback anyone
can want. There is no callers-visible "on/off" surface to adjudicate: the
off-state would be the defect. Rollback is revert. If the review record
adjudicates a toggle anyway, it must supply the ADR-0020 three parts.

## Explicitly not claimed

- **Branch ③'s outbound-teardown defect is not fixed or claimed here.** The
  E14 S11 review adjudicated it a real product defect (outbound leg leak after
  cancel-after-200; per-call state leak on the shared handler —
  [`../reviews/review-e14/S11.md`](../reviews/review-e14/S11.md) problems 1–2)
  to be tracked/scheduled separately; this requirement neither fixes it nor
  re-adjudicates it. Branch ③'s *parity evidence* duty (a real-stack record of
  the branch as it behaves) sits with REQ-F-8.
- **No forking coverage.** Forked outbound INVITEs and CANCEL-for-fork are
  outside the registration scope and unprobed.
- **No CANCEL-without-mapping claim.** A CANCEL whose inbound leg has no
  outbound mapping (correlation miss) keeps the existing fail-closed behavior;
  this requirement only covers the mapped, live-transaction case.
- **Not implemented.** The branch-② forward does not exist today (that is the
  defect); all acceptance criteria are targets, not current state.
  *(Superseded 2026-11-02 — the branch-② forward landed 2026-11-01 (E15): the
  CANCEL forwards with zero downstream responses (`forwardCancelDownstream`),
  the late 487 correlates exactly once, and both criterion-4 outcome forms —
  `UAS_FAILURE_MAPPED` via a plain 486 rejection (D4) and
  `UAS_TERMINAL_CORRELATION` — are test-pinned; the outbound INVITE's
  zero-retransmission after the forward is asserted over a 1.6 s window (D10);
  the branch-② wire corpus is replayed by declarative contract cases (D9).
  All review findings D1–D11 are closed; the review record's open item is the
  maintainer signature O-1 only — proxy-signed 2026-11-02 under maintainer chat
  authorisation 「授权代签」 (not a handwritten signature; only O-4, the PRD /
  M8-matrix registration, remains, awaiting separate authorisation).)*

## Evidence and reports

- E15 probe observation record: [`../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md) (probe-d section is the authoritative fact base)
- Wire/console captures: [`../../testbed/contracts/sip-baseline/E15-in-dialog-probe/`](../../testbed/contracts/sip-baseline/E15-in-dialog-probe/) (`probe-d-cancel-silent-*`, 11 files)
- Branch ① / ③ corpora: [`../../testbed/contracts/sip-baseline/S11-cancel-race/`](../../testbed/contracts/sip-baseline/S11-cancel-race/) (E14 S11, 23 captures + README), capture script [`../../testbed/contracts/sip-baseline/capture_cancel_race.py`](../../testbed/contracts/sip-baseline/capture_cancel_race.py)
- E14 S11 review (branch ③ defect adjudication): [`../reviews/review-e14/S11.md`](../reviews/review-e14/S11.md)
- M8-era baseline: [`../acceptance/artifacts/m5/2026-10-12/FAILCLOSED-s11-cancel-before-any-downstream-response-2026-10-12.txt`](../acceptance/artifacts/m5/2026-10-12/FAILCLOSED-s11-cancel-before-any-downstream-response-2026-10-12.txt)
- Design: [ADR-0030](../architecture/adr/0030-cancel-branch2-forward.md); implementation landing design in [`../architecture/lld.md`](../architecture/lld.md) §6.2
