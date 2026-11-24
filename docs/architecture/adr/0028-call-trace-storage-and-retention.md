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

# ADR-0028 — Call-trace storage and retention

- **Status**: accepted (review record signed 2026-10-31; external RPO/RTO commitment still gated on a measured failover drill, REQ-NF-18 criterion 5)
- **Date**: 2026-10-30
- **Decides**: where call traces are stored, how long they are kept, and what triggers their deletion
- **Responds to REQ**: REQ-NF-17 (call-trace retention and storage); unblocks REQ-F-13 / NF-7

## Context

Call traces need a retention carrier. Two values were already adjudicated by the
maintainer and are **not** re-decided here:

- **O4** — retention defaults to **10 days**, configurable per deployment;
- **D5** — storage is **in-cluster PostgreSQL**.

What was never adjudicated is everything else: the storage **shape**, the cleanup
**trigger point**, the **time-counting basis**, and the query entry point. That is
why REQ-F-13 / NF-7 (Call-ID tracing) could not start — it has no place to put its
data and no rule for deleting it.

Facts observed on disk (2026-10-30):

- `docs/architecture/adr/0026-in-cluster-state-stores-proposal.md` proposes the
  **bundled state stores** and supplies the deployment substrate. It says nothing
  about trace tables, retention or deletion.
- The trace storage / query / delete capability **does not exist** anywhere in
  `src/`; there is no `CallTrace` code outside two mentions in
  `docs/architecture/system-architecture.md`.
- `plan.md` §5.1 O4 requires the **cleanup trigger point and the time-counting
  basis** to be defined — it explicitly calls this out rather than leaving it as
  an implementation detail.
- The chart ships **no backup Job** (`docs/product/security-privacy.md` §4.1), so
  a retention store of record acquires a backup consequence that did not exist
  before.

## Decision

1. **Storage** — call traces are stored in the **in-cluster PostgreSQL** provided
   by ADR-0026. **No new external dependency** is introduced. ADR-0026 is **not
   amended**: it provides the substrate, this ADR governs the trace use of it.
2. **Retention** — default **10 days**, configurable per deployment. The
   configuration item's meaning and bounds are specified in the LLD.
3. **Cleanup** — a scheduled job. The **time-counting basis is the call end
   time**, not the write time, so that back-filled or late-written records are not
   purged prematurely. The trigger point is defined in the LLD.
4. **Query** — any query entry point is authenticated and audited
   (`AGENT.md` §13).
5. **Toggle** — the feature ships with a toggle adjudicated under ADR-0020 with
   all three parts: default state, canary, and removal condition.

## Consequences

### Positive

- REQ-F-13 / NF-7 has a defined place to store traces and a defined deletion rule,
  so it can start.
- Retention becomes a single, auditable knob instead of an emergent property.

### Negative / accepted

- A new PostgreSQL schema and migration are required.
- **Backup**: the chart has no backup Job today; adding a store of record creates
  a backup obligation that must be handled, and is tracked as a consequence here
  rather than silently assumed away.
- **PDPO**: retaining call data for 10 days has privacy consequences;
  `docs/product/security-privacy.md` must be updated in the same change.
- Retaining traces increases the blast radius of a database compromise, which
  reinforces the authentication and audit requirement of decision 4.

## Non-goals

- **RPO / RTO** are not decided here. They belong to REQ-NF-18 and the O5 / D3
  line (ADR-0008).
- The console UI, and the production of the trace itself (REQ-F-13), are out of
  scope.

## Review

Review record: [`docs/reviews/2026-10-30-e12-b2-b3-review.md`](../../reviews/2026-10-30-e12-b2-b3-review.md).
This ADR was **accepted** when that record was signed (2026-10-31); the status line at the top records the acceptance. (LOW-9, 2026-11-01 review: the former "stays proposed until signed" sentence is now stale and removed.)
