# NOTE — E13 outbound-emission gap (recorded 2026-11-01)

This is an informational note, **not pass evidence** for anything. It records an honest
capability boundary of the call-trace capture seam landed by E13 batches A–D
(REQ-F-13 / REQ-NF-7 / REQ-NF-17; ADR-0028; lld.md §6.1).

## What IS captured today

| Emission point | Where | Payload |
|---|---|---|
| INBOUND INVITE request | `src/platform/src/as_platform/sip/resip_runtime.py:398` (`_emit_trace_message(direction="in", ...)`, called before the decision so rejected calls trace too) | the raw **body text** the native bridge hands Python: `summary_body_text(sip_summary)` (`resip_runtime.py:127`); the full raw wire text (start-line + headers + body) is **not** surfaced by the native binding |
| CALL-END mark | **NOT captured in any runtime mode** — `notify_leg_terminated` has no production caller, so `_emit_trace_call_end` never fires (the native `terminated` callback is wired to `SipStackService._on_dialog_terminated`, decrement-only). Dead code; same disposition as OUTBOUND: **pending E15** native-bridge work (see review F-2). | n/a |

## What is NOT captured today

- **CALL-END mark** (the leg-termination signal). Although `notify_leg_terminated` exists
  and emits `_emit_trace_call_end`, it has **no production caller** — the native `terminated`
  callback is wired to `SipStackService._on_dialog_terminated` (decrement-only), not to
  `notify_leg_terminated`. So `call_end_at` is never written in any runtime mode; this is
  dead code pending E15 native-bridge wiring (review F-2, 2026-11-01). Same honest
  disposition as OUTBOUND: until wired, no document may claim the CALL-END mark is captured.
- **OUTBOUND messages** (responses and requests sent on either leg). Two independent
  reasons, both confirmed on disk 2026-11-01:
  1. the native log-event pump `emit_native_log_event`
     (`src/platform/src/as_platform/sip/resip_runtime.py:63`) exists with a contract
     (`resip_runtime_log_contract.py`) and tests, but has **no production caller** —
     nothing forwards native console lines into it in the product path;
  2. the C++ bridge surfaces no outbound raw text at the Python boundary, so there is
     no outbound payload to record even if the pump were wired.
- Extending capture to outbound traffic therefore requires native-bridge work and is
  **E15 scope** (`handoff/2026-10-29-r2612-cont-execution-plan.md` §6 E15;
  `make m2-platform-resip-build` + `make gate-native`), not a config-service or store gap.

## Consequence

- REQ-NF-17 criterion 1 ("the complete signalling sequence of one call can be retrieved
  by Call-ID") is only **partially evidenced**: retrieval by Call-ID, storage, retention
  and the authenticated/audited query endpoint are proven
  (`PASS-e13-store-integration-pg12-2026-11-01.txt`,
  `PASS-e13-trace-api-integration-2026-11-01.txt`), but the captured sequence is
  **inbound-INVITE only** — neither OUTBOUND nor the CALL-END mark is captured today
  (F-2 corrects the earlier "call-end captured" claim).
- Recorded as findings **F-1**, **F-2** and **F-3** (F-2 BLOCKER; F-1/F-3 P0 for
  criterion-1 completeness) in the review record
  [`../../reviews/2026-11-01-e13-call-trace-review.md`](../../../reviews/2026-11-01-e13-call-trace-review.md).
  F-2 is adjudicated as an honest re-scope (Option B): CALL-END is treated like OUTBOUND,
  pending E15. Until F-1/F-2/F-3 are closed via the E15 native-bridge extension, no
  document may claim REQ-NF-17 criterion 1 fully met.
