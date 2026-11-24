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

"""The PostgreSQL call-trace store (lld.md §6.1; ADR-0028).

One transaction per emitted message: upsert the call row, bump
``last_activity_at``, and insert the message row with the next per-call
``seq`` — the number is derived from the rows already there, in the same
statement that writes the new one, so a concurrent writer cannot duplicate it
(the ``UNIQUE (call_id, seq)`` constraint is the backstop). The call end is
written once — first writer wins — and never overwritten, so a late duplicate
termination notice cannot move the retention basis.

Unavailability is handled at the boundary, not here: ``from_dsn`` connects
lazily on first use, a failed connect logs and re-raises, and the trace writer
treats any store exception as drop-one-record-and-continue. Traces are
best-effort; an unreachable database must never take the call path down.

Every timestamp is a parameter — this module reads no clock (AGENT.md §5).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg import sql

from as_platform.trace.record import CallTraceRecord
from as_platform.trace.retention import RetentionConfig, retention_seconds
from as_platform.trace.schema import TRACE_CALL_TABLE, TRACE_MESSAGE_TABLE

_LOGGER = logging.getLogger(__name__)

_CONNECT_TIMEOUT_SECONDS = 3

_UPSERT_CALL = sql.SQL(
    "INSERT INTO {} (call_id, first_seen_at, last_activity_at, use_case) "
    "VALUES (%s, %s, %s, %s) ON CONFLICT (call_id) DO NOTHING"
).format(TRACE_CALL_TABLE)

# The upsert alone does not refresh an existing row's activity, so the bump
# follows it; GREATEST keeps a late-arriving record from moving the stamp back.
_BUMP_LAST_ACTIVITY = sql.SQL(
    "UPDATE {} SET last_activity_at = GREATEST(last_activity_at, %s) WHERE call_id = %s"
).format(TRACE_CALL_TABLE)

# The seq is derived in the same statement that inserts, from the rows already
# committed for this call. See lld.md §6.1.
_INSERT_MESSAGE = sql.SQL(
    "INSERT INTO {} (call_id, seq, direction, method, at, payload) "
    "SELECT %s, COALESCE(MAX(seq), 0) + 1, %s, %s, %s, %s FROM {} WHERE call_id = %s"
).format(TRACE_MESSAGE_TABLE, TRACE_MESSAGE_TABLE)

# First writer wins: the WHERE clause excludes a row that already has an end,
# so a second termination notice cannot move the retention basis. See ADR-0028.
_CALL_END = sql.SQL(
    "UPDATE {} SET call_end_at = %s, last_activity_at = GREATEST(last_activity_at, %s) "
    "WHERE call_id = %s AND call_end_at IS NULL"
).format(TRACE_CALL_TABLE)

_SELECT_CALL_EXISTS = sql.SQL("SELECT call_id FROM {} WHERE call_id = %s").format(TRACE_CALL_TABLE)

# The query contract's order: by (at, seq). See testbed/contracts/call-trace.
# MED-2 (2026-11-01 review): a hard fetch cap bounds the response body, the
# memory, and the DB load on a high-volume call_id even for an authenticated
# READER_CONFIG caller. The cap is a constant, not a caller parameter, so the
# query-contract shape is unchanged (cases stay well under it). The response
# truncation declaration is deferred behind an ADR + contract-sync (contract
# README: adding/ changing a case is an interface change).
_MAX_FETCH_MESSAGES = 1000

_SELECT_MESSAGES = sql.SQL(
    "SELECT call_id, direction, method, at, payload FROM {} "
    "WHERE call_id = %s ORDER BY at ASC, seq ASC LIMIT %s"
).format(TRACE_MESSAGE_TABLE)

# The one purge expression (REQ-NF-17 criterion 3; ADR-0028 decision 3). The
# comparison matches ``is_expired`` in retention.py exactly: equality is
# expired. Messages cascade via the foreign key. See lld.md §6.1.
_DELETE_EXPIRED = sql.SQL(
    "DELETE FROM {} WHERE COALESCE(call_end_at, last_activity_at + %s) + %s <= %s"
).format(TRACE_CALL_TABLE)


@dataclass(frozen=True)
class TraceMessageRow:
    """One message of a fetched trace, with exactly the query-contract fields.

    Attributes:
        call_id: The SIP Call-ID of the leg the message belongs to.
        direction: ``in`` for a received message, ``out`` for a sent one.
        method: The SIP method of the message.
        at: When the message was observed.
        payload: The raw message text stored at capture time.
    """

    call_id: str
    direction: str
    method: str
    at: float
    payload: str


class PostgresTraceStore:
    """The call-trace store on the in-cluster PostgreSQL. See ADR-0028.

    Built either with an injected connection (tests, or a caller that owns the
    connection lifecycle) or through :meth:`from_dsn`, which connects lazily on
    first use: a database that is down at startup only degrades the trace —
    the store logs, re-raises, and retries on every later call.
    """

    def __init__(
        self,
        connection: psycopg.Connection[Any] | None = None,
        *,
        dsn: str | None = None,
    ) -> None:
        """Wrap a connection, or remember a DSN for lazy connect.

        Args:
            connection: An open psycopg connection the caller owns.
            dsn: A connection string for lazy connect; used by :meth:`from_dsn`.

        Raises:
            ValueError: If neither a connection nor a DSN is given.
        """
        if connection is None and dsn is None:
            raise ValueError("PostgresTraceStore needs a connection or a dsn")
        self._connection = connection
        self._dsn = dsn

    @classmethod
    def from_dsn(cls, dsn: str) -> PostgresTraceStore:
        """Build a store that connects to ``dsn`` on first use.

        The lazy connect is the degraded-mode contract: a database that is
        unreachable at process start does not fail the AS, because nothing
        touches the server until the first trace record is written — and that
        write is best-effort by design.

        Args:
            dsn: The PostgreSQL connection string.

        Returns:
            A store that connects on first use and retries after failures.
        """
        return cls(dsn=dsn)

    def record_message(self, record: CallTraceRecord, *, use_case: str = "") -> None:
        """Write one message and its call row in a single transaction.

        The call row is upserted (``ON CONFLICT DO NOTHING``), its
        ``last_activity_at`` is bumped forward, and the message gets the next
        per-call ``seq`` — all in one transaction, so a message never appears
        without its call row.

        Args:
            record: The captured message.
            use_case: The use case recorded when the call row is first created.

        Raises:
            psycopg.Error: On a failed write; the caller decides the drop
                policy (the trace writer drops and continues).
        """
        connection = self._live_connection()
        try:
            connection.execute(_UPSERT_CALL, (record.call_id, record.at, record.at, use_case))
            connection.execute(_BUMP_LAST_ACTIVITY, (record.at, record.call_id))
            connection.execute(
                _INSERT_MESSAGE,
                (
                    record.call_id,
                    record.direction,
                    record.method,
                    record.at,
                    record.payload,
                    record.call_id,
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    def record_call_end(self, call_id: str, at: float) -> None:
        """Mark a call ended, once; the first writer wins.

        A call with no row yet is a no-op: an end mark without any captured
        message is not a trace worth a row.

        Args:
            call_id: The SIP Call-ID of the terminated leg.
            at: When termination was observed, injected by the caller.

        Raises:
            psycopg.Error: On a failed write.
        """
        connection = self._live_connection()
        try:
            connection.execute(_CALL_END, (at, at, call_id))
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    def fetch_call_trace(self, call_id: str) -> list[TraceMessageRow] | None:
        """Read one call's trace, ordered by ``(at, seq)``.

        Args:
            call_id: The SIP Call-ID to read.

        Returns:
            The messages in contract order, or ``None`` when no ``trace_call``
            row exists (which the query API answers with ``404``).
        """
        connection = self._live_connection()
        try:
            cursor = connection.execute(_SELECT_CALL_EXISTS, (call_id,))
            if cursor.fetchone() is None:
                connection.commit()
                return None
            cursor = connection.execute(_SELECT_MESSAGES, (call_id, _MAX_FETCH_MESSAGES))
            rows = cursor.fetchall()
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        return [
            TraceMessageRow(
                call_id=str(row[0]),
                direction=str(row[1]),
                method=str(row[2]),
                at=float(row[3]),
                payload=str(row[4]),
            )
            for row in rows
        ]

    def delete_expired(self, now: float, config: RetentionConfig) -> int:
        """Delete traces whose purge deadline has passed; messages cascade.

        The comparison matches :func:`as_platform.trace.retention.is_expired`
        exactly: a trace is deletable at its ``purge_at`` instant, so equality
        is expired. Ends calls count from ``call_end_at``; never-ended calls
        from ``last_activity_at + abandoned_after_seconds``.

        Args:
            now: The current time, injected by the caller.
            config: The retention configuration in force.

        Returns:
            How many call rows were deleted (message rows are not counted).
        """
        connection = self._live_connection()
        try:
            cursor = connection.execute(
                _DELETE_EXPIRED,
                (config.abandoned_after_seconds, retention_seconds(config), now),
            )
            deleted = int(cursor.rowcount)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        return deleted

    def close(self) -> None:
        """Close the underlying connection, if one is open."""
        connection = self._connection
        if connection is not None and not connection.closed:
            connection.close()
        self._connection = None

    def _live_connection(self) -> psycopg.Connection[Any]:
        """Return the open connection, connecting lazily in DSN mode.

        In DSN mode a failed connect is logged and re-raised: the caller (the
        trace writer) drops the record and continues, and the next call retries
        the connect.

        Returns:
            An open connection.

        Raises:
            psycopg.Error: When the database cannot be reached.
        """
        existing = self._connection
        if existing is not None and not existing.closed:
            return existing
        if self._dsn is not None:
            connection = self._connect()
            self._connection = connection
            return connection
        assert existing is not None, "the constructor guarantees a connection or a dsn"
        return existing

    def _connect(self) -> psycopg.Connection[Any]:
        """Open the DSN connection, logging before the failure propagates.

        Returns:
            A freshly opened connection.

        Raises:
            Exception: Whatever the driver raised; logged first so the
                degraded state is visible in the process logs.
        """
        assert self._dsn is not None
        try:
            return psycopg.connect(self._dsn, connect_timeout=_CONNECT_TIMEOUT_SECONDS)
        except Exception as exc:
            _LOGGER.warning("call trace store unreachable; degraded, retrying on next use: %s", exc)
            raise
