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

"""Call-trace kernel module: capture records, retention math, sinks, store.

See lld.md §6.1 and ADR-0028. The kernel never imports consumers; the
config-service imports the store and the schema DDL from here as a declared
internal dependency (AGENT.md §4), which is why they live in this package
rather than in the service.
"""

from as_platform.trace.env import TraceEnv, load_trace_config
from as_platform.trace.record import CallTraceRecord
from as_platform.trace.retention import RetentionConfig, is_expired, purge_at
from as_platform.trace.schema import SCHEMA_NAME, ensure_schema
from as_platform.trace.sink import (
    BufferedTraceSink,
    NullTraceSink,
    RetentionCleanup,
    TraceCallEnd,
    TraceSink,
    TraceStore,
    TraceWriter,
)
from as_platform.trace.store import PostgresTraceStore, TraceMessageRow

__all__ = [
    "BufferedTraceSink",
    "CallTraceRecord",
    "NullTraceSink",
    "PostgresTraceStore",
    "RetentionCleanup",
    "RetentionConfig",
    "SCHEMA_NAME",
    "TraceCallEnd",
    "TraceEnv",
    "TraceMessageRow",
    "TraceSink",
    "TraceStore",
    "TraceWriter",
    "ensure_schema",
    "is_expired",
    "load_trace_config",
    "purge_at",
]
