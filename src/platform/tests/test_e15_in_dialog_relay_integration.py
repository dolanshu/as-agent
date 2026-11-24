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

"""E15 integration: in-dialog re-INVITE/UPDATE relay, CANCEL branch 2, events.

Wire-level cases against the real ``_resip_runtime`` extension on the product
forward path (two UDP peers, one FORWARD rule — the E15 probe wiring):

- REQ-F-9 (ADR-0029): an in-dialog re-INVITE from the caller is relayed to the
  out-term leg and the out-term leg's answer is relayed back; an UPDATE with
  an SDP offer crosses the B2BUA with its answer relayed back; a bodyless
  UPDATE is forwarded (superseding the stack-local-only 200 baseline).
- REQ-F-11 (ADR-0030): a CANCEL with zero downstream responses is forwarded
  downstream (branch 2), and the late downstream 487 maps to exactly one
  terminal correlation outcome on the REQ-F-8 event surface.
- REQ-F-8 leg-terminated fact event (D8/E19 batch ①; closes E13 F-2): an
  in-dialog BYE produces one `RESIP_RUNTIME_LEG_TERMINATED` event per leg and
  the trace call-end marks land in the sink (lld §6.1/§6.2).
- ADR-0029 decisions 7/8 (E19 batch ②): the RFC 3311 §5.2 glare/immediate-
  terminal matrix on the in-term leg (second UPDATE while one is unanswered →
  500 + Retry-After 0-10 s; UPDATE with an offer while the AS's own relayed
  offer is unanswered → 491; a new offer while a received offer is unanswered
  → 500 + Retry-After) and the terminal-response deadline for a relayed
  in-term modification whose out-term answer never arrives (16 s bridge
  deadline, half the upstream UAC's Timer F of 32 s).
- E15 closing batch (review D4/D10, closed 2026-11-02): a plain downstream
  rejection (486 Busy, no CANCEL anywhere) exercises the mapped
  `UAS_FAILURE_MAPPED` form of the REQ-F-11 criterion-4 outcome; a forced
  in-dialog PRACK still answers 405 with no core-side request (REQ-F-9
  criterion 7 preservation, post-F-9); and the branch-2 case asserts the
  outbound INVITE stops retransmitting after the CANCEL forward (REQ-F-11
  criterion 2, wire-observed in the PARITY record before this).

The vendor DUM state machine answers the glare conditions itself (500 +
Retry-After in ``dispatchReceivedUpdateOrReinvite``; 491 in the Sent* states)
with no handler callback; the bridge surfaces them on the REQ-F-8 event
surface (``RESIP_RUNTIME_IN_DIALOG_GLARE_REJECTED``) from ``onReadyToSend``
and enforces the decision-8 deadline (``RESIP_RUNTIME_IN_DIALOG_RELAY_TIMEOUT``
→ mapped 500). Condition ④ (488 + Warning) and 504 have no bridge-layer
detection surface: SDP bodies are relayed opaquely (REQ-F-9), so "not
acceptable" is the peers' judgment, and the AS has no user-prompting surface.

UPDATE is carried on the out-term leg as a re-INVITE and answered per
RFC 3311 §5.2/§5.3 and RFC 6337 Pattern 6 (adjudicated conformant
2026-11-02, see ADR-0029; DUM exposes no public API to originate an
in-dialog UPDATE): the answer's 200 keeps the original UPDATE method on
the in-term leg, and the structured events record the original method.
The stack-local 200 for a bodyless UPDATE cannot be suppressed without
a vendor patch; the forward happens as the 200 goes out.
"""

from __future__ import annotations

import importlib.util
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from native_extensions import require_resip_runtime_extension

from as_platform.decision import Rule, RuleSet
from as_platform.decision.rules import Action
from as_platform.sip.ingress import TransportIngressGate
from as_platform.sip.resip_runtime import ResipRuntimeListener
from as_platform.sip.transport import PeerPolicy, TlsConfig, TransportSeam
from as_platform.trace.record import CallTraceRecord

_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "two_leg_udp_peer.py"
_spec = importlib.util.spec_from_file_location("two_leg_udp_peer", _FIXTURE_PATH)
assert _spec is not None and _spec.loader is not None
_peer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_peer)
bind_udp = _peer.bind_udp
parse_sip_message = _peer.parse_sip_message
required_header = _peer.required_header

pytestmark = pytest.mark.integration

_HOST = "127.0.0.1"
_TIMEOUT = 8.0
_TLS = TlsConfig(
    certificate_path="",
    private_key_path="",
    require_client_certificate=False,
)

_OFFER_SDP = (
    b"v=0\r\n"
    b"o=- 0 0 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 11000 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)
_ANSWER_SDP = (
    b"v=0\r\n"
    b"o=- 0 0 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 12000 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)
_REINVITE_OFFER_SDP = (
    b"v=0\r\n"
    b"o=- 1 1 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 13000 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)
_REINVITE_ANSWER_SDP = (
    b"v=0\r\n"
    b"o=- 1 1 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 14000 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)


class EventCapture:
    """Thread-safe capture of the structured native events (DUM worker thread)."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def __call__(self, event: dict[str, Any]) -> None:
        with self._lock:
            self.events.append(dict(event))

    def names(self, name: str) -> list[dict[str, Any]]:
        with self._lock:
            return [event for event in self.events if event.get("event") == name]

    def wait_for(self, predicate, timeout: float = _TIMEOUT) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                if any(predicate(event) for event in self.events):
                    return True
            time.sleep(0.02)
        return False


def _require_extension() -> object:
    return require_resip_runtime_extension()


def _rules(downstream_port: int) -> RuleSet:
    return RuleSet(
        rules=(
            Rule(
                rule_id="e15-forward",
                prefix="+15558675309",
                action=Action.FORWARD,
                target=f"sip:peer@{_HOST}:{downstream_port};transport=udp",
            ),
        )
    )


def _gate() -> TransportIngressGate:
    return TransportIngressGate(
        TransportSeam(
            tls=_TLS,
            peer_policy=PeerPolicy(
                allowed_addresses=frozenset({_HOST}),
                allowed_certificate_ids=frozenset(),
            ),
            config_version=1,
        )
    )


def _listener_with_events(
    downstream_port: int,
) -> tuple[ResipRuntimeListener, EventCapture, list[CallTraceRecord], list[tuple[str, float]]]:
    listener = ResipRuntimeListener(_gate(), _rules(downstream_port))
    capture = EventCapture()
    trace: list[CallTraceRecord] = []
    call_ends: list[tuple[str, float]] = []

    class _Sink:
        def record_message(self, record: CallTraceRecord) -> None:
            trace.append(record)

        def record_call_end(self, call_id: str, at: float) -> None:
            call_ends.append((call_id, at))

    listener._trace_sink = _Sink()  # noqa: SLF001 - wiring-layer test seam
    # Capture events AND keep the real fan-out (NF-13 record + trace capture):
    # the production callback runs, so assertions cover the true path.
    production_callback = listener._on_event

    def _capture_and_fan_out(event: dict[str, Any]) -> None:
        capture(event)
        production_callback(event)

    listener._on_event = _capture_and_fan_out  # type: ignore[method-assign]
    return listener, capture, trace, call_ends


def _invite(server_port: int, caller_port: int, call_id: str) -> bytes:
    branch = "z9hG4bK-" + uuid.uuid4().hex
    lines = (
        f"INVITE sip:+15558675309@{_HOST}:{server_port} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport",
        "Max-Forwards: 70",
        f"From: <sip:+15551230001@{_HOST}>;tag=e15-caller",
        f"To: <sip:+15558675309@{_HOST}>",
        f"Call-ID: {call_id}",
        "CSeq: 1 INVITE",
        f"Contact: <sip:+15551230001@{_HOST}:{caller_port}>",
        "Content-Type: application/sdp",
        f"Content-Length: {len(_OFFER_SDP)}",
        "",
        "",
    )
    return "\r\n".join(lines).encode("ascii") + _OFFER_SDP


def _response(
    request: bytes,
    status: int,
    reason: str,
    *,
    answer_sdp: bytes | None = None,
    contact: str | None = None,
) -> bytes:
    _, headers = parse_sip_message(request)
    vias = _header_values(headers, "via")
    from_value = required_header(headers, "from")
    to_value = required_header(headers, "to")
    call_id = required_header(headers, "call-id")
    cseq = required_header(headers, "cseq")
    if status != 100 and not re.search(r"(?:^|;)\s*tag\s*=", to_value, flags=re.IGNORECASE):
        to_value = f"{to_value};tag=e15-peer"
    lines = [f"SIP/2.0 {status} {reason}"]
    lines.extend(f"Via: {via}" for via in vias)
    lines.extend(
        (
            f"From: {from_value}",
            f"To: {to_value}",
            f"Call-ID: {call_id}",
            f"CSeq: {cseq}",
        )
    )
    # Dialog-establishing responses need a Contact so reSIProcate can set the
    # remote target; derive it from the To URI like the S11 cancel-race fixture.
    if contact is None and status >= 200:
        uri_match = re.search(r"<sip:[^>]*@([^:;>]+):(\d+)[^>]*>", to_value)
        if uri_match:
            contact = f"<sip:peer@{uri_match.group(1)}:{uri_match.group(2)}>"
    if contact:
        lines.append(f"Contact: {contact}")
    if answer_sdp is not None:
        lines.append("Content-Type: application/sdp")
        lines.append(f"Content-Length: {len(answer_sdp)}")
        lines.extend(("", ""))
        return "\r\n".join(lines).encode("latin-1") + answer_sdp
    lines.extend(("Content-Length: 0", "", ""))
    return "\r\n".join(lines).encode("latin-1")


def _in_dialog_request(
    upstream_ok: bytes,
    caller_port: int,
    method: str,
    cseq: int,
    *,
    body: bytes | None = None,
    listener_port: int = 0,
) -> bytes:
    """Build an in-dialog request on the caller leg from the upstream 200."""
    _, ok_headers = parse_sip_message(upstream_ok)
    to_value = required_header(ok_headers, "to")
    from_value = required_header(ok_headers, "from")
    call_id = required_header(ok_headers, "call-id")
    contact_match = re.search(r"Contact:\s*<([^>]+)>", upstream_ok.decode("latin-1"))
    request_uri = (
        contact_match.group(1) if contact_match else (f"sip:+15558675309@{_HOST}:{listener_port}")
    )
    branch = "z9hG4bK-" + uuid.uuid4().hex
    lines = [
        f"{method} {request_uri} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport",
        "Max-Forwards: 70",
        f"From: {from_value}",
        f"To: {to_value}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} {method}",
        f"Contact: <sip:+15551230001@{_HOST}:{caller_port}>",
    ]
    if body is not None:
        lines.append("Content-Type: application/sdp")
        lines.append(f"Content-Length: {len(body)}")
        lines.extend(("", ""))
        return "\r\n".join(lines).encode("ascii") + body
    lines.extend(("Content-Length: 0", "", ""))
    return "\r\n".join(lines).encode("ascii")


def _ack_for(upstream_ok: bytes, caller_port: int, cseq: int) -> bytes:
    _, ok_headers = parse_sip_message(upstream_ok)
    to_value = required_header(ok_headers, "to")
    from_value = required_header(ok_headers, "from")
    call_id = required_header(ok_headers, "call-id")
    contact_match = re.search(r"Contact:\s*<([^>]+)>", upstream_ok.decode("latin-1"))
    request_uri = contact_match.group(1) if contact_match else f"sip:+15558675309@{_HOST}"
    lines = [
        f"ACK {request_uri} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch=z9hG4bK-ack-{cseq};rport",
        "Max-Forwards: 70",
        f"From: {from_value}",
        f"To: {to_value}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} ACK",
        "Content-Length: 0",
        "",
        "",
    ]
    return "\r\n".join(lines).encode("ascii")


def _cancel_for(inbound_invite: bytes, caller_port: int) -> bytes:
    """Build a CANCEL matching the INVITE's race wire form (probe-d shape)."""
    _, headers = parse_sip_message(inbound_invite)
    via = _header_values(headers, "via")[0]
    from_value = required_header(headers, "from")
    to_value = required_header(headers, "to")
    call_id = required_header(headers, "call-id")
    request_uri = parse_sip_message(inbound_invite)[0].split()[1]
    lines = [
        f"CANCEL {request_uri} SIP/2.0",
        f"Via: {via}",
        "Max-Forwards: 70",
        f"From: {from_value}",
        f"To: {to_value}",
        f"Call-ID: {call_id}",
        "CSeq: 1 CANCEL",
        "Content-Length: 0",
        "",
        "",
    ]
    return "\r\n".join(lines).encode("ascii")


def _core_in_dialog_request(
    outbound_invite: bytes,
    listener_port: int,
    core_port: int,
    method: str,
    cseq: int,
    *,
    body: bytes | None = None,
) -> bytes:
    """Build an in-dialog request on the core (out-term) leg.

    The core leg's dialog: the AS's identity is the outbound INVITE's From
    (the wire INVITE already carries the UAC tag) and the peer's the To —
    the core originates with From/To swapped and its own tag, targeting the
    AS's advertised Contact (``sip:as-runtime@host:port``).
    """
    _, invite_headers = parse_sip_message(outbound_invite)
    as_from = required_header(invite_headers, "from")
    peer_to = required_header(invite_headers, "to")
    call_id = required_header(invite_headers, "call-id")
    branch = "z9hG4bK-" + uuid.uuid4().hex
    lines = [
        f"{method} sip:as-runtime@{_HOST}:{listener_port} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{core_port};branch={branch};rport",
        "Max-Forwards: 70",
        f"From: {peer_to};tag=e15-peer",
        f"To: {as_from}",
        f"Call-ID: {call_id}",
        f"CSeq: {cseq} {method}",
        f"Contact: <sip:peer@{_HOST}:{core_port}>",
    ]
    if body is not None:
        lines.append("Content-Type: application/sdp")
        lines.append(f"Content-Length: {len(body)}")
        lines.extend(("", ""))
        return "\r\n".join(lines).encode("ascii") + body
    lines.extend(("Content-Length: 0", "", ""))
    return "\r\n".join(lines).encode("ascii")


def _header_values(headers: dict[str, list[str]], name: str) -> list[str]:
    compact = {"via": ("via", "v")}
    values: list[str] = []
    for candidate in compact.get(name, (name,)):
        values.extend(headers.get(candidate, ()))
    return values


def _recv_matching(sock, predicate, timeout: float = _TIMEOUT) -> bytes:
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            pytest.fail("timed out waiting for matching SIP message")
        sock.settimeout(remaining)
        data, address = sock.recvfrom(65535)
        if predicate(data):
            return data, address


def _establish_call(
    listener: ResipRuntimeListener,
    upstream,
    downstream,
) -> tuple[bytes, bytes, bytes, tuple[str, int], str]:
    """Run INVITE -> outbound INVITE -> 200+answer -> upstream 200 -> ACK.

    Returns ``(inbound_invite, outbound_invite, upstream_ok, dum_addr,
    outbound_call_id)``.
    """
    call_id = f"e15-relay-{uuid.uuid4()}@{_HOST}"
    inbound_invite = _invite(listener.port, upstream.getsockname()[1], call_id)
    upstream.sendto(inbound_invite, (_HOST, listener.port))

    outbound_invite, dum_addr = _recv_matching(
        downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE ")
    )
    downstream.sendto(_response(outbound_invite, 200, "OK", answer_sdp=_ANSWER_SDP), dum_addr)

    upstream_ok, _ = _recv_matching(
        upstream, lambda data: parse_sip_message(data)[0].startswith("SIP/2.0 200")
    )
    upstream.sendto(_ack_for(upstream_ok, upstream.getsockname()[1], 1), (_HOST, listener.port))
    outbound_call_id = required_header(parse_sip_message(outbound_invite)[1], "call-id")
    return inbound_invite, outbound_invite, upstream_ok, dum_addr, outbound_call_id


def test_in_dialog_reinvite_is_relayed_and_answer_returns() -> None:
    """REQ-F-9 criterion 1/2/6: re-INVITE crosses, answer returns, BYE still works."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _, _, upstream_ok, dum_addr, _ = _establish_call(listener, upstream, downstream)

        # Caller sends an in-dialog re-INVITE (CSeq 2, new SDP offer).
        reinvite = _in_dialog_request(
            upstream_ok,
            upstream.getsockname()[1],
            "INVITE",
            2,
            body=_REINVITE_OFFER_SDP,
        )
        upstream.sendto(reinvite, (_HOST, listener.port))

        # The core leg receives a re-INVITE (not a new INVITE: same Call-ID,
        # per-leg CSeq continuity), carrying the relayed offer.
        relayed, addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE ")
        )
        relayed_start, relayed_headers = parse_sip_message(relayed)
        assert required_header(relayed_headers, "cseq") == "2 INVITE"
        assert required_header(relayed_headers, "call-id") != required_header(
            parse_sip_message(reinvite)[1], "call-id"
        )
        assert _REINVITE_OFFER_SDP in relayed

        # The core's answer is relayed back as the re-INVITE's final response.
        downstream.sendto(_response(relayed, 200, "OK", answer_sdp=_REINVITE_ANSWER_SDP), addr)
        upstream_final, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 INVITE"
            ),
        )
        assert _REINVITE_ANSWER_SDP in upstream_final
        upstream.sendto(
            _ack_for(upstream_final, upstream.getsockname()[1], 2), (_HOST, listener.port)
        )

        # Dialog stays usable: a subsequent in-dialog BYE still routes (criterion 6).
        bye = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "BYE", 3, listener_port=listener.port
        )
        upstream.sendto(bye, (_HOST, listener.port))
        downstream_bye, downstream_addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("BYE ")
        )
        downstream.sendto(_response(downstream_bye, 200, "OK"), downstream_addr)
        _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq").endswith("BYE")
            ),
        )

        # REQ-F-8 linkage: the in-dialog relay points emitted structured events.
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_IN_DIALOG_REQUEST_RECEIVED"
                and event.get("method") == "INVITE"
                and event.get("direction") == "in"
            )
        )
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_IN_DIALOG_REQUEST_FORWARDED"
                and event.get("method") == "INVITE"
                and event.get("direction") == "out"
            )
        )
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_update_with_sdp_offer_is_forwarded_and_answer_returned() -> None:
    """REQ-F-9 criterion 3: an UPDATE carrying an SDP offer crosses the B2BUA."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _, _, upstream_ok, _dum_addr, _ = _establish_call(listener, upstream, downstream)

        update = _in_dialog_request(
            upstream_ok,
            upstream.getsockname()[1],
            "UPDATE",
            2,
            body=_REINVITE_OFFER_SDP,
        )
        upstream.sendto(update, (_HOST, listener.port))

        # The peer leg receives the session modification with the relayed offer.
        # (Deviation: the forwarded request is a re-INVITE — DUM exposes no
        # public API to originate an in-dialog UPDATE; see module docstring.)
        relayed, addr = _recv_matching(
            downstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("INVITE ")
                or parse_sip_message(data)[0].startswith("UPDATE ")
            ),
        )
        relayed_headers = parse_sip_message(relayed)[1]
        assert _REINVITE_OFFER_SDP in relayed
        assert required_header(relayed_headers, "call-id") != required_header(
            parse_sip_message(update)[1], "call-id"
        )

        # The answer is relayed back with the ORIGINAL method on the caller leg.
        downstream.sendto(_response(relayed, 200, "OK", answer_sdp=_REINVITE_ANSWER_SDP), addr)
        upstream_final, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 UPDATE"
            ),
        )
        assert _REINVITE_ANSWER_SDP in upstream_final

        # The event surface records the original UPDATE method (REQ-F-9 criterion 9).
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_IN_DIALOG_REQUEST_RECEIVED"
                and event.get("method") == "UPDATE"
                and event.get("direction") == "in"
            )
        )
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_bodyless_update_is_forwarded_to_peer() -> None:
    """REQ-F-9 criterion 4: a bodyless UPDATE crosses (supersedes local-200-only)."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _, _, upstream_ok, _dum_addr, _ = _establish_call(listener, upstream, downstream)

        update = _in_dialog_request(upstream_ok, upstream.getsockname()[1], "UPDATE", 2)
        upstream.sendto(update, (_HOST, listener.port))

        # The caller's UPDATE is answered (stack-local 200 — see module docstring).
        upstream_final, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 UPDATE"
            ),
        )

        # ...and the session modification is forwarded to the peer leg.
        relayed, addr = _recv_matching(
            downstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("INVITE ")
                or parse_sip_message(data)[0].startswith("UPDATE ")
            ),
        )
        assert required_header(parse_sip_message(relayed)[1], "call-id") != (
            required_header(parse_sip_message(update)[1], "call-id")
        )

        # The peer's 200 (carrying an offer for the no-offer request) completes
        # with an ACK from the AS: the forwarded refresh round-trip terminates.
        downstream.sendto(_response(relayed, 200, "OK", answer_sdp=_ANSWER_SDP), addr)
        _recv_matching(downstream, lambda data: parse_sip_message(data)[0].startswith("ACK "))

        # Event surface: the bodyless UPDATE's local 200 and the forwarded
        # refresh request both surface at the wire boundary (DUM fires no
        # handler for a bodyless UPDATE itself, so the UPDATE surfaces via its
        # local 200 response; the forward is the re-INVITE request sent out).
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_WIRE_OUT"
                and event.get("method") == "UPDATE"
                and event.get("status") == 200
            )
        )
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_WIRE_OUT"
                and event.get("method") == "INVITE"
                and event.get("status") is None
                and event.get("direction") == "out"
            )
        )
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_cancel_with_zero_downstream_responses_is_forwarded() -> None:
    """REQ-F-11 branch 2: CANCEL forwards with no downstream responses at all."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    call_id = f"e15-cancel-{uuid.uuid4()}@{_HOST}"
    try:
        listener.start()
        inbound_invite = _invite(listener.port, upstream.getsockname()[1], call_id)
        upstream.sendto(inbound_invite, (_HOST, listener.port))

        # The core peer stays completely silent (the probe-d shape).
        outbound_invite, dum_addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE ")
        )

        # The caller cancels in the exact race wire form.
        upstream.sendto(
            _cancel_for(inbound_invite, upstream.getsockname()[1]),
            (_HOST, listener.port),
        )

        # THE FLIP: a CANCEL leaves the AS toward the core peer.
        forwarded_cancel, addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("CANCEL ")
        )
        assert required_header(parse_sip_message(forwarded_cancel)[1], "call-id") == (
            required_header(parse_sip_message(outbound_invite)[1], "call-id")
        )

        # REQ-F-11 criterion 2 (review D10, closed 2026-11-02): after the
        # forward the outbound INVITE stops retransmitting — the Calling-state
        # abandonment stops Timer A, so no INVITE datagram may reach the core
        # peer within a window covering T1 and 2*T1 after the INVITE (the
        # pre-fix behavior kept retransmitting; wire-only evidence in the
        # PARITY record until this assertion).
        retransmission_deadline = time.monotonic() + 1.6
        downstream.settimeout(0.1)
        while time.monotonic() < retransmission_deadline:
            try:
                data, _peer_addr = downstream.recvfrom(65535)
            except TimeoutError:
                continue
            assert not parse_sip_message(data)[0].startswith("INVITE "), (
                "the outbound INVITE must not retransmit after the CANCEL forward"
            )

        # The downstream teardown completes: 200-for-CANCEL, then 487-for-INVITE.
        downstream.sendto(_response(forwarded_cancel, 200, "OK"), addr)
        downstream.sendto(_response(outbound_invite, 487, "Request Terminated"), dum_addr)

        # Caller-side regression: one 487 upstream (criterion 3).
        upstream_487, _ = _recv_matching(
            upstream, lambda data: parse_sip_message(data)[0].startswith("SIP/2.0 487")
        )
        assert required_header(parse_sip_message(upstream_487)[1], "call-id") == call_id
        upstream.sendto(_peer.make_non2xx_ack(inbound_invite, upstream_487), (_HOST, listener.port))

        # Exactly-once terminal correlation (criterion 4): exactly one outcome
        # event, no duplicated failure pair.
        assert capture.wait_for(
            lambda event: (
                event.get("event")
                in {"RESIP_RUNTIME_UAS_FAILURE_MAPPED", "RESIP_RUNTIME_UAS_TERMINAL_CORRELATION"}
            )
        )
        time.sleep(0.5)
        terminal = [
            event
            for event in capture.events
            if event.get("event")
            in {"RESIP_RUNTIME_UAS_FAILURE_MAPPED", "RESIP_RUNTIME_UAS_TERMINAL_CORRELATION"}
        ]
        assert len(terminal) == 1, [event.get("event") for event in capture.events]
        failures = capture.names("RESIP_RUNTIME_UAC_FAILURE")
        assert len(failures) == 1, [event.get("event") for event in capture.events]
        assert failures[0].get("status") == 487

        # The forward is visible on the event surface (REQ-F-8: CANCEL forwarded).
        assert capture.names("RESIP_RUNTIME_OUTBOUND_CANCEL_FORWARD")

        # Review D3 (2026-11-02 补齐): the raw-sent CANCEL surfaces on the wire
        # event surface too — exactly one WIRE_OUT CANCEL with the raw text,
        # alongside the semantic OUTBOUND_CANCEL_FORWARD (which carries no raw;
        # the two surfaces do not double-record each other).
        wire_cancels = [
            event
            for event in capture.names("RESIP_RUNTIME_WIRE_OUT")
            if event.get("method") == "CANCEL" and event.get("status") is None
        ]
        assert len(wire_cancels) == 1, [event.get("event") for event in capture.events]
        assert wire_cancels[0].get("raw", "").startswith("CANCEL ")
        assert wire_cancels[0].get("call_id") == required_header(
            parse_sip_message(outbound_invite)[1], "call-id"
        )
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_downstream_486_rejection_maps_upstream_with_failure_mapped_event() -> None:
    """REQ-F-11 criterion 4, mapped form (review D4, closed 2026-11-02): the core
    rejects the outbound INVITE outright (486 Busy, no CANCEL anywhere) while the
    inbound leg is intact — the caller receives the mapped final status
    (``mapUpstreamFailureStatus(486)`` keeps 486), and the event stream carries
    exactly one ``RESIP_RUNTIME_UAS_FAILURE_MAPPED`` and never the
    terminal-correlation successor (the CANCEL shapes took that form because the
    inbound CANCEL had already destroyed the session; this plain-rejection shape
    keeps the session alive and takes the ``reject()`` arm)."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    call_id = f"e15-reject-{uuid.uuid4()}@{_HOST}"
    try:
        listener.start()
        inbound_invite = _invite(listener.port, upstream.getsockname()[1], call_id)
        upstream.sendto(inbound_invite, (_HOST, listener.port))
        outbound_invite, dum_addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE ")
        )

        # The core rejects the outbound INVITE directly; no CANCEL was ever sent.
        downstream.sendto(_response(outbound_invite, 486, "Busy Here"), dum_addr)

        # (a) The caller receives the mapped terminal status (486 maps to 486).
        upstream_486, _ = _recv_matching(
            upstream, lambda data: parse_sip_message(data)[0].startswith("SIP/2.0 486")
        )
        assert required_header(parse_sip_message(upstream_486)[1], "cseq") == "1 INVITE"
        assert required_header(parse_sip_message(upstream_486)[1], "call-id") == call_id
        upstream.sendto(_peer.make_non2xx_ack(inbound_invite, upstream_486), (_HOST, listener.port))
        # The AS ACKs the downstream non-2xx itself (its own client transaction).
        _recv_matching(downstream, lambda data: parse_sip_message(data)[0].startswith("ACK "))

        # (b) The mapped event fires exactly once; never the correlation form.
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_UAS_FAILURE_MAPPED"
                and event.get("status") == 486
            )
        )
        time.sleep(0.5)
        mapped = capture.names("RESIP_RUNTIME_UAS_FAILURE_MAPPED")
        assert len(mapped) == 1, [event.get("event") for event in capture.events]
        assert capture.names("RESIP_RUNTIME_UAS_TERMINAL_CORRELATION") == []
        failures = capture.names("RESIP_RUNTIME_UAC_FAILURE")
        assert len(failures) == 1, [event.get("event") for event in capture.events]
        assert failures[0].get("status") == 486
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_forced_prack_on_established_dialog_is_answered_405_with_no_core_request() -> None:
    """REQ-F-9 criterion 7 preservation (review D10, closed 2026-11-02): on an
    established dialog a forced in-dialog PRACK is still answered 405 with a
    capability set that excludes PRACK, and no new request reaches the core
    peer — the F-9 relay changes did not open a PRACK path (the probe-c 405
    evidence predates the F-9 code; this re-checks the behavior post-change)."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _inbound, _outbound, upstream_ok, _dum_addr, _outbound_call_id = _establish_call(
            listener, upstream, downstream
        )

        # Let the establishment's own core-side 2xx ACK land before the
        # observation window, so it cannot be mistaken for a new request.
        ack_deadline = time.monotonic() + 1.0
        downstream.settimeout(0.1)
        while time.monotonic() < ack_deadline:
            try:
                data, _peer_addr = downstream.recvfrom(65535)
            except TimeoutError:
                continue
            if parse_sip_message(data)[0].startswith("ACK "):
                break

        # The caller forces a synthetic in-dialog PRACK (the probe-c wire shape:
        # a fabricated RAck — no RSeq was ever relayed upstream).
        prack = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "PRACK", 2, listener_port=listener.port
        )
        prack = prack.replace(b"Content-Length: 0", b"RAck: 1 1 INVITE\r\nContent-Length: 0", 1)
        upstream.sendto(prack, (_HOST, listener.port))

        response, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 405")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 PRACK"
            ),
        )
        allow_values = _header_values(parse_sip_message(response)[1], "allow")
        assert allow_values, "the 405 must declare the capability set (Allow)"
        allowed = {token.strip().upper() for token in " ".join(allow_values).split(",")}
        assert "PRACK" not in allowed, allowed

        # Zero new requests reach the core peer within the observation window.
        quiet_deadline = time.monotonic() + 1.0
        while time.monotonic() < quiet_deadline:
            try:
                data, _peer_addr = downstream.recvfrom(65535)
            except TimeoutError:
                continue
            pytest.fail(
                "no new request may reach the core peer after a forced PRACK, got: "
                + parse_sip_message(data)[0]
            )
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_outbound_messages_carry_raw_text_events_and_trace() -> None:
    """REQ-F-8 criterion 1/3: AS-originated messages surface with raw wire text."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _inbound_invite, outbound_invite, _upstream_ok, _addr, outbound_call_id = _establish_call(
            listener, upstream, downstream
        )

        # The semantic INVITE-SENT event carries both leg Call-IDs; the
        # wire-boundary event carries the raw wire text of the message the AS
        # itself sent (F-3), keyed under the outbound leg's Call-ID.
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_UAC_INVITE_SENT"
                and event.get("direction") == "out"
                and event.get("call_id") == outbound_call_id
            )
        )
        invite_event = capture.names("RESIP_RUNTIME_UAC_INVITE_SENT")[0]
        assert invite_event.get("outbound_call_id") == outbound_call_id
        assert "inbound_call_id" in invite_event

        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_WIRE_OUT"
                and event.get("method") == "INVITE"
                and event.get("status") is None
                and event.get("call_id") == outbound_call_id
            )
        )
        wire_invite = [
            event
            for event in capture.names("RESIP_RUNTIME_WIRE_OUT")
            if event.get("method") == "INVITE" and event.get("status") is None
        ][0]
        assert wire_invite.get("raw", "").startswith("INVITE sip:")
        assert wire_invite.get("outbound_call_id") == outbound_call_id
        assert "inbound_call_id" in wire_invite

        # The relayed 200 upstream surfaces at the wire boundary too (it travels
        # on the caller leg, so its Call-ID is the inbound leg's), and the
        # outbound INVITE lands in the trace sink with per-leg direction.
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_WIRE_OUT"
                and event.get("method") == "INVITE"
                and event.get("status") == 200
                and event.get("call_id") != outbound_call_id
            )
        )
        relayed_200 = [
            event
            for event in capture.names("RESIP_RUNTIME_WIRE_OUT")
            if event.get("method") == "INVITE" and event.get("status") == 200
        ][0]
        assert relayed_200.get("inbound_call_id") == relayed_200.get("call_id")
        assert "outbound_call_id" in relayed_200
        outbound_trace = [record for record in trace if record.call_id == outbound_call_id]
        assert any(
            record.direction == "out" and record.payload.startswith("INVITE sip:")
            for record in outbound_trace
        )
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_bye_emits_leg_terminated_events_and_trace_call_ends() -> None:
    """D8/F-2 (E19 batch ①): the in-dialog BYE produces one leg-terminated fact
    event per leg (in-term and out-term, each keyed to that leg's Call-ID), and
    the real ``_on_event`` fan-out turns them into the trace call-end marks the
    store's retention basis needs (``notify_leg_terminated`` →
    ``_emit_trace_call_end``; lld §6.1/§6.2)."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        inbound_invite, _outbound_invite, upstream_ok, _addr, outbound_call_id = _establish_call(
            listener, upstream, downstream
        )
        inbound_call_id = required_header(parse_sip_message(inbound_invite)[1], "call-id")

        # The caller hangs up: in-dialog BYE (CSeq 2) on the in-term leg.
        bye = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "BYE", 2, listener_port=listener.port
        )
        upstream.sendto(bye, (_HOST, listener.port))
        downstream_bye, downstream_addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("BYE ")
        )
        assert required_header(parse_sip_message(downstream_bye)[1], "call-id") == (
            outbound_call_id
        )
        downstream.sendto(_response(downstream_bye, 200, "OK"), downstream_addr)
        _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq").endswith("BYE")
            ),
        )

        # One leg-terminated fact event per leg, each keyed to its own Call-ID.
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_LEG_TERMINATED"
                and event.get("direction") == "in"
                and event.get("call_id") == inbound_call_id
            )
        )
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_LEG_TERMINATED"
                and event.get("direction") == "out"
                and event.get("call_id") == outbound_call_id
            )
        )
        time.sleep(0.5)
        leg_events = capture.names("RESIP_RUNTIME_LEG_TERMINATED")
        in_events = [event for event in leg_events if event.get("call_id") == inbound_call_id]
        out_events = [event for event in leg_events if event.get("call_id") == outbound_call_id]
        assert len(in_events) == 1, [event.get("event") for event in capture.events]
        assert len(out_events) == 1, [event.get("event") for event in capture.events]
        # The cross-leg pair rides both events; the reasons name how each leg
        # ended (upstream BYE = remote_bye on the in-term leg, the bridge's own
        # end() = local_bye on the out-term leg).
        assert in_events[0].get("inbound_call_id") == inbound_call_id
        assert in_events[0].get("outbound_call_id") == outbound_call_id
        assert out_events[0].get("inbound_call_id") == inbound_call_id
        assert out_events[0].get("outbound_call_id") == outbound_call_id
        assert in_events[0].get("reason") == "remote_bye"
        assert out_events[0].get("reason") == "local_bye"

        # F-2: the trace sink recorded the call-end mark of BOTH legs — the
        # retention basis (call_end_at, first-writer-wins per lld §6.1).
        deadline = time.monotonic() + _TIMEOUT
        while time.monotonic() < deadline and not (
            {call_id for call_id, _at in call_ends} >= {inbound_call_id, outbound_call_id}
        ):
            time.sleep(0.02)
        assert {call_id for call_id, _at in call_ends} >= {
            inbound_call_id,
            outbound_call_id,
        }, call_ends
        assert [call_id for call_id, _at in call_ends].count(inbound_call_id) == 1, call_ends
        assert [call_id for call_id, _at in call_ends].count(outbound_call_id) == 1, call_ends
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_glare_second_update_gets_500_with_retry_after() -> None:
    """ADR-0029 decision 7 condition ①: a second UPDATE on the same dialog
    while the previous one has no final response → 500 + Retry-After 0-10 s,
    and the pending UPDATE stays completable (dialog usable, criterion 6)."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _inbound, _outbound, upstream_ok, _addr, _outbound_call_id = _establish_call(
            listener, upstream, downstream
        )

        # UPDATE #1 carries an offer; the AS relays it to the core leg, which
        # stays silent — the in-term UPDATE transaction stays unanswered.
        update1 = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "UPDATE", 2, body=_REINVITE_OFFER_SDP
        )
        upstream.sendto(update1, (_HOST, listener.port))
        relayed, relay_addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE ")
        )

        # UPDATE #2 arrives on the same dialog while #1 has no final response.
        update2 = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "UPDATE", 3, body=_REINVITE_ANSWER_SDP
        )
        upstream.sendto(update2, (_HOST, listener.port))
        glare, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 500")
                and required_header(parse_sip_message(data)[1], "cseq") == "3 UPDATE"
            ),
        )
        retry_after = re.search(rb"Retry-After:\s*(\d+)", glare, flags=re.IGNORECASE)
        assert retry_after is not None, glare
        assert 0 <= int(retry_after.group(1)) <= 10

        # REQ-F-8: the glare rejection surfaces as a structured event.
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_IN_DIALOG_GLARE_REJECTED"
                and event.get("method") == "UPDATE"
                and event.get("status") == 500
                and event.get("direction") == "out"
            )
        )

        # The glare 500 answered only UPDATE #2: the pending UPDATE #1 still
        # completes when the core's answer arrives (RFC 3311 §5.2/§5.3).
        downstream.sendto(
            _response(relayed, 200, "OK", answer_sdp=_REINVITE_ANSWER_SDP), relay_addr
        )
        upstream_final, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 UPDATE"
            ),
        )
        assert _REINVITE_ANSWER_SDP in upstream_final
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_glare_update_while_relayed_offer_unanswered_gets_491() -> None:
    """ADR-0029 decision 7 condition ②: the core originates an in-dialog
    re-INVITE with an offer, the AS relays it to the caller (its own offer is
    now outstanding on the in-term leg), and the caller sends an UPDATE with an
    offer before answering → 491. Also covers the downstream-originated relay
    direction's answer path (REQ-F-9 criterion 5 shape)."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _inbound, outbound_invite, upstream_ok, dum_addr, _outbound_call_id = _establish_call(
            listener, upstream, downstream
        )

        # The core originates the in-dialog re-INVITE with an offer; the AS
        # relays it to the caller as a re-INVITE with the relayed offer.
        core_reinvite = _core_in_dialog_request(
            outbound_invite,
            listener.port,
            downstream.getsockname()[1],
            "INVITE",
            2,
            body=_REINVITE_OFFER_SDP,
        )
        downstream.sendto(core_reinvite, dum_addr)
        relayed_to_caller, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("INVITE ")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 INVITE"
            ),
        )
        assert _REINVITE_OFFER_SDP in relayed_to_caller

        # The caller sends an UPDATE with an offer BEFORE answering: the AS has
        # sent an offer (the relayed re-INVITE) and has not received the answer
        # → 491 (the vendor SentReinvite glare auto-answer).
        update = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "UPDATE", 3, body=_REINVITE_ANSWER_SDP
        )
        upstream.sendto(update, (_HOST, listener.port))
        glare, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 491")
                and required_header(parse_sip_message(data)[1], "cseq") == "3 UPDATE"
            ),
        )
        assert glare is not None
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_IN_DIALOG_GLARE_REJECTED"
                and event.get("method") == "UPDATE"
                and event.get("status") == 491
            )
        )

        # The relayed re-INVITE survives the glare rejection: the caller's
        # answer completes it and is relayed back to the core leg.
        upstream.sendto(
            _response(relayed_to_caller, 200, "OK", answer_sdp=_REINVITE_ANSWER_SDP),
            (_HOST, listener.port),
        )
        core_final, _ = _recv_matching(
            downstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 INVITE"
            ),
        )
        assert _REINVITE_ANSWER_SDP in core_final
        downstream.sendto(_ack_for(core_final, downstream.getsockname()[1], 2), dum_addr)
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_glare_reinvite_while_received_offer_unanswered_gets_500() -> None:
    """ADR-0029 decision 7 condition ③: the AS has received an offer (UPDATE #1)
    and has not generated the answer; a new offer arrives on the same dialog as
    a re-INVITE → 500 + Retry-After 0-10 s (same vendor state-machine branch as
    condition ①, distinct method on the wire)."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _inbound, _outbound, upstream_ok, _addr, _outbound_call_id = _establish_call(
            listener, upstream, downstream
        )

        update1 = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "UPDATE", 2, body=_REINVITE_OFFER_SDP
        )
        upstream.sendto(update1, (_HOST, listener.port))
        relayed, relay_addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE ")
        )

        # While the received offer (UPDATE #1) is unanswered, a re-INVITE with
        # a new offer arrives on the same dialog.
        reinvite = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "INVITE", 3, body=_REINVITE_ANSWER_SDP
        )
        upstream.sendto(reinvite, (_HOST, listener.port))
        glare, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 500")
                and required_header(parse_sip_message(data)[1], "cseq") == "3 INVITE"
            ),
        )
        retry_after = re.search(rb"Retry-After:\s*(\d+)", glare, flags=re.IGNORECASE)
        assert retry_after is not None, glare
        assert 0 <= int(retry_after.group(1)) <= 10
        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_IN_DIALOG_GLARE_REJECTED"
                and event.get("method") == "INVITE"
                and event.get("status") == 500
            )
        )

        # UPDATE #1 remains completable after the glare rejection.
        downstream.sendto(
            _response(relayed, 200, "OK", answer_sdp=_REINVITE_ANSWER_SDP), relay_addr
        )
        upstream_final, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 200")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 UPDATE"
            ),
        )
        assert _REINVITE_ANSWER_SDP in upstream_final
    finally:
        listener.stop()
        upstream.close()
        downstream.close()


def test_relay_answer_deadline_returns_final_response_within_timer_f() -> None:
    """ADR-0029 decision 8: the core never answers the relayed modification —
    the in-term UPDATE still receives a final response within the bridge
    deadline (16 s, half the upstream UAC's Timer F of 32 s; asserted with the
    loose upper bound 20 s), the stack sends no provisional other than 100 for
    the non-INVITE (RFC 3261 §8.2.6.1 / RFC 4320 §4.1), and the deadline event
    carries the structured outcome."""
    _require_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    listener, capture, _trace, _call_ends = _listener_with_events(downstream.getsockname()[1])
    try:
        listener.start()
        _inbound, _outbound, upstream_ok, _addr, _outbound_call_id = _establish_call(
            listener, upstream, downstream
        )

        update1 = _in_dialog_request(
            upstream_ok, upstream.getsockname()[1], "UPDATE", 2, body=_REINVITE_OFFER_SDP
        )
        upstream.sendto(update1, (_HOST, listener.port))
        # The relayed modification reaches the core leg, which stays SILENT.
        _recv_matching(downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE "))

        started = time.monotonic()
        upstream_final, _ = _recv_matching(
            upstream,
            lambda data: (
                parse_sip_message(data)[0].startswith("SIP/2.0 500")
                and required_header(parse_sip_message(data)[1], "cseq") == "2 UPDATE"
            ),
            timeout=25.0,
        )
        elapsed = time.monotonic() - started
        assert elapsed < 20.0, elapsed

        # RFC 3261 §8.2.6.1 / RFC 4320 §4.1: no provisional other than 100 for
        # a non-INVITE (the §4.2 "processing" 100 itself is stack-generated).
        provisional = [
            event
            for event in capture.events
            if event.get("event") == "RESIP_RUNTIME_WIRE_OUT"
            and event.get("method") == "UPDATE"
            and isinstance(event.get("status"), int)
            and 100 <= event["status"] < 200
        ]
        assert all(event["status"] == 100 for event in provisional), provisional

        assert capture.wait_for(
            lambda event: (
                event.get("event") == "RESIP_RUNTIME_IN_DIALOG_RELAY_TIMEOUT"
                and event.get("method") == "UPDATE"
                and event.get("status") == 500
                and event.get("reason") == "answer_deadline_exceeded"
            )
        )
    finally:
        listener.stop()
        upstream.close()
        downstream.close()
