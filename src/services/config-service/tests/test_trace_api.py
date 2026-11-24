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

"""Unit coverage for the call-trace query endpoint. REQ-F-13; lld.md §6.1.

The fakes reuse ``test_api``'s stores so the endpoint is exercised against the
same identity / audit fixtures as every other console route. The trace store is
a ``PostgresTraceStore`` subclass whose ``fetch_call_trace`` answers from a
dict: the endpoint's contract with the store is exactly that method, and the
real store's ordering semantics are pinned by the store's own tests plus the
PostgreSQL integration test.
"""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import quote

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from test_api import (
    _AUDIT_RESOURCE_HMAC_KEY,
    FakeAuditStore,
    FakeAuthStore,
    FakeChangeOrderStore,
    FakeManagedRuleStore,
    Identity,
)

from as_config_service.api import ApiIdentity, create_app
from as_console.access import AuditOutcome, Role
from as_platform.trace.store import PostgresTraceStore, TraceMessageRow

pytestmark = pytest.mark.unit

_NOW = 1_700_000_000.0
_CALL_ID = "call@region-1"
_TRACE_PATH = f"/api/v1/traces/{quote(_CALL_ID, safe='@-')}"


class FakeTraceStore(PostgresTraceStore):
    """In-memory stand-in answering exactly what fetch_call_trace promises."""

    def __init__(self, calls: dict[str, list[TraceMessageRow]] | None = None) -> None:
        super().__init__(dsn="postgresql://fake-unreachable/trace")  # never connected
        self.calls = calls or {}
        self.fetch_calls: list[str] = []

    def fetch_call_trace(self, call_id: str) -> list[TraceMessageRow] | None:
        self.fetch_calls.append(call_id)
        return self.calls.get(call_id)


def _row(direction: str, method: str, at: float, payload: str) -> TraceMessageRow:
    return TraceMessageRow(
        call_id=_CALL_ID, direction=direction, method=method, at=at, payload=payload
    )


def _client(
    *,
    identity: Identity | None = None,
    allowed: bool = True,
    auth_store: FakeAuthStore | None = None,
    audit_store: FakeAuditStore | None = None,
    trace_store: FakeTraceStore | None = None,
    now: Callable[[], float] | None = None,
) -> TestClient:
    def resolve_identity(request: Request) -> ApiIdentity | None:
        return identity

    def can_read_config(candidate: ApiIdentity) -> bool:
        return allowed and candidate.user_id == "ops-alice"

    app = create_app(
        managed_rule_store=FakeManagedRuleStore(()),
        change_order_store=FakeChangeOrderStore(),
        resolve_identity=resolve_identity,
        can_read_config=can_read_config,
        now=now or (lambda: _NOW),
        new_change_id=lambda: "new-change@region-1",
        auth_store=auth_store,
        audit_store=(audit_store or (FakeAuditStore() if auth_store is not None else None)),
        allow_unaudited_callback_mode=auth_store is None,
        audit_resource_hmac_key=_AUDIT_RESOURCE_HMAC_KEY,
        trace_store=trace_store,
    )
    return TestClient(app, base_url="https://testserver")


def _login(client: TestClient) -> None:
    response = client.post(
        "/internal/v1/auth/login",
        json={"user_id": "admin-1", "password": "admin-password-long"},
    )
    assert response.status_code == 200, response.text


def test_trace_query_requires_identity() -> None:
    response = _client(trace_store=FakeTraceStore()).get(_TRACE_PATH)

    assert response.status_code == 401, response.text


def test_trace_query_fails_closed_without_trace_store() -> None:
    response = _client(identity=Identity("ops-alice")).get(_TRACE_PATH)

    assert response.status_code == 503
    assert response.json() == {"detail": "call trace store unavailable"}


def test_viewer_session_can_fetch_an_ordered_trace() -> None:
    # Rows are handed over already in (at, seq) store order; the endpoint must
    # preserve that order and the exact five-field shape.
    trace_store = FakeTraceStore(
        {
            _CALL_ID: [
                _row("in", "INVITE", _NOW, "FIRST"),
                _row("out", "INVITE", _NOW, "SECOND"),
                _row("in", "INVITE", _NOW + 2.0, "THIRD"),
            ]
        }
    )
    audit_store = FakeAuditStore()
    client = _client(
        auth_store=FakeAuthStore(frozenset({Role.VIEWER})),
        audit_store=audit_store,
        trace_store=trace_store,
    )
    _login(client)

    response = client.get(_TRACE_PATH)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "call_id": _CALL_ID,
        "messages": [
            {
                "call_id": _CALL_ID,
                "direction": "in",
                "method": "INVITE",
                "at": _NOW,
                "payload": "FIRST",
            },
            {
                "call_id": _CALL_ID,
                "direction": "out",
                "method": "INVITE",
                "at": _NOW,
                "payload": "SECOND",
            },
            {
                "call_id": _CALL_ID,
                "direction": "in",
                "method": "INVITE",
                "at": _NOW + 2.0,
                "payload": "THIRD",
            },
        ],
    }
    assert trace_store.fetch_calls == [_CALL_ID]
    assert len(audit_store.records) == 2  # login + read
    record = audit_store.records[-1]
    assert record.actor == "admin-1"
    assert record.action == "GET /api/v1/traces/{call_id}"
    assert record.resource == f"call_trace:{_CALL_ID}"
    assert record.outcome is AuditOutcome.ALLOWED


def test_denied_read_is_forbidden_and_audited_with_the_call_resource() -> None:
    audit_store = FakeAuditStore()
    client = _client(
        identity=Identity("ops-alice"),
        allowed=False,
        audit_store=audit_store,
        trace_store=FakeTraceStore(),
    )

    response = client.get(_TRACE_PATH)

    assert response.status_code == 403
    assert response.json() == {"detail": "config read access denied"}
    assert len(audit_store.records) == 1
    record = audit_store.records[0]
    assert record.actor == "ops-alice"
    assert record.action == "GET /api/v1/traces/{call_id}"
    assert record.resource == f"call_trace:{_CALL_ID}"
    assert record.outcome is AuditOutcome.DENIED


def test_unknown_call_is_not_found_and_audited() -> None:
    audit_store = FakeAuditStore()
    client = _client(
        identity=Identity("ops-alice"),
        audit_store=audit_store,
        trace_store=FakeTraceStore(),
    )

    response = client.get(_TRACE_PATH)

    assert response.status_code == 404
    assert response.json() == {"detail": "call trace not found"}
    record = audit_store.records[0]
    assert record.resource == f"call_trace:{_CALL_ID}"
    assert record.outcome is AuditOutcome.DENIED


def test_trace_query_rejects_blank_and_control_call_ids() -> None:
    client = _client(identity=Identity("ops-alice"), trace_store=FakeTraceStore())

    control_call_id = "call\u0007@region-1"
    blank = client.get("/api/v1/traces/%20")
    control = client.get(f"/api/v1/traces/{quote(control_call_id, safe='@-')}")

    assert blank.status_code == 422
    assert control.status_code == 422
