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

# Alerting — In-house IMS Application Server

> **Sole authority for rules**: [`../../deploy/alerts/as-alerts.yaml`](../../deploy/alerts/as-alerts.yaml) (REQ-NF-14).
> **Loading and validation**: [`../../deploy/alerts/README.md`](../../deploy/alerts/README.md) (`promtool check rules` / `make alert-check`).
> **Alert actions**: see [`alert-response-matrix.md`](alert-response-matrix.md).

## X1 dependency (annotated 2026-11-03)

The `as_*` rules in `deploy/alerts/as-alerts.yaml` (ASHighErrorRatio,
ASTelemetryDropped, ASCallStateStoreUnavailable, ASActiveCallsSurge,
ASDownscaleBlocked) have NO data source until X1 scrape wiring lands. X1 is an
EXTERNAL HARD DEPENDENCY and is currently halted
(`next-release-v1.1-plan.md` §2 / §9); the rule file deliberately ships NO
scrape configuration of its own (no `prometheus.io/scrape` annotation, no
ServiceMonitor, no PodMonitor). Do not treat these rules as live until X1 is
wired.

The kube-state-metrics-based rules (ASRestartLoop, ASPodNotReady,
ASDeploymentReplicasUnavailable, ASStatefulSetUnavailable,
ASServiceEndpointsAbsent) depend on the cluster running kube-state-metrics,
which is cluster-provided and unaffected by X1.
