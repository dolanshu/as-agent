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

# E13 evidence index (call trace, REQ-F-13 / REQ-NF-7 / REQ-NF-17)

Per-command transcripts collected 2026-11-01 (batch D) on the registered environment
(`WIN-03IB7NIEPF0`, WSL2; see `docs/environments.md`). Each `.txt` file carries its own
command, date, host context and exit code in a header block. Index convention follows
`artifacts/m5/README.md`.

| File | Verdict | Command | Result |
|---|---|---|---|
| `2026-11-01/PASS-e13-gate-2026-11-01.txt` | PASS | `make gate` | full gate green (final artifact set; see note below) |
| `2026-11-01/PASS-e13-trace-unit-contract-2026-11-01.txt` | PASS | focused trace unit/contract pytest (record/retention/env/sink/runtime-seam/contract) | 82 passed |
| `2026-11-01/PASS-e13-store-integration-pg12-2026-11-01.txt` | PASS | `AS_PG_TEST_DSN=…:55432/postgres uv run pytest src/platform/tests/test_call_trace_store_integration.py -q` (postgres:12.22 container `as-m4b8-dev-postgres-1`) | 8 passed |
| `2026-11-01/PASS-e13-trace-api-integration-2026-11-01.txt` | PASS | `AS_PG_TEST_DSN=…:55432/postgres uv run pytest …/test_postgres_trace_api_integration.py …/test_postgres_migrate_integration.py -q` | 5 passed |
| `2026-11-01/PASS-e13-chart-check-2026-11-01.txt` | PASS | `make chart-check` | `chart-check: OK` |
| `2026-11-01/FAIL-e13-artifact-naming-2026-11-01.txt` | **Not pass evidence** | first `make gate` run | failed 1 evidence-discipline test: the initially prescribed artifact names (`PASS-e13-gate.txt`, no date suffix) violate the `tests/test_evidence_discipline.py` name rule; all artifacts were renamed `<verdict>-<subject>-<YYYY-MM-DD>.txt` and the gate re-run green (see PASS-e13-gate row). Product code was never at fault; kept for traceability, not counted as a pass |
| `2026-11-01/NOTE-e13-outbound-emission-gap-2026-11-01.md` | NOTE (informational) | — | records the outbound-emission gap: only inbound INVITE + call-end are captured; outbound messages pending native bridge (E15). **Not pass evidence** for REQ-NF-17 criterion 1 |

Review record: `docs/reviews/2026-11-01-e13-call-trace-review.md` (maintainer adjudication
pending). Acceptance-report section: `docs/acceptance/report.md` §0.13.
