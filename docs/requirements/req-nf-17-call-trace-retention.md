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

# REQ-NF-17: call-trace retention and storage

> **Status:** reviewed and accepted 2026-10-31 (review record signed; external RPO/RTO commitment gated on measured failover drill, REQ-NF-18 criterion 5) — implementation landed 2026-11-01 (see the implementation note below)
> **Carried ADR:** [ADR-0028](../architecture/adr/0028-call-trace-storage-and-retention.md)
> **PRD index:** not yet registered — declaring REQ-NF-17 in `prd.md` requires a row in `m8-test-plan-matrix.md`, which changes the frozen M8 counts; left to the maintainer to authorise
> **Decided values inherited from:** O4 (retention 10 days, deployment-configurable) and D5 (in-cluster PostgreSQL) — both adjudicated by the maintainer and recorded in [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §3-1.

## Business description

A single call (identified by its Call-ID) must leave a trace that can be retrieved
during a defined retention window, for fault demarcation and for the operator's
compliance obligations. This REQ fixes **where** the trace lives, **how long** it
lives, and **what happens when it expires**. It does not define the console UI,
and it does not define how the trace is produced — the production of the trace is
REQ-F-13 / NF-7 (Call-ID tracing).

Decided values (not re-opened by this REQ):

| Item | Value |
|---|---|
| Retention (O4) | **Default 10 days**, configurable per deployment |
| Storage (D5) | **In-cluster PostgreSQL**, provided by the bundled state store of ADR-0026 |
| Redis | Continues to serve **runtime** checkpoints; it is not the retention store |

## Acceptance criteria

1. The complete signalling sequence of one call can be retrieved by Call-ID
   within the retention window.
2. Retention defaults to **10 days** and is **configurable per deployment**; the
   meaning and the bounds of the configuration item are written into the LLD and
   the product documentation.
3. The **cleanup trigger point** and the **time-counting basis** are defined
   explicitly in the LLD (this is a hard requirement of `plan.md` §5.1 O4). The
   counting basis must be unique. Recommended: **call end time**, not write time
   — otherwise back-filled or late-written records are purged prematurely.
4. Expired data is deleted, and the deletion action is **auditable** (consistent
   with PDPO and [`../product/security-privacy.md`](../product/security-privacy.md) §4.1).
5. The lifecycle of Redis runtime checkpoints is kept **distinct** from the
   PostgreSQL retention records: the former is runtime state, the latter is
   retained payload.
6. The feature's toggle is adjudicated under ADR-0020 with all three parts:
   default state, canary, and removal condition.
7. Any query entry point is authenticated **and** audited (`AGENT.md` §13).

## Implementation note (2026-11-01)

Implemented per [ADR-0028](../architecture/adr/0028-call-trace-storage-and-retention.md) and
[lld.md §6.1](../architecture/lld.md) (E13 batches A–D, 2026-11-01):

- **Storage**: PostgreSQL schema `as_trace` (`trace_call` / `trace_message`), created by
  `as-config-migrate` importing the DDL from `as_platform.trace.schema` (single source of
  schema truth).
- **Retention**: purge basis is the **call end time** —
  `purge_at = COALESCE(call_end_at, last_activity_at + abandoned_after_seconds) + retention_seconds`
  — default **10 days**, configurable per deployment (`AS_TRACE_RETENTION_DAYS`), bounds
  enforced fail-closed at startup.
- **Toggle**: `AS_CALL_TRACE_ENABLED` default **off**; the ADR-0020 three parts (default
  state, canary, removal condition) are recorded in lld.md §6.1 (criterion 6).
- **Query**: `GET /api/v1/traces/{call_id}` — session-authenticated, `as_console.access`
  `READ_CONFIG` authorized, allow and deny both audited (criterion 7).
- **Cleanup**: idempotent `DELETE` of expired rows; one structured log line (cutoff, rows
  deleted) plus the `as_trace_expired_deleted_total` counter per run is the deletion audit
  trail (criterion 4).

Criterion-by-criterion evidence pointers:
[`../acceptance/artifacts/e13/2026-11-01/`](../acceptance/artifacts/e13/2026-11-01/) and the
criterion table in [`../acceptance/report.md`](../acceptance/report.md) §0.13. **Criterion 1
is only partially evidenced**: the capture seam currently records inbound INVITE requests and
call-end marks; outbound messages are not yet captured (native-bridge scope, E15) — see the
review record [`../reviews/2026-11-01-e13-call-trace-review.md`](../reviews/2026-11-01-e13-call-trace-review.md)
F-1/F-3.

## Explicitly not claimed

- ~~**Not** implemented yet. This REQ is the acceptance target; the storage, query and
  delete capability does not exist on disk today. Nothing may be described as "the system
  already purges at 10 days" until criterion 3 is implemented and evidenced.~~
  **Superseded 2026-11-01**: the storage, query and delete capability **is** implemented and
  evidenced (see the implementation note above); the original bullet is retained
  struck-through for traceability. Criterion 1's "complete signalling sequence" remains
  **partially** evidenced until outbound capture lands (E15).
- **Not** an availability commitment. RPO / RTO for the trace store belong to
  REQ-NF-18 and the O5 / D3 line, not here.
- The chart currently ships **no backup Job**
  ([`../product/security-privacy.md`](../product/security-privacy.md) §4.1); a
  backup strategy for this store is a consequence tracked in ADR-0028, not a
  precondition of this REQ.

## Evidence and reports

Drafted from [`../handoff/2026-10-30-e12-b2-b3-requirement-draft.md`](../handoff/2026-10-30-e12-b2-b3-requirement-draft.md) §3; review record
[`../reviews/2026-10-30-e12-b2-b3-review.md`](../reviews/2026-10-30-e12-b2-b3-review.md).
