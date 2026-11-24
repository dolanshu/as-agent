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

"""Contract replay: call-trace query semantics against the declarative cases.

The cases in ``testbed/contracts/call-trace/cases.json`` pin what a trace query
answers — ``404`` for an unknown Call-ID, otherwise the call's own messages
ordered by ``(at, seq)`` with exactly the five contract fields — regardless of
storage order and regardless of what other calls hold. This file replays every
``fake-store`` case against an in-memory store that mirrors
``PostgresTraceStore.fetch_call_trace`` (``None`` vs ordered list); the
``postgres-store`` column of ``applies_to`` is covered by the real-PostgreSQL
integration test, so the contract is replayed against every implementation.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from as_platform.trace.record import CallTraceRecord

pytestmark = pytest.mark.contract

_CASES_PATH = (
    Path(__file__).resolve().parents[3] / "testbed" / "contracts" / "call-trace" / "cases.json"
)

# The message fields the query contract exposes, and nothing else.
_MESSAGE_FIELDS = ("call_id", "direction", "method", "at", "payload")


class FakeTraceStore:
    """In-memory stand-in for ``PostgresTraceStore.fetch_call_trace`` semantics.

    It applies a case's ``trace_call`` / ``trace_message`` rows verbatim, keeps
    the storage order it was given, and answers like the PostgreSQL store: a
    query for a Call-ID with no ``trace_call`` row returns ``None``; otherwise
    the call's own messages, ordered by ``(at, seq)``.
    """

    def __init__(self) -> None:
        self.calls: dict[str, dict[str, object]] = {}
        self.messages: list[dict[str, object]] = []

    def apply(self, case_store: dict[str, list[dict[str, object]]]) -> None:
        for call in case_store["trace_call"]:
            self.calls[str(call["call_id"])] = call
        self.messages.extend(case_store["trace_message"])

    def fetch_call_trace(self, call_id: str) -> list[CallTraceRecord] | None:
        if call_id not in self.calls:
            return None
        own = [message for message in self.messages if message["call_id"] == call_id]
        ordered = sorted(own, key=lambda message: (float(message["at"]), int(message["seq"])))
        return [
            CallTraceRecord(
                call_id=str(message["call_id"]),
                direction=str(message["direction"]),
                method=str(message["method"]),
                at=float(message["at"]),
                payload=str(message["payload"]),
            )
            for message in ordered
        ]


def _cases() -> list[dict[str, object]]:
    return json.loads(_CASES_PATH.read_text(encoding="utf-8"))


def _query(store: FakeTraceStore, call_id: str) -> tuple[int, dict[str, object] | None]:
    """Answer a query the way the API maps the store, so cases assert real shapes."""
    messages = store.fetch_call_trace(call_id)
    if messages is None:
        return 404, None
    body: dict[str, object] = {
        "call_id": call_id,
        "messages": [
            {field: getattr(record, field) for field in _MESSAGE_FIELDS} for record in messages
        ],
    }
    return 200, body


@pytest.mark.parametrize("case", _cases(), ids=lambda case: str(case["case_id"]))
def test_contract_case(case: dict[str, object]) -> None:
    """Replay one declarative case against the in-memory store."""
    assert "fake-store" in case["applies_to"], "case must declare fake-store applicability"

    store = FakeTraceStore()
    case_store = case["store"]
    assert isinstance(case_store, dict)
    store.apply(case_store)
    query = case["query"]
    assert isinstance(query, dict)
    status, body = _query(store, str(query["call_id"]))

    expected = case["expected"]
    assert isinstance(expected, dict)
    assert status == expected["status"]
    if "body" in expected:
        assert body == expected["body"]
