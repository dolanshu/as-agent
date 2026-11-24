<!--
Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.su@gmail.com>, Apache-2.0

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-->

# REQ-NF-18: Redis HA and disaster recovery

> **Status:** reviewed and accepted 2026-10-31 (review record signed; external RPO/RTO commitment gated on measured failover drill, REQ-NF-18 criterion 5)
> **Decided values inherited from:** O5 (N+1 within a site + 1+1 warm standby across sites) and D3 (Redis primary/replica + Sentinel, ADR-0008) — adjudicated by the maintainer, recorded in [`../next-release-v1.1-plan.md`](../next-release-v1.1-plan.md) §4-2.
> **RPO / RTO:** set by the maintainer on 2026-10-30, see below.

## Business description

Session, dialog and anti-fraud rate-window state live in Redis
(ADR-0002 / ADR-0007). This REQ states what the system must guarantee when the
Redis tier fails, in two distinct failure scopes, and what evidence is required
before any of it may be stated externally.

Decided values (not re-opened by this REQ):

| Item | Value |
|---|---|
| Topology (D3) | **Primary/replica + Sentinel**, following ADR-0008. Redis Cluster is **not** chosen |
| DR shape (O5) | **N+1 within a site + 1+1 warm standby across sites** |
| Tolerance boundary | **No rack- or AZ-level fault-tolerance promise** — stated together with the figures, never separately |

## RPO / RTO (maintainer value, 2026-10-30)

| Scope | RPO | RTO |
|---|---|---|
| Failover **within a site** | **≤ 5 s** | **≤ 30 s** |
| **Cross-site** switchover | ‹same discipline as in-site› | **minutes** (a minute-level band, not a second-level number) |

Registration follows the O1 two-value separation:

- **Internal engineering target** — the figures above, effective immediately, used
  as the acceptance threshold.
- **External commitment** — the same figures **plus** "effective only after the
  Sentinel failover measurement passes". Until that measurement exists, **no
  figure may be written into any external or customer-facing material**.

## Acceptance criteria

1. With the D3 topology deployed, failover completes automatically (Sentinel
   decision + client reconnect).
2. Data loss window on an **in-site** failover is **≤ 5 s**.
3. Service recovery time on an **in-site** failover is **≤ 30 s**.
4. **Cross-site** switchover recovery time is within the **minute-level** band,
   with the "no rack / AZ-level promise" statement attached.
5. A switchover **drill with measured evidence** exists, recorded under
   `docs/acceptance/artifacts/`, including a timeline and the measured values.
   **Inference from a single-replica kind deployment is not acceptable evidence.**
6. Redis Cluster is **not** introduced.
7. The concrete Sentinel topology — **how many Sentinels, quorum, and its
   relationship to Kubernetes scheduling** — is pinned in the ADR. This is an
   open confirmation item on ADR-0008 today.
8. The measured result of criterion 5 is what converts the internal target into
   an external commitment.

## Explicitly not claimed

- **Not** implemented. The Sentinel implementation has not landed; the chart still
  renders a **single Redis replica**, and there is **no measured failover
  behaviour** anywhere in the repository.
- RPO / RTO here cover the **runtime state in Redis**. They do **not** cover call
  traces, which live in PostgreSQL and are governed by REQ-NF-17.
- The wiring defect where the chart rendered `REDIS_SENTINEL_*` while the client
  read `AS_REDIS_SENTINEL_*` was fixed on 2026-10-30 (both spellings now
  accepted). That fix restores **wiring only** — it is not HA and produces no
  failover evidence.

## Evidence and reports

Drafted from [`../handoff/2026-10-30-e12-b2-b3-requirement-draft.md`](../handoff/2026-10-30-e12-b2-b3-requirement-draft.md) §2; review record
[`../reviews/2026-10-30-e12-b2-b3-review.md`](../reviews/2026-10-30-e12-b2-b3-review.md).
