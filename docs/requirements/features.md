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

# Feature pipeline register

> **Purpose:** single authoritative register for post-v1.1 enhancement features. A feature receives its `FEAT-NNN` identifier at direction-adjudication time, before the requirement document is drafted.
>
> **Namespace rules:** `FEAT-NNN` is decoupled from three existing number series: `REQ-*` requirement numbers in `prd.md` / this directory; the M8-matrix `F-NN` shorthand, which is 1:1 with the `REQ-F-1…REQ-F-16` rows (see `../handoff/2026-10-11-s1-execution-record.md` L156 numbering-contiguity guard); and `ADR` numbers (`00NN`). An FEAT id never implies the existence of a REQ or ADR number, and vice versa.
>
> **Lifecycle:** direction adjudication (maintainer) → REQ document → carried ADR → HLD/LLD → contract → code + tests → acceptance + review record (`AGENT.md` §3 / §3.4).
>
> **Status vocabulary:** `adjudicated` / `in design` / `in implementation` / `landed` / `deferred` / `dropped`.

## Register

| Feature ID | REQ | Title | Direction | Status | Notes |
|---|---|---|---|---|---|
| FEAT-001 | [REQ-NF-19](req-nf-19-zero-loss-rolling-upgrade.md) | Zero-call-loss rolling upgrade (drain + instance stickiness) | candidates ① process-level drain + ③ instance stickiness (maintainer adjudication 2026-11-03) | adjudicated — carried ADR (planned ADR-0032) not yet drafted; implementation not started | source: `../next-release-v1.1-plan.md` §3-8; status index: `../handoff/2026-10-30-remaining-work-master-list.md` §1 E17 |
| FEAT-002 | [REQ-S-1](prd.md) | Peer allowlist match semantics OR→AND (`authorize_peer` tightening, D4-02) | tightening accepted (maintainer adjudication 2026-10-31, all at suggested values) | in implementation — Pilot B full-chain pilot 2026-11-24 lives on branch `feat/feat-002-whitelist-and`; NOT merged, merge / `landed` adjudication pending maintainer | registration added to main under explicit maintainer authorisation (task-board Task #18) to satisfy the `sdlc-precheck` M1 precondition; implementation + carried ADR-0033 (draft) remain on the branch; adjudication: `../handoff/2026-10-30-remaining-work-master-list.md` §4.1 item 3; source: `../next-release-v1.1-plan.md` §5-10 |

## Adding a feature

- Allocate the next free `FEAT-NNN` (this file is the only allocator; do not reuse dropped ids).
- Stamp the id in the REQ document header (`> **Feature ID:** …`) and link back here.
- Keep the Status column current in the same change that moves the feature's phase; record the adjudication date and the deciding authority in the row.
- Feature-level decision records still live in ADRs and review records; this register is an index, not a decision record.
