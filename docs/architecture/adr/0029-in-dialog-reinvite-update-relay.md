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

# ADR-0029 — In-dialog re-INVITE / UPDATE cross-leg relay

- **Status**: accepted (E15 batch E; D1/D2 adjudicated **conformant** by the maintainer 2026-11-02 — decisions 1/2 revised below and the glare/timing matrix added as decisions 7/8, landed in E19 batch ②; review record signed 2026-11-02 — O-1 proxy-signed by AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature; PRD / M8-matrix registration O-4 still gated on separate authorisation)
- **Date**: 2026-11-01 (decisions 1/2 revised, 7/8 added: 2026-11-02 maintainer adjudication)
- **Decides**: how in-dialog re-INVITE and UPDATE cross the product B2BUA — relay both directions at the DUM session layer with the receiving leg's final response following the offer/answer state machine (an offer-bearing UPDATE's offer is answered by the 2xx to that same UPDATE, returned only after the out-term leg's answer arrives); the bodyless UPDATE's stack-local 200 with a parallel forward is conformant; the glare/terminal-response matrix and timing bounds from the 2026-11-02 adjudication; PRACK/100rel stays out of scope
- **Responds to REQ**: [REQ-F-9](../../requirements/req-f-9-in-dialog-reinvite-update.md) (registration: [`../../next-release-v1.1-plan.md`](../../next-release-v1.1-plan.md) §3-3)
- **Terminology (2026-11-02)**: this AS sits on the called side. The inbound leg is the **in-term leg** (role anchor: TS 24.229 §5.7.2, AS acting as terminating UA); the outbound leg is the **out-term leg** (the UA role of the AS on that leg: TS 24.229 §5.7.3, AS acting as originating UA). These are **project names** — RFC 7092 literally says only "UAS side"/"UAC side". The earlier name "forwarded leg" is **retired** (it collides with 3GPP Communication Forwarding / CFU-CFB semantics). Full definition: [`../../architecture/lld.md`](../../architecture/lld.md) §6.2.

## Context

In-dialog session modification is currently a dead end in the product bridge.
The E15 in-dialog probe (2026-11-01; observation record
[`../../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md),
captures `testbed/contracts/sip-baseline/E15-in-dialog-probe/`, 47 files)
established, on the wire:

- **re-INVITE** (probe-a): the caller's in-dialog re-INVITE was answered
  `100 Trying` and then received no final response within the observation
  window; **nothing** was forwarded to the core peer
  (`probe-a-reinvite-08-in-trunk-invite.txt`,
  `probe-a-reinvite-09-out-trunk-100.txt`). The transaction hangs.
- **UPDATE** (probe-b): a bodyless UPDATE was answered `200 OK` **by the stack
  itself** (`probe-b-update-08/09`), so the two legs' session state silently
  desynchronizes — the caller believes the session was refreshed, the core peer
  never saw it; an UPDATE with an SDP offer hangs after `100 Trying`
  (`probe-b-update-10/11`). No UPDATE ever crossed the B2BUA.
- **PRACK/100rel** (probe-c): a reliable `180` (`Require: 100rel`, `RSeq: 1`)
  was not relayed upstream and the AS never PRACK'd downstream on its own
  (`probe-c-prack-04-in-core-180.txt`); a synthetic in-dialog PRACK was answered
  `405 Method Not Allowed` (`probe-c-prack-09/10`). There is no PRACK trigger
  condition because no reliable provisional is ever relayed — the 405 is
  protocol-self-consistent with the empty surface.
- **Zero events** for all of the above (console, all scenarios): the handler
  layer never surfaces in-dialog requests to Python.

Inference (code-supported, not wire-proven, per the NOTE): DUM dispatches
in-dialog offers to `onOffer`, which on the product forward path
(`src/platform/native/resip_runtime/runtime_module.cxx`) returns immediately —
only the accept-all harness proceeds (`onOffer` guard); DUM answers a bodyless
UPDATE session-locally; `onProvisional` is an empty override, so nothing relays
1xx of any kind. There is no cross-leg forward logic for in-dialog requests
anywhere in the handler.

REQ-F-9 was registered as a v1.1 feature before any of this was measured (the
M8-era artifact `FAILCLOSED-s9-reinvite-update-not-implemented-2026-10-12.txt`
recorded "not implemented"); the probe now supplies the observed baseline the
design must flip. ADR-0022 remains the frame: DUM owns dialog/`InviteSession`
semantics, the product controller owns cross-leg coordination; this ADR decides
how in-dialog modification is bridged inside that frame.

## Decision

1. ~~**Relay at the DUM session layer, both directions.** An in-dialog
   re-INVITE or UPDATE received on either leg is bridged to the peer leg as the
   same method (a re-INVITE stays a re-INVITE, an UPDATE stays an UPDATE) with
   the offer body relayed; the peer leg's answer is relayed back as the
   response body.~~
   **Superseded 2026-11-02** (maintainer adjudication: the implemented shape is
   **conformant**, not a deviation — review record D1). Revised decision:

   **Relay at the DUM session layer, both directions; the receiving leg's
   final response follows the offer/answer state machine.** An in-dialog
   re-INVITE or UPDATE received on the in-term leg is bridged to the out-term
   leg as a session modification with the offer body relayed; the out-term
   leg's answer is relayed back as the response body. The offer carried in an
   UPDATE is answered by the 2xx to that same UPDATE (RFC 3311 §3; RFC 6337
   §2.2, Pattern 6 "UPDATE Req. → 2xx UPDATE Resp."). Because the AS is a
   B2BUA whose out-term leg's 2xx SDP comes from the downstream response, the
   forward 2xx on the receiving leg is sent **only after the out-term leg's
   answer has arrived**, and carries that answer; a downstream 4xx/5xx/6xx
   maps to a final failure upstream, with the session parameters remaining
   unchanged (RFC 3311 §5.3). If the AS can generate the answer itself (pure
   local SDP modification), it answers locally without waiting for the
   out-term leg.

   Wire shape on the out-term leg: the modification is carried as a
   **re-INVITE** — DUM exposes no public API to originate an offer-bearing
   in-dialog UPDATE (`provideOffer` sends a re-INVITE from Connected;
   `targetRefresh` is a Contact-refresh shape; `sessionRefresh` is protected —
   vendor grounding re-verified from reSIProcate 1.14.0 @ `632e215c`). The
   receiving leg's final response keeps the method of the request it answers
   (`CSeq: n UPDATE`). The maintainer's 2026-11-02 reading: the standards
   constrain the **offer/answer pairing and final-response timing on the
   receiving leg** (RFC 3311 §5.2: the UPDATE "MUST be responded to promptly";
   the offer/answer model: Pattern 6), not which method the B2BUA uses toward
   its own downstream leg — so this shape is conformant and moves from
   registered deviation into the decision body. The bridge lives in the native
   DUM handler (where the `InviteSession` handles exist), with cross-leg
   correlation keyed per call.
2. ~~**Bodyless UPDATE is forwarded, superseding the stack-local 200.** The
   observed stack-local answer is a session-state desynchronization hazard, not
   a behavior to preserve; this ADR supersedes it explicitly.~~
   **Superseded 2026-11-02** (maintainer adjudication: the implemented parallel
   shape is **conformant**, not a deviation — review record D2). (The M8-era S9
   BYE behavior is untouched.) Revised decision:

   **Bodyless UPDATE: the stack-local 200 with a parallel out-term forward is
   the decided, conformant behavior.** A bodyless UPDATE carries no offer, so
   no answer closure is pending: RFC 6337 §2.2 NOTE states it is "legal to
   have UPDATE/2xx exchanges without offer/answer exchanges (Pattern 6)", and
   RFC 3311 §5.2 requires the UPDATE "MUST be responded to promptly" on the
   basis of local processing. The vendor DUM answers a bodyless UPDATE
   session-locally with no handler interception point
   (`InviteSession::dispatchConnected` case `OnUpdate` builds and sends the
   200; reSIProcate 1.14.0 @ `632e215c`), so the bridge starts the cross-leg
   refresh as the local 200 goes out (`requestOffer` on the out-term session;
   the returning offer is answered session-locally with the current SDP — a
   bodyless UPDATE carries no SDP change). The two legs no longer silently
   desynchronize on session *state* (the refresh does cross); the caller's
   view is refreshed before the out-term result is known, and a late out-term
   failure leaves the caller refreshed while the out-term session parameters
   remain unchanged (RFC 3311 §5.3) — accepted, see Consequences.
3. **No hanging transactions.** Every relayed in-dialog INVITE/UPDATE ends in a
   final response upstream — the relayed answer, or a mapped failure if the
   peer leg fails — within the transaction, instead of today's indefinite
   100-only state.
4. **PRACK/100rel stays out of scope.** The AS neither relays reliable
   provisionals nor originates PRACKs; a PRACK without a pending reliable
   provisional keeps being answered 405. The 100rel relay is registered as a
   **v1.2 candidate** (REQ-F-9, "Explicitly not claimed"); it is deliberately
   not half-delivered here.
5. **Per-call state replaces shared single-call fields.** The relay requires
   holding both legs' session context for the life of the call; the handler's
   shared single-call fields (`mForwardActive`, `mServerSession`,
   `mOutboundDialogSet`) are reworked toward per-Call-ID state for what this
   feature needs, in the direction the E14 S11 review already indicated
   ([`../../reviews/review-e14/S11.md`](../../reviews/review-e14/S11.md)
   problems 1–2).
6. **Toggle: none.** Gap-closing change; the pre-change behavior (hang or
   state-desynchronizing local 200) is not a fallback worth a switch. Full
   rationale in REQ-F-9 §Toggle adjudication; ADR-0020's three parts are n/a
   for a no-switch decision.
7. **Glare / immediate-terminal matrix (added 2026-11-02).** The situations
   below require an immediate terminal response on the receiving leg (all
   RFC 3311 §5.2):
   - ① a second UPDATE arrives on the same dialog while a previous UPDATE has
     no final response → **500 with Retry-After** (random 0–10 s);
   - ② the AS has sent an offer (in an UPDATE, PRACK or INVITE) and has not
     received the answer → **491**;
   - ③ the AS has received an offer (in an UPDATE, PRACK or INVITE) and has
     not generated the answer → **500 with Retry-After** (random 0–10 s);
   - ④ the new session description is not acceptable → **488**, SHOULD include
     a Warning header field;
   - the session parameters cannot be changed without prompting the user →
     **504** (SHOULD).
   **Implementation status (verified 2026-11-02 against
   `src/platform/native/resip_runtime/runtime_module.cxx` and the vendored
   reSIProcate source): not implemented.** The product bridge contains no
   491/Retry-After/glare logic (a relay failure maps to a bare 500 without
   Retry-After); the vendor DUM covers only part of condition ②, UAC-side —
   `dispatchSentUpdate` / `dispatchSentReinviteNoOffer` / `dispatchSentOptions`
   auto-answer an incoming INVITE/UPDATE with 491 while the session's own
   offer-bearing request is outstanding, plus a 491 retry timer
   (`InviteSession.cxx` `start491Timer`) — and the vendor state machine has no
   500+Retry-After path at all. Registered as follow-up batch **E19**
   (master list §1). *(Updated 2026-11-02: landed in E19 batch ②, see PASS-e19-2)*
8. **Terminal-response timing bounds (added 2026-11-02).** Final responses to
   non-INVITE in-dialog requests follow RFC 3261 §8.2.6.1 (the UAS SHOULD
   generate a final response to a non-INVITE request as soon as possible and
   SHOULD NOT issue a provisional response) and RFC 4320 §4.1 (no provisional
   response with a status code other than 100; over UDP, no 100 before the
   client transaction's Timer E reaches T2 ≈ 4 s, and a 100 MUST be sent if
   no final response has been sent by then — the 100 means "processing",
   carries no answer, and does not substitute the final response; RFC 4320
   §4.2: the server never sends 408 to a non-INVITE). When the forward final
   response waits for the out-term leg, it MUST land within the upstream
   UAC's Timer F (64×T1 ≈ 32 s, RFC 3261 §17.1.2.2); beyond it the UAC treats
   the transaction as timed out — the RFC 3311 §5.3 timeout case (same as
   408) — and terminates the dialog. Decision 3's "no hanging transactions"
   is bounded by this timing.

The exact DUM mechanism (which handler virtuals receive in-dialog UPDATE vs
re-INVITE on each leg, and the answer-relay call on the peer session) is
confirmed in code during implementation; the decisions above are at the
behavior/architecture level and the wire-observed facts are the acceptance
targets. The implementation landing design is
[`../../architecture/lld.md`](../../architecture/lld.md) §6.2.

## Consequences

### Positive

- Mid-call session modification works through the AS; endpoints converge on one
  session state instead of silently diverging (bodyless UPDATE case) or hanging
  (offer case).
- The in-dialog surface becomes observable (REQ-F-8 events) and testable
  (declarative contract cases replayed against real captures).

### Negative / accepted

- **PRACK/100rel gap remains, deliberately.** Callers of endpoints that use
  reliable provisionals still get no ring indication until 200; the related
  "ordinary 180 not relayed" gap (E14 S11 review problem 4) also remains. Both
  are registered, not silently assumed away.
- **Route/Record-Route handling on relayed in-dialog requests is minimal** and
  bounded by the F-5 defer (trunk-side Record-Route forwarding remains a
  separate v1.1 registration); deployments relying on strict Route processing
  of in-dialog requests are not fully served by this ADR.
- **Per-call state rework touches the shared-handler concurrency hazard** (E14
  S11 review problem 2) only as far as F-9 needs; a full concurrency audit of
  the singleton handler remains open and is not claimed closed here.
- **Net-new bridge surface** increases the parity/contract burden: new request
  shapes on the wire mean new contract cases must be recorded and replayed;
  skipping that would repeat the "assumed, not observed" class of gap.
- **No toggle means no runtime kill switch**: if the relay misbehaves in the
  field, mitigation is rollback/revert, not a configuration flip. Accepted
  because the pre-change state is a defect for the same traffic.

### Adjudication addenda (maintainer ruling 2026-11-02)

- **① Bodyless UPDATE parallel shape = conformant.** The stack-local 200 with
  the cross-leg forward in parallel is the decided behavior (Decision 2
  revised): RFC 6337 §2.2 NOTE makes UPDATE/2xx without offer/answer legal,
  and RFC 3311 §5.2 bases the prompt response on local processing. The
  accepted window: the caller's view is refreshed before the out-term result
  is known; a late out-term failure leaves the caller refreshed while the
  out-term session parameters remain unchanged (RFC 3311 §5.3).
- **② Glare matrix implementation status.** The RFC 3311 §5.2 immediate-terminal
  matrix (Decision 7) is **not implemented** — neither in the product bridge
  (no 491/Retry-After/glare logic) nor fully in the vendor DUM (UAC-side 491
  auto-answer + retry timer only; no 500+Retry-After path). Registered as
  follow-up batch **E19** together with the Decision 8 timing assertions.
  *(Updated 2026-11-02: landed in E19 batch ②, see PASS-e19-2)*
- **③ Timer F 32 s constraint.** A forward final response that waits for the
  out-term leg is bounded by the upstream UAC's Timer F (64×T1 ≈ 32 s, RFC
  3261 §17.1.2.2; RFC 3311 §5.3 timeout case); the non-INVITE provisional /
  100-Trying discipline is RFC 3261 §8.2.6.1 + RFC 4320 §4.1/§4.2. The
  implementation assertions for this bound ride **E19** as well.
- **Terminology.** "forwarded leg" is retired (3GPP Communication Forwarding
  collision); legs are named **in-term leg** / **out-term leg** (project names;
  RFC 7092's literal terms are UAS side / UAC side; role anchors TS 24.229
  §5.7.2/§5.7.3).

## Alternatives considered

| Option | Why not |
|---|---|
| Keep the stack-local 200 for bodyless UPDATE, relay only offer-bearing requests | Preserves a silent two-leg desynchronization: the core peer's dialog state never learns of the refresh. The probe shows the local 200 is easy; it is also the wrong behavior for a B2BUA. *(Reasoning revised 2026-11-02: the local 200 itself is conformant — RFC 6337 §2.2 NOTE, RFC 3311 §5.2 — and the decided behavior is local 200 **with** the parallel forward, Decision 2 revised; what remains wrong is local 200 **without** the forward, i.e. the pre-fix observed state.)* |
| Relay in-dialog requests as new transactions at the message layer (bypass DUM sessions) | Duplicates dialog/CSeq/target-refresh state the stack already owns and fights ADR-0022's "controller must not duplicate stack transactions" rule. |
| Include PRACK/100rel relay in the same change | No observed trigger condition exists (nothing relays reliable 1xx); bundling would couple a proven gap fix to a capability with zero observed baseline. Registered as v1.2 candidate instead. |
| Introduce a runtime toggle | No usable off-state exists (see Decision 6 / REQ-F-9); a toggle would preserve the hang and the desynchronizing 200 as a "supported" mode. |

## Evidence

- E15 probe observation record + captures: `probe-a-reinvite-*` (9 files), `probe-b-update-*` (11 files), `probe-c-prack-*` (10 files), all four `*-native-stdout.txt` — facts as cited in Context.
- Code grounding (Inference): `src/platform/native/resip_runtime/runtime_module.cxx` — `onNewSession` forward branch, `onOffer` harness-only guard, empty `onProvisional`, shared state fields; product-path no-op for in-dialog offers.
- M8-era baselines: `PASS-s9-in-dialog-bye-routing-2026-10-12.txt` (BYE branch works, untouched), `FAILCLOSED-s9-reinvite-update-not-implemented-2026-10-12.txt`.
- E14 S11 review: `docs/reviews/review-e14/S11.md` (problems 1–2 state ownership; problem 4 the 180-relay gap).
- Maintainer adjudication 2026-11-02 (D1/D2 conformant + the standard reading): recorded in the review record's Adjudication section ([`../../reviews/2026-11-01-e15-native-bridge-review.md`](../../reviews/2026-11-01-e15-native-bridge-review.md)). Standard anchors verified against the RFC texts: RFC 3311 §3/§5.1/§5.2/§5.3; RFC 6337 §2.2 (Pattern 6 + the UPDATE/2xx-without-offer/answer NOTE); RFC 3261 §8.2.6.1/§17.1.2.2; RFC 4320 §4.1/§4.2. Glare/timing implementation status verified 2026-11-02 against `runtime_module.cxx` (no 491/Retry-After/glare logic) and the vendored reSIProcate `InviteSession.cxx` (UAC-side 491 auto-answer in `dispatchSentUpdate`/`dispatchSentReinviteNoOffer`/`dispatchSentOptions` + `start491Timer`; no 500+Retry-After path).

## Related

- [ADR-0022](0022-resiprocate-b2bua-control.md) — B2BUA control layer; unchanged, this ADR fills its in-dialog coordination gap.
- [ADR-0020](0020-feature-capability-gating.md) — gating framework; adjudicated not applicable here (no toggle).
- [ADR-0031](0031-native-structured-event-callback.md) — the event surface F-9's bridge points emit through.
- [`../system-architecture.md`](../system-architecture.md) — **no sync required**: this ADR implements the in-dialog coordination ADR-0022 §8 already assigns; it overturns no §0 ledger line and no sentence of the design baseline.
