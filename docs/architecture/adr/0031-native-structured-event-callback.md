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

# ADR-0031 — Structured native→Python event callback replaces the stdout product-event path; outbound capture wiring

- **Status**: accepted (E15 batch E; review record signed 2026-11-02 — O-1 proxy-signed by AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature; PRD / M8-matrix registration O-4 still gated on separate authorisation)
- **Date**: 2026-11-01
- **Decides**: the product event transport is a structured native→Python callback (PyObject dict); stdout keeps only process-lifecycle lines; outbound raw wire text is wired into the call-trace outbound capture — extending ADR-0028's capture completeness, not overturning it
- **Responds to REQ**: [REQ-F-8](../../requirements/req-f-8-native-event-callback-parity.md) (registration: [`../../next-release-v1.1-plan.md`](../../next-release-v1.1-plan.md) §3-2); closes E13-review findings **F-1** and **F-3** (attributed to the E15 domain)

## Context

The native bridge's entire observable event surface, as measured by the E15
probe across four scenarios, is **five stdout text lines on fd 1/fd 2**:

```text
RESIP_RUNTIME_LISTENING   RESIP_RUNTIME_UAC_INVITE_SENT   RESIP_RUNTIME_UAC_NEW_SESSION
RESIP_RUNTIME_UAS_ANSWER_RELAYED   RESIP_RUNTIME_UAC_FAILURE
```

(Observed; `testbed/contracts/sip-baseline/E15-in-dialog-probe/*-native-stdout.txt`; observation record
[`../../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md`](../../acceptance/artifacts/e15/2026-11-01/NOTE-e15-in-dialog-probe-observations.md)
§"F-8 / F-1 / F-3 status".) Three structural gaps follow (**Observed**):

1. **In-dialog requests produce zero events** — re-INVITE, UPDATE, PRACK are
   invisible to Python; an event design must add these events, not just
   re-transport existing ones.
2. **Outbound emissions are invisible at the Python boundary** — every message
   the AS itself sends (the 100-for-re-INVITE, the UPDATE 200, the 405, the
   CANCEL 200, the 487) appears in wire captures but never in the event
   stream. This is E13-review finding **F-3**, and it caps REQ-NF-17 criterion
   1 at *partially* evidenced: the call-trace write path
   ([ADR-0028](0028-call-trace-storage-and-retention.md), lld §6.1) names
   "outbound response/request" as an emission-point class that has no producer.
3. **The JSON log pump has no production caller** — E13-review finding **F-1**:
   `emit_native_log_event` (`src/platform/src/as_platform/sip/resip_runtime.py`)
   builds REQ-NF-13-shaped records from `RESIP_RUNTIME_*` lines, but the lines
   are reachable only by fd-level redirection that only testbed probes perform;
   no production caller exists.

The F-8 registration line (`next-release-v1.1-plan.md` §3-2) bundles this with
the CANCEL three-branch real-stack parity duty: branch ① and ③ already have
real-stack records (E14 S11 corpus), branch ② gets its post-fix record when
[ADR-0030](0030-cancel-branch2-forward.md) lands.

## Decision

1. **One structured event callback is the product event path.** The native
   bridge exposes an asynchronous callback to Python carrying a dictionary per
   product-relevant occurrence: `event`, `inbound_call_id` /
   `outbound_call_id` (each when known; both when the cross-leg mapping
   exists), `direction` (`in`/`out`), `method`, `status` (responses), and
   `raw` — the raw wire text **when the bridge can obtain it** (field absent
   otherwise; no serializer is invented at the Python boundary, preserving the
   existing honesty seam). Event classes cover at minimum: forwarded INVITE
   sent, response received on the outbound leg, response relayed upstream,
   in-dialog request received/answered/forwarded (F-9's new bridge points),
   CANCEL received/forwarded, failure mapped, leg terminated.
2. **stdout is reduced to process-lifecycle lines.** `RESIP_RUNTIME_LISTENING`,
   worker startup/error, and similar stay on stdout; all **call-scoped** events
   — including call-scoped errors — migrate to the callback. No product
   behavior may depend on scraping stdout.
3. **F-1 closes**: the Python listener emits the callback events as
   REQ-NF-13-shaped structured JSON log records through the existing native-log
   path — `emit_native_log_event`'s record shape gains its production caller,
   and the NF-13 native-event contract holds without fd redirection. The line
   parser remains for lifecycle lines and test replay.
4. **F-3 closes**: events carrying `direction="out"` with raw text are handed
   to the call trace via `_emit_trace_message(direction="out", …)`, with sink
   semantics exactly as REQ-NF-17 / lld §6.1 define (TraceSink, non-blocking,
   drop-on-overflow, never raises into the callback); keying follows the §6.1
   write path — each message recorded under the Call-ID of the leg it belongs
   to.
5. **ADR-0028 is not overturned — this is its capture-completeness
   extension.** ADR-0028 decided storage, retention, and cleanup; its write
   path already enumerated outbound messages as an emission-point class. This
   ADR supplies the missing producer for that class. The retention, schema, and
   query decisions stand unchanged.
6. **Three-branch parity evidence standard**: branch ① = existing E14 S11
   `cancel-while-proceeding-*` captures; branch ② = re-captured after the
   ADR-0030 fix (probe-d scenario); branch ③ = existing E14 S11
   `cancel-after-200-*` captures, documenting the branch as it behaves
   (including its known, separately-tracked defect) — a parity record is not a
   pass.
7. **Toggle: none.** The callback **replaces** an observability transport; the
   only known consumers of the retired stdout product lines were
   fd-redirection probes, and the downstream JSON record shape is preserved.
   Full rationale in REQ-F-8 §Toggle adjudication; if the review record
   adjudicates a transition toggle, its removal condition must be the release
   deleting the stdout product-line emitter.

The callback signature, emission points, and Python wiring land in
[`../../architecture/lld.md`](../../architecture/lld.md) §6.2; the callback
must obey the DUM-callback non-blocking discipline (AGENT.md §5) with fan-out
through the existing non-blocking seams.

## Consequences

### Positive

- REQ-NF-17 criterion 1 becomes fully satisfiable: outbound raw text reaches
  the trace store, so a call's complete signalling sequence is queryable.
- REQ-NF-13's native-event log contract is met by a production path instead of
  a test-only redirection trick.
- In-dialog activity (F-9) and CANCEL handling (F-11/ADR-0030's exactly-once
  outcome) become observable at the moment they are built, instead of being
  wired for observability after the fact.

### Negative / accepted

- **Raw text is best-effort.** Where the bridge cannot obtain the encoded wire
  text for a message it emits, the `raw` field is absent and the trace payload
  records only what is available. Accepted to avoid inventing a SIP serializer
  in Python; the gap is visible per-record rather than hidden.
- **Per-leg keying means a two-leg call is two `trace_call` rows** (caller-leg
  and core-leg Call-IDs). A single business-call view across legs was never
  decided by ADR-0028 and is not decided here; today's query answers per
  Call-ID. Registered as an open UX/correlation question, not silently assumed
  into this batch.
- **stdout product lines are removed** — any consumer that scrapes fd 1/fd 2
  for call events breaks. No production consumer is adjudicated to exist (the
  only known consumers were probe-side fd redirection); the risk is accepted
  and documented rather than guarded by a toggle.
- **The callback adds per-message work at the Python boundary on the DUM
  thread.** It must stay non-blocking (bounded, non-raising fan-out); a
  misbehaving consumer would pressure the call path — the same discipline
  ADR-0005 already enforces for telemetry, now applied at one more seam.
- **E13 F-2 remains open**: leg-terminated *events* exist in the surface, but
  the call-end trace mark (`notify_leg_terminated` production caller) is not
  wired by this ADR; it stays with its E13-review disposition.

## Alternatives considered

| Option | Why not |
|---|---|
| Keep stdout as the transport, teach Python to capture fd 1/fd 2 | The fd-redirection trick is a testbed maneuver, not a production mechanism (in-process fd hijacking, race-prone, unparseable under concurrency); it is exactly the debt F-1 registers. |
| Ship events only for the new F-9/F-11 points, keep existing five on stdout | Two transports for one event class, with the old one still carrying call events; keeps half of F-1/F-3 open and makes every consumer handle both. |
| Push raw wire text into the existing `on_invite` `sip_summary` and skip a new callback | `on_invite` is the synchronous decision path for one message type; widening it into a general event channel overloads a decision seam and still misses responses the AS originates. |
| Toggle stdout vs callback per deployment | Preserves the dead-path debt the registration exists to close; no production consumer adjudicated for the stdout variant. See Decision 7. |

## Evidence

- E15 probe event-surface facts: all four `*-native-stdout.txt` / `*-native-stderr.txt` under `testbed/contracts/sip-baseline/E15-in-dialog-probe/`; observation record §"F-8 / F-1 / F-3 status" (five-line set; zero in-dialog/outbound events; fd-capture mechanism sanity-checked so empty stderr means "nothing written").
- E13 review findings F-1/F-3: `docs/reviews/2026-11-01-e13-call-trace-review.md`; call-end F-2 disposition in lld §6.1 amendment.
- Python-side grounding: `src/platform/src/as_platform/sip/resip_runtime.py` (`emit_native_log_event`, `_emit_trace_message`, `extension.start` callback wiring); sink semantics `src/platform/src/as_platform/trace/sink.py`.
- CANCEL parity corpora: `testbed/contracts/sip-baseline/S11-cancel-race/` (E14 branches ①/③), `E15-in-dialog-probe/probe-d-cancel-silent-*` (branch ② pre-fix baseline).

## Related

- [ADR-0028](0028-call-trace-storage-and-retention.md) — extended (capture completeness), not overturned; no amendment to its decisions required.
- [ADR-0005](0005-observability-otel.md) — non-blocking export discipline; unchanged and reinforced at the new seam.
- [ADR-0022](0022-resiprocate-b2bua-control.md) — bridge boundary; the callback is a product bridge surface, not a general DUM binding.
- [ADR-0029](0029-in-dialog-reinvite-update-relay.md) / [ADR-0030](0030-cancel-branch2-forward.md) — the feature decisions whose bridge points emit through this surface.
- [`../system-architecture.md`](../system-architecture.md) — **no sync required**: the transport change is inside the bridge boundary ADR-0022 describes; no §0 ledger line is overturned (observability decisions ADR-0005/ADR-0017/ADR-0028 all stand).
