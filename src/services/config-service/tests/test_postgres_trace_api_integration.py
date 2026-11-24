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

"""Real-PostgreSQL coverage for the call-trace query endpoint. REQ-F-13.

The fixture provisions ``as_trace`` through the platform's own ``ensure_schema``
(the single DDL source, as the migrate job does), seeds rows through
``PostgresTraceStore``, and drives the real FastAPI app with a DSN-backed trace
store — the same lazy wiring ``runtime.py`` uses (lld.md §6.1). Allow and deny
audit rows are asserted against the real append-only audit store.

The DSN comes from ``AS_PG_TEST_DSN``; a run without a reachable server skips
instead of failing. Rows carry a per-run call-id prefix and are deleted in the
teardown, so a parallel run cannot collide (AGENT.md §6). Every timestamp is
injected; no case reads a clock (AGENT.md §5).
"""

from __future__ import annotations

import os
import sys
import uuid
import warnings
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from test_api import FakeChangeOrderStore, FakeManagedRuleStore

from as_config_service.api import ApiIdentity, create_app
from as_config_service.audit_store import PostgresAuditStore
from as_console.access import AuditOutcome
from as_platform.trace.record import CallTraceRecord
from as_platform.trace.schema import ensure_schema
from as_platform.trace.store import PostgresTraceStore

pytestmark = pytest.mark.integration

TEST_DSN = os.environ.get(
    "AS_PG_TEST_DSN", "postgresql://postgres:postgres@127.0.0.1:55432/postgres"
)
_CONNECT_TIMEOUT_SECONDS = 3
_NOW = 1_700_000_000.0
_AUDIT_RESOURCE_HMAC_KEY = b"v" * 32
_NETWORK_UNAVAILABLE_MESSAGES = (
    "connection refused",
    "connection timed out",
    "timeout expired",
    "operation timed out",
    "no route to host",
    "network is unreachable",
    "server closed the connection unexpectedly",
)


def _is_network_unavailable(exc: BaseException, operational_error: type[BaseException]) -> bool:
    if not isinstance(exc, operational_error):
        return False
    normalized = str(exc).lower()
    return any(marker in normalized for marker in _NETWORK_UNAVAILABLE_MESSAGES)


@dataclass
class TraceApiHarness:
    """Owner and runtime connections, the audit store, and the seeding store."""

    connection: Any
    runtime_connection: Any
    driver: Any
    prefix: str
    audit_store: PostgresAuditStore
    store: PostgresTraceStore
    clock: list[float]

    def audit_events(self) -> tuple[Any, ...]:
        events = self.audit_store.list_events()
        self.runtime_connection.rollback()
        return events


@pytest.fixture()
def pg() -> Iterator[TraceApiHarness]:
    driver = pytest.importorskip("psycopg")
    from psycopg import sql

    parsed = urlparse(TEST_DSN)
    prefix = f"trace_api_{uuid.uuid4().hex[:10]}"
    audit_schema = f"{prefix}_audit"
    runtime_role = f"{prefix}_runtime"
    connection = None
    runtime_connection = None
    role_created = False
    try:
        try:
            connection = driver.connect(TEST_DSN, connect_timeout=_CONNECT_TIMEOUT_SECONDS)
        except Exception as exc:
            if _is_network_unavailable(exc, driver.OperationalError):
                pytest.skip(
                    f"no PostgreSQL server reachable at {parsed.hostname}:{parsed.port}: {exc}"
                )
            raise
        ensure_schema(connection)
        cursor = connection.cursor()
        cursor.execute("DELETE FROM as_trace.trace_call WHERE call_id LIKE %s", (f"{prefix}%",))
        cursor.execute(
            sql.SQL("CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEROLE").format(
                sql.Identifier(runtime_role)
            )
        )
        role_created = True
        connection.commit()
        cursor.close()

        # The app's audit store runs on a dedicated connection operating as the
        # pre-provisioned least-privilege role — the same shape the runtime
        # wiring and the auth API integration fixture use.
        runtime_connection = driver.connect(TEST_DSN, connect_timeout=_CONNECT_TIMEOUT_SECONDS)
        audit_store = PostgresAuditStore(
            runtime_connection, prefix=f"{prefix}_audit", schema=audit_schema
        )
        audit_store.ensure_schema(runtime_role=runtime_role)
        role_cursor = runtime_connection.cursor()
        role_cursor.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(runtime_role)))
        role_cursor.execute("SELECT current_user")
        assert role_cursor.fetchone()[0] == runtime_role
        runtime_connection.commit()
        role_cursor.close()
        audit_store = PostgresAuditStore(
            runtime_connection, prefix=f"{prefix}_audit", schema=audit_schema
        )

        harness = TraceApiHarness(
            connection=connection,
            runtime_connection=runtime_connection,
            driver=driver,
            prefix=prefix,
            audit_store=audit_store,
            store=PostgresTraceStore(connection),
            clock=[_NOW],
        )
        yield harness
    finally:
        primary_exception = sys.exc_info()[1]
        cleanup_errors: list[BaseException] = []
        if connection is not None:
            try:
                connection.rollback()
                cursor = connection.cursor()
                cursor.execute(
                    "DELETE FROM as_trace.trace_call WHERE call_id LIKE %s", (f"{prefix}%",)
                )
                cursor.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(audit_schema))
                )
                if role_created:
                    cursor.execute(
                        sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(runtime_role))
                    )
                connection.commit()
                cursor.close()
            except BaseException as exc:
                cleanup_errors.append(exc)
                with suppress(BaseException):
                    connection.rollback()
            try:
                connection.close()
            except BaseException as exc:
                cleanup_errors.append(exc)
        if runtime_connection is not None:
            try:
                runtime_connection.close()
            except BaseException as exc:
                cleanup_errors.append(exc)
        if cleanup_errors:
            details = "; ".join(f"{type(exc).__name__}: {exc}" for exc in cleanup_errors)
            message = f"PostgreSQL trace API fixture cleanup failed: {details}"
            if primary_exception is not None:
                with suppress(BaseException):
                    warnings.warn(message, RuntimeWarning, stacklevel=2)
            else:
                raise RuntimeError(message) from cleanup_errors[0]


@dataclass(frozen=True)
class _Identity:
    user_id: str


def _app(pg: TraceApiHarness, *, allowed: bool = True, actor: str = "ops-viewer") -> Any:
    def resolve_identity(request: Request) -> ApiIdentity | None:
        return _Identity(actor)

    return create_app(
        managed_rule_store=FakeManagedRuleStore(()),
        change_order_store=FakeChangeOrderStore(),
        resolve_identity=resolve_identity,
        can_read_config=lambda _: allowed,
        now=lambda: pg.clock[0],
        audit_store=pg.audit_store,
        audit_resource_hmac_key=_AUDIT_RESOURCE_HMAC_KEY,
        trace_store=PostgresTraceStore.from_dsn(TEST_DSN),
    )


def _record(call_id: str, direction: str, method: str, at: float, payload: str) -> CallTraceRecord:
    return CallTraceRecord(
        call_id=call_id, direction=direction, method=method, at=at, payload=payload
    )


def test_known_call_returns_contract_ordered_messages_and_audits_allow(pg: TraceApiHarness) -> None:
    call_id = f"{pg.prefix}@ordered"
    # Written out of order; the store assigns seq by write order and the query
    # orders by (at, seq), so the response order differs from the write order.
    pg.store.record_message(
        _record(call_id, "in", "INVITE", _NOW + 2.0, "LATE-RING"), use_case="translation"
    )
    pg.store.record_message(_record(call_id, "out", "INVITE", _NOW, "SECOND-OUT"))
    pg.store.record_message(_record(call_id, "in", "INVITE", _NOW, "FIRST-IN"))
    pg.connection.commit()

    response = TestClient(_app(pg)).get(f"/api/v1/traces/{call_id}")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "call_id": call_id,
        "messages": [
            {
                "call_id": call_id,
                "direction": "out",
                "method": "INVITE",
                "at": _NOW,
                "payload": "SECOND-OUT",
            },
            {
                "call_id": call_id,
                "direction": "in",
                "method": "INVITE",
                "at": _NOW,
                "payload": "FIRST-IN",
            },
            {
                "call_id": call_id,
                "direction": "in",
                "method": "INVITE",
                "at": _NOW + 2.0,
                "payload": "LATE-RING",
            },
        ],
    }
    events = pg.audit_events()
    assert len(events) == 1
    record = events[0].record
    assert record.actor == "ops-viewer"
    assert record.action == "GET /api/v1/traces/{call_id}"
    assert record.resource == f"call_trace:{call_id}"
    assert record.outcome is AuditOutcome.ALLOWED


def test_unknown_call_answers_404_and_audits_deny(pg: TraceApiHarness) -> None:
    missing_call = f"{pg.prefix}@missing"

    response = TestClient(_app(pg)).get(f"/api/v1/traces/{missing_call}")

    assert response.status_code == 404
    assert response.json() == {"detail": "call trace not found"}
    events = pg.audit_events()
    assert len(events) == 1
    record = events[0].record
    assert record.actor == "ops-viewer"
    assert record.resource == f"call_trace:{missing_call}"
    assert record.outcome is AuditOutcome.DENIED


def test_denied_query_is_403_and_persists_a_denied_audit_row(pg: TraceApiHarness) -> None:
    call_id = f"{pg.prefix}@denied"
    pg.store.record_message(_record(call_id, "in", "INVITE", _NOW, "INVITE"))
    pg.connection.commit()

    response = TestClient(_app(pg, allowed=False)).get(f"/api/v1/traces/{call_id}")

    assert response.status_code == 403
    assert response.json() == {"detail": "config read access denied"}
    events = pg.audit_events()
    assert len(events) == 1
    record = events[0].record
    assert record.actor == "ops-viewer"
    assert record.action == "GET /api/v1/traces/{call_id}"
    assert record.resource == f"call_trace:{call_id}"
    assert record.outcome is AuditOutcome.DENIED


def test_query_never_leaks_another_calls_messages(pg: TraceApiHarness) -> None:
    queried_call = f"{pg.prefix}@queried"
    other_call = f"{pg.prefix}@other"
    for call_id in (queried_call, other_call):
        # Identical at values, directions and methods across the two calls.
        pg.store.record_message(_record(call_id, "in", "INVITE", _NOW, f"IN {call_id}"))
        pg.store.record_message(_record(call_id, "out", "INVITE", _NOW + 1.0, f"OUT {call_id}"))
    pg.store.record_call_end(queried_call, _NOW + 2.0)
    pg.connection.commit()

    response = TestClient(_app(pg)).get(f"/api/v1/traces/{queried_call}")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["call_id"] == queried_call
    assert [message["payload"] for message in body["messages"]] == [
        f"IN {queried_call}",
        f"OUT {queried_call}",
    ]
    assert not any("other" in message["call_id"] for message in body["messages"])
