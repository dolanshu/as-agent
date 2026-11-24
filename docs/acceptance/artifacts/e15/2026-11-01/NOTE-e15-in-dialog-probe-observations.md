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

# NOTE — E15 in-dialog / CANCEL-branch-2 probe observations (recorded 2026-11-01)

This is an **observation record, not pass evidence**. Per AGENT.md §5 ("SIP stack
behavior is observed, not assumed"), it captures what the product's native
`_resip_runtime` (reSIProcate DUM) actually does with in-dialog requests and with a
CANCEL arriving while the downstream leg has produced zero responses, before any
F-9 / F-11 requirement text, ADR, or implementation work is adjudicated. No product
code was changed for this probe; the branch is R2612.

- Probe script: `testbed/contracts/sip-baseline/probe_e15_in_dialog.py`
- Wire + console captures: `testbed/contracts/sip-baseline/E15-in-dialog-probe/` (47 files)
- Wiring: identical to `capture_cancel_race.py` / `test_m7_forward_two_leg_integration.py` —
  one trunk-side (caller) UDP peer, one core-side (called) UDP peer, one FORWARD rule
  (`+15558675309` → `sip:+15559990002@127.0.0.1:<core_port>;transport=udp`), fresh
  listener per scenario, every datagram captured verbatim.
- Native event surface: during each scenario the process fd 1 and fd 2 were redirected
  into temp files (`os.dup2`) and restored afterwards; the captured console streams are
  written verbatim as `<tag>-native-stdout.txt` / `<tag>-native-stderr.txt`. The
  fd-capture mechanism itself was sanity-checked (raw fd-level writes to both fds are
  captured), so an empty stderr file below means "nothing was written", not "not captured".

Every scenario below distinguishes **Observed** (wire capture or console line) from
**Inference** (code-supported reasoning, not directly visible on the wire).

## Run accounting (rerun discipline)

- Run 1: probe-a/b/c were truncated mid-flow by a bug in the probe script itself
  (`header_values` in the capture template does not know the `contact` header name —
  the probe's own helper, not the stack); probe-d ran to completion.
- Run 2 (final, the corpus on disk): all four scenarios ran to their planned
  observation end after fixing the probe helper and the wire-file-name regex. Every
  scenario was therefore rerun at most once (≤ 2 runs each); probe-d was observed
  twice with consistent results. No run was repeated to chase a desired behavior —
  the gaps below are final for this record.

## probe-a-reinvite — in-dialog re-INVITE (F-9)

Drive sequence: full call establishment (inbound INVITE with SDP offer → outbound
INVITE → core 200 + answer SDP → upstream 200 relayed → caller 2xx ACK → AS
downstream 2xx ACK), then the caller sends an in-dialog re-INVITE on the inbound
dialog: new CSeq (`2 INVITE`), new SDP offer, dialog state (To with the AS tag
`bcc0e9a5`, From `s11-caller`, same Call-ID), Request-URI = the Contact of the
upstream 200, fresh Via branch, no Route. The core peer would have answered a
forwarded re-INVITE with 200 + answer SDP.

Wire captures (9): `probe-a-reinvite-01-in-trunk-invite.txt` … `07-in-trunk-ack.txt`
(base call, message set identical to the E14 `cancel-after-200` base), then
`08-in-trunk-invite.txt` (the re-INVITE), `09-out-trunk-100.txt`.

Native stdout events (full sequence):

```text
RESIP_RUNTIME_LISTENING address=127.0.0.1 advertised=127.0.0.1 udp_port=47574
RESIP_RUNTIME_UAC_INVITE_SENT outgoing_call_id=YoeDFh0aQoYGk_yWA4Ntow.. inbound_call_id=e15-in-dialog-probe-reinvite-...@127.0.0.1 route_uri=sip:+15559990002@127.0.0.1:46292;transport=udp
RESIP_RUNTIME_UAC_NEW_SESSION outgoing_call_id=YoeDFh0aQoYGk_yWA4Ntow..
RESIP_RUNTIME_UAS_ANSWER_RELAYED outgoing_call_id=YoeDFh0aQoYGk_yWA4Ntow..
```

Observed conclusions:

- **The AS forwarded nothing to the core peer** within the 3.0 s observation window
  (+1.5 s drain) after the re-INVITE: no re-INVITE, no new INVITE, no request of any
  kind (observed, wire).
- **The AS answered the re-INVITE with `100 Trying` (CSeq `2 INVITE`)** and then sent
  no final response within the window. No 481 / 488 / 500 / 501 was produced
  (observed, wire).
- The AS emitted **no native event at all** for the re-INVITE (observed, console).
- The AS sent no BYE and no other teardown during the window (observed, wire); the
  dialog itself stayed up.

Inference (code-supported, not wire-proven): a re-INVITE is an in-dialog offer that
DUM dispatches to `onOffer`, which is a no-op on the product forward path
(`runtime_module.cxx` returns immediately unless the accept-all harness is on), so the
offer is never answered and DUM's auto-100 is the only reaction; no cross-leg forward
logic exists for in-dialog INVITEs.

**Bottom line: in-dialog re-INVITE is not relayed and not finally answered today —
the re-INVITE transaction hangs after 100 Trying. F-9 re-INVITE has no existing
behavior to preserve; it is net-new bridge work.**

## probe-b-update — in-dialog UPDATE, bodyless then with SDP (F-9)

Drive sequence: base call as in probe-a, then the caller sends an in-dialog UPDATE
without a body (CSeq `2 UPDATE`), waits, then an UPDATE with an SDP offer
(CSeq `3 UPDATE`). The core peer would have answered a forwarded UPDATE with 200
(+ answer for the SDP one).

Wire captures (11): base call `01`–`07`, `08-in-trunk-update.txt` (bodyless),
`09-out-trunk-200.txt` (CSeq `2 UPDATE` → `200 OK`), `10-in-trunk-update.txt`
(SDP offer), `11-out-trunk-100.txt` (CSeq `3 UPDATE` → `100 Trying`).

Native stdout events: same four-event shape as probe-a (LISTENING, UAC_INVITE_SENT,
UAC_NEW_SESSION, UAS_ANSWER_RELAYED); **no event for either UPDATE** (observed).

Observed conclusions:

- **Bodyless UPDATE: the AS answered `200 OK` itself** (CSeq `2 UPDATE`, To = AS tag,
  `Allow: INVITE, ACK, CANCEL, OPTIONS, BYE, UPDATE`) and forwarded nothing to the
  core peer (observed, wire).
- **SDP-offer UPDATE: the AS answered `100 Trying` (CSeq `3 UPDATE`) and then sent no
  final response within the window**; nothing was forwarded to the core peer
  (observed, wire). Same hang shape as the re-INVITE: an in-dialog offer is never
  answered.
- No 481 / 500 / 501 for either UPDATE (observed, wire).

Inference (code-supported): DUM's InviteSession handles UPDATE session-locally — a
bodyless UPDATE is auto-answered 200 by the stack, an UPDATE carrying an offer enters
the same never-answered-offer state as the re-INVITE. The `Allow` list on the 200
confirms UPDATE is in the session's declared capability set, but nothing forwards it
cross-leg.

**Bottom line: UPDATE never crosses the B2BUA. Bodyless UPDATE gets a stack-local
200; UPDATE with offer hangs after 100. F-9 UPDATE is net-new bridge work.**

## probe-c-prack — reliable 180 (100rel) and PRACK (F-9)

Drive sequence: inbound INVITE → outbound INVITE; the core peer answers the outbound
INVITE with `180 Ringing` carrying `Require: 100rel` and `RSeq: 1` (built by the
probe by inserting the two header lines into the standard peer 180). Observation
window; then the core peer sends 200 + answer SDP and the call is established
normally; finally the caller sends a synthetic in-dialog PRACK (CSeq `2 PRACK`,
`RAck: 1 1 INVITE` — fabricated, see honest gaps).

Wire captures (10): `01-in-trunk-invite`, `02-out-trunk-100`, `03-out-core-invite`,
`04-in-core-180` (the reliable 180), `05-in-core-200`, `06-out-core-ack`,
`07-out-trunk-200`, `08-in-trunk-ack`, `09-in-trunk-prack`, `10-out-trunk-405`.

Native stdout events: same four-event shape; **no event related to the 1xx, to
PRACK, or to relaying** (observed).

Observed conclusions:

- **The reliable 180 (Require: 100rel, RSeq: 1) was not relayed upstream** within the
  3.0 s window: no 1xx of any kind reached the caller after the AS's own 100 Trying
  (observed, wire). Consistent with the E14 finding that ordinary 180 is not relayed
  either (`onProvisional` is an empty override — code citation, not a wire conclusion).
- **The AS generated no PRACK towards the core peer** in response to the reliable
  provisional (observed, wire) — DUM did not auto-PRACK downstream either.
- The call establishment completed normally afterwards (200 relayed, both ACKs). This
  run's ordering: the AS's downstream 2xx ACK (`06-out-core-ack`) preceded the
  upstream 200 relay (`07-out-trunk-200`) — the same run-to-run ordering jitter E14
  documented (observed).
- **The synthetic in-dialog PRACK was answered `405 Method Not Allowed`** (CSeq
  `2 PRACK`) with `Allow: INVITE, ACK, CANCEL, OPTIONS, BYE, UPDATE` — PRACK is not
  in the declared capability set — and nothing was forwarded to the core peer
  (observed, wire).

**Bottom line: PRACK has no trigger condition today (no reliable provisional is ever
relayed upstream, and the AS never PRACKs downstream on its own), and a forced
in-dialog PRACK is rejected 405. The 100rel/PRACK capability surface is empty; F-9
PRACK is net-new bridge work.**

## probe-d-cancel-silent — F-11 branch 2: CANCEL with zero downstream responses

Drive sequence: inbound INVITE → outbound INVITE; the core peer then stays completely
silent (no response of any kind; only the AS's outbound INVITE retransmissions were
observed on the core socket, collapsed ×2 as retransmissions over the scenario
window). The caller then sends CANCEL in the exact race wire form (same
Request-URI/Via branch/From/To without tag/Call-ID as the INVITE, CSeq `1 CANCEL`).
Afterwards the core peer answers the outbound INVITE with a late `487 Request
Terminated` (a standard peer's answer once it eventually responds); a core-side
200-for-CANCEL was not sent because no CANCEL ever reached the core for it to answer.

Wire captures (9): `01-in-trunk-invite`, `02-out-trunk-100`, `03-out-core-invite`,
`04-in-trunk-cancel`, `05-out-trunk-200` (CSeq `1 CANCEL` → `200 OK`, To = AS tag
`51459425`), `06-out-trunk-487` (CSeq `1 INVITE` → `487 Request Terminated`),
`07-in-trunk-ack` (caller's non-2xx ACK), `08-in-core-487` (late downstream 487),
`09-out-core-ack` (the AS's non-2xx ACK for it).

Native stdout events (full sequence):

```text
RESIP_RUNTIME_LISTENING address=127.0.0.1 advertised=127.0.0.1 udp_port=48075
RESIP_RUNTIME_UAC_INVITE_SENT outgoing_call_id=BL59doK9tolFl01Yi-1R1Q.. inbound_call_id=e15-in-dialog-probe-cancel-silent-...@127.0.0.1 route_uri=sip:+15559990002@127.0.0.1:47738;transport=udp
RESIP_RUNTIME_UAC_FAILURE outgoing_call_id=BL59doK9tolFl01Yi-1R1Q.. status=487
RESIP_RUNTIME_UAC_FAILURE outgoing_call_id=BL59doK9tolFl01Yi-1R1Q.. status=487
```

Observed conclusions:

- **The AS answered the caller's CANCEL with `200 OK`** (observed, wire).
- **The AS forwarded nothing downstream**: with zero responses ever received from the
  core peer, no CANCEL — and no other request — left the AS towards the core
  (observed, wire). **F-11 branch 2's CANCEL-forward does not happen today.**
- **The AS answered the inbound INVITE with `487 Request Terminated`** and the caller's
  non-2xx ACK closed the inbound transaction cleanly (observed, wire). One 487, one
  ACK, no duplicate ACK on either leg (observed, wire).
- **The late downstream 487 was ACK'd by the AS on the core side** (non-2xx ACK,
  transaction-correct; observed, wire) and produced **no new traffic towards the
  caller** — in particular no second 487, no BYE (observed, wire).
- The console logged **`RESIP_RUNTIME_UAC_FAILURE status=487` twice** for the single
  late 487, and emitted **neither `RESIP_RUNTIME_UAS_FAILURE_MAPPED` nor
  `RESIP_RUNTIME_UAC_CORRELATION_MISS`**, with the captured stderr genuinely empty
  (observed, console). The worker stayed alive afterwards (the downstream ACK was
  emitted after both failure events).
- The outbound INVITE transaction was never cancelled downstream and kept
  retransmitting until the late 487 arrived (collapsed retransmissions core=2,
  trunk=2; observed).

Inference (code-supported, not wire-proven): the CANCEL-forward branch
(`runtime_module.cxx` L1157–1176) only runs from `onTerminated(..., RemoteCancel, ...)`;
in this shape the forward condition did not result in a downstream CANCEL even though
`RESIP_RUNTIME_UAC_NEW_SESSION` had fired. Likewise, `onFailure`'s correlation →
`reject()` → `UAS_FAILURE_MAPPED` path (L1105–1121) operates on a
`ServerInviteSessionHandle` whose session the CANCEL already terminated; a handler
exception would be swallowed inside resip's internal dispatch with logging suppressed
(`Log::initialize(Log::Cout, Log::None, ...)`), which would explain both the missing
MAPPED line and the duplicated UAC_FAILURE without any stderr trace. These are
mechanism hypotheses for the requirement/ADR phase to confirm in code — the wire and
console facts above are the authoritative observations.

**Bottom line for F-11 branch 2: caller-side teardown converges correctly (200 for
CANCEL, one 487, caller ACK), but the outbound leg receives nothing — no CANCEL
forward, and the late downstream 487 leaves no upstream trace (no mapping event, no
trunk traffic, two silent UAC_FAILURE console lines). The outbound leg's teardown is
an observably unresolved path today.**

## F-8 / F-1 / F-3 status: the native event surface seen by this probe

Across all four scenarios the complete set of `RESIP_RUNTIME_*` events the native
bridge emitted is:

```text
RESIP_RUNTIME_LISTENING            (fd 1, once per listener)
RESIP_RUNTIME_UAC_INVITE_SENT      (fd 1, forward branch)
RESIP_RUNTIME_UAC_NEW_SESSION      (fd 1, client usage created)
RESIP_RUNTIME_UAS_ANSWER_RELAYED   (fd 1, 200 relayed upstream)
RESIP_RUNTIME_UAC_FAILURE          (fd 1, downstream failure; emitted twice in probe-d)
```

Observed facts:

- All native events are **console text on fd 1 / fd 2** (`std::cout` / `std::cerr`
  with `std::endl`), reachable only by fd-level redirection from the owning process.
  Nothing arrives in Python except the synchronous `on_invite` callback — the
  `emit_native_log_event` pump in `resip_runtime.py` has no production caller (E13
  finding F-1, re-confirmed: no `RESIP_RUNTIME_*` line was ever observable from the
  Python layer in any of these scenarios).
- **No event exists for in-dialog requests at all**: re-INVITE, UPDATE, and PRACK
  produced zero console events — the handler layer never sees them, so an F-8
  structured event design must add both the events and the transport.
- Outbound emissions (responses and requests the AS sends) are invisible at the Python
  boundary (E13 findings F-1/F-3 re-confirmed by the wire captures: the capture peers
  saw messages the event stream never mentioned, e.g. the 100-for-re-INVITE, the
  UPDATE 200, the 405, the CANCEL 200, the 487).

## Honest gaps

1. Observation windows are 3.0 s per probe step + 1.5 s final drain. "No final
   response" claims are within-window claims; a stack offer/answer timeout longer
   than the window cannot be excluded from the wire alone (the code shows no such
   timer on this path — inference).
2. The double `UAC_FAILURE` in probe-d is an observed fact; its attribution
   (swallowed handler exception vs. DUM re-dispatch) is inference, not wire-proven.
3. The "AS relays a reliable 1xx" and "AS forwards a PRACK" branches of probe-c were
   never exercised because the trigger never occurred (no relay happened); those
   arms of the probe record absence, not behavior.
4. The probe-c in-dialog PRACK carries a fabricated `RAck: 1 1 INVITE` (no RSeq was
   ever learned, since nothing was relayed). The observed 405 is therefore the answer
   to "PRACK on an established dialog without a pending reliable provisional", not to
   a protocol-valid PRACK of a relayed 1xx.
5. Run 1 truncated probe-a/b/c with a probe-script bug before their in-dialog steps;
   run 2 is the only complete run for those scenarios. probe-d ran twice with
   consistent results.
6. Reproducibility note: in this IDE's shell the extension import fails with
   `GLIBCXX_3.4.29 not found` because `LD_LIBRARY_PATH` points at a trae-cn-server
   bundled older `libstdc++.so.6`; run the probe with the variable cleared:
   `env -u LD_LIBRARY_PATH uv run python testbed/contracts/sip-baseline/probe_e15_in_dialog.py`.

## What this record feeds

- **F-9** (re-INVITE / UPDATE / PRACK): no existing relaying behavior on any of the
  three; bodyless UPDATE gets a stack-local 200 (the only "working" in-dialog case);
  the requirement/ADR must treat all three as net-new native-bridge work and decide
  whether the stack-local 200 is preserved or superseded.
- **F-11 branch 2** (CANCEL before any downstream response): no downstream CANCEL
  forward; caller side converges (200 + 487 + ACK); outbound-leg teardown and the
  late-487 path are the gaps the requirement must cover (the harness-mode
  `earlyCancelHarness` branch is not this product path).
- **F-8 / F-1 / F-3**: the event surface is fd-1/fd-2 console text with no in-dialog
  or outbound coverage; the structured async event design has to add the missing
  events, not just re-transport the existing ones.
