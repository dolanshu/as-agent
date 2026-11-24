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

# PARITY — CANCEL three branches against the real stack (recorded 2026-11-01)

This is a **parity record, not pass evidence**: per REQ-F-8 Part 4 it documents,
for each of the three CANCEL branches, what the product's native `_resip_runtime`
(reSIProcate DUM) actually does on the wire and what its event surface shows, so
the three branches can be compared against each other and against their
requirement texts (REQ-F-11 for branch ②, ADR-0019 §5 S11 for the race
convergence shape). Branch ② is the core deliverable of this batch: the
**post-fix re-capture** after the REQ-F-11 branch-② forward landed (the pre-fix
baseline is the E15 probe's `probe-d-cancel-silent-*`, where nothing was ever
forwarded). Branches ① and ③ lean on the E14 S11 corpus; branch ① additionally
has a post-fix regression re-capture from this batch. Branch ③ is **not**
re-captured — it carries the known defect adjudicated by the E14 review and
registered for batch E18, and this record annotates it as it is; nothing here
re-captures or re-adjudicates that defect away.

- Post-fix capture script: `testbed/contracts/sip-baseline/capture_e15_cancel_branch2.py`
- Post-fix captures: `testbed/contracts/sip-baseline/E15-cancel-branch2/`
  (branch ② 11 wire files, branch ① regression 12 wire files, each sub-case with
  `-native-stdout.txt` / `-native-stderr.txt` / `-native-events.txt`)
- Pre-fix branch ② baseline: `testbed/contracts/sip-baseline/E15-in-dialog-probe/probe-d-cancel-silent-*`
  + [`NOTE-e15-in-dialog-probe-observations.md`](NOTE-e15-in-dialog-probe-observations.md) §probe-d
- Branch ① / ③ corpora: `testbed/contracts/sip-baseline/S11-cancel-race/`
  (E14: `cancel-while-proceeding-*`, `cancel-after-200-*` + README)
- Wiring: identical to `capture_cancel_race.py` / the E15 probe — one trunk-side
  (caller) UDP peer, one core-side (called) UDP peer, one FORWARD rule
  (`+15558675309` → `sip:+15559990002@127.0.0.1:<core_port>;transport=udp`),
  fresh listener per sub-case, every datagram captured verbatim; the caller
  CANCEL is always the race wire form (RFC 3261 §9.1: no To tag, the INVITE's
  Via branch, CSeq `1 CANCEL`).
- Native event surface: during each sub-case fd 1/fd 2 were redirected
  (`os.dup2`, mechanism imported from `probe_e15_in_dialog.py`) and the listener
  was subclassed to record every dict the structured event callback delivers
  (ADR-0031 product event path). Post-F-8 the stdout files carry only
  process-lifecycle lines (`RESIP_RUNTIME_LISTENING`, nothing else; stderr
  genuinely empty) — the stdout-reduction shape REQ-F-8 criterion 4 requires —
  and the structured events are recorded in `<tag>-native-events.txt`.

Every statement below distinguishes **Observed** (wire capture, console line, or
recorded callback event) from **Inference** (code-supported reasoning, not
directly visible on the wire). Wire file names use the shared convention
`<tag>-NN-<in|out>-<trunk|core>-<desc>.txt`; `NN` is capture order and jitters
between runs where the AS's internal event-loop scheduling allows it (noted per
branch).

## Run accounting (rerun discipline)

The capture script ran twice: run 1 instrumented the wire only; run 2 added the
structured-event recording and is the corpus on disk. Both sub-case flows
behaved identically across the two runs (branch ② forward present, one upstream
487, ACK convergence each time) — the re-run added evidence surface, it did not
chase a behavior change. No assertion wait timed out in either run. Within run
2, the two branch-② wire orderings discussed below were additionally observed
across the two runs.

## Branch ① — CANCEL after a downstream 18x (while proceeding)

**Record sources.** E14: `S11-cancel-race/cancel-while-proceeding-*` (12 wire
captures + README, contract cases in `test_s11_cancel_race_contract.py`). This
batch: `E15-cancel-branch2/branch1-while-proceeding-regression-*` (12 wire
captures, 15 files total), captured **after** the branch ② fix to prove the
branch ① forward did not regress (REQ-F-11 criterion 6).

**Drive sequence.** Caller INVITE (SDP offer) → the core peer answers the
outbound INVITE with `180 Ringing` (early downstream dialog) and stays silent
otherwise → caller CANCEL → the script answers the forwarded CANCEL with 200
and the outbound INVITE with 487 (standard peer behavior) → the flow runs to
its end.

**Wire capture set (this batch's sample run).**
`01-in-trunk-invite`, `02-out-trunk-100`, `03-out-core-invite`, `04-in-core-180`,
`05-in-trunk-cancel`, `06-out-trunk-200` (CSeq `1 CANCEL` → 200),
`07-out-core-cancel` (**the forwarded CANCEL** — Request-URI = the FORWARD
target, outbound-leg Call-ID, From `as-runtime` tag, CSeq `1 CANCEL`, Via branch
identical to the outbound INVITE's transaction branch),
`08-in-core-200` (peer 200 for the CANCEL), `09-in-core-487` (peer 487 for the
outbound INVITE), `10-out-trunk-487` (single 487 mapped upstream),
`11-out-core-ack` (the AS's non-2xx ACK, branch reused), `12-in-trunk-ack`
(caller's non-2xx ACK). Message set and shapes are identical to the E14
baseline (Observed; the E14-documented ordering jitter between the upstream 487
and the downstream forward/487 reappeared — this run had the peer's 487 arrive
before the upstream 487, one of the two orderings the S11 README records).

**Native event sequence (post-fix, `-native-events.txt`, abridged).**
`UAC_INVITE_SENT` → `WIRE_OUT` 100 → `WIRE_OUT` outbound INVITE → `WIRE_IN` 180
→ `WIRE_IN` CANCEL → `CANCEL_RECEIVED` → `OUTBOUND_CANCEL_FORWARD` → `WIRE_OUT`
CANCEL 200 (upstream) → `WIRE_OUT` INVITE 487 (upstream) → `WIRE_OUT` CANCEL
(the forwarded one, raw present) → `WIRE_IN` CANCEL 200 → `WIRE_IN` INVITE 487 →
`WIRE_OUT` ACK (downstream) → `UAC_FAILURE` 487 → `UAS_TERMINAL_CORRELATION` →
`WIRE_IN` ACK (caller's; leg IDs already resolved to `call_id` only — the
forwarded-call mapping record was erased at terminal correlation).

Observed conclusions:

- The branch ① forward **still happens** after the branch ② fix: exactly one
  CANCEL left the AS towards the core peer (Observed, wire `07`).
- Exactly **one** 487-for-INVITE on the trunk side across the whole scenario;
  the AS sent no ACK towards the caller (it does not ACK its own upstream 487);
  one non-2xx ACK per leg (Observed, wire + the script's counts).
- The peer's 180 was still not relayed upstream within the 1.0 s window
  (Observed; unchanged from E14 — the `onProvisional` gap registered as the E18
  story, see honest gaps).
- The structured event surface now covers the whole shape, including the
  forwarded CANCEL (`WIRE_OUT` raw present) and the semantic pair
  `CANCEL_RECEIVED`/`OUTBOUND_CANCEL_FORWARD` (Observed, callback events).

## Branch ② — CANCEL with zero downstream responses (silent core) — post-fix re-capture

**Record sources.** Pre-fix baseline: `E15-in-dialog-probe/probe-d-cancel-silent-*`
(9 wire captures + console; nothing was ever forwarded — the adjudicated defect
REQ-F-11 fixes). Post-fix (this batch, the core deliverable):
`E15-cancel-branch2/branch2-silent-core-*` (11 wire captures + console + events,
14 files).

**Drive sequence.** Caller INVITE (SDP offer) → the core peer stays completely
silent (zero responses of any kind) → caller CANCEL in the race wire form → the
script waits, assertion-style, for: the AS's response to the CANCEL, the
CANCEL's arrival on the core peer, the upstream final response for the inbound
INVITE, the caller's non-2xx ACK; then injects the late downstream 487 (the
standard peer's eventual answer) and waits for the AS's downstream ACK; finally
counts the 487-for-INVITE responses on the trunk side across the whole scenario.

**Wire capture set (this batch's sample run).**
`01-in-trunk-invite`, `02-out-trunk-100`, `03-out-core-invite`, `04-in-trunk-cancel`,
`05-out-core-cancel` (**the branch ② forward — the flip**: same wire shape as the
branch ① forward — outbound-leg Call-ID, `as-runtime` From tag, CSeq `1 CANCEL`,
Via branch identical to the outbound INVITE's transaction branch; observed
leaving the AS **before any downstream response ever existed**),
`06-out-trunk-200` (AS answers the caller's CANCEL 200),
`07-in-core-200` (peer 200 for the forwarded CANCEL), `08-out-trunk-487`
(single 487 mapped upstream, To = AS tag), `09-in-trunk-ack` (caller's non-2xx
ACK), `10-in-core-487` (the late downstream 487), `11-out-core-ack` (the AS's
non-2xx ACK for it). **Ordering jitter (observed across the two runs)**: the
forwarded CANCEL and the upstream 200-for-CANCEL swap order between runs (run 1
had `out-trunk-200` first; the on-disk run has `out-core-cancel` first) —
message sets are identical, `NN` differs.

**Native event sequence (post-fix, `-native-events.txt`, full).**

```text
RESIP_RUNTIME_UAC_INVITE_SENT          (out, INVITE)
RESIP_RUNTIME_WIRE_OUT                 (out, INVITE, status=100)
RESIP_RUNTIME_WIRE_OUT                 (out, INVITE — the outbound INVITE)
RESIP_RUNTIME_WIRE_IN                  (in, CANCEL)
RESIP_RUNTIME_CANCEL_RECEIVED          (in, CANCEL)
RESIP_RUNTIME_OUTBOUND_CANCEL_FORWARD  (out, CANCEL)
RESIP_RUNTIME_WIRE_OUT                 (out, CANCEL, status=200 — upstream)
RESIP_RUNTIME_WIRE_OUT                 (out, INVITE, status=487 — upstream)
RESIP_RUNTIME_WIRE_IN                  (in, CANCEL, status=200 — downstream answer)
RESIP_RUNTIME_WIRE_IN                  (in, ACK — the caller's)
RESIP_RUNTIME_WIRE_IN                  (in, INVITE, status=487 — the late downstream 487)
RESIP_RUNTIME_WIRE_OUT                 (out, ACK — the AS's downstream ACK)
RESIP_RUNTIME_UAC_FAILURE              (in, INVITE, status=487 — exactly once)
RESIP_RUNTIME_UAS_TERMINAL_CORRELATION (in, INVITE, status=487 — the single terminal outcome)
```

Observed conclusions (each contrasted with the pre-fix probe-d baseline):

- **The flip (REQ-F-11 criterion 1).** A CANCEL left the AS towards the core
  peer although the outbound leg had produced zero responses (Observed, wire
  `05`; pre-fix: nothing ever left). Its Via branch equals the outbound
  INVITE's transaction branch (Observed; the forward is built from the captured
  wire INVITE — code path `forwardCancelDownstream`, ADR-0030).
- **Downstream teardown completes (criterion 2).** The peer answered the
  forwarded CANCEL 200; the late 487 for the outbound INVITE was ACK'd by the
  AS on the core side; and the outbound INVITE **stopped retransmitting** —
  zero collapsed retransmissions on either socket across the whole scenario
  (Observed; pre-fix probe-d: core-side retransmissions collapsed ×2 while the
  abandoned outbound INVITE kept retransmitting until the late 487).
- **Caller-side regression holds (criterion 3).** CANCEL → 200, exactly one
  inbound 487, one caller non-2xx ACK (Observed; identical to probe-d's
  converged baseline).
- **Exactly-once late-487 mapping (criterion 4).** Exactly **one**
  487-for-INVITE on the trunk side across the whole scenario, and exactly one
  terminal correlation outcome on the event surface: a single `UAC_FAILURE
  status=487` followed by a single `UAS_TERMINAL_CORRELATION status=487`
  (Observed; pre-fix: two `UAC_FAILURE` lines, zero mapped/correlation events).
  The outcome event is `UAS_TERMINAL_CORRELATION`, not `UAS_FAILURE_MAPPED` —
  see honest gaps.
- **No spurious upstream traffic (criterion 5).** The late downstream 487
  produced no second upstream 487 and no BYE (Observed).
- **Worker survival (criterion 7).** The listener kept serving through the
  whole race; all late-phase events fired after the failure events (Observed).

Inference (code-supported, not wire-proven): the forward is gated on
mapping-liveness state (`outboundInviteFinalSeen` / `cancelForwarded`) instead
of the session-termination bookkeeping the pre-fix shape defeated; the raw
transport-boundary send exists precisely because the DUM Calling state swallows
a CANCEL sent through the transaction path, which is also why the branch ②
forwarded CANCEL — unlike branch ①'s — has no `WIRE_OUT` event (it bypasses the
outbound-message hook; only the semantic `OUTBOUND_CANCEL_FORWARD` marks it).
The exactly-once guard (`terminalCorrelationDone` + record erasure) explains the
single failure/correlation pair.

## Branch ③ — CANCEL after the downstream 200 was relayed (cancel-after-200)

**Record source.** E14 only: `S11-cancel-race/cancel-after-200-*` (11 wire
captures + README). **Not re-captured in this batch** — deliberately: the shape
is unchanged by the branch ② fix (Inference, code: the forward's liveness check
requires no final response seen downstream, which branch ③ fails by
construction), and its known defect state is already adjudicated; re-capturing
it now could only re-document the same defect, and re-capturing it *after* a
future fix belongs to that fix's batch (E18).

**Behavior as recorded (Observed, E14 corpus + README — summarized here, not
re-evidenced).** Full happy path (200 relayed, both 2xx ACKs), then the caller's
late race-form CANCEL: the AS answers it **200** (not 481, not silence), then
**tears the established dialog down itself with a BYE to the caller**, and the
caller's answer completes the teardown. Within the observation window the
downstream leg received **no teardown of any kind** (no BYE/CANCEL) — the
outbound-leg leak. The E14 review adjudicated this a real product defect
(per-call state leak on the shared handler; outbound leg leak after
cancel-after-200 — `docs/reviews/review-e14/S11.md` problems 1–2), registered
for cleanup in batch E18 (see `docs/handoff/2026-10-30-remaining-work-master-list.md`).

**Native event surface: none recorded for branch ③.** The E14 capture predates
the F-8 event surface, and this batch did not re-drive the shape, so branch ③
has wire-only parity evidence (honest gap; also true of the pre-fix probe-d
baseline it shares a recording date with — the pre-fix *baseline* console facts
live in the NOTE §probe-d).

## Cross-branch consistency comparison

| Aspect | ① while-proceeding | ② silent core (post-fix) | ③ after-200 |
|---|---|---|---|
| CANCEL forwarded downstream | **Yes** (one CANCEL, transaction branch reused) | **Yes** (post-fix; pre-fix baseline: nothing forwarded) | N/A — no forwarded CANCEL is possible once 200 was relayed; the late CANCEL is answered locally |
| CANCEL answered upstream | 200 | 200 (unchanged from pre-fix baseline) | 200 (the AS's own quirk; not 481/silence) |
| Upstream 487-for-INVITE count | Exactly 1 | Exactly 1 (pre-fix also 1 — the flip never touched this) | N/A (call had been established; no INVITE failure) |
| Late downstream 487 handling | ACK'd downstream, no second upstream 487 | ACK'd downstream, no second upstream 487, no BYE | Not applicable in the E14 drive (the core answered 200; the outbound leg then leaked silently) |
| ACK convergence | Exactly one non-2xx ACK per leg; AS never ACKs its own upstream 487 | Same (observed both runs) | 2xx ACKs during establishment; BYE round-trip 200; no duplicate ACKs (defect is the missing downstream teardown, not ACK duplication) |
| Outbound-leg teardown | Complete: CANCEL → 200 + 487 → AS ACK | Complete post-fix: CANCEL forward → 200 + late 487 → AS ACK; INVITE retransmission stopped (zero collapsed retransmissions) | **Absent** — known defect (AS-initiated upstream BYE, no downstream teardown), E14 review, registered E18 |
| Structured events (F-8 surface) | `CANCEL_RECEIVED` + `OUTBOUND_CANCEL_FORWARD` + `WIRE_OUT` CANCEL (raw present) + terminal pair | `CANCEL_RECEIVED` + `OUTBOUND_CANCEL_FORWARD` + terminal pair; **no `WIRE_OUT` for the forwarded CANCEL** (raw send bypasses the hook) | Not captured (pre-F-8 corpus, not re-driven) |
| Consistency verdict | Converged per transaction semantics; forward preserved post-fix | Now converges **including the outbound leg** — the branch ② gap is closed on the wire | Converges upstream only; outbound leg unresolved by design until E18 |

## F-8 event-surface facts observed by this batch

- New event types seen live at the Python boundary: `RESIP_RUNTIME_WIRE_IN`,
  `RESIP_RUNTIME_WIRE_OUT` (raw present for every wire message),
  `RESIP_RUNTIME_CANCEL_RECEIVED`, `RESIP_RUNTIME_OUTBOUND_CANCEL_FORWARD`,
  `RESIP_RUNTIME_UAS_TERMINAL_CORRELATION`; `UAC_INVITE_SENT`/`UAC_FAILURE`
  retained. `UAS_FAILURE_MAPPED` was **not** observed in any sub-case (see
  honest gaps). All Observed, `-native-events.txt` both sub-cases.
- stdout carries only `RESIP_RUNTIME_LISTENING`; both `-native-stderr.txt`
  files are genuinely empty (the fd-capture mechanism was sanity-checked by the
  E15 probe). Observed — the REQ-F-8 criterion 4 stdout-reduction shape.
- Event-stream order is callback-delivery order, **not** wire order (Observed:
  in branch ① the `WIRE_OUT` for the forwarded CANCEL follows the upstream 487
  events in the stream, while the wire shows the CANCEL leaving before the
  487). Cross-branch consistency claims above rest on message **sets** and the
  wire captures, not on event-stream order.

## Honest gaps

1. **Branch ③ is documented from the E14 corpus only** — no post-fix re-drive,
   no event-surface record. This is deliberate (see the branch ③ section) but it
   means the three-branch parity table's ③ column rests on one recording batch
   and predates the F-8 event surface entirely.
2. **Branch ③'s known defects stand, unmasked:** the AS-initiated BYE +
   outbound-leg leak (E14 review problems 1–2, registered E18) and, visible in
   this batch's branch ① re-capture too, the 180-not-relayed `onProvisional`
   gap (E18 story). Nothing in this record re-adjudicates or passes them.
3. **The branch ② forwarded CANCEL produces no `WIRE_OUT` event** (the raw
   transport-boundary send bypasses the outbound-message hook;
   `OUTBOUND_CANCEL_FORWARD` is its only marker). An F-8 "full event coverage of
   a two-leg call" reading that counts `WIRE_OUT` per outgoing datagram would
   find this one datagram uncovered. Inference from the raw-send code path;
   wire presence is Observed (`05-out-core-cancel.txt`).
4. **`UAS_FAILURE_MAPPED` never fired in any captured shape.** In both branch ②
   and branch ① the inbound CANCEL had already destroyed the inbound session
   before the downstream 487 arrived, so the mapped-reject path was unavailable
   and the exactly-once outcome took the `UAS_TERMINAL_CORRELATION` form
   (single). The mapped event presumably requires a downstream failure with no
   preceding inbound CANCEL (e.g. a plain 486 rejection) — outside this
   record's scope. Inference from code; the single-correlation-outcome wire
   behavior is Observed.
5. **Within-window claims.** "No second 487", "no BYE", and "retransmission
   stopped" are observations inside the scenario window (~2 s drive + 1.5 s
   drain). Longer-timer behavior cannot be excluded from the wire alone.
6. **Event-stream order ≠ wire order** (see the F-8 section): ordering claims
   in this record come from wire capture indices; the `-native-events.txt`
   sequences are citable for surface membership, not for wire ordering.
7. **Run accounting:** the script ran twice (instrumentation grew between
   runs); both runs behaved identically; the on-disk corpus is run 2. The two
   branch-② orderings of `out-core-cancel` vs `out-trunk-200` were observed
   across the two runs — jitter, not a behavior change.
8. **Reproducibility:** run with the IDE-bundled `libstdc++` out of the way:
   `env -u LD_LIBRARY_PATH uv run python
   testbed/contracts/sip-baseline/capture_e15_cancel_branch2.py`.

## What this record feeds

- **REQ-F-11 acceptance:** branch ② criteria 1–3, 5, and 7 have post-fix
  real-stack evidence on disk (`E15-cancel-branch2/branch2-silent-core-*`);
  criterion 4's exactly-once outcome is evidenced in its
  `UAS_TERMINAL_CORRELATION` form (gap 4 above); criterion 6 (branch ①
  regression) is evidenced by `branch1-while-proceeding-regression-*`. Wire
  facts only — declarative contract cases replaying these corpora are the
  separate REQ-F-8 criterion 5 duty and are not claimed here.
- **REQ-F-8 Part 4:** the three-branch parity duty has its per-branch record
  pointers and the cross-branch comparison table; the F-8 structured event
  surface is evidenced live (`-native-events.txt`), and the stdout-reduction
  criterion-4 shape is evidenced by the near-empty `-native-stdout.txt` files.
- **E18:** branch ③'s outbound-leg leak and the 180-not-relayed story remain
  the registered defects this record documents but does not fix.
