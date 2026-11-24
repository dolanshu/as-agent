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

# Requirements

This directory holds product-requirement documents.

| File | Content | Status |
|---|---|---|
| [prd.md](prd.md) | Product Requirements Document (PRD), v0.2 reviewed | reviewed — all 24 Gap items from prd-v0.1-review accepted and modified, persisted |
| [req-nf-15-testbed-performance.md](req-nf-15-testbed-performance.md) | REQ-NF-15: three-layer testbed + real-socket capacity research (ADR-0014) | reviewed — D8 closed 2026-10-05 |
| [req-f-9-in-dialog-reinvite-update.md](req-f-9-in-dialog-reinvite-update.md) | REQ-F-9: in-dialog re-INVITE / UPDATE cross-leg relay (ADR-0029; v1.1 plan §3-3) | landed 2026-11-02 (E15/E19) — review record D1–D11 closed; maintainer sign-off O-1 proxy-signed 2026-11-02 (AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature) |
| [req-f-11-cancel-branch2-forward.md](req-f-11-cancel-branch2-forward.md) | REQ-F-11: CANCEL branch ② forward before any downstream response + exactly-once late-487 mapping (ADR-0030; v1.1 plan §3-4) | landed 2026-11-02 (E15) — review record D1–D11 closed; maintainer sign-off O-1 proxy-signed 2026-11-02 (AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature) |
| [req-f-8-native-event-callback-parity.md](req-f-8-native-event-callback-parity.md) | REQ-F-8: native→Python structured event callback + CANCEL three-branch real-stack parity; closes E13 F-1/F-3 (ADR-0031; v1.1 plan §3-2) | landed 2026-11-02 (E15/E19) — review record D1–D11 closed; maintainer sign-off O-1 proxy-signed 2026-11-02 (AI agent under maintainer chat authorisation 「授权代签」, not a handwritten signature) |
| [req-nf-19-zero-loss-rolling-upgrade.md](req-nf-19-zero-loss-rolling-upgrade.md) | REQ-NF-19: zero-call-loss rolling upgrade enhancement — process-level drain + instance stickiness (v1.1 plan §3-8; direction adjudicated ①+③ 2026-11-03) | drafted 2026-11-03 — carried ADR not yet drafted; implementation not started (maintainer instruction) |

## Feature pipeline

Post-v1.1 enhancement features are registered and tracked in [features.md](features.md)
(`FEAT-NNN` namespace). FEAT-001 = REQ-NF-19 (zero-call-loss rolling upgrade).

The acceptance test plan has moved to [docs/acceptance/](../acceptance/).

The PRD is the first link in the whole document chain (AGENT.md §3). Format and numbering rules are in the prd.md header.
