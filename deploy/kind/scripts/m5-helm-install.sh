#!/usr/bin/env bash
# Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.

set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
# shellcheck source=scripts/lib/repo-toolchain.sh
source "${ROOT}/scripts/lib/repo-toolchain.sh"
repo_toolchain_prepend_path "${ROOT}"
CLUSTER_NAME="${KIND_CLUSTER_NAME:-as-m5}"
RELEASE="${HELM_RELEASE_NAME:-as}"
PLATFORM_TAG="${AS_PLATFORM_IMAGE:-as-platform:m5}"
HELM="$(repo_require_helm "${ROOT}")"

kubectl config use-context "kind-${CLUSTER_NAME}"
kubectl create namespace as-m5 --dry-run=client -o yaml | kubectl apply -f -

BUNDLED_STATE="${M5_BUNDLED_STATE:-1}"
STATE_SET=()
if [[ "${BUNDLED_STATE}" == "1" ]]; then
  STATE_SET=(
    --set stateStores.enabled=true
    --set stateStores.bootstrapDevCredentials=true
    --set stateStores.networkPolicy.enabled=true
  )
  echo "==> ADR-0026 bundled in-cluster PostgreSQL + Redis (M5 §4.6 / D12 kind profile)"
fi

# Dev credentials: self-signed dev certificate generated in-place (NOT customer PKI,
# per ADR-0016 — customer PKI wiring stays out of scope for the kind profile).
# 2026-11-04 D6 remote test: the previous --from-literal=tls.crt=dev placeholders made
# reSIProcate fail-closed on startup ("Failed opening PEM chain file"), so we now
# generate a real self-signed cert (SAN: as-m5.dev, localhost, 127.0.0.1).
M5_TLS_TMPDIR="$(mktemp -d)"
trap 'rm -rf "${M5_TLS_TMPDIR}"' EXIT
openssl req -x509 -newkey rsa:2048 -sha256 -days 825 -nodes \
  -keyout "${M5_TLS_TMPDIR}/tls.key" \
  -out "${M5_TLS_TMPDIR}/tls.crt" \
  -subj "/CN=as-m5.dev" \
  -addext "subjectAltName=DNS:as-m5.dev,DNS:localhost,IP:127.0.0.1" 2>/dev/null
# ca.crt reuses the self-signed tls.crt (self-issued dev trust anchor).
kubectl create secret generic as-m5-dev-tls -n as-m5 \
  --from-file=tls.crt="${M5_TLS_TMPDIR}/tls.crt" \
  --from-file=tls.key="${M5_TLS_TMPDIR}/tls.key" \
  --from-file=ca.crt="${M5_TLS_TMPDIR}/tls.crt" \
  --dry-run=client -o yaml | kubectl apply -f -

"${HELM}" upgrade --install "${RELEASE}" "${ROOT}/deploy/helm" \
  --namespace as-m5 \
  --set image.repository="${PLATFORM_TAG%%:*}" \
  --set image.tag="${PLATFORM_TAG##*:}" \
  --set sip.peerAllowlist=10.0.0.0/8 \
  --set tls.secretName=as-m5-dev-tls \
  --set m5.probeSipStatusCode=404 \
  "${STATE_SET[@]}" \
  --wait --timeout 300s

kubectl -n as-m5 rollout status deployment -l "app.kubernetes.io/instance=${RELEASE}" --timeout=300s
if [[ "${BUNDLED_STATE}" == "1" ]]; then
  kubectl -n as-m5 rollout status "statefulset/${RELEASE}-3rdparty-as-postgres" --timeout=300s 2>/dev/null \
    || kubectl -n as-m5 rollout status statefulset -l app.kubernetes.io/component=state-postgres --timeout=300s
  kubectl -n as-m5 rollout status deployment -l app.kubernetes.io/component=state-redis --timeout=300s
fi
