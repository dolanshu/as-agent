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

"""E15: structured native event callback wiring (REQ-F-8; ADR-0031).

Unit-level: the listener's ``_on_event`` fan-out — each callback dict becomes a
REQ-NF-13-shaped JSON record on the native log path (closing E13 finding F-1,
the production caller ``emit_native_log_event`` lacked), and events carrying
raw wire text land in the call-trace sink with the direction the message
travelled (closing E13 finding F-3, the outbound capture gap; lld.md §6.2).
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from as_platform.decision import Decision, DecisionAction, RuleSet
from as_platform.sip.call_controller import LegId
from as_platform.sip.ingress import TransportIngressGate
from as_platform.sip.resip_runtime import (
    ResipRuntimeListener,
    controller_effects_for_inbound_invite,
    emit_native_log_event,
)
from as_platform.sip.transport import PeerPolicy, TlsConfig, TransportSeam
from as_platform.trace.record import CallTraceRecord

pytestmark = pytest.mark.unit

_HOST = "127.0.0.1"
_CLOCK = 1_700_000_100.0

_TLS = TlsConfig(
    certificate_path="",
    private_key_path="",
    require_client_certificate=False,
)

_NATIVE_LOGGER = "as_platform.sip.resip_runtime.native"


class RecordingSink:
    """Captures what the listener emits; performs no IO of its own."""

    def __init__(self) -> None:
        self.messages: list[CallTraceRecord] = []
        self.call_ends: list[tuple[str, float]] = []

    def record_message(self, record: CallTraceRecord) -> None:
        self.messages.append(record)

    def record_call_end(self, call_id: str, at: float) -> None:
        self.call_ends.append((call_id, at))


class ExplodingSink(RecordingSink):
    """A broken sink: every call raises; the callback must survive it anyway."""

    def record_message(self, record: CallTraceRecord) -> None:
        raise RuntimeError("sink broken")

    def record_call_end(self, call_id: str, at: float) -> None:
        raise RuntimeError("sink broken")


def _listener(sink: RecordingSink | None = None, **kwargs: Any) -> ResipRuntimeListener:
    gate = TransportIngressGate(
        TransportSeam(
            tls=_TLS,
            peer_policy=PeerPolicy(
                allowed_addresses=frozenset({_HOST}),
                allowed_certificate_ids=frozenset(),
            ),
            config_version=1,
        )
    )
    return ResipRuntimeListener(
        gate,
        RuleSet(rules=()),
        received_at=lambda: _CLOCK,
        trace_sink=sink,
        **kwargs,
    )


def _outbound_invite_event() -> dict[str, Any]:
    return {
        "event": "RESIP_RUNTIME_UAC_INVITE_SENT",
        "direction": "out",
        "method": "INVITE",
        "status": None,
        "call_id": "out-leg@127.0.0.1",
        "inbound_call_id": "in-leg@127.0.0.1",
        "outbound_call_id": "out-leg@127.0.0.1",
        "raw": "INVITE sip:peer@127.0.0.1:5070 SIP/2.0\r\nCall-ID: out-leg@127.0.0.1\r\n\r\n",
    }


def test_event_dict_becomes_nf13_json_record(caplog: pytest.LogCaptureFixture) -> None:
    """F-1: the event callback emits the REQ-NF-13 record shape (production path)."""
    listener = _listener()
    with caplog.at_level(logging.INFO, logger=_NATIVE_LOGGER):
        listener._on_event(_outbound_invite_event())

    assert len(caplog.records) == 1
    record = json.loads(caplog.records[0].getMessage())
    assert set(record) == {
        "timestamp",
        "level",
        "trace_id",
        "call_id",
        "direction",
        "method",
        "native_event",
        "native_fields",
    }
    assert record["timestamp"] == _CLOCK
    assert record["level"] == "info"
    assert record["trace_id"] == "out-leg@127.0.0.1"
    assert record["call_id"] == "out-leg@127.0.0.1"
    assert record["direction"] == "out"
    assert record["method"] == "INVITE"
    assert record["native_event"] == "RESIP_RUNTIME_UAC_INVITE_SENT"
    assert record["native_fields"] == {
        "inbound_call_id": "in-leg@127.0.0.1",
        "outbound_call_id": "out-leg@127.0.0.1",
    }


def test_event_callback_shares_native_log_path_with_line_pump(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """F-1: both the retained line pump and the callback land on one emitter."""
    with caplog.at_level(logging.INFO, logger=_NATIVE_LOGGER):
        emitted = emit_native_log_event(
            "RESIP_RUNTIME_LISTENING address=127.0.0.1 advertised=127.0.0.1 udp_port=5060",
            timestamp=_CLOCK,
        )
        listener = _listener()
        listener._on_event(_outbound_invite_event())

    assert emitted is not None
    assert len(caplog.records) == 2
    shapes = [set(json.loads(record.getMessage())) for record in caplog.records]
    assert shapes[0] == shapes[1]


def test_outbound_raw_text_lands_in_trace_sink() -> None:
    """F-3: direction="out" events with raw text reach the trace sink keyed per leg."""
    sink = RecordingSink()
    listener = _listener(sink)
    listener._on_event(_outbound_invite_event())

    assert len(sink.messages) == 1
    record = sink.messages[0]
    assert record.call_id == "out-leg@127.0.0.1"
    assert record.direction == "out"
    assert record.method == "INVITE"
    assert record.at == _CLOCK
    assert record.payload.startswith("INVITE sip:peer@127.0.0.1:5070 SIP/2.0")


def test_inbound_event_with_raw_text_is_captured_inbound() -> None:
    sink = RecordingSink()
    listener = _listener(sink)
    listener._on_event(
        {
            "event": "RESIP_RUNTIME_CANCEL_RECEIVED",
            "direction": "in",
            "method": "CANCEL",
            "status": None,
            "call_id": "in-leg@127.0.0.1",
            "inbound_call_id": "in-leg@127.0.0.1",
            "outbound_call_id": "out-leg@127.0.0.1",
            "raw": "CANCEL sip:+15558675309@127.0.0.1 SIP/2.0\r\n\r\n",
        }
    )

    assert len(sink.messages) == 1
    record = sink.messages[0]
    assert record.direction == "in"
    assert record.method == "CANCEL"
    assert record.call_id == "in-leg@127.0.0.1"


def test_event_without_raw_text_skips_trace_but_still_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """raw is best-effort (ADR-0031): absent raw keeps the NF-13 record only."""
    sink = RecordingSink()
    listener = _listener(sink)
    with caplog.at_level(logging.INFO, logger=_NATIVE_LOGGER):
        listener._on_event(
            {
                "event": "RESIP_RUNTIME_UAS_FAILURE_MAPPED",
                "direction": "out",
                "method": "INVITE",
                "status": 502,
                "call_id": "in-leg@127.0.0.1",
                "inbound_call_id": "in-leg@127.0.0.1",
                "outbound_call_id": "out-leg@127.0.0.1",
            }
        )

    assert sink.messages == []
    assert len(caplog.records) == 1
    record = json.loads(caplog.records[0].getMessage())
    assert record["native_fields"]["status"] == "502"


def test_broken_sink_never_raises_into_the_callback() -> None:
    listener = _listener(ExplodingSink())
    listener._on_event(_outbound_invite_event())  # must not raise


def test_malformed_event_dict_never_raises() -> None:
    """Defensive fan-out: a shape-drifted dict must not raise into the caller."""
    sink = RecordingSink()
    listener = _listener(sink)
    listener._on_event({})  # missing every field
    listener._on_event({"event": "X", "raw": 123})  # wrong raw type

    # The records still emit (empty fields); non-str raw never reaches the sink.
    assert sink.messages == []


# ---------------------------------------------------------------------------
# The leg-terminated fact event (D8; closes E13 review F-2, E19 batch ①)
# ---------------------------------------------------------------------------


def _register_forward_call(listener: ResipRuntimeListener) -> None:
    """Register a two-leg correlation the way the INVITE decision path does."""
    decision = Decision(
        action=DecisionAction.FORWARD,
        target="sip:peer@127.0.0.1:5070",
        reason_code="MATCH_FORWARD",
        matched_rule_id="e19-unit",
    )
    effects = controller_effects_for_inbound_invite(
        listener.call_controller, "in-leg@127.0.0.1", decision
    )
    assert len(effects) == 1
    listener.call_controller.on_outbound_response(
        LegId(call_id="out-leg@127.0.0.1"),
        status_code=200,
        is_final=True,
        inbound=LegId(call_id="in-leg@127.0.0.1"),
    )


def _leg_terminated_event(call_id: str, *, direction: str = "in") -> dict[str, Any]:
    """One leg-terminated fact event shaped like the native bridge emits it."""
    return {
        "event": "RESIP_RUNTIME_LEG_TERMINATED",
        "direction": direction,
        "method": "INVITE",
        "status": None,
        "call_id": call_id,
        "inbound_call_id": "in-leg@127.0.0.1",
        "outbound_call_id": "out-leg@127.0.0.1",
        "reason": "remote_bye",
    }


def test_leg_terminated_event_wires_call_end_mark_and_controller(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """D8/F-2: the leg-terminated event drives the trace call-end mark and the
    controller correlation drop — the production caller notify_leg_terminated
    had lacked (lld §6.2; the F-2 disposition this wiring closes)."""
    sink = RecordingSink()
    listener = _listener(sink)
    _register_forward_call(listener)
    assert listener.call_controller.active_call_count() == 1

    with caplog.at_level(logging.INFO, logger=_NATIVE_LOGGER):
        listener._on_event(_leg_terminated_event("in-leg@127.0.0.1"))

    # The call-end mark reaches the sink keyed to the terminated leg's Call-ID.
    assert sink.call_ends == [("in-leg@127.0.0.1", _CLOCK)]
    # The controller correlation is dropped (active_call_count 1 -> 0).
    assert listener.call_controller.active_call_count() == 0
    # The NF-13 record carries the reason token the bridge mapped from DUM.
    record = json.loads(caplog.records[0].getMessage())
    assert record["native_event"] == "RESIP_RUNTIME_LEG_TERMINATED"
    assert record["call_id"] == "in-leg@127.0.0.1"
    assert record["direction"] == "in"
    assert record["native_fields"]["reason"] == "remote_bye"


def test_both_legs_terminating_in_sequence_each_mark_their_own_call_end() -> None:
    """A two-leg call ends one leg at a time: each leg's event marks its own
    call end; the second event finds no controller correlation left to drop."""
    sink = RecordingSink()
    listener = _listener(sink)
    _register_forward_call(listener)

    listener._on_event(_leg_terminated_event("in-leg@127.0.0.1"))
    listener._on_event(_leg_terminated_event("out-leg@127.0.0.1", direction="out"))

    assert [(call_id, at) for call_id, at in sink.call_ends] == [
        ("in-leg@127.0.0.1", _CLOCK),
        ("out-leg@127.0.0.1", _CLOCK),
    ]
    assert listener.call_controller.active_call_count() == 0


def test_duplicate_leg_terminated_event_cannot_double_count() -> None:
    """A repeated termination event is absorbed at this seam: the controller
    correlation is pop-based (already dropped), the connection-closed hook is
    guarded, and the store's ``call_end_at`` is first-writer-wins (lld §6.1;
    ``PostgresTraceStore.record_call_end``). The sink seam itself is a raw
    observer, so it sees one call per dispatch — nothing else double-counts."""
    closed: list[str] = []
    sink = RecordingSink()
    listener = _listener(sink, on_connection_closed=closed.append)
    listener._last_connection_id = "conn-1"  # noqa: SLF001 - wiring-layer test seam
    _register_forward_call(listener)

    event = _leg_terminated_event("in-leg@127.0.0.1")
    listener._on_event(event)
    listener._on_event(event)

    assert listener.call_controller.active_call_count() == 0
    assert closed == ["conn-1"]
    # The store's first-writer-wins is what keeps a duplicate from moving the
    # retention basis; the sink-level duplicate call is by design (raw seam).
    assert [call_id for call_id, _at in sink.call_ends].count("in-leg@127.0.0.1") == 2


def test_leg_terminated_event_for_unknown_call_id_is_a_no_op_trace() -> None:
    """A termination notice for a leg the controller never saw must not raise;
    the call-end mark still reaches the sink (the store turns a mark with no
    captured message into a no-op — ``PostgresTraceStore.record_call_end``)."""
    sink = RecordingSink()
    listener = _listener(sink)

    listener._on_event(_leg_terminated_event("never-seen@127.0.0.1"))

    assert listener.call_controller.active_call_count() == 0
    assert sink.call_ends == [("never-seen@127.0.0.1", _CLOCK)]
