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

"""E16-F5 integration: the UAC leg's route_set derives from the downstream 2xx.

REQ-F-5 point 4 (RFC 3261 §12.1.2): when the downstream peer's dialog-
establishing ``200 OK`` carries ``Record-Route``, the AS's UAC (out-term) leg
must carry that Record-Route as its route set. The native bridge built it from
the wrong message — ``runtime_module.cxx`` ``buildUacLegDict`` read the AS's
own outbound INVITE (which carries no Record-Route) instead of the stored
downstream answer, so ``uac_leg.route_set`` was observed empty on the real
stack (pre-fix baseline ``testbed/contracts/sip-baseline/E16-f5-route-set/``).
The fix passes ``outboundAnswer`` (the downstream 2xx copy stored in
``onAnswer``) to ``buildRouteSetList``.

Wire shape (the E16-F5 probe wiring, two UDP peers + one FORWARD rule): the
inbound INVITE carries an S-SBC-style ``Route`` header (S1 baseline line 11)
plus one S-SBC ``Record-Route`` hop; the core peer answers with ``200 OK`` +
answer SDP + ``Record-Route``. Per-leg sources stay independent (single hop,
no ordering ambiguity):

- UAS (in-term) leg: route set from the inbound request's Record-Route
  (RFC 3261 §12.1.1; ``buildEstablishedLegDict`` reads ``h_RecordRoutes`` of
  the stored inbound INVITE). The ``Route`` header drives ingress routing only
  and never enters a route set.
- UAC (out-term) leg: route set from the downstream 2xx's Record-Route
  (RFC 3261 §12.1.2 — this fix).
"""

from __future__ import annotations

import importlib.util
import re
import socket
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

_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "two_leg_udp_peer.py"
_spec = importlib.util.spec_from_file_location("two_leg_udp_peer", _FIXTURE_PATH)
assert _spec is not None and _spec.loader is not None
_peer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_peer)
bind_udp = _peer.bind_udp
header_values = _peer.header_values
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


class DialogEstablishedCapture:
    """Thread-safe capture of the ``on_dialog_established`` payload.

    The native stack invokes the callback on its own DUM worker thread; the
    callback must never raise into the stack.
    """

    def __init__(self) -> None:
        self.event = threading.Event()
        self.payload: dict[str, Any] | None = None

    def __call__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.event.set()


def _rules(downstream_port: int) -> RuleSet:
    return RuleSet(
        rules=(
            Rule(
                rule_id="e16-f5-forward",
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


def _invite(server_port: int, caller_port: int, call_id: str) -> bytes:
    """Inbound INVITE with the S-SBC wire shape: a Route header (S1 line 11)
    pointing at the AS plus one S-SBC Record-Route hop (the UAS leg's own
    route-set source, RFC 3261 §12.1.1)."""
    branch = "z9hG4bK-" + uuid.uuid4().hex
    lines = (
        f"INVITE sip:+15558675309@{_HOST}:{server_port} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport",
        "Max-Forwards: 70",
        f"From: <sip:+15551230001@{_HOST}>;tag=e16-caller",
        f"To: <sip:+15558675309@{_HOST}>",
        f"Call-ID: {call_id}",
        "CSeq: 1 INVITE",
        f"Contact: <sip:+15551230001@{_HOST}:{caller_port}>",
        f"Route: <sip:{_HOST}:{server_port};lr>",
        f"Record-Route: <sip:{_HOST}:{caller_port};lr>",
        "Content-Type: application/sdp",
        f"Content-Length: {len(_OFFER_SDP)}",
        "",
        "",
    )
    return "\r\n".join(lines).encode("ascii") + _OFFER_SDP


def _core_200_ok(outbound_invite: bytes, core_port: int) -> bytes:
    """Core peer's dialog-establishing 200 OK: answer SDP + Record-Route."""
    _, headers = parse_sip_message(outbound_invite)
    to_value = required_header(headers, "to")
    if not re.search(r"(?:^|;)\s*tag\s*=", to_value, flags=re.IGNORECASE):
        to_value = f"{to_value};tag=e16-core"
    lines = ["SIP/2.0 200 OK"]
    lines.extend(f"Via: {via}" for via in header_values(headers, "via"))
    lines.extend(
        (
            f"From: {required_header(headers, 'from')}",
            f"To: {to_value}",
            f"Call-ID: {required_header(headers, 'call-id')}",
            f"CSeq: {required_header(headers, 'cseq')}",
            f"Record-Route: <sip:{_HOST}:{core_port};lr>",
            f"Contact: <sip:peer@{_HOST}:{core_port}>",
            "Content-Type: application/sdp",
            f"Content-Length: {len(_ANSWER_SDP)}",
            "",
            "",
        )
    )
    return "\r\n".join(lines).encode("latin-1") + _ANSWER_SDP


def _caller_ack(upstream_ok: bytes, caller_port: int) -> bytes:
    """2xx ACK on the caller leg, derived from the relayed upstream 200."""
    _, ok_headers = parse_sip_message(upstream_ok)
    contact_match = re.search(r"Contact:\s*<([^>]+)>", upstream_ok.decode("latin-1"))
    request_uri = contact_match.group(1) if contact_match else f"sip:+15558675309@{_HOST}"
    cseq = required_header(ok_headers, "cseq").split()[0]
    lines = [
        f"ACK {request_uri} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch=z9hG4bK-ack-{cseq};rport",
        "Max-Forwards: 70",
        f"From: {required_header(ok_headers, 'from')}",
        f"To: {required_header(ok_headers, 'to')}",
        f"Call-ID: {required_header(ok_headers, 'call-id')}",
        f"CSeq: {cseq} ACK",
        "Content-Length: 0",
        "",
        "",
    ]
    return "\r\n".join(lines).encode("ascii")


def _recv_matching(
    sock: socket.socket, predicate: Any, timeout: float = _TIMEOUT
) -> tuple[bytes, Any]:
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            pytest.fail("timed out waiting for matching SIP message")
        sock.settimeout(remaining)
        data, address = sock.recvfrom(65535)
        if predicate(data):
            return data, address


def test_uac_leg_route_set_derives_from_downstream_2xx_record_route() -> None:
    """REQ-F-5 point 4 (RFC 3261 §12.1.2): the UAC leg's route_set carries the
    downstream 200 OK's Record-Route; the UAS leg keeps its own source (the
    inbound request's Record-Route, §12.1.1) and is unaffected by the fix."""
    require_resip_runtime_extension()
    upstream = bind_udp("upstream")
    downstream = bind_udp("downstream")
    caller_port = upstream.getsockname()[1]
    core_port = downstream.getsockname()[1]
    capture = DialogEstablishedCapture()
    listener = ResipRuntimeListener(_gate(), _rules(core_port), on_dialog_established=capture)
    try:
        listener.start()
        call_id = f"e16-f5-route-set-{uuid.uuid4()}@{_HOST}"
        inbound_invite = _invite(listener.port, caller_port, call_id)
        upstream.sendto(inbound_invite, (_HOST, listener.port))

        outbound_invite, dum_addr = _recv_matching(
            downstream, lambda data: parse_sip_message(data)[0].startswith("INVITE ")
        )
        downstream.sendto(_core_200_ok(outbound_invite, core_port), dum_addr)

        upstream_ok, _ = _recv_matching(
            upstream, lambda data: parse_sip_message(data)[0].startswith("SIP/2.0 200")
        )
        upstream.sendto(_caller_ack(upstream_ok, caller_port), (_HOST, listener.port))

        assert capture.event.wait(_TIMEOUT), "the on_dialog_established callback did not fire"
        payload = capture.payload
        assert payload is not None
        assert "uac_leg" in payload, payload

        # THE FIX: the UAC leg's route set is the downstream 200's Record-Route
        # (reSIProcate Uri::toString() form, no angle brackets), not the empty
        # set of the AS's own outbound INVITE (the pre-fix observation).
        uac_leg = payload["uac_leg"]
        assert uac_leg["route_set"] == [f"sip:{_HOST}:{core_port};lr"], uac_leg

        # The UAS leg keeps its independent source: the inbound request's
        # Record-Route (§12.1.1) — not the downstream answer's, and never the
        # ingress Route header.
        assert payload["route_set"] == [f"sip:{_HOST}:{caller_port};lr"], payload
    finally:
        listener.stop()
        upstream.close()
        downstream.close()
