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

"""Unit tests for the call-trace emission seam in the SIP runtime (lld.md §6.1).

The seam is thin by rule (AGENT.md §5): the runtime listener captures the
inbound request where the boundary view exists and marks the call end when DUM
reports the leg terminated; the clock is read only at this wiring layer; and a
broken sink must never turn into a SIP error. What is NOT covered here is the
native transport itself — the extension is not started; these tests drive the
real ``_on_invite`` / ``notify_leg_terminated`` with the world around them
stubbed, the same stand-in pattern as ``test_req_s1_whitelist_rejection.py``.
"""

from __future__ import annotations

from typing import Any

import pytest

from as_platform.decision import RuleSet
from as_platform.sip.ingress import TransportIngressGate
from as_platform.sip.resip_runtime import ResipRuntimeListener, summary_body_text
from as_platform.sip.transport import PeerPolicy, TlsConfig, TransportSeam
from as_platform.trace.record import CallTraceRecord
from as_platform.trace.sink import NullTraceSink

pytestmark = pytest.mark.unit

_HOST = "127.0.0.1"
_CLOCK = 1_700_000_042.0

_TLS = TlsConfig(
    certificate_path="/etc/as/tls/as.pem",
    private_key_path="/etc/as/tls/as.key",
    ca_path="/etc/as/tls/ca.pem",
)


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


def _seam() -> TransportSeam:
    return TransportSeam(
        tls=_TLS,
        peer_policy=PeerPolicy(
            allowed_addresses=frozenset({_HOST}),
            allowed_certificate_ids=frozenset(),
        ),
        config_version=1,
    )


def _listener(sink: Any | None) -> tuple[ResipRuntimeListener, list[float]]:
    """Build a real listener with an injected clock probe and optional sink."""
    clock_calls: list[float] = []

    def received_at() -> float:
        clock_calls.append(_CLOCK)
        return _CLOCK

    listener = ResipRuntimeListener(
        TransportIngressGate(_seam()),
        RuleSet(rules=()),
        received_at=received_at,
        trace_sink=sink,
    )
    return listener, clock_calls


def _peer_dict() -> dict[str, Any]:
    return {"address": _HOST, "port": 5060, "transport": "tls"}


def _sip_summary() -> dict[str, Any]:
    return {
        "method": "INVITE",
        "request_uri": f"sips:+15558675309@{_HOST}",
        "call_id": "trace-seam@test",
        "calling_number": "+15551230001",
        "called_number": "+15558675309",
        "body": b"v=0\r\n",
    }


def test_inbound_invite_is_captured_with_boundary_fields() -> None:
    sink = RecordingSink()
    listener, clock_calls = _listener(sink)

    listener._on_invite(_peer_dict(), _sip_summary())

    assert len(sink.messages) == 1
    record = sink.messages[0]
    assert record.call_id == "trace-seam@test"
    assert record.direction == "in"
    assert record.method == "INVITE"
    assert record.at == _CLOCK
    assert record.payload == "v=0\r\n"
    # One wiring-layer clock read, reused for both the trace record and
    # decide()'s received_at (LOW-4, 2026-11-01 review): the two cannot diverge.
    assert clock_calls == [_CLOCK]


def test_listener_without_sink_captures_nothing() -> None:
    listener, _ = _listener(None)

    listener._on_invite(_peer_dict(), _sip_summary())
    listener.notify_leg_terminated("trace-seam@test")


def test_ingress_denied_invite_is_not_captured() -> None:
    """A peer outside the whitelist never becomes a trace record."""
    sink = RecordingSink()
    outside = TransportSeam(
        tls=_TLS,
        peer_policy=PeerPolicy(
            allowed_addresses=frozenset({"10.9.9.9"}),
            allowed_certificate_ids=frozenset(),
        ),
        config_version=1,
    )

    def received_at() -> float:
        return _CLOCK

    listener = ResipRuntimeListener(
        TransportIngressGate(outside),
        RuleSet(rules=()),
        received_at=received_at,
        trace_sink=sink,
    )

    assert listener._on_invite(_peer_dict(), _sip_summary()) == 403
    assert sink.messages == []


def test_leg_termination_marks_the_call_end() -> None:
    sink = RecordingSink()
    listener, clock_calls = _listener(sink)

    listener.notify_leg_terminated("trace-seam@test")

    assert sink.call_ends == [("trace-seam@test", _CLOCK)]
    assert clock_calls == [_CLOCK]


def test_broken_sink_never_raises_into_the_sip_callback() -> None:
    """A sink that violates its contract still cannot fail the call path."""
    listener, _ = _listener(ExplodingSink())

    listener._on_invite(_peer_dict(), _sip_summary())
    listener.notify_leg_terminated("trace-seam@test")


def test_null_sink_is_the_default_off_behaviour() -> None:
    """The disabled feature is a real no-op sink wired by the executable."""
    listener, _ = _listener(NullTraceSink())

    listener._on_invite(_peer_dict(), _sip_summary())

    # Invariant (LOW-13, 2026-11-01 review): the disabled path uses a real
    # NullTraceSink, never a None sentinel, so no call path can touch a store;
    # the call above must not raise and must not leak any capture.
    assert isinstance(listener._trace_sink, NullTraceSink)


def test_summary_body_text_accepts_bytes_and_str() -> None:
    assert summary_body_text({"body": b"v=0"}) == "v=0"
    assert summary_body_text({"body": "v=0"}) == "v=0"
    assert summary_body_text({}) == ""
