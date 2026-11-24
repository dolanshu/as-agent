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

# REQ-F-9: in-dialog re-INVITE / UPDATE cross-leg relay

> **Status:** drafted 2026-11-01 (E15 batch E, document-chain front half: requirement → ADR → design); implementation landed 2026-11-01 and the UPDATE behaviors were **adjudicated conformant 2026-11-02** (ADR-0029 decisions 1/2 revised; criteria 3/4 below revised accordingly); all review findings D1–D11 closed 2026-11-02 (E19 batches ①/② + the E15 closing batch) — review record signature (O-1) proxy-signed 2026-11-02 (AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature; only O-4, the PRD / M8-matrix registration, remains, awaiting separate authorisation)
> **Carried ADR:** [ADR-0029](../architecture/adr/0029-in-dialog-reinvite-update-relay.md)
> **Registration:** [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3 row 3 (**F-9** — "in-dialog re-INVITE / UPDATE", v1.1 feature); acceptance-matrix row `REQ-F-9` in [`../acceptance/m8-test-plan-matrix.md`](../acceptance/m8-test-plan-matrix.md) (`defer`, v1.1)
> **Evidence basis:** the E15 in-dialog probe — [`../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md) and the 47 wire/console captures under [`../../testbed/contracts/sip-baseline/E15-in-dialog-probe/`](../../testbed/contracts/sip-baseline/E15-in-dialog-probe/). Every behavior statement below distinguishes **Observed** (wire capture or console line) from **Inference**.

## Business description

An established two-leg call through the AS is a business call whose legs are
independent SIP dialogs (REQ-F-2). Mid-call session modification — a re-INVITE
or an UPDATE sent on either leg — must cross the B2BUA: the request is relayed
to the out-term leg, and the out-term leg's answer is relayed back, so that
both endpoints converge on one session state. The AS relays offer/answer bodies
opaquely; it does not interpret or anchor media (ADR-0004).

> **Terminology (2026-11-02 maintainer adjudication):** this AS sits on the
> called side. The inbound leg is the **in-term leg** (TS 24.229 §5.7.2 role
> anchor: AS acting as terminating UA); the outbound leg is the **out-term
> leg** (the UA role of the AS on that leg: TS 24.229 §5.7.3, AS acting as
> originating UA). Project names — RFC 7092 literally says only "UAS side"/
> "UAC side". The earlier name "forwarded leg" is retired (3GPP Communication
> Forwarding collision); full definition in
> [`../architecture/lld.md`](../architecture/lld.md) §6.2.

Scope adjudicated from the probe evidence (suggested values, final at review;
the UPDATE rows were re-adjudicated 2026-11-02 — see the criteria):

| Item | Decision |
|---|---|
| re-INVITE | **In scope** — relayed cross-leg in both directions (UAS↔UAC), offer and answer relayed |
| UPDATE with body (SDP offer) | **In scope** — relayed cross-leg; the offer is answered by the 2xx to that same UPDATE (RFC 3311 §3; RFC 6337 §2.2 Pattern 6), and the forward 2xx is returned only after the out-term leg's answer has arrived, carrying it; the out-term leg carries the modification as a re-INVITE (vendor API grounding; **conformant** per the 2026-11-02 adjudication, ADR-0029 decision 1 revised) |
| UPDATE without body | **In scope** — answered promptly from local processing (the stack-local `200 OK` remains) **while the refresh is forwarded to the out-term leg in parallel**; **conformant** per the 2026-11-02 adjudication (RFC 3311 §5.2 "responded to promptly"; RFC 6337 §2.2 NOTE — UPDATE/2xx without offer/answer is legal), ADR-0029 decision 2 revised |
| PRACK / 100rel (reliable provisional relay) | **Out of scope** — no trigger condition exists today (see below); registered as a **v1.2 candidate**, honestly, not covered by F-9 |
| In-dialog BYE | Not reopened — already works (see below) |

Observed baseline (the behavior this requirement replaces — all **Observed** on
the wire, E15-in-dialog-probe captures):

- **re-INVITE hangs**: an in-dialog re-INVITE (new CSeq `2 INVITE`, new SDP
  offer) from the caller was answered `100 Trying`
  (`probe-a-reinvite-08-in-trunk-invite.txt`,
  `probe-a-reinvite-09-out-trunk-100.txt`) and received no final response
  within the 3.0 s window (+1.5 s drain); **nothing** — no request of any kind —
  was forwarded to the core peer.
- **UPDATE never crosses the B2BUA**: a bodyless UPDATE was answered `200 OK`
  **by the stack itself** (`probe-b-update-08-in-trunk-update.txt`,
  `probe-b-update-09-out-trunk-200.txt`, `Allow: INVITE, ACK, CANCEL, OPTIONS,
  BYE, UPDATE`); an UPDATE carrying an SDP offer was answered `100 Trying` and
  hung (`probe-b-update-10-in-trunk-update.txt`,
  `probe-b-update-11-out-trunk-100.txt`). Nothing was forwarded in either case.
- **PRACK / 100rel surface is empty**: a reliable `180 Ringing` (`Require:
  100rel`, `RSeq: 1`) was not relayed upstream, and the AS generated no PRACK
  downstream on its own (`probe-c-prack-04-in-core-180.txt`); a synthetic
  in-dialog PRACK was answered `405 Method Not Allowed`
  (`probe-c-prack-09-in-trunk-prack.txt`, `probe-c-prack-10-out-trunk-405.txt`).
  Because no reliable provisional is ever relayed, a caller never has a valid
  PRACK trigger; the 405 is protocol-self-consistent with that empty surface,
  and this requirement **preserves it** rather than "fixing" it.
- No native event of any kind was emitted for re-INVITE, UPDATE, or PRACK
  (Observed, console — all four scenarios' `*-native-stdout.txt`).

Inference (code-supported, not wire-proven, per the NOTE): in-dialog offers are
dispatched by DUM to `onOffer`, which is a no-op on the product forward path
(`runtime_module.cxx` returns immediately unless the accept-all harness is on);
DUM handles a bodyless UPDATE session-locally. The requirement is written
against the wire-observed facts; mechanism confirmation belongs to ADR-0029 /
the implementation.

## Acceptance criteria

All assertions are wire-level against the same two-peer probe wiring as the E15
probe (`testbed/contracts/sip-baseline/probe_e15_in_dialog.py` shape), unless a
criterion names another vehicle. "Today" statements are the observed baselines
above; each is expected to **flip** when this requirement lands, and the
contract captures are re-recorded to prove it.

1. **re-INVITE reaches the core leg.** An in-dialog re-INVITE from the caller
   produces a corresponding request on the outbound leg toward the core peer
   (today: zero traffic — `probe-a-reinvite-08/09`). The relayed request is a
   re-INVITE (not a new INVITE) with per-leg CSeq continuity.
2. **Answer returns to the caller.** The core peer's final response with answer
   SDP is relayed to the caller as the re-INVITE's final response (today: the
   re-INVITE transaction hangs after 100 Trying — no 481/488/500/501 either).
   No in-dialog INVITE/UPDATE transaction is left hanging: every relayed
   in-dialog request ends in a final response upstream, relayed or mapped.
3. **UPDATE with SDP offer is forwarded** and its answer relayed back (today:
   hangs after 100 — `probe-b-update-10/11`). Per the 2026-11-02 adjudication
   (criterion text revised): the offer in the UPDATE is answered by the 2xx to
   that same UPDATE (RFC 3311 §3; RFC 6337 §2.2 Pattern 6) — the forward 2xx
   is returned **only after the out-term leg's answer has arrived** and carries
   that answer; a non-2xx on the out-term leg maps to a final failure upstream
   with the session parameters unchanged (RFC 3311 §5.3). The out-term leg
   carries the modification as a re-INVITE — **conformant** per the
   adjudication (ADR-0029 decision 1 revised), not a deviation.
4. **Bodyless UPDATE is answered promptly from local processing while the
   refresh is forwarded to the out-term leg in parallel** (today: answered
   locally with no forward — `probe-b-update-08/09`). Per the 2026-11-02
   adjudication (criterion text revised): the stack-local 200 remains
   (supersession is **not** required — the original "superseding" wording was
   withdrawn); RFC 6337 §2.2 NOTE makes UPDATE/2xx without offer/answer legal,
   and RFC 3311 §5.2 requires the prompt response on the basis of local
   processing (ADR-0029 decision 2 revised — **conformant**, not a deviation).
5. **Bidirectional.** A downstream-originated in-dialog re-INVITE/UPDATE is
   relayed the same way — from the out-term leg toward the in-term leg (the
   answer direction and the local-answer cases follow the same
   offer/answer state machine per ADR-0029 decision 1). (No probe arm
   exercised this direction today — net-new, no observed baseline; the
   acceptance capture is recorded fresh.)
6. **Dialog stays usable.** After a relayed re-INVITE/UPDATE completes, the
   established dialog continues to work (subsequent BYE routes as today —
   in-dialog BYE is the working branch, evidence
   [`../acceptance/artifacts/m5/2026-10-12/PASS-s9-in-dialog-bye-routing-2026-10-12.txt`](../acceptance/artifacts/m5/2026-10-12/PASS-s9-in-dialog-bye-routing-2026-10-12.txt));
   after a failed/rejected in-dialog request, the dialog is not torn down
   silently.
7. **No PRACK claim.** The 100rel/PRACK surface stays as observed: no reliable
   provisional is relayed upstream, and an in-dialog PRACK on a dialog without
   a pending reliable provisional is answered 405. This criterion is
   *preservation*, not capability (see Explicitly not claimed).
8. **Base call regression.** Initial-call establishment (INVITE → 200 → ACK,
   both legs) is unchanged by the in-dialog work (`probe-a-reinvite-01..07`
   message set is the regression shape).
9. **Structured-event visibility.** In-dialog requests and their relayed
   answers appear on the REQ-F-8 structured event surface (today: zero events —
   this is the REQ-F-8 linkage; the assertion here is only that F-9's new
   bridge points emit events, not that the event transport exists).

## Toggle adjudication (AGENT.md §3.4 / ADR-0020)

**No runtime toggle is introduced.** Rationale: this is a gap-closing change —
the pre-change behavior is a hung transaction (re-INVITE/UPDATE with offer) or
a stack-local 200 that silently desynchronizes the two legs' session state
(bodyless UPDATE). Neither is a usable "off" fallback worth preserving behind a
switch; there is no partial-deployment need adjudicated anywhere in the
registration chain (`next-release-v1.1-plan.md` §3-3); and rollback is
"revert the change", which a toggle cannot improve. ADR-0020's three parts
therefore do not apply (default state / canary / removal condition: n/a — no
switch exists). If the review record adjudicates otherwise, it must supply all
three parts per ADR-0020.

## Explicitly not claimed

- **Not PRACK / 100rel.** F-9 does not relay reliable provisionals, does not
  originate PRACKs, and does not change the 405. 100rel relay is a **v1.2
  candidate** registered here honestly; it is not delivered, scheduled, or
  claimed by this requirement. (The related "ordinary 180 is not relayed
  upstream" gap is tracked by the E14 review, [`../reviews/review-e14/S11.md`](../reviews/review-e14/S11.md)
  problem 4, and is likewise not claimed here.)
- **Not media.** SDP bodies are relayed opaquely; no RTP, no media anchoring
  (ADR-0004).
- **Not Route/Record-Route completeness.** Trunk-side Record-Route forwarding
  remains deferred to its own registration (`next-release-v1.1-plan.md` §3-1,
  F-5); in-dialog relay is bounded by that defer.
- **Not implemented.** *(Superseded 2026-11-02 — the implementation landed
  2026-11-01 and the UPDATE behaviors were adjudicated conformant.)* Current
  evidence status: criteria 1–4/6/8/9 are covered by the landed integration
  tests and the flipped probe baselines (review record §6); **criteria 5 and
  7 have no post-change automated coverage yet** (review record D10), and the
  glare/immediate-terminal matrix and terminal-response timing bounds of
  ADR-0029 decisions 7/8 are not implemented (follow-up batch **E19**).
  *(Superseded 2026-11-02, E19 batch ②: decisions 7/8 landed — the RFC 3311
  §5.2 glare rejections surface from the vendor DUM state machine via
  `RESIP_RUNTIME_IN_DIALOG_GLARE_REJECTED`, the decision-8 deadline returns a
  mapped 500 within the 16 s bridge bound (half the upstream Timer F), and
  conditions ④/504 are registered as having no bridge-layer detection surface
  (SDP relayed opaquely; no user-prompting surface); evidence
  [`../acceptance/artifacts/e19/2026-11-02/PASS-e19-2-glare-matrix-2026-11-02.txt`](../acceptance/artifacts/e19/2026-11-02/PASS-e19-2-glare-matrix-2026-11-02.txt).
  The E19 batch-② cases also give the criterion-5 downstream-originated
  relay + answer-return direction a real-stack test; criterion 7 (PRACK 405
  preservation) remains uncovered — D10's disposition stays with the review
  record.)* *(Superseded 2026-11-02, E15 closing batch (D10): criterion 7 now
  has post-change automated coverage — a forced in-dialog PRACK on an
  established dialog is answered 405 (Allow excludes PRACK) with zero
  core-side requests, and the branch-② case asserts the outbound INVITE stops
  retransmitting after the forward. All review findings D1–D11 are closed; the
  review record's open item is the maintainer signature O-1 only — proxy-signed
  2026-11-02 under maintainer chat authorisation 「授权代签」 (not a handwritten
  signature; only O-4, the PRD / M8-matrix registration, remains, awaiting
  separate authorisation).)* No
  criterion may be recorded as pass on the strength of this document alone.

## Evidence and reports

- E15 probe observation record (authoritative facts):
  [`../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md)
- Wire/console captures: [`../../testbed/contracts/sip-baseline/E15-in-dialog-probe/`](../../testbed/contracts/sip-baseline/E15-in-dialog-probe/) (47 files; probe-a/b/c/d)
- Design: [ADR-0029](../architecture/adr/0029-in-dialog-reinvite-update-relay.md); implementation landing design in [`../architecture/lld.md`](../architecture/lld.md) §6.2
- M8-era baselines: `FAILCLOSED-s9-reinvite-update-not-implemented-2026-10-12.txt` and `PASS-s9-in-dialog-bye-routing-2026-10-12.txt` under [`../acceptance/artifacts/m5/2026-10-12/`](../acceptance/artifacts/m5/2026-10-12/)
