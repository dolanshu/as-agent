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

"""Unit tests for the call-trace sinks, writer, and cleanup loop (lld.md §6.1).

The invariants under test are the ones that protect the call path: a sink call
never blocks and never raises (AGENT.md §5), overflow drops with a counter
instead of applying back pressure (ADR-0028 / ADR-0005 pattern), and the
background threads make progress with fake stores — no sockets, no PostgreSQL.
"""

from __future__ import annotations

import threading
import time

import psycopg
import pytest

from as_platform.telemetry.metrics import CallMetrics, MetricsRegistry
from as_platform.trace.record import CallTraceRecord
from as_platform.trace.retention import RetentionConfig
from as_platform.trace.sink import (
    BufferedTraceSink,
    NullTraceSink,
    RetentionCleanup,
    TraceCallEnd,
    TraceWriter,
)

pytestmark = pytest.mark.unit

_JOIN_TIMEOUT_SECONDS = 5.0


def _record(call_id: str = "sink@test", at: float = 1_700_000_000.0) -> CallTraceRecord:
    return CallTraceRecord(
        call_id=call_id,
        direction="in",
        method="INVITE",
        at=at,
        payload="INVITE sip:+8613800138000@ims.example SIP/2.0\r\n\r\n",
    )


class FakeStore:
    """Records every write it is asked for; can be told to fail."""

    def __init__(self) -> None:
        self.messages: list[CallTraceRecord] = []
        self.call_ends: list[tuple[str, float]] = []
        self.deleted: list[tuple[float, RetentionConfig]] = []
        self.fail_writes = False

    def record_message(self, record: CallTraceRecord) -> None:
        if self.fail_writes:
            raise psycopg.OperationalError("store unreachable")
        self.messages.append(record)

    def record_call_end(self, call_id: str, at: float) -> None:
        if self.fail_writes:
            raise psycopg.OperationalError("store unreachable")
        self.call_ends.append((call_id, at))

    def delete_expired(self, now: float, config: RetentionConfig) -> int:
        self.deleted.append((now, config))
        return 3


def _counter_value(registry: MetricsRegistry, name: str) -> float:
    points = [point for point in registry.snapshot() if point.name == name]
    assert len(points) == 1, f"expected one series for {name}, got {points}"
    return points[0].value


class TestNullTraceSink:
    def test_noop_methods_neither_raise_nor_block(self) -> None:
        sink = NullTraceSink()

        sink.record_message(_record())
        sink.record_call_end("sink@test", 1_700_000_000.0)


class TestBufferedTraceSink:
    def test_accepts_message_and_call_end(self) -> None:
        sink = BufferedTraceSink(maxsize=4)

        sink.record_message(_record())
        sink.record_call_end("sink@test", 1_700_000_001.0)

        assert sink.queue.qsize() == 2
        assert isinstance(sink.queue.get_nowait(), CallTraceRecord)
        assert isinstance(sink.queue.get_nowait(), TraceCallEnd)

    def test_overflow_drops_and_counts_never_blocks(self) -> None:
        registry = MetricsRegistry()
        sink = BufferedTraceSink(maxsize=2, metrics=CallMetrics(registry))

        sink.record_message(_record(at=1.0))
        sink.record_message(_record(at=2.0))
        sink.record_message(_record(at=3.0))  # over the maxsize: dropped

        assert sink.queue.qsize() == 2
        assert _counter_value(registry, "as_trace_buffer_dropped_total") == 1.0

    def test_overflow_without_metrics_stays_silent(self) -> None:
        sink = BufferedTraceSink(maxsize=1)

        sink.record_message(_record(at=1.0))
        sink.record_message(_record(at=2.0))

        assert sink.queue.qsize() == 1

    def test_zero_maxsize_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="maxsize"):
            BufferedTraceSink(maxsize=0)


class TestTraceWriter:
    def test_drains_records_into_the_store(self) -> None:
        store = FakeStore()
        sink = BufferedTraceSink(maxsize=8)
        stop = threading.Event()
        writer = TraceWriter(sink=sink, store=store, stop_event=stop, poll_interval=0.01)
        sink.record_message(_record(at=1.0))
        sink.record_call_end("ended@test", 2.0)

        writer.start()
        deadline = time.monotonic() + _JOIN_TIMEOUT_SECONDS
        while len(store.messages) + len(store.call_ends) < 2 and time.monotonic() < deadline:
            time.sleep(0.005)
        stop.set()
        writer.join(timeout=_JOIN_TIMEOUT_SECONDS)

        assert not writer.is_alive()
        assert store.messages == [_record(at=1.0)]
        assert store.call_ends == [("ended@test", 2.0)]

    def test_store_exception_drops_the_record_and_keeps_the_loop_alive(self) -> None:
        store = FakeStore()
        sink = BufferedTraceSink(maxsize=8)
        stop = threading.Event()
        writer = TraceWriter(sink=sink, store=store, stop_event=stop, poll_interval=0.01)
        store.fail_writes = True
        sink.record_message(_record(at=1.0))
        sink.record_message(_record(at=2.0))

        writer.start()
        deadline = time.monotonic() + _JOIN_TIMEOUT_SECONDS
        while sink.queue.qsize() > 0 and time.monotonic() < deadline:
            time.sleep(0.005)
        store.fail_writes = False
        sink.record_message(_record(at=3.0))
        while len(store.messages) < 1 and time.monotonic() < deadline:
            time.sleep(0.005)
        stop.set()
        writer.join(timeout=_JOIN_TIMEOUT_SECONDS)

        assert not writer.is_alive()
        assert store.messages == [_record(at=3.0)], "the loop must recover after failures"

    def test_stop_event_flushes_remaining_records_then_exits(self) -> None:
        store = FakeStore()
        sink = BufferedTraceSink(maxsize=8)
        stop = threading.Event()
        writer = TraceWriter(sink=sink, store=store, stop_event=stop, poll_interval=0.01)

        writer.start()
        time.sleep(0.05)  # let the writer reach its poll wait
        sink.record_message(_record(at=1.0))
        sink.record_message(_record(at=2.0))
        stop.set()
        writer.join(timeout=_JOIN_TIMEOUT_SECONDS)

        assert not writer.is_alive()
        assert len(store.messages) == 2, "stop must drain-and-flush, not abandon the queue"


class TestRetentionCleanup:
    def test_calls_delete_expired_with_the_injected_clock_and_config(self) -> None:
        store = FakeStore()
        config = RetentionConfig(cleanup_interval_seconds=60)
        stop = threading.Event()
        cleanup = RetentionCleanup(
            store=store, config=config, stop_event=stop, now=lambda: 1_700_123_456.0
        )

        cleanup.start()
        deadline = time.monotonic() + _JOIN_TIMEOUT_SECONDS
        while not store.deleted and time.monotonic() < deadline:
            time.sleep(0.01)
        stop.set()
        cleanup.join(timeout=_JOIN_TIMEOUT_SECONDS)

        assert not cleanup.is_alive()
        assert store.deleted == [(1_700_123_456.0, config)]

    def test_counts_deleted_rows_in_the_metric(self) -> None:
        registry = MetricsRegistry()
        store = FakeStore()
        config = RetentionConfig(cleanup_interval_seconds=60)
        stop = threading.Event()
        cleanup = RetentionCleanup(
            store=store,
            config=config,
            stop_event=stop,
            metrics=CallMetrics(registry),
            now=lambda: 1.0,
        )

        cleanup.start()
        deadline = time.monotonic() + _JOIN_TIMEOUT_SECONDS
        while not store.deleted and time.monotonic() < deadline:
            time.sleep(0.01)
        stop.set()
        cleanup.join(timeout=_JOIN_TIMEOUT_SECONDS)

        assert _counter_value(registry, "as_trace_expired_deleted_total") == 3.0

    def test_store_failure_does_not_kill_the_cleanup_thread(self) -> None:
        class FailingStore(FakeStore):
            def delete_expired(self, now: float, config: RetentionConfig) -> int:
                raise RuntimeError("store unreachable")

        store = FailingStore()
        config = RetentionConfig(cleanup_interval_seconds=60)
        stop = threading.Event()
        cleanup = RetentionCleanup(store=store, config=config, stop_event=stop, now=lambda: 1.0)

        cleanup.start()
        time.sleep(0.1)  # one failed run, then wait for the next interval
        stop.set()
        cleanup.join(timeout=_JOIN_TIMEOUT_SECONDS)

        assert not cleanup.is_alive()
