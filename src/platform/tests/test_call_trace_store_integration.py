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

"""Integration tests for PostgresTraceStore against a real PostgreSQL server.

The DSN comes from the environment (``AS_PG_TEST_DSN``), never from a hardcoded
number inside a case (AGENT.md §6). A run without a reachable server skips
instead of failing: the absence of PostgreSQL is an environment fact, not a
regression — the same convention as the config-service store integration test.

Every timestamp below is injected by the test; no case reads a clock
(AGENT.md §5). Rows are created under a per-run call-id prefix and deleted in
the fixture teardown, so a parallel run cannot collide.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlparse

import pytest

from as_platform.trace.record import CallTraceRecord
from as_platform.trace.retention import RetentionConfig
from as_platform.trace.schema import ensure_schema
from as_platform.trace.store import PostgresTraceStore

pytestmark = pytest.mark.integration

TEST_DSN = os.environ.get(
    "AS_PG_TEST_DSN", "postgresql://postgres:postgres@127.0.0.1:55432/postgres"
)
_CONNECT_TIMEOUT_SECONDS = 3

# Retention numbers the deletion cases compute against, in seconds.
_DAY = 86_400
_CLEANUP_CONFIG = RetentionConfig(
    retention_days=10,
    cleanup_interval_seconds=3_600,
    abandoned_after_seconds=_DAY,
)
_T0 = 1_700_000_000.0


class PgHarness:
    """A store on a real server, plus the raw cursor the cases assert with."""

    def __init__(self, connection: Any, store: PostgresTraceStore, prefix: str) -> None:
        self.connection = connection
        self.store = store
        self.prefix = prefix

    def sql(self, statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
        """Run one raw statement and return every row it produced.

        Args:
            statement: The SQL text; identifiers here are test-owned literals.
            params: The values bound to its placeholders.

        Returns:
            The rows the server returned; empty for row-less statements (a
            ``DELETE`` produces no records, and psycopg refuses ``fetchall``
            on it).
        """
        cursor = self.connection.cursor()
        cursor.execute(statement, params)
        if cursor.description is None:
            return []
        return list(cursor.fetchall())

    def call_end_at(self, call_id: str) -> float | None:
        """Read ``call_end_at`` straight from the table."""
        rows = self.sql(
            "SELECT call_end_at FROM as_trace.trace_call WHERE call_id = %s", (call_id,)
        )
        assert len(rows) == 1, f"expected exactly one call row for {call_id}"
        return None if rows[0][0] is None else float(rows[0][0])


@pytest.fixture()
def pg() -> Iterator[PgHarness]:
    """A trace store on a real PostgreSQL server, its rows dropped afterwards."""
    parsed = urlparse(TEST_DSN)
    try:
        connection = _connect()
    except Exception as exc:  # noqa: BLE001 - any failure to reach the server skips
        pytest.skip(f"no PostgreSQL server reachable at {parsed.hostname}:{parsed.port}: {exc}")

    ensure_schema(connection)
    # Wipe leftovers of earlier runs of this file first: delete_expired is
    # global by design, so the deletion case must start from a known table.
    # The contract replay uses the cases' own fixed call-ids, so it pre-cleans
    # those too.
    connection.cursor().execute(
        "DELETE FROM as_trace.trace_call WHERE call_id LIKE %s OR call_id LIKE %s",
        ("trace-it-%", "contract-trace-%"),
    )
    connection.commit()
    prefix = f"trace-it-{uuid.uuid4().hex[:8]}"
    harness = PgHarness(connection=connection, store=PostgresTraceStore(connection), prefix=prefix)
    try:
        yield harness
    finally:
        harness.sql(
            "DELETE FROM as_trace.trace_call WHERE call_id LIKE %s OR call_id LIKE %s",
            (f"{prefix}%", "contract-trace-%"),
        )
        connection.commit()
        connection.close()


def _connect() -> Any:
    """Open the test connection from the module-level DSN.

    Returns:
        An open psycopg connection.
    """
    import psycopg

    return psycopg.connect(TEST_DSN, connect_timeout=_CONNECT_TIMEOUT_SECONDS)


def test_ensure_schema_is_idempotent(pg: PgHarness) -> None:
    """Creating the schema twice is a no-op, so a restart does not fail."""
    ensure_schema(pg.connection)
    ensure_schema(pg.connection)

    rows = pg.sql("SELECT COUNT(*) FROM as_trace.trace_call")
    assert rows[0][0] >= 0


def test_record_and_fetch_round_trip_is_ordered_by_at_then_seq(pg: PgHarness) -> None:
    """A fetch returns the call's messages ordered by (at, seq), not write order."""
    call_id = f"{pg.prefix}@roundtrip"
    first = CallTraceRecord(
        call_id=call_id, direction="in", method="INVITE", at=_T0, payload="INVITE"
    )
    second = CallTraceRecord(
        call_id=call_id, direction="out", method="INVITE", at=_T0 + 2.0, payload="OUT-INVITE"
    )
    third = CallTraceRecord(
        call_id=call_id, direction="out", method="INVITE", at=_T0 + 1.0, payload="OUT-EARLIER"
    )

    pg.store.record_message(first, use_case="translation")
    pg.store.record_message(second)
    pg.store.record_message(third)  # written last, but ``at`` orders it second

    trace = pg.store.fetch_call_trace(call_id)
    assert trace is not None
    assert [message.payload for message in trace] == ["INVITE", "OUT-EARLIER", "OUT-INVITE"]
    assert all(message.call_id == call_id for message in trace)


def test_seq_increments_per_call_and_starts_fresh_for_the_next(pg: PgHarness) -> None:
    """seq is per call: 1, 2, ... within one call; another call starts at 1."""
    first_call = f"{pg.prefix}@seq-a"
    second_call = f"{pg.prefix}@seq-b"

    pg.store.record_message(
        CallTraceRecord(call_id=first_call, direction="in", method="INVITE", at=_T0, payload="a1")
    )
    pg.store.record_message(
        CallTraceRecord(
            call_id=first_call, direction="out", method="INVITE", at=_T0 + 1, payload="a2"
        )
    )
    pg.store.record_message(
        CallTraceRecord(
            call_id=second_call, direction="in", method="INVITE", at=_T0 + 2, payload="b1"
        )
    )

    seqs = pg.sql(
        "SELECT call_id, seq FROM as_trace.trace_message WHERE call_id IN (%s, %s) "
        "ORDER BY call_id, seq",
        (first_call, second_call),
    )
    assert seqs == [(first_call, 1), (first_call, 2), (second_call, 1)]


def test_record_call_end_sets_the_end_once(pg: PgHarness) -> None:
    """The first end mark wins; a second, later one must not overwrite it."""
    call_id = f"{pg.prefix}@end-once"
    pg.store.record_message(
        CallTraceRecord(call_id=call_id, direction="in", method="INVITE", at=_T0, payload="INVITE")
    )

    pg.store.record_call_end(call_id, _T0 + 100.0)
    pg.store.record_call_end(call_id, _T0 + 999.0)

    assert pg.call_end_at(call_id) == _T0 + 100.0


def test_late_message_after_call_end_is_still_fetched(pg: PgHarness) -> None:
    """A back-filled message stays in the trace: retention counts from call end."""
    call_id = f"{pg.prefix}@late-write"
    pg.store.record_message(
        CallTraceRecord(call_id=call_id, direction="in", method="INVITE", at=_T0, payload="INVITE")
    )
    pg.store.record_call_end(call_id, _T0 + 1.0)
    pg.store.record_message(
        CallTraceRecord(
            call_id=call_id, direction="in", method="BYE", at=_T0 + 500.0, payload="LATE-BYE"
        )
    )

    trace = pg.store.fetch_call_trace(call_id)
    assert trace is not None
    assert [message.payload for message in trace] == ["INVITE", "LATE-BYE"]


def test_fetch_on_unknown_call_is_none(pg: PgHarness) -> None:
    """No trace_call row answers None, which the query API maps to 404."""
    assert pg.store.fetch_call_trace(f"{pg.prefix}@missing") is None


def test_delete_expired_removes_only_expired_calls_on_both_bases(pg: PgHarness) -> None:
    """Ended, abandoned, and fresh calls are treated exactly per the purge math."""
    ended_call = f"{pg.prefix}@expired-ended"
    abandoned_call = f"{pg.prefix}@expired-abandoned"
    fresh_call = f"{pg.prefix}@fresh"

    # Ended call: purge basis is call_end_at; 10 days retention, so it expires
    # exactly at _T0 + 10 days (equality is expired).
    pg.store.record_message(
        CallTraceRecord(
            call_id=ended_call, direction="in", method="INVITE", at=_T0, payload="ENDED"
        )
    )
    pg.store.record_call_end(ended_call, _T0)

    # Never-ended call: abandoned one day after its last activity, so it also
    # expires at _T0 + 1 day + 10 days.
    pg.store.record_message(
        CallTraceRecord(
            call_id=abandoned_call, direction="in", method="INVITE", at=_T0, payload="ABANDONED"
        )
    )

    # Fresh call: ended well inside the retention window.
    pg.store.record_message(
        CallTraceRecord(
            call_id=fresh_call, direction="in", method="INVITE", at=_T0, payload="FRESH"
        )
    )
    pg.store.record_call_end(fresh_call, _T0 + 5 * _DAY)

    now = _T0 + 11 * _DAY
    deleted = pg.store.delete_expired(now, _CLEANUP_CONFIG)

    assert deleted == 2, "the ended and the abandoned call expire; the fresh one stays"
    rows = pg.sql(
        "SELECT call_id FROM as_trace.trace_call WHERE call_id = %s",
        (fresh_call,),
    )
    assert len(rows) == 1, "the fresh call must survive"
    # Cascade check: no message rows survive for the deleted calls.
    orphans = pg.sql(
        "SELECT COUNT(*) FROM as_trace.trace_message m "
        "LEFT JOIN as_trace.trace_call c ON c.call_id = m.call_id "
        "WHERE c.call_id IS NULL"
    )
    assert orphans[0][0] == 0


def test_contract_cases_replay_against_the_real_store(pg: PgHarness) -> None:
    """Every postgres-store contract case replays against real PostgreSQL."""
    import json
    from pathlib import Path

    cases_path = (
        Path(__file__).resolve().parents[3] / "testbed" / "contracts" / "call-trace" / "cases.json"
    )
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    replayed = 0

    for case in cases:
        if "postgres-store" not in case["applies_to"]:
            continue
        replayed += 1
        call_rows = case["store"]["trace_call"]
        message_rows = case["store"]["trace_message"]
        for row in call_rows:
            pg.sql(
                "INSERT INTO as_trace.trace_call "
                "(call_id, first_seen_at, last_activity_at, call_end_at, use_case) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (call_id) DO NOTHING",
                (
                    row["call_id"],
                    row["first_seen_at"],
                    row["last_activity_at"],
                    row["call_end_at"],
                    row["use_case"],
                ),
            )
        for row in message_rows:
            pg.sql(
                "INSERT INTO as_trace.trace_message "
                "(call_id, seq, direction, method, at, payload) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT DO NOTHING",
                (
                    row["call_id"],
                    row["seq"],
                    row["direction"],
                    row["method"],
                    row["at"],
                    row["payload"],
                ),
            )
        pg.connection.commit()

        trace = pg.store.fetch_call_trace(str(case["query"]["call_id"]))
        expected = case["expected"]
        if "body" not in expected:
            assert trace is None, f"case {case['case_id']} must answer 404"
            continue
        assert trace is not None
        assert [row.call_id for row in trace] == [
            m["call_id"] for m in expected["body"]["messages"]
        ]
        assert [row.direction for row in trace] == [
            m["direction"] for m in expected["body"]["messages"]
        ]
        assert [row.method for row in trace] == [m["method"] for m in expected["body"]["messages"]]
        assert [row.at for row in trace] == [m["at"] for m in expected["body"]["messages"]]
        assert [row.payload for row in trace] == [
            m["payload"] for m in expected["body"]["messages"]
        ]

    assert replayed > 0, "the contract must keep at least one postgres-store case"
