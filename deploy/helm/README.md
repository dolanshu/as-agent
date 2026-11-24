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

# `deploy/helm/` — Production delivery form

The repository currently contains the AS workload Helm chart, plus a code-level workload slice for the M4b-7.2c config-service (disabled by default). **Chart regression**: `make chart-check` at the repository root (or `deploy/helm/scripts/chart-check.sh`) asserts the AS default render, config-service enabled, ingress template paths, and HPA fail-fast; it is already part of the gate ① fast layer. Real-cluster HTTPS ingress/trusted-proxy (7.2d) is still an un-accepted M5 item.

The historical planned form: one chart `as/`, one subchart or values block per component
(`apps.translation`, `apps.antiFraud`, `services.configService`, `services.console`), plus one
values schema that makes operator-grade knobs explicit rather than emergent:

- `replicaCount` / `minReplicas` per use case, derived from the traffic model
- `draining.preStopSeconds`, `draining.graceWindowSeconds`, `draining.forceRelease`
- `peers.allowlist`, `transport.tls.enabled`, `transport.tls.secretRef`
- `state.redis.sentinel.*`, `state.postgres.*` (external)
- `observability.otlpEndpoint`, `observability.exportMode` (must be non-blocking; see ADR-0005)

v1 does not write an Operator: Helm + standard Deployment / ConfigMap / Secret is sufficient (ADR-0013).

---

## M5 addendum — what the chart renders, and what it refuses to render

Written in English: deployment artifacts follow the artifact language rule
(`AGENT.md` §5). The section above is the historical plan text, translated
into English under the same rule.

### Layout

| File | Renders |
|---|---|
| `templates/_helpers.tpl` | naming and labels (`as.fullname`, `as.useCaseLabels`, …) |
| `templates/serviceaccount.yaml` | one ServiceAccount, no API token mounted |
| `templates/configmap.yaml` | non-sensitive config; sensitive values stay in Secrets |
| `templates/secret.yaml` | **placeholder** credentials Secret (empty strings) |
| `templates/deployment.yaml` | one Deployment per entry in `useCases` (ADR-0002) |
| `templates/service.yaml` | one Service per use case, `sessionAffinity: ClientIP` |
| `templates/hpa.yaml` | one HPA per use case — only when thresholds exist |
| `templates/pdb.yaml` | one PDB per use case — only when `minAvailable` is set |
| `templates/NOTES.txt` | post-install checks: version reporting, rollback |
| `templates/config-service-deployment.yaml` | optional non-root config-service Deployment; disabled by default; references external runtime Secret keys and pre-provisioned runtime role |
| `templates/config-service-service.yaml` | optional ClusterIP Service for config-service HTTP on port 8000 |
| `templates/config-service-ingress.yaml` | optional ingress-nginx-only same-origin Ingress for `/` and `/internal/v1`; requires hostname, TLS Secret, proxy headers, and explicit trusted proxy addresses; always redirects and forces HTTPS |
| `templates/state-postgres.yaml` | optional in-cluster PostgreSQL (`stateStores.enabled`, ADR-0026) |
| `templates/state-redis.yaml` | optional in-cluster Redis |
| `templates/state-networkpolicy.yaml` | optional NetworkPolicy for state components; since 2026-10-30 it declares both `Ingress` and `Egress` (Egress = DNS only) and scopes the ingress source to the release namespace |
| `templates/state-config-runtime-secret.yaml` | dev/kind only: `AS_CONFIG_DSN` when `bootstrapDevCredentials` |

**`stateStores`** (ADR-0026): single chart, same namespace. Default `enabled: false` keeps the AS-only render (7 objects). Production: `-f values-onprem.example.yaml`. Runbook: [`docs/acceptance/m5-state-stores-runbook.md`](../../docs/acceptance/m5-state-stores-runbook.md). `bootstrapDevCredentials` is **kind/dev only**. Sentinel HA remains O5/D3 (M2).

The three config-service templates above are code-level delivery only. Helm lint/template/render and the dedicated Docker image build were blocked by unavailable tooling/registry access; no rendered-chart or deployed-ingress proof is claimed. These additions do not change the existing capacity guards below.

### Keys left empty on purpose (O1 / M6)

O1 — the capacity target — is measured in M6 with a real-socket harness.
`AGENT.md` §2 / §6 and `docs/plan.md` §5.1 forbid publishing a CPS or
concurrency figure before that, so every capacity-bearing key ships as `null`
and its **template refuses to render the resource** rather than fall back to a
guess:

| Key | Behaviour when empty / null |
|---|---|
| `autoscaling.targetCPUUtilizationPercentage` | no CPU metric block in the HPA |
| `autoscaling.targetMemoryUtilizationPercentage` | no memory metric block in the HPA |
| `autoscaling.customMetric.name` / `.targetValue` | no custom-metric block in the HPA |
| `autoscaling.enabled: false` (default) | `hpa.yaml` renders nothing at all |
| `autoscaling.minReplicas` / `.maxReplicas` | `required` — install **fails** with an explicit message when autoscaling is enabled. There is no default, because a default would be a guessed capacity number |
| `useCases[].replicaCount` | Deployment renders `replicas: 1` with an inline comment: a rendering fallback, **not** a capacity conclusion |
| `podDisruptionBudget.minAvailable` | `pdb.yaml` renders nothing — an availability floor invented here would be a decision nobody made |
| ~~`useCases[].resources`~~ | **No longer empty since 2026-10-30** — filled with engineering sizing measured on kind (`requests` 200m / 256Mi, `limits` 1 / 512Mi). It is **not** the O1 externally committed value and must not be quoted externally; re-measure in the target environment before go-live. Same source and same caveat as the HPA thresholds in `values-onprem.example.yaml` |

**Real capacity thresholds are filled in after M6, from its measurement. Do not
guess one before then** — an invented threshold is worse than no HPA, because it
looks authoritative and silently caps or over-scales the system.

### Other empty keys (not capacity, but still not ours to invent)

| Key | Why |
|---|---|
| `redis.sentinel.masters` / `.addresses` | topology depends on unresolved O5 (N+1 vs N+M) and D3 (Sentinel wiring, split-brain window) |
| `postgres.host` / `.database` | customer-specific, external store (ADR-0007) |
| `tls.secretName` | customer PKI; the chart only references it (ADR-0016) |
| `telemetry.otlpEndpoint` | customer's collector; empty means NoOp export, which is safe for the call path (ADR-0005) |
| `sip.peerAllowlist` | S-SBC allowlist; empty must be treated as fail-closed (ADR-0016) |

### Call trace (`trace`, ADR-0028)

`values.yaml` carries a top-level `trace` block. **Default `enabled: false`**
per the maintainer adjudication of 2026-10-31 (new switches default off,
ADR-0020); when disabled the AS Deployment renders none of the keys below and
the process fails closed — no capture, no PostgreSQL trace connection.

| Key | Default | Meaning |
|---|---|---|
| `trace.enabled` | `false` | Turns on per-Pod call-trace capture: the bounded buffer, the writer thread, and the retention cleanup thread of lld.md §6.1. It does **not** gate the config-service query endpoint `GET /api/v1/traces/{call_id}`, which is part of the internal API regardless of this switch |
| `trace.retentionDays` | `10` | How long a finished trace is kept; bounds [1, 365] (lld.md §6.1). Out-of-bounds values fail the Pod's startup |
| `trace.cleanupIntervalSeconds` | `3600` | Retention cleanup cadence; bounds [60, 86400] |
| `trace.abandonedAfterSeconds` | `86400` | When a never-ended call counts as abandoned; bounds [3600, 2592000] |

Enabling injects `AS_CALL_TRACE_ENABLED="true"` plus the three retention keys
into each use-case Deployment. **No new DSN is wired**: the store reads the
`CONFIG_DB_URL` the Pods already receive (`lld.md` §6.1 — the trace store is
that variable's first reader), so no credential or Secret changes when the
switch is flipped. The `as_trace` schema and the runtime-role grants are
provisioned by the owner-only `as-config-migrate` job, which imports the DDL
from `as_platform.trace.schema`; run it before enabling the first canary.

**No independent trace DSN in the chart (LOW-12, 2026-11-01 review):** there is
no `trace.pgDsnSecret` (or equivalent) injection point — the trace store always
reuses the Pod's `CONFIG_DB_URL`, and the trace DDL/store hard-code the
`as_trace` schema. A deployment that needs a **separate** trace PostgreSQL is
**not supported by the chart** today; provisioning it would require a new
secret-driven DSN wiring outside E13 scope.
Canary strategy: deployments are single-tenant, so enable on a canary customer
first, then the others. The removal condition and the full toggle adjudication
are in ADR-0028 / lld.md §6.1.

### Probes

| Workload | startup | liveness | readiness |
|---|---|---|---|
| AS (each use case) | `GET /health/live`, `failureThreshold: 30` × `periodSeconds: 5` — a **startup budget** of 150 s, not a capacity figure. Added 2026-10-30: while the startup probe has not succeeded, liveness stays disabled, so a slow first start is no longer killed before it can answer | `GET /health/live` | `GET /health/ready` — answers `503` while draining, which is what removes the Pod from the Endpoint (ADR-0009) |
| config-service | none | `GET /health` | `GET /health` |

2026-10-30: the config-service probes were changed from `tcpSocket` (which only
proves the port is open) to `httpGet /health`, so both workloads answer an
application-level health check. The config-service has no draining state of its
own in this chart, so its liveness and readiness deliberately share one path;
that is stated in the template rather than implied by two paths.

### Render guards, in one sentence each

- `deployment.yaml` / `service.yaml` range over `useCases`; `enabled: false`
  renders nothing.
- `hpa.yaml` renders only when `autoscaling.enabled` **and** at least one target
  threshold is non-null; `minReplicas` / `maxReplicas` are then `required`.
- `pdb.yaml` renders only when `podDisruptionBudget.minAvailable` is non-null.
- `secret.yaml` renders only when `postgres.secretName` is empty (otherwise the
  customer-managed Secret is the single source).

### Notes for operators

- **Credentials**: the shipped Secret contains empty strings. Replace it, or set
  `postgres.secretName` to a customer-managed Secret. Real credentials,
  certificates or addresses are never committed (`AGENT.md` §13).
- **TLS**: certificates are mounted from `tls.secretName` and reloaded hot; a
  Pod is never restarted for a rotation (ADR-0016).
- **Session affinity**: `sessionAffinity: ClientIP` on the Service is one half
  of a double safeguard; the other half is the application-level Redis session
  table. Neither alone is sufficient (ADR-0002).
- **Draining**: `preStop` plus an extended `terminationGracePeriodSeconds` let
  in-flight calls finish. ISSU is draining, not state migration (ADR-0009).
- **Capacity**: see the table above. Nothing in this chart states a CPS or
  concurrency figure.

## Config-service control plane (M4b-7.2c engineering slice)

The config-service workload is disabled by default. Enable it only after
publishing the dedicated image built from the repository root:

```sh
docker build -t registry.example.com/3rdparty-as-config-service:0.1.0 \
  -f deploy/docker/config-service.Dockerfile .
```

Example values (replace the documentation-only hostname/CIDR with customer
infrastructure details):

```yaml
services:
  configService:
    enabled: true
    image:
      repository: registry.example.com/3rdparty-as-config-service
      tag: "0.1.0"
    secretName: config-service-runtime
    runtimeRole: as_config_runtime
    configSchema: as_config
    auditSchema: console_audit
    proxyHeaders: true
    trustedProxies:
      - 192.0.2.0/24
    ingress:
      enabled: true
      className: nginx
      host: console.example.com
      tlsSecretName: console-example-tls
```

Set `services.configService.enabled: true`, its image repository/tag, a
customer-managed `services.configService.secretName`, and
`services.configService.runtimeRole`. The external Secret must contain the
required keys `AS_CONFIG_DSN` and `AS_AUDIT_RESOURCE_HMAC_KEY_B64`; the
chart only references those keys and never writes their values into Helm values,
ConfigMaps or rendered manifests. Do not point this at `postgres.secretName`:
that Secret has a separate AS-workload contract. The database login in the DSN
must be allowed to `SET ROLE` to the pre-provisioned least-privilege `NOLOGIN`
runtime role. The DBA must pre-provision both the login role and the dedicated
`NOLOGIN` runtime role; no role creation is performed by the chart or service.

Before installing/enabling the config-service workload, run the owner-only
`as-config-migrate` command manually from an authorized environment, then run
`as-config-bootstrap-admin` once to create the first administrator. Migration
uses `AS_CONFIG_OWNER_DSN` and `AS_CONFIG_RUNTIME_ROLE`; it creates/verifies the
dedicated schemas, runs store schema setup, and grants the runtime role only its
required config-table/column permissions. `configSchema` defaults to
`as_config`; it and `auditSchema` must differ and neither may be `public`.
Runtime startup performs no DDL, migration, role provisioning, or grants.

Never put `AS_CONFIG_OWNER_DSN` in Helm values, chart-managed/external runtime
Secrets, or the web Pod. Helm references only the runtime Secret containing
`AS_CONFIG_DSN` and the audit HMAC key; the owner DSN is used only by the
operator's manual migration and bootstrap commands.

The service exposes a ClusterIP HTTP endpoint on port 8000. The application
serves both the console at `/` and API under `/internal/v1` from that same
origin; there is no separate console workload. For production, enable
`services.configService.ingress` and set its customer hostname and externally
managed TLS Secret name. This template supports ingress-nginx only and fails
unless `className` is `nginx`; it always sets the ingress-nginx SSL redirect
and force-redirect annotations to `"true"`, which user values cannot override.
Other ingress controllers require separately reviewed external configuration
and must not be represented by this template. Ingress requires
`proxyHeaders: true` and a non-empty
`trustedProxies` list of the actual ingress proxy IPs/CIDRs. Wildcards and
default routes (`*`, `0.0.0.0/0`, `::/0`, and other `/0` entries) are rejected.
Do not broaden proxy trust to make forwarded HTTPS work; configure the exact
controller source ranges and its forwarded-scheme behavior. TLS must be active
for login, and console plus API must remain on the same HTTPS origin.

The standalone Python `http.server` preview is for static `?preview=1` UI work
only; it does not serve the API and is not a deployment option. These image and
Helm resources are code-level delivery evidence only, not deployed HTTPS,
trusted-proxy, browser flow, M4b, or REQ acceptance evidence.

### M4b-7.2d ingress-nginx deployment prerequisites (BLOCKED)

The Ingress annotations are chart-level requests only; they cannot configure
the external ingress-nginx controller. Before claiming HTTPS behavior, verify
all of the following against the actual customer/test deployment:

- Retain the default ingress-nginx annotation prefix,
  `nginx.ingress.kubernetes.io`; a customized prefix can cause these chart
  annotations to be ignored.
- Verify the controller's `no-tls-redirect-locations` setting does not exempt
  `/` (and thus this same-origin console/API route) from HTTPS redirects.
- Configure the Ingress to use the customer-managed TLS Secret containing the
  certificate for the deployed hostname.
- From an external client, test actual HTTP access to `/` and `/internal/v1`:
  confirm HTTP is redirected to HTTPS or rejected, then verify in a real
  browser that login credentials are never submitted over HTTP.
- Verify forwarded scheme headers are trusted only when received from the
  explicitly configured ingress proxy IPs/CIDRs; do not trust arbitrary
  clients or broaden `trustedProxies` to make the scheme appear secure.

Keep 7.2d **BLOCKED** until controller configuration, deployed HTTP/HTTPS
behavior, trusted-proxy behavior, and browser/network evidence from the real
deployment are recorded. Template annotations alone are not redirect proof.
