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

"""Call-trace schema DDL: the single source of schema truth (lld.md §6.1).

Two tables in the dedicated non-public ``as_trace`` schema of the in-cluster
PostgreSQL (ADR-0026 substrate; ADR-0028 decision 1):

* ``trace_call`` — one row per Call-ID, with the retention timestamps.
* ``trace_message`` — one row per captured message; ``(call_id, seq)`` is
  unique and rows cascade when their call row is deleted.

The statements are composed with ``psycopg.sql`` — identifiers are never
f-string-interpolated. ``ensure_schema`` is idempotent; production provisioning
runs through ``as-config-migrate``, which imports the DDL from this module so
the AS and the migration cannot drift apart.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg import sql

SCHEMA_NAME = "as_trace"

# Qualified table names, shared with the store so both spell the schema the
# same way. See lld.md §6.1.
TRACE_CALL_TABLE = sql.SQL("{}.{}").format(
    sql.Identifier(SCHEMA_NAME), sql.Identifier("trace_call")
)
TRACE_MESSAGE_TABLE = sql.SQL("{}.{}").format(
    sql.Identifier(SCHEMA_NAME), sql.Identifier("trace_message")
)

_CREATE_SCHEMA = sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(SCHEMA_NAME))

# The call row carries the retention inputs: when the call was first seen, when
# it was last active, and — once — when it ended. ``use_case`` defaults to the
# empty string so a call captured outside a use case is still a valid row.
# See lld.md §6.1.
_CREATE_TRACE_CALL = sql.SQL(
    "CREATE TABLE IF NOT EXISTS {} ("
    "call_id text PRIMARY KEY, "
    "first_seen_at double precision NOT NULL, "
    "last_activity_at double precision NOT NULL, "
    "call_end_at double precision NULL, "
    "use_case text NOT NULL DEFAULT '')"
).format(TRACE_CALL_TABLE)

# Messages belong to exactly one call row and die with it (ON DELETE CASCADE,
# which is what makes the retention DELETE a single statement). ``seq`` is
# unique per call, assigned by the store inside the write transaction.
# See lld.md §6.1.
_CREATE_TRACE_MESSAGE = sql.SQL(
    "CREATE TABLE IF NOT EXISTS {} ("
    "id bigserial PRIMARY KEY, "
    "call_id text NOT NULL REFERENCES {} (call_id) ON DELETE CASCADE, "
    "seq integer NOT NULL, "
    "direction text NOT NULL, "
    "method text NOT NULL, "
    "at double precision NOT NULL, "
    "payload text NOT NULL, "
    "UNIQUE (call_id, seq))"
).format(TRACE_MESSAGE_TABLE, TRACE_CALL_TABLE)


def ensure_schema(conn: psycopg.Connection[Any]) -> None:
    """Create the schema and both tables if they do not exist. Idempotent.

    Commits before returning, so a restart can call it again and a caller that
    shares the connection starts from a clean transaction boundary.

    Args:
        conn: An open psycopg connection; the caller owns it.
    """
    conn.execute(_CREATE_SCHEMA)
    conn.execute(_CREATE_TRACE_CALL)
    conn.execute(_CREATE_TRACE_MESSAGE)
    conn.commit()
