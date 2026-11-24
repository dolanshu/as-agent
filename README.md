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

# In-house IMS Application Server (documentation descriptor name)

> **Status block (read this before the rest of the page)**
>
> - **The product name is a documentation descriptor name (not a trademark / brand claim).** Throughout this document we use **In-house IMS Application Server**, first appearing as the title above; its network role is the 3GPP **Third-Party AS role**. This descriptor name has been formally adopted by G8-2 (not a trademark / brand claim); the authoritative naming decision lives in [`docs/plan.md`](docs/plan.md) §0 "Product Decision Log".
> - **git repo name**: Per the [`docs/plan.md`](docs/plan.md) §0 decision line, the git repository name and remote URL use `inhouse-ims-as` (**only** at the repository-name / remote-URL level); **the chart name, image name, and OTel service name remain `3rdparty-as` unchanged** (see [`deploy/helm/Chart.yaml`](deploy/helm/Chart.yaml)). Internal content and component naming are unaffected.
> - **Target scenario**: **xx Operator internal production-readiness / release review** —— **G8-1 official wording** (confirmed by maintainer 2026-10-09, recorded in [`docs/plan.md`](docs/plan.md) §0 "Product Decision Log"), not intended for external commercial use.
> - **Current status**: **M8 exit sign-off completed (2026-10-13, path C: countersigned + written acceptance of external hard-dependency risk)**, but **no claim of all-green, no coverage of REQ-level acceptance** ([`docs/acceptance/report.md`](docs/acceptance/report.md) §0.11). E1 (reSIProcate production-path behavior) / E4 (TLS certificate hot-rotation) / E5 (state externalization & recovery) **remain un-accepted at REQ level** (accepted on engineering evidence only).
> - **This document contains no capacity/performance numbers**: no CPS / CAPS / BHCA / concurrency / throughput / latency / percentage capacity. O1 (capacity target) **is unresolved** ([`AGENT.md`](AGENT.md) §2).

A **multi-service hosting platform**: each business use case is an independent process, business engines are pluggable, and **adding a new service requires no change to the IMS core network** —— the S-CSCF triggers ISC based on the iFC subscription in the HSS, the operator's S-SBC acts as a transparent bridge to deliver calls off-net, and the core network only sees a standard ISC trigger. Business logic runs in our own processes, so we are **not bound by any core-network vendor's service release version**. The delivery form is **single-tenant, on-premises**: runtime and governance-state data all remain inside the customer's data center and never leave the customer boundary. It is a **product**, not a POC —— the POC (`../3rtparty_AS_POC`) and its extracted library (`../as_platform`) entered this repository only after per-file triage ([`docs/migration/triage.md`](docs/migration/triage.md)).

---

## Position in the network

```mermaid
flowchart LR
    subgraph IMS["Operator IMS core network · trust domain"]
        UE["UE"] --> PCSCF["P-CSCF"] --> SCSCF["S-CSCF<br/>triggered by iFC"]
        HSS["HSS"] -. "iFC subscription" .-> SCSCF
    end
    subgraph EDGE["Operator boundary · not delivered"]
        SSBC["S-SBC<br/>transparent bridging / topology hiding"]
    end
    subgraph EXT["Off-net · this project's delivery boundary"]
        AS["3rd-Party AS"]
    end
    SCSCF -->|"ISC trigger"| SSBC
    SSBC ==>|"SIP trunk · UDP 5060 / TLS"| AS
    AS -.->|"return"| SSBC
    style AS fill:#e8f0fe,stroke:#1a73e8,stroke-width:2px
    style SSBC fill:#fff4e5,stroke:#e8a33d
```

The S-SBC performs transparent bridging on both sides: to the S-CSCF the AS looks like an on-net AS, and to the AS the peer looks like the S-CSCF. Therefore this system implements **only one access semantic —— ISC** (ADR-0003). The iFC trigger logic belongs to the S-CSCF / HSS, outside our delivery boundary; the AS only implements the business decision after the ISC trigger. **The charging domain is not in the diagram**: this product has no interface to the charging domain, marked **N/A** (no CDR / charging, ADR-0017).

## Architecture overview

```mermaid
flowchart TB
    subgraph SIG["① Signaling plane · src/apps/ · stateless · one process per use case"]
        direction LR
        APP1["src/apps/translation<br/>number translation"]
        APP2["src/apps/anti-fraud<br/>anti-fraud"]
        APPN["src/apps/&lt;use case&gt;<br/>pluggable business engine"]
    end
    subgraph CORE["② Core · src/platform/ · stateless"]
        CORE1["process shell BaseAsStack<br/>decide() pure-function decision seam<br/>Transport seam · StateStore seam"]
    end
    subgraph CTRL["③ Control plane · src/services/ · stateless"]
        direction LR
        CFG["config-service<br/>rule version store · change orders · canary distribution"]
        CON["console<br/>ops console · auth · audit"]
    end
    subgraph DATA["④ Data plane · stateful · same namespace"]
        direction LR
        REDIS[("Redis<br/>runtime: session state · rate windows")]
        PG[("PostgreSQL<br/>governance: rule versions · change orders · audit")]
    end
    subgraph CROSS["⑤ Cross-cutting capabilities"]
        direction LR
        OBS["Observability<br/>as_* metrics · OTel"]
        SEC["Security<br/>allowlist · mTLS · auth · audit"]
        OPS["Operations<br/>Helm · scale · ISSU draining"]
    end
    subgraph TEST["⑥ testbed/ · R&D asset · not a v1 deliverable"]
        TB1["contract cases · simulated NEs · real-socket load test"]
    end

    SIG --> CORE
    CORE --> DATA
    CTRL --> DATA
    CTRL -. "rule distribution / version report" .-> SIG
    SIG -. "metrics / logs" .-> OBS
    CTRL -. "metrics / logs" .-> OBS
    OBS -. "metric-driven" .-> OPS
    TEST -. "R&D validation, not in delivery boundary" .-> SIG

    style SIG fill:#e8f0fe,stroke:#1a73e8
    style CORE fill:#e6f4ea,stroke:#34a853
    style CTRL fill:#fef7e0,stroke:#f9ab00
    style DATA fill:#fce8e6,stroke:#ea4335
    style CROSS fill:#f3e8fd,stroke:#a142f4
    style TEST fill:#f1f3f4,stroke:#5f6368,stroke-dasharray: 5 5
```

**Decision seams (swap parts, not architecture)**: `decide()` is a pure-function decision seam (no socket, no clock, no global state inside the module, TDD enforceable); the Transport seam makes peer admission and transport policy replaceable (ADR-0016); the StateStore seam makes the runtime store replaceable (ADR-0007); `apps/` one process per use case = one Deployment / one fault domain / one canary unit (ADR-0002); scale-down and upgrade use **ISSU = draining** (drain traffic → draining → exit only at zero, no in-flight call migration, ADR-0009). The full design baseline is in [`docs/architecture/system-architecture.md`](docs/architecture/system-architecture.md).

## Key KPIs (definitional, no values)

Metric names and semantics take `src/platform/src/as_platform/telemetry/metrics.py` as the single authority; the collection path is the process's `/metrics` endpoint (`HealthServer`, requires `AS_HEALTH_PORT`). **This page gives definitions only — no thresholds, no target values.**

| KPI | Metric name | Current observability status (stated honestly) |
|---|---|---|
| In-flight calls | `as_active_calls{use_case,pod}` | Production path **has** a producer, but it only increments/decrements on SIP-runtime-built dialog events; E1 un-accepted → **no production evidence yet** |
| Downscale removable flag | `as_downscale_removable{use_case,pod}` | Production path **wired** (periodic write based on guard config and draining status). No threshold, no target value |
| State-store availability | `as_state_store_available{use_case}` | Production path **wired but conditional**: probed only when `REDIS_URL` is non-empty; when unset the series **does not exist** (not 0) |
| SIP response count | `as_sip_responses_total{use_case,status_class,status_code}` | Production path **has no data producer yet**: only a one-time startup probe; the product SIP adapter's write point is still pending; alerts depending on it will not fire now |
| Rule-hit count | `as_rule_hits_total{rule}` | Definition and write interface exist, but production path has **no caller**, and it is not in the alert contract |
| Telemetry-dropped count | `as_telemetry_dropped_total{use_case}` | Bounded queue enabled only when `OTEL_EXPORTER_OTLP_ENDPOINT` is non-empty; exporter defaults to `NoOpExporter`, **real OTLP backend wiring incomplete** |

> **⚠️ No latency / throughput / CPS metrics.** `MetricKind` has only `COUNTER` and `GAUGE`, **no histogram type**; the registry contains no latency or throughput series; alert thresholds are all ratios, relative changes, or state conditions — **no absolute capacity values**.
>
> **⚠️ Standard-deployment scrape wiring still missing**: the `/metrics` endpoint exists, but the chart has **no** `prometheus.io/scrape` annotation, and **no** ServiceMonitor / PodMonitor template —— in a standard deployment Prometheus cannot receive the series above. Completing scrape wiring is one of the necessary actions after O1 is resolved.
>
> **Capacity metrics await O1 resolution**; the capacity model and measurement methodology are in [`docs/product/ne-datasheet.md`](docs/product/ne-datasheet.md) §3, §5.

## Specification compliance summary

The per-clause matrix is in [`docs/product/compliance-matrix.md`](docs/product/compliance-matrix.md) (four-state verdict: **Fully** / **Partial** / **N/A** / **open**; every Fully / Partial cell must give a `file:line` or contract scenario number — **never write Fully when evidence cannot be found**).

| Specification | Applicability | Status |
|---|---|---|
| 3GPP TS 24.229 (IMS SIP, ISC trigger) | Applicable | **Partial** —— clause-level conformance not checked clause by clause, recorded as open |
| RFC 3261 (SIP) | Applicable | **Partial** —— forking / 3xx / REFER / PRACK-UPDATE interleaving not implemented |
| RFC 4566 (SDP) | Applicable (passthrough only) | **Partial** —— body passed through byte-for-byte, REQ-F-4 sign-off incomplete |
| GSMA IR.92 / IR.94 | Applicable | **open** —— original text not retained in repo, no clause-by-clause implementation evidence |
| 3GPP TS 29.328 / 29.329 (Sh) | **Not applicable** | **N/A** —— data comes from our own data plane, no interaction with HSS |
| 3GPP TS 32.260 / 32.299 (charging / CDR) | **Not applicable** | **N/A** —— no collection, no delivery, no archiving, no rating (ADR-0017) |

**No cell is currently marked Fully**: every positive capability depends on at least one of E1 / E4 / E5, and these three are **not yet accepted**. **The production SIP stack is reSIProcate** (ADR-0019 accepted); **sippy is only a behavioral baseline reference under `testbed/`, not a production dependency** (attribution in [`NOTICE`](NOTICE)). testbed simulation results are R&D / demo assets and **must not be used as operator IOT or live-network evidence**.

## Three-step deployment

Helm is the only production delivery form (ADR-0013), chart name `3rdparty-as`. Parameter semantics take [`deploy/helm/README.md`](deploy/helm/README.md) as the **single authority**; this page does not repeat the values parameters.

| Step | What to do | Exit criteria |
|---|---|---|
| ① Preflight environment | `docs/delivery/preflight.sh -n as-prod -f deploy/helm/values-onprem.example.yaml` —— validate K8s version & API, node resources, dependency services, Helm, RBAC, chart render fail-closed | No `FAIL` (no `WARN` under `--strict`) → exit code 0 |
| ② Install | After images and customer Secrets are in place: `helm upgrade --install as deploy/helm -f deploy/helm/values-onprem.example.yaml --namespace as-prod --create-namespace` (each business use case renders as an independent Deployment) | Helm release succeeds; the three fail-closed guards not tripped |
| ③ Connect & verify | Peer the SIP trunk with the S-SBC (UDP/TCP 5060, TLS 5061, mTLS + peer allowlist); trigger via iFC subscription on the S-CSCF / HSS side; verify `/health/live`, `/health/ready`, console item by item per `NOTES.txt` | Pod / Endpoint ready, verification items evidenced one by one |

The full command sequence and delivery checklist are in [`docs/delivery/install-guide.md`](docs/delivery/install-guide.md); for air-gapped data centers see [`docs/delivery/airgap-package.md`](docs/delivery/airgap-package.md). **Out of scope**: production ingress (7.2d) and real-cluster evidence are currently still **blocked**; this page offers no in-cluster verification conclusions.

## What we are / are not

The full comparison table is in [`docs/product/one-pager.md`](docs/product/one-pager.md) §2.

| Dimension | What we are | What we are not | Basis |
|---|---|---|---|
| Network role | An external AS **outside** the IMS network | Not a replacement for S-CSCF / S-SBC / HSS | Core network is the operator's (`AGENT.md` §1) |
| Access semantic | Only ISC | No "on-net / off-net" dual-mode adapter | ADR-0003 |
| Service plane | Signaling only, SDP passed through as-is | **No media** (no RTP / transcoding / DTMF / MRF) | ADR-0004 |
| Call records | Call trace by Call-ID | **No CDR / no charging / no rating** | ADR-0017 |
| Compliance | In-boundary security: allowlist + mTLS + auth audit | **No LI** (IRI belongs to on-net NEs) | ADR-0016 |
| Interface plane | Only SIP trunk outward | **No Diameter Sh** | `AGENT.md` §2 (no separate ADR) |
| Deployment form | Single-tenant, on-premises | **No multi-tenant** | `AGENT.md` §2 (REQ-NF-9) |
| Config governance | Change order → approval → write DB → canary → rollbackable | **No GitOps** | ADR-0006 |
| Deliverables | Helm + standard Deployment / ConfigMap / Secret | **No Operator (CRD)** | ADR-0013 |
| Capacity wording | Only declares "how to measure" | **Publishes no capacity numbers** | O1 unresolved (`AGENT.md` §2) |

## Documentation index

Layered by reader. Full documentation navigation is in [`docs/README.md`](docs/README.md).

| Reader | Documents |
|---|---|
| **Review** | [`docs/product/one-pager.md`](docs/product/one-pager.md) one-pager · [`ne-datasheet.md`](docs/product/ne-datasheet.md) NE profile · [`compliance-matrix.md`](docs/product/compliance-matrix.md) spec compliance · [`responsibility-matrix.md`](docs/product/responsibility-matrix.md) responsibility boundaries RACI · [`version-lifecycle.md`](docs/product/version-lifecycle.md) version lifecycle & EOL · [`security-privacy.md`](docs/product/security-privacy.md) security & privacy (PDPO) |
| **Operations** | [`docs/operations/README.md`](docs/operations/README.md) section overview · [`runbook-l1.md`](docs/operations/runbook-l1.md) L1/NOC · [`runbook-l2.md`](docs/operations/runbook-l2.md) L2/second-line · [`fault-demarcation.md`](docs/operations/fault-demarcation.md) fault demarcation · [`rollback-playbook.md`](docs/operations/rollback-playbook.md) drain-and-rollback · [`backup-restore.md`](docs/operations/backup-restore.md) backup & restore · [`alert-response-matrix.md`](docs/operations/alert-response-matrix.md) alert-to-action matrix · [`grafana-dashboards/README.md`](docs/operations/grafana-dashboards/README.md) dashboard templates |
| **Delivery** | [`docs/delivery/README.md`](docs/delivery/README.md) overview · [`install-guide.md`](docs/delivery/install-guide.md) install & deploy guide · [`airgap-package.md`](docs/delivery/airgap-package.md) offline install package · [`preflight.sh`](docs/delivery/preflight.sh) environment preflight · [`deploy/helm/README.md`](deploy/helm/README.md) Helm parameter authority |
| **Engineering** | [`AGENT.md`](AGENT.md) collaboration rules (read first) · [`docs/architecture/system-architecture.md`](docs/architecture/system-architecture.md) design baseline · [`docs/architecture/adr/`](docs/architecture/adr/) decision records · [`docs/requirements/prd.md`](docs/requirements/prd.md) requirements · [`docs/requirements/features.md`](docs/requirements/features.md) **FEAT-NNN feature register** · [`docs/plan.md`](docs/plan.md) milestones & open items · [`docs/migration/triage.md`](docs/migration/triage.md) POC triage · [`docs/acceptance/report.md`](docs/acceptance/report.md) acceptance report · [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`SECURITY.md`](SECURITY.md) · [`CHANGELOG.md`](CHANGELOG.md) · [`docs/product-packaging-plan.md`](docs/product-packaging-plan.md) packaging plan |

## Environment variables

Single authority = **the code under `src/`**. This table was produced by
enumerating every read site (`os.environ.get` / helper wrappers) on 2026-10-30,
so it covers **all** variables the processes actually read — not only the ones
the chart injects. Anything listed as *no reader in `src/`* is stated that way
rather than dropped.

**Counting rule (stated 2026-10-31)**: **73 distinct names** appear in the
*Variable* column across **56 rows**. Where one row names several
interchangeable variables (for example `AS_SIP_UDP_PORT` / `AS_SIP_TCP_PORT` /
`AS_SIP_TLS_PORT`) each name counts separately, and a name repeated on two rows
(`AS_CONFIG_SCHEMA`) counts once. History of the figure, so the two older numbers
can be reconciled rather than re-litigated: the table as first committed on
2026-10-30 yielded **66** (the **65** quoted at the time excluded the
non-product-prefixed `TMPDIR`); 2026-10-31 added the two chart spellings of the
Sentinel pair (`REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME`), which
brings it to **68**; 2026-11-01 added the five call-trace variables
(ADR-0028), which brings it to **73** across **56** rows.

Legend for "Set by": **chart** = rendered from `deploy/helm/values.yaml` values;
**operator** = supplied by the customer deployment; **—** = neither, read only
if someone sets it.

### A. Instance, lifecycle, health

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `AS_INSTANCE_ID` | Explicit instance identity; `POD_NAME` / `HOSTNAME` are the fallbacks | `runtime/active_calls.py:27` | — (`POD_NAME` by chart) |
| `AS_USE_CASE` | Use-case label carried on every metric series | `__main__.py:213` | chart |
| `AS_HEALTH_PORT` | Port of the health/metrics HTTP server. **Unset means no server**: no `/health/live`, no `/health/ready`, no `/metrics` | `__main__.py:240` | chart (`health.port`) |
| `AS_ENABLE_SIP_RUNTIME` | Start the reSIProcate listener; a missing native extension is exit code 2, not a crash | `runtime/sip_stack_service.py:152` | operator |

### B. Redis state store

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `AS_REDIS_URL` | Redis DSN, preferred over `REDIS_URL` | `state/redis_store.py:288` | — |
| `REDIS_URL` | Redis DSN fallback; also the gate for the `as_state_store_available` probe (unset → the series is **absent, not 0**) | `state/redis_store.py:288`, `__main__.py:139` | chart |
| `AS_REDIS_SENTINEL_HOSTS` | Sentinel host list. Both it and the master name must be set together, otherwise `ValueError`. Takes precedence over the chart spelling below | `state/redis_store.py:292` | — ⚠️ see the first mismatch below |
| `AS_REDIS_SENTINEL_MASTER` | Sentinel master name; takes precedence over the chart spelling below | `state/redis_store.py:296` | — ⚠️ see the first mismatch below |
| `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME` | **The chart's spellings** (`deploy/helm/templates/configmap.yaml:59-60`), accepted as aliases since 2026-10-30 so that configuring `redis.sentinel.*` actually reaches the client. Still a single pair: host list and master name must be set together | `state/redis_store.py:293,297` | chart ⚠️ see the first mismatch below |

### C. SIP transport, TLS, peer policy

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `AS_SIP_BIND_ADDRESS` | Socket bind address (preferred) | `runtime/transport_env.py:49` | operator |
| `SIP_LISTEN_ADDR` | Bind address fallback | `runtime/transport_env.py:51` | chart |
| `AS_SIP_ADVERTISED_ADDRESS` | Address put into Contact / SDP. **Required when the bind address is `0.0.0.0`** | `runtime/transport_env.py:52` | operator |
| `SIP_LISTEN_PORT` | Fallback UDP / TCP port and the legacy name | `runtime/sip_stack_service.py:181-182` | chart |
| `AS_SIP_UDP_PORT` / `AS_SIP_TCP_PORT` / `AS_SIP_TLS_PORT` | Per-transport listen ports, each falling back to `SIP_LISTEN_PORT` / `SIP_TLS_LISTEN_PORT` | `runtime/sip_stack_service.py:181-183` | operator |
| `SIP_TLS_LISTEN_PORT` | TLS port fallback | `runtime/sip_stack_service.py:183` | chart |
| `SIP_TLS_ENABLED` | Chart-side TLS switch | `runtime/transport_env.py:66` | chart |
| `AS_TLS_ENABLE` | Operator-side TLS switch | `runtime/transport_env.py:77` | operator |
| `AS_TLS_CERT_PATH` / `AS_TLS_KEY_PATH` / `AS_TLS_CA_PATH` | Operator PKI paths (preferred when set) | `runtime/transport_env.py:67-69` | operator |
| `SIP_TLS_CERT_PATH` / `SIP_TLS_KEY_PATH` / `SIP_TLS_CA_PATH` | Chart PKI paths, consulted only when `SIP_TLS_ENABLED` | `runtime/transport_env.py:72-76` | chart |
| `AS_TLS_REQUIRE_CLIENT_CERT` / `SIP_TLS_REQUIRE_CLIENT_CERT` | Mutual TLS. **Default is `true` when neither is set** — fail-closed | `runtime/transport_env.py:79-81` | operator / chart |
| `SIP_PEER_ALLOWLIST` | Peer source allowlist (CSV). Empty is fail-closed at install time (ADR-0016) | `runtime/transport_env.py:100` | chart |
| `AS_PEER_ALLOWED_ADDRESSES` | Additional allowed peer addresses | `runtime/transport_env.py:98` | operator |
| `AS_PEER_ALLOWED_CERT_FINGERPRINTS` | Allowed peer certificate fingerprints | `runtime/transport_env.py:101` | operator |

### D. Scale-down guard (ADR-0010)

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `AS_DOWNSCALE_GUARD_ENABLED` | Guard switch. **Default `true`** — any call in flight protects the instance | `ops/downscale_config.py:54` | chart |
| `AS_DOWNSCALE_GUARD_PROTECT_ABOVE` | Protect instances carrying more than this many calls. Default `0`; negative values clamp to `0` so an invalid value can never widen the protection | `ops/downscale_config.py:55` | chart |

### E. Telemetry (ADR-0005)

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Read and logged at start-up. ⚠️ **There is no OTLP exporter yet** — the bounded queue is created in every deployment and drains into `NoOpExporter`, so today this variable selects no behaviour. Introducing a real exporter needs a requirement and an ADR | `__main__.py:226` | operator |

### F. Transport toggles and native / recovery evidence

These are evidence and integration switches, not sizing knobs. Several exist
only for the reSIProcate and recovery harnesses.

| Variable | What it does | Read at |
|---|---|---|
| `AS_SIP_ENABLE_TCP` / `AS_SIP_DISABLE_UDP` | Transport toggles | `runtime/sip_stack_service.py:169,180` |
| `AS_SIP_ACCEPT_ALL_INVITES` | Integration fixture behaviour | `runtime/sip_stack_service.py:175` |
| `AS_RECOVERY_NATIVE_ON_START` | Recovery harness: native built on start | `runtime/sip_stack_service.py:177` |
| `AS_RECOVERY_CASE` | Recovery case name (default `translation`) | `runtime/sip_stack_service.py:173` |
| `AS_RECOVERY_CALL_KEYS` | Recovery call keys (CSV) | `runtime/sip_stack_service.py:70` |
| `AS_RECOVERY_CHECKPOINT_TTL_SECONDS` | Checkpoint TTL (default `3600`) | `runtime/sip_stack_service.py:77` |
| `AS_RESIP_RUNTIME_BUILD` / `AS_RESIP_TWO_LEG_BUILD` / `AS_RESIP_RECOVERY_BUILD` | Native build directory overrides | `sip/resip_runtime.py:87`, `sip/resip_two_leg.py:29`, `sip/resip_recovery.py:33` |
| `AS_RESIP_RECOVERY_CHECKPOINT_FILE` | Recovery checkpoint file path | `sip/recovery.py:41` |
| `AS_SIP_ROUTE_HOOK` | Module providing a `route_target` override | `sip/resip_runtime.py:159` |
| `AS_M5_SIMULATED_ACTIVE_CALLS` | Pins `as_active_calls` — **evidence only, not production load** | `runtime/active_calls.py:35` |
| `AS_M5_PROBE_SIP_STATUS` | One-shot `as_sip_responses_total` probe; production leaves it unset | `__main__.py:107` |
| `AS_D10_PORT_FILE` / `AS_D10_RECOVERY_PORT_FILE` | Internal child-process port hand-off, not operator-facing | `runtime/_d10_child.py:55-56` |
| `TMPDIR` | Temp directory used by the SIP stack | `runtime/sip_stack_service.py:292` |

### G. Decision configuration

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `AS_RULESET_JSON` | Inline ruleset: a rule list, or an object with `rules` | `runtime/ruleset_loader.py:94` | operator |
| `AS_CONFIG_BUNDLE_PATH` | Path to a governing `ConfigBundle` JSON file | `runtime/ruleset_loader.py:105` | operator |

### H. Translation application

| Variable | What it does | Read at |
|---|---|---|
| `AS_TRANSLATION_RULES_JSON` | Inline translation rule list | `src/apps/translation/src/as_translation/outbound.py:32` |
| `AS_SIP_NEXT_HOP` | Outbound next-hop host, optionally a `sip:` / `sips:` URI | `…/outbound.py:56` |
| `AS_SIP_NEXT_HOP_PORT` / `AS_SIP_NEXT_HOP_TLS_PORT` | Next-hop ports (defaults `5060` / `5061`) | `…/outbound.py:60,62` |

### I. config-service control plane

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `AS_CONFIG_DSN` | **Required.** Runtime PostgreSQL DSN | `src/services/config-service/…/runtime.py:134` | chart (external Secret) |
| `AS_CONFIG_RUNTIME_ROLE` | **Required.** Pre-provisioned NOLOGIN role | `…/runtime.py:136` | chart |
| `AS_AUDIT_RESOURCE_HMAC_KEY_B64` | **Required.** Base64, decodes to exactly 32 bytes | `…/runtime.py:140` | chart (external Secret) |
| `AS_CONFIG_SCHEMA` / `AS_AUDIT_SCHEMA` | The two schemas; **must differ**, neither may be `public` | `…/runtime.py:149-155` | chart |
| `AS_CONFIG_OWNER_DSN` / `AS_CONFIG_SCHEMA` | Owner-side bootstrap | `…/bootstrap_admin.py:31,36` | — (bootstrap path) |
| `AS_CONFIG_HOST` / `AS_CONFIG_PORT` | Bind address and port (defaults `127.0.0.1` / `8000`) | `…/runtime.py:157-160` | chart |
| `AS_CONFIG_PROXY_HEADERS` | Honour `X-Forwarded-*` | `…/runtime.py` | chart |
| `AS_CONFIG_TRUSTED_PROXIES` | **Required when proxy headers are on**; explicit IPs or CIDRs only — wildcards and default routes are rejected | `…/runtime.py:105-127` | chart |
| `OTEL_SERVICE_NAME` | Service name for telemetry labelling | — | chart |

### J. Call trace (ADR-0028, lld.md §6.1)

Capture/retention switches for the AS process, all fail-closed: anything but
the explicit truthy literals leaves the feature off, and a malformed or
out-of-bounds retention value fails startup. The switch gates capture and
retention only — the config-service query endpoint is part of the internal API
regardless of toggle state.

| Variable | What it does | Read at | Set by |
|---|---|---|---|
| `AS_CALL_TRACE_ENABLED` | Feature switch. **Default off** (2026-10-31 maintainer adjudication: new switches default off). Off means `NullTraceSink`: no capture, no PostgreSQL connection attempted | `trace/env.py:105` | chart (`trace.enabled`) |
| `AS_TRACE_PG_DSN` | Optional trace-store DSN override; unset falls back to the runtime's `CONFIG_DB_URL` | `trace/env.py:108`, `__main__.py:210` | — (override; the chart injects none) |
| `AS_TRACE_RETENTION_DAYS` / `AS_TRACE_CLEANUP_INTERVAL_SECONDS` / `AS_TRACE_ABANDONED_AFTER_SECONDS` | Retention knobs; defaults `10` / `3600` / `86400`, bounds pinned by lld.md §6.1 ([1,365] d / [60,86400] s / [3600,2592000] s). Out-of-bounds values fail startup | `trace/env.py:114-124` | chart (`trace.*`) |

### ⚠️ Two mismatches this table exposed

1. **Sentinel switch names did not line up — fixed 2026-10-30.** The chart
   renders `REDIS_SENTINEL_HOSTS` / `REDIS_SENTINEL_MASTER_NAME`
   (`deploy/helm/templates/configmap.yaml`), while the store read
   `AS_REDIS_SENTINEL_HOSTS` / `AS_REDIS_SENTINEL_MASTER`, so configured
   Sentinel values never reached the client — and `preflight.sh` only checks the
   **rendered** ConfigMap keys, so it reported PASS on a configuration the
   process ignored. The store now accepts **both** spellings, preferring the
   `AS_*` ones (`state/redis_store.py`). Chart values are unchanged, so this is
   backward compatible.
   ⚠️ This restores the **wiring**, not the failover: Sentinel HA itself is still
   **not landed** (O5 / D3) — the chart still renders a single Redis replica and
   there is no measured failover evidence. See
   [`docs/handoff/2026-10-30-root-readme-env-var-table.md`](docs/handoff/2026-10-30-root-readme-env-var-table.md).
2. **Chart-injected keys with no reader in `src/`**:
   `AS_PAYLOAD_LOGS_ENABLED`, `CONFIG_DB_HOST` / `CONFIG_DB_NAME` /
   `CONFIG_DB_PORT`, `CONFIG_VERSION`, `LOG_LEVEL`. `CONFIG_DB_HOST` is read by
   `docs/delivery/preflight.sh` (as a rendered key), the others have no reader
   anywhere outside the chart. They are listed here rather than deleted,
   because removing them is a chart-contract change, not a documentation one.
   **Update 2026-11-01 (ADR-0028)**: the `CONFIG_DB_*` family is no longer
   entirely reader-less — `CONFIG_DB_URL` (assembled by the chart from these
   parts plus the credentials Secret) is now read by the call-trace store as
   its DSN fallback when `AS_CALL_TRACE_ENABLED` is on
   (`trace/env.py:108`, `__main__.py:210`). The chart-injected parts themselves
   (`CONFIG_DB_HOST` / `CONFIG_DB_NAME` / `CONFIG_DB_PORT`) are still read only
   at render time, so they stay listed here.

## Development & gate

```bash
uv sync            # resolve and lock the whole workspace (8 members)
make gate          # ruff format --check → ruff check → mypy → pytest unit+contract
make help          # all targets
make chart-check   # helm lint + template guards (requires helm 3.x)
make alert-check   # promtool check rules (requires promtool)
```

Requires `uv` and Python 3.10 —— but **D1 (Python 3.10 end-of-life) is unresolved**: the product locks 3.10 because that is the version sippy was validated on (ADR-0001); that version has reached end-of-life, and a migration or registering it as an accepted risk in an ADR **has not been resolved** ([`docs/plan.md`](docs/plan.md) §5.2 D1).

The local gate runs the same four layers: **① fast (unit or contract) → ② integration → ③ e2e → ④ performance**. `make gate` is layer ①, with four fixed steps; the AST scan (REQ-G-3 ADR annotation) is **not** inside `make gate`, triggered by `make gate-strict` (= four steps + ADR-annotation scan). **A local gate's conclusion covers only what it actually ran** — never phrase a local rerun's result as stronger than the verification it performed.

## Repository tour

```
AGENT.md            ★ read this first: rules, layering, gate, git rules
pyproject.toml      uv workspace root (virtual manifest): the only tool config
VERSION              product release version number (single source of truth, ADR-0018)
src/                 product source tree:
  platform/          core library, includes "no reverse dependency" guard test
  apps/              translation/ · anti-fraud/
  services/          config-service/ · console/
testbed/             contracts/ · simulators/ · load/
deploy/             helm/ (only production form) · compose/ (dev only) · alerts/ · kind/
docs/               product/ (review) · operations/ (ops) · delivery/ (delivery)
                    architecture/ (incl. adr/) · requirements/ · acceptance/ · reviews/
                    migration/ · handoff/ · agents/ + plan.md + product-packaging-plan.md
tests/              cross-cutting structural guards: layout, version, dependency direction
Makefile            make gate = gate layer ① (lint → type → unit/contract)
```

**Layering is guaranteed not by directories but by tests**: in a monorepo any import resolves, so dependency direction is asserted by `src/platform/tests/test_library_independence.py` and `tests/test_workspace_layout.py`; the single source of version is guarded by `tests/test_version_consistency.py`. The ADR ledger has three states — `accepted` / `draft` / `skeleton` — check each file header before referencing.

## System layering

| Layer | Directory | Responsibility | Statefulness |
|---|---|---|---|
| ① Signaling plane | `src/apps/` | One process per use case, carries calls & business decisions | **Stateless** (state in Redis) |
| ② Core | `src/platform/` | Process shell, B2BUA state machine, `decide()` decision seam, Transport/StateStore seams | Stateless |
| ③ Control plane | `src/services/` | Rule version store & change orders, ops console | Stateless (state in PostgreSQL) |
| ④ Data plane | — | Redis runtime, PostgreSQL governance | **Stateful**, redundant |
| ⑤ Cross-cutting | — | Observability, security, operations | Stateless (except backends) |
| ⑥ Testbed | `testbed/` | Contract case set, simulated NEs, real-socket load test | R&D asset |

The full design is in [`docs/architecture/system-architecture.md`](docs/architecture/system-architecture.md).

## Current status

**Pre-release stage.** Current product version `0.2.0` ([`VERSION`](VERSION) / [`CHANGELOG.md`](CHANGELOG.md) marked **Unreleased**) —— `v1` / `v1.1` are scope references, **not release versions**.

- **M8**: release-candidate artifacts ready, **exit sign-off completed (2026-10-13, path C: countersigned + risk accepted)**, but **no claim of all-green, no coverage of REQ-level acceptance**. **Sign-off ≠ all-green**.
- **M2 / M6 / M7 / M7.1**: **engineering complete / engineering closed**, but engineering closure **does not equal** REQ-level acceptance (`docs/plan.md` §2).
- **Sign-off matrix** ([`docs/acceptance/report.md`](docs/acceptance/report.md) §0.10 current count, matrix "M8 batch 4 finalization countersigned"): pass **27** / fail 0 / **blocked 12** / n-a 4 / **open 24** —— **no claim of all-green** (M8 sign-off does not cover REQ-level acceptance, matrix count unchanged).
- **E1 / E4 / E5 un-accepted**: reSIProcate production-path behavior, TLS certificate hot-rotation, state externalization & recovery. 7.2d production ingress still **blocked**, lacking a real operator S-SBC and customer K8s environment.
- **e2e landed**: `tests/e2e/` already has stable passing end-to-end cases (no longer zero; running on kind / self-signed-cert environment, not a real operator S-SBC).
- **Capacity numbers unresolved**: O1 open; M6 dev-host measurements are internal references, **not for external use**, not cited here.
- **testbed is an R&D asset**: ADR-0014 explicitly excludes testbed from v1 deliverables.

The full list of open and blocked items is held in [`docs/plan.md`](docs/plan.md) §5 (**O1 / D1 still open**; O4 / D5 / O5 / D3 values resolved, only details such as RTO/RPO figures remain open). **Do not silently resolve an open item** (`AGENT.md` §15).

## License

Apache-2.0 ([`LICENSE`](LICENSE)). Third-party notices in [`NOTICE`](NOTICE), which includes sippy's BSD-2-Clause attribution (sippy is a testbed behavioral baseline only, not a production dependency).

## 项目来源（as-agent-loop 独立实验仓，2026-11-24 追加）

本仓是以 `3rdparty-as` 为基线的**独立实验仓**，用于落地 agent-loop 工作流（方案见 `docs/handoff/2026-11-24-as-agent-loop-bootstrap-plan.md`）。

- **来源仓路径**：`/home/shudong/project/3rdparty-as`
- **源分支**：`R2612`
- **源 commit**：`e254292`（快照时工作树干净，已核实）
- **快照日期**：2026-11-24
- **基线 tag**：`base-r2612-e254292`（本仓首个 commit）
- **快照方式**：rsync 文件快照，排除 `.git/`、`.venv/`、各类缓存（`.mypy_cache/`、`.pytest_cache/`、`.ruff_cache/`、`.cache/`）、`node_modules/`、`airgap-out/`、`__pycache__/`；其余产品代码、tests/、docs/、testbed/、deploy/、scripts/、tools/、Makefile、pyproject.toml、uv.lock 等全部保留。
- **独立性声明**：本仓与原仓无共同 git 历史、不设 remote、不 push、**不回流**；原仓后续演进与本项目脱钩（如需吸收上游改动，属未来可选的人工重放）。源仓在快照过程中保持只读、零改动。
- **纪律继承**：工程纪律（make gate 四步门禁、守护测试、文档保史 append-only、证据三元组等）原样继承；git 操作限制在本仓解除（每独立任务自动 commit、message 说明 WHY、可建分支/tag，不 force-push 共享分支、不跳 hook），详见 `AGENT.md` §10 修订注记。
