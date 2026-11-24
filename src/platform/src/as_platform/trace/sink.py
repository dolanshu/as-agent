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

"""Call-trace sinks: the never-block, never-raise boundary and its workers.

The call path only ever touches a :class:`TraceSink`, and only from inside a
SIP callback — so a sink call enqueues (``put_nowait``) and returns. A full
buffer drops the record and counts the drop; losing a trace record is
acceptable, applying back pressure to call setup is not (AGENT.md §5; the
telemetry precedent is ADR-0005). The PostgreSQL writes run on their own
threads: :class:`TraceWriter` drains the buffer into the store, and
:class:`RetentionCleanup` deletes expired traces on the retention schedule
(lld.md §6.1, ADR-0028).

Both workers are best-effort by contract: a store failure logs and drops the
offending record (or skips the cleanup run) and the loop continues, so an
unreachable database degrades the trace, never the call path.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import psycopg

from as_platform.telemetry.metrics import CallMetrics
from as_platform.trace.record import CallTraceRecord
from as_platform.trace.retention import RetentionConfig, retention_seconds

_LOGGER = logging.getLogger(__name__)

_DEFAULT_MAXSIZE = 4096
_DEFAULT_POLL_INTERVAL_SECONDS = 0.05


@dataclass(frozen=True)
class TraceCallEnd:
    """The call-end mark of one leg: the first writer of ``call_end_at`` wins.

    Attributes:
        call_id: The SIP Call-ID of the terminated leg.
        at: When termination was observed, injected by the caller.
    """

    call_id: str
    at: float


# See ADR-0028.
class TraceSink(Protocol):
    """The call path's only dependency for emitting call-trace records.

    Implementations never block and never raise: the SIP callback that calls
    into a sink must return immediately no matter what the backend is doing.
    """

    def record_message(self, record: CallTraceRecord) -> None:
        """Hand one message record to the sink without blocking the call path.

        Args:
            record: The captured message.
        """
        ...

    def record_call_end(self, call_id: str, at: float) -> None:
        """Mark one leg's call end without blocking the call path.

        Args:
            call_id: The SIP Call-ID of the terminated leg.
            at: When termination was observed, injected by the caller.
        """
        ...


class NullTraceSink:
    """The disabled feature's sink: both methods do nothing and cannot fail.

    Off means no PostgreSQL connection is attempted anywhere (ADR-0020
    fail-closed; lld.md §6.1 toggle section).
    """

    def record_message(self, record: CallTraceRecord) -> None:
        """Discard a record.

        Args:
            record: The captured message.
        """
        del record  # intentionally unused

    def record_call_end(self, call_id: str, at: float) -> None:
        """Discard a call-end mark.

        Args:
            call_id: The SIP Call-ID of the terminated leg.
            at: When termination was observed.
        """
        del call_id, at  # intentionally unused


class TraceStore(Protocol):
    """What the trace workers need from a store, and no more.

    :class:`~as_platform.trace.store.PostgresTraceStore` satisfies this
    structurally; tests inject fakes, which is why the workers never import
    the PostgreSQL implementation.
    """

    def record_message(self, record: CallTraceRecord) -> None:
        """Persist one message record.

        Args:
            record: The captured message.
        """
        ...

    def record_call_end(self, call_id: str, at: float) -> None:
        """Persist one call-end mark.

        Args:
            call_id: The SIP Call-ID of the terminated leg.
            at: When termination was observed.
        """
        ...

    def delete_expired(self, now: float, config: RetentionConfig) -> int:
        """Delete expired traces and return how many call rows were removed.

        Args:
            now: The current time, injected by the caller.
            config: The retention configuration in force.
        """
        ...


class BufferedTraceSink:
    """The only sink the call path may touch: enqueue, then return.

    Attributes:
        queue: The bounded work queue the :class:`TraceWriter` drains.
    """

    def __init__(self, maxsize: int = _DEFAULT_MAXSIZE, metrics: CallMetrics | None = None) -> None:
        """Create a bounded sink.

        Args:
            maxsize: How many work items the queue holds before dropping.
            metrics: Optional facade whose ``as_trace_buffer_dropped_total``
                counter records every drop.

        Raises:
            ValueError: If ``maxsize`` is not positive.
        """
        if maxsize < 1:
            raise ValueError(f"maxsize must be positive, got {maxsize}")
        self.queue: queue.Queue[CallTraceRecord | TraceCallEnd] = queue.Queue(maxsize=maxsize)
        self._metrics = metrics

    def record_message(self, record: CallTraceRecord) -> None:
        """Enqueue one message record without ever blocking or raising.

        Args:
            record: The captured message.
        """
        self._enqueue(record)

    def record_call_end(self, call_id: str, at: float) -> None:
        """Enqueue one call-end mark without ever blocking or raising.

        Args:
            call_id: The SIP Call-ID of the terminated leg.
            at: When termination was observed, injected by the caller.
        """
        self._enqueue(TraceCallEnd(call_id=call_id, at=at))

    def _enqueue(self, item: CallTraceRecord | TraceCallEnd) -> None:
        """Put one item on the queue; drop and count on overflow.

        Args:
            item: The work item to enqueue.
        """
        try:
            self.queue.put_nowait(item)
        except queue.Full:
            # Dropping is the designed behaviour: trace loss is acceptable,
            # back pressure on the call path is not. See ADR-0028, ADR-0005.
            if self._metrics is not None:
                self._metrics.record_trace_buffer_dropped()


class TraceWriter:
    """Background thread that drains a :class:`BufferedTraceSink` into a store.

    One work item at a time, so a slow backend cannot reorder a trace. A store
    exception logs a warning and drops that record — traces are best-effort —
    and the loop continues. On ``stop_event``, the remaining queue is drained
    and flushed best-effort before the thread exits.
    """

    def __init__(
        self,
        sink: BufferedTraceSink,
        store: TraceStore,
        stop_event: threading.Event,
        poll_interval: float = _DEFAULT_POLL_INTERVAL_SECONDS,
    ) -> None:
        """Create a writer; call :meth:`start` to spawn the thread.

        Args:
            sink: The bounded sink whose queue is drained.
            store: The trace store the items are written to.
            stop_event: Set to ask the thread to flush and exit.
            poll_interval: How long the thread waits on an empty queue before
                re-checking the stop event.
        """
        self._sink = sink
        self._store = store
        self._stop = stop_event
        self._poll_interval = poll_interval
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the writer thread; calling twice is a no-op."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._drain, name="as-trace-writer", daemon=True)
        self._thread.start()

    def join(self, timeout: float | None = None) -> None:
        """Wait for the writer thread to exit.

        Args:
            timeout: How long to wait, in seconds; ``None`` waits forever.
        """
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def is_alive(self) -> bool:
        """Whether the writer thread is running.

        Returns:
            ``False`` before :meth:`start` or after the thread finished.
        """
        return self._thread is not None and self._thread.is_alive()

    def _drain(self) -> None:
        """Consume the queue one item at a time until stopped, then flush."""
        while True:
            try:
                item = self._sink.queue.get(timeout=self._poll_interval)
            except queue.Empty:
                if self._stop.is_set():
                    return
                continue
            self._write(item)
            if self._stop.is_set():
                self._flush_remaining()
                return

    def _flush_remaining(self) -> None:
        """Drain whatever is left, best-effort, then return."""
        while True:
            try:
                item = self._sink.queue.get_nowait()
            except queue.Empty:
                return
            self._write(item)

    def _write(self, item: CallTraceRecord | TraceCallEnd) -> None:
        """Write one item; a store failure drops the record and keeps the loop.

        Args:
            item: The work item to persist.
        """
        try:
            if isinstance(item, TraceCallEnd):
                self._store.record_call_end(item.call_id, item.at)
            else:
                self._store.record_message(item)
        except psycopg.Error:  # noqa: BLE001 - a broken store must not stop the loop
            _LOGGER.warning(
                "call trace store write failed; dropping one trace record (best-effort)"
            )


class RetentionCleanup:
    """Background thread that deletes expired traces on the retention schedule.

    Each run executes the store's idempotent ``DELETE``, logs one structured
    line (cutoffs and rows deleted — the deletion audit trail, REQ-NF-17
    criterion 4), and counts the rows in ``as_trace_expired_deleted_total``.
    """

    def __init__(
        self,
        store: TraceStore,
        config: RetentionConfig,
        stop_event: threading.Event,
        metrics: CallMetrics | None = None,
        now: Callable[[], float] | None = None,
    ) -> None:
        """Create a cleanup loop; call :meth:`start` to spawn the thread.

        Args:
            store: The trace store whose expired rows are deleted.
            config: The retention configuration; also carries the interval.
            stop_event: Set to ask the thread to exit after the current wait.
            metrics: Optional facade for ``as_trace_expired_deleted_total``.
            now: Clock for purge evaluation; defaults to :func:`time.time` at
                the thread boundary (never inside the pure math).
        """
        self._store = store
        self._config = config
        self._stop = stop_event
        self._metrics = metrics
        self._now = now if now is not None else time.time
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the cleanup thread; calling twice is a no-op."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._loop, name="as-trace-retention-cleanup", daemon=True
        )
        self._thread.start()

    def join(self, timeout: float | None = None) -> None:
        """Wait for the cleanup thread to exit.

        Args:
            timeout: How long to wait, in seconds; ``None`` waits forever.
        """
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def is_alive(self) -> bool:
        """Whether the cleanup thread is running.

        Returns:
            ``False`` before :meth:`start` or after the thread finished.
        """
        return self._thread is not None and self._thread.is_alive()

    def _loop(self) -> None:
        """Run one pass at start, then once per cleanup interval until stopped.

        The first pass is immediate so a restart reaps the backlog right away
        and tests can observe a run in bounded time; every later pass follows
        the same wait-on-stop-event rhythm.
        """
        while True:
            self._run_once()
            if self._stop.wait(self._config.cleanup_interval_seconds):
                return

    def _run_once(self) -> None:
        """Run one deletion pass; a failure skips the run, the thread survives."""
        now = self._now()
        try:
            deleted = self._store.delete_expired(now, self._config)
        except Exception:  # noqa: BLE001 - an unreachable store must not kill the thread
            _LOGGER.warning("trace retention cleanup failed; retrying next interval")
            return
        # Two cutoffs because the counting basis differs: ended calls count
        # from call_end_at, abandoned calls from last_activity_at. See lld §6.1.
        retention = retention_seconds(self._config)
        cutoff_ended = now - retention
        cutoff_abandoned = now - retention - self._config.abandoned_after_seconds
        _LOGGER.info(
            "trace retention cleanup: cutoff_ended=%.3f cutoff_abandoned=%.3f rows_deleted=%d",
            cutoff_ended,
            cutoff_abandoned,
            deleted,
        )
        if deleted > 0 and self._metrics is not None:
            self._metrics.record_trace_expired_deleted(deleted)
