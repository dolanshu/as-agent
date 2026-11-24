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

# REQ-F-8: native→Python structured event callback and CANCEL three-branch real-stack parity

> **Status:** drafted 2026-11-01 (E15 batch E, document-chain front half: requirement → ADR → design); implementation landed 2026-11-01 (E15) **except the leg-terminated event** (E15 review finding D8), which — together with the F-2 call-end wiring it drives — landed **2026-11-02 (E19 batch ①)**; review record signature O-1 proxy-signed 2026-11-02 (AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature; only O-4, the PRD / M8-matrix registration, remains, awaiting separate authorisation)
> **Carried ADR:** [ADR-0031](../architecture/adr/0031-native-structured-event-callback.md)
> **Registration:** [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3 row 2 (**F-8** — "Real-stack parity for the three CANCEL branches + a native C++→Python JSON callback", v1.1 engineering supplementary work); acceptance-matrix row `REQ-F-8` in [`../acceptance/m8-test-plan-matrix.md`](../acceptance/m8-test-plan-matrix.md) (`defer`, v1.1)
> **Also closes (E13 review attributions to the E15 domain):** **F-1** (the `emit_native_log_event` JSON log path has no production caller) and **F-3** (outbound message raw text invisible at the Python boundary → call-trace outbound capture gap) from [`../reviews/2026-11-01-e13-call-trace-review.md`](../reviews/2026-11-01-e13-call-trace-review.md); E13's **F-2** (call-end trace mark never fires) is **not** claimed by this requirement
> **Evidence basis:** the native event surface observed by the E15 probe — [`../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md) §"F-8 / F-1 / F-3 status" — plus the E14 S11 CANCEL corpora. **Observed** vs **Inference** distinguished per statement.

## Business description

Today the product's native bridge (`_resip_runtime`, reSIProcate DUM) reports
call activity to Python through exactly one synchronous callback (the inbound
INVITE decision path) and one observable channel: **stdout text lines on fd
1/fd 2**, reachable only by fd-level redirection from the owning process. The
complete observed event set across all four E15 probe scenarios is five lines:

```text
RESIP_RUNTIME_LISTENING            RESIP_RUNTIME_UAC_INVITE_SENT
RESIP_RUNTIME_UAC_NEW_SESSION      RESIP_RUNTIME_UAS_ANSWER_RELAYED
RESIP_RUNTIME_UAC_FAILURE          (emitted twice for one late 487 in probe-d)
```

(Observed; all `*-native-stdout.txt` under `E15-in-dialog-probe/`.) Three facts
drive this requirement (**Observed**):

1. **No event exists for in-dialog requests** — re-INVITE, UPDATE, and PRACK
   produced zero events, so the handler layer never sees them in Python.
2. **Outbound emissions are invisible at the Python boundary** — responses and
   requests the AS itself sends (the 100-for-re-INVITE, the UPDATE 200, the
   405, the CANCEL 200, the 487) appear in wire captures but never in the event
   stream. This is exactly E13 review finding **F-3**, and it caps REQ-NF-17
   criterion 1 ("complete signalling sequence") at *partially* evidenced.
3. **The JSON log path has no production caller** — E13 review finding **F-1**:
   `emit_native_log_event` (`resip_runtime.py`) parses `RESIP_RUNTIME_*` lines
   into REQ-NF-13-shaped records, but nothing in production ever feeds it; the
   pump depends on fd redirection that only testbed probes perform.

**The requirement — three parts:**

### Part 1: structured event callback (the product event path)

The native bridge exposes an **asynchronous structured event callback** to
Python carrying, per product-relevant occurrence, a dictionary (PyObject dict)
with at least:

| Field | Content |
|---|---|
| `event` | event name (forwarded INVITE sent, response received, response relayed upstream, in-dialog request received/answered/forwarded, CANCEL received/forwarded, failure mapped, leg terminated, …) |
| `inbound_call_id` / `outbound_call_id` | the leg Call-ID(s), each when known to the bridge (both when the cross-leg mapping exists) |
| `direction` | `in` (received) / `out` (sent by the AS) |
| `method` | SIP method of the request, or the method of the transaction a response belongs to |
| `status` | response status code, when the event is a response |
| `raw` | the raw wire text of the message, **when the bridge can obtain it** (absent otherwise — no invented serializer) |

This callback is the **product event path**. The stdout `RESIP_RUNTIME_*`
**product call events are retired from the production path**; stdout text lines
are retained only for **process-lifecycle** events (`RESIP_RUNTIME_LISTENING`,
worker startup/error lines, and similar). Call-scoped events — including
call-scoped errors — travel through the callback.

### Part 2: F-1 closure — the JSON log path gains its production caller

Events arriving through the callback are emitted from the Python listener as
REQ-NF-13-shaped structured JSON log records (the record shape
`emit_native_log_event` already builds: `timestamp` / `level` / `trace_id` /
`call_id` / `direction` / `method` / `native_event` / fields). After this
requirement lands, the NF-13 native-event log contract is satisfied by the
callback→record path **without fd redirection**. The existing line parser
remains for the retained lifecycle lines and for test replay; no product
behavior may depend on scraping stdout.

### Part 3: F-3 closure — outbound raw text wired into call-trace outbound capture

When an event carries `direction="out"` and raw wire text, the Python listener
hands it to the call trace via the existing seam:
`_emit_trace_message(direction="out", call_id=…, method=…, payload=raw, …)`,
with sink semantics exactly as REQ-NF-17 and
[`../architecture/lld.md`](../architecture/lld.md) §6.1 define (TraceSink,
non-blocking, drop-on-overflow, never raises into the callback). Keying follows
the §6.1 write path: each message is recorded under the Call-ID of the leg it
belongs to (the event carries both leg IDs when mapped, so the wiring can pick
the right one). [ADR-0028](../architecture/adr/0028-call-trace-storage-and-retention.md)
is **not** overturned — its write path already names "outbound response/request"
as an emission-point class; this part is what makes that class real.

### Part 4: CANCEL three-branch real-stack parity

The registration line's parity duty is discharged with a **real-stack record
for each of the three CANCEL branches** (cross-implementation parity spirit of
ADR-0012, applied to the product native stack):

| Branch | Record source | Status |
|---|---|---|
| ① CANCEL after downstream 18x | E14 S11 `cancel-while-proceeding-*` captures + contract cases | **Existing** (`testbed/contracts/sip-baseline/S11-cancel-race/`) |
| ② CANCEL with zero downstream responses | probe-d scenario, **re-captured after the REQ-F-11 fix lands** | **To be recorded this batch** (`E15-in-dialog-probe/probe-d-cancel-silent-*` is the pre-fix baseline) |
| ③ CANCEL after downstream 200 | E14 S11 `cancel-after-200-*` captures | **Existing**, reflecting the known branch-③ defect state adjudicated by the E14 review — the record documents behavior as it is, it does not pass the defect |

## Acceptance criteria

1. **Full event coverage of a two-leg call.** For a base call scenario (and the
   REQ-F-9 / REQ-F-11 scenarios), every wire message on both legs — requests
   and responses, including those the AS originates — has a corresponding
   structured event at the Python boundary (today: zero for in-dialog and
   outbound; Observed).
2. **F-1: production caller exists.** REQ-NF-13-shaped native-event JSON
   records appear in the process log during a normal call with **no fd
   redirection**; the existing log-contract test layer (`test_resip_runtime_log_contract.py`)
   remains green against the record shape.
3. **F-3: outbound text queryable.** After Part 3 wiring, an outbound message's
   raw text is retrievable via `GET /api/v1/traces/{call_id}` with
   `direction="out"`. REQ-NF-17 criterion 1 may be declared **fully** evidenced
   only from this criterion — never before.
4. **stdout reduction.** During a call scenario, fd 1/fd 2 carry only
   process-lifecycle lines; no product call event line is emitted on stdout
   (today: five product event types on fd 1; Observed).
5. **Three-branch parity records.** Each CANCEL branch (table above) has a
   real-stack capture set on disk plus declarative contract cases replayed
   against it; branch ② is re-captured post-fix and shows the REQ-F-11
   behaviors (forward + exactly-once mapping).
6. **Non-blocking.** The callback path obeys the DUM-callback discipline
   (AGENT.md §5): no blocking I/O, no synchronous network round trips; fan-out
   (log record, trace sink) is the existing non-blocking seam.
7. **No toggle.** See Toggle adjudication.

## Toggle adjudication (AGENT.md §3.4 / ADR-0020)

**No runtime toggle is introduced.** Rationale: the structured callback
**replaces** an observability transport, not a product behavior — the only
consumers of the retired stdout product lines were fd-redirection probes (no
production consumer adjudicated anywhere in the registration chain), and the
JSON record shape consumed downstream is preserved, so the change is invisible
to legitimate log consumers. Keeping both transports behind a switch would
preserve the exact dead-path debt (F-1: a pump with no caller) that this
requirement exists to close. Rollback is revert. If the review record
adjudicates a transition toggle anyway, it must supply the ADR-0020 three
parts, and the removal condition must be the release that deletes the stdout
product-line emitter.

## Explicitly not claimed

- **Not a general DUM Python binding.** The ADR-0022 boundary stands: this is a
  product bridge surface with enumerated events, not `BUILD_PYTHON=ON`-style
  binding of DUM.
- **Not E13 F-2.** *(Superseded 2026-11-02 — E19 batch ① wired the call-end
  mark through the leg-terminated event this requirement enumerates:
  `RESIP_RUNTIME_LEG_TERMINATED` → `notify_leg_terminated` →
  `_emit_trace_call_end` + the controller drop; the E13 review F-2 disposition
  is closed. Original claim retained below for traceability.)* The call-end
  trace mark (`notify_leg_terminated` /
  `_emit_trace_call_end` having a production caller) is **not** closed by this
  requirement; leg-terminated *events* are in the event surface, but wiring the
  trace call-end mark through them is a separate adjudication (E13 review F-2).
- **Not OTel.** Structured log records and trace-sink records are the existing
  REQ-NF-13 / REQ-NF-17 seams; no span/trace integration is introduced or
  claimed (ADR-0005 unchanged).
- **Raw text is best-effort.** Where the bridge cannot obtain the encoded wire
  text for a message it emits, the `raw` field is absent and the trace payload
  records what is available — the same honesty seam as
  `summary_body_text` (`resip_runtime.py`); no serializer is invented on the
  Python side (AGENT.md §5).
- **Not implemented.** *(Superseded — the implementation landed 2026-11-01
  (E15) and the leg-terminated event with its F-2 call-end wiring landed
  2026-11-02 (E19 batch ①); criteria remain acceptance targets until their own
  evidence is collected.)* Every "today" statement above is the observed current
  state; all criteria are targets. *(Updated 2026-11-02, E15 closing batch: the
  branch-② raw-send CANCEL now emits a `WIRE_OUT` event (D3 — criterion 1's
  letter complete) and the declarative contract replay for the branch-② corpus
  landed (D9 — criterion 5's contract-case half); review findings D1–D11 are
  all closed and the review record's open item is the maintainer signature
  O-1 only — proxy-signed 2026-11-02 under maintainer chat authorisation
  「授权代签」 (not a handwritten signature; only O-4, the PRD / M8-matrix
  registration, remains, awaiting separate authorisation).)*

## Evidence and reports

- E15 probe observation record (authoritative fact base):
  [`../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md)
- Native stdout/stderr captures: [`../../testbed/contracts/sip-baseline/E15-in-dialog-probe/`](../../testbed/contracts/sip-baseline/E15-in-dialog-probe/) (`*-native-stdout.txt`, `*-native-stderr.txt`, per scenario)
- E13 review (F-1/F-2/F-3 origin): [`../reviews/2026-11-01-e13-call-trace-review.md`](../reviews/2026-11-01-e13-call-trace-review.md)
- REQ-NF-17 / lld §6.1 (sink semantics the outbound capture must satisfy):
  [`req-nf-17-call-trace-retention.md`](req-nf-17-call-trace-retention.md), [`../architecture/lld.md`](../architecture/lld.md) §6.1
- CANCEL branch corpora: [`../../testbed/contracts/sip-baseline/S11-cancel-race/`](../../testbed/contracts/sip-baseline/S11-cancel-race/) (E14), `E15-in-dialog-probe/probe-d-cancel-silent-*` (E15 baseline)
- M8-era baseline pointer: [`../reviews/m8-phase-a-f6-f8-note-2026-10-06.md`](../reviews/m8-phase-a-f6-f8-note-2026-10-06.md) N2 #3
- Design: [ADR-0031](../architecture/adr/0031-native-structured-event-callback.md); implementation landing design in [`../architecture/lld.md`](../architecture/lld.md) §6.2
