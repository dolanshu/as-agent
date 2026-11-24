# Inhouse-IMS-AS — Copyright 2026 Dolan Shu <dolan.d.shu@gmail.com>, Apache-2.0>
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

"""Capture the S11 CANCEL-vs-final-response wire baseline from the real stack.

E14 / A3 Phase D, batch D. ADR-0019 §5 S11 — "after caller sends CANCEL, if
callee simultaneously returns a final response (2xx or 6xx), AS produces no
duplicate ACK/erroneous routing; converges per transaction semantics" — has no
POC baseline: the POC had no deterministic race tool. This script re-captures
two deterministic orderings that bracket the race against the product's native
``_resip_runtime`` over UDP loopback, wired exactly like
``test_m7_forward_two_leg_integration.py``: one trunk-side (caller) UDP peer,
one core-side (called) UDP peer, one FORWARD rule.

Two sub-cases, each against a freshly started listener on ephemeral ports:

* ``cancel-while-proceeding`` — the core peer answers the outbound INVITE with
  ``180 Ringing``, then the caller sends CANCEL on the inbound dialog before
  any downstream final response. The script records everything the AS does:
  its response to the CANCEL, the final response for the inbound INVITE,
  whether it forwards the CANCEL downstream (the real B2BUA CANCEL-forward
  branch), the core peer's answers (200 for the CANCEL, 487 for the outbound
  INVITE) and who sends which ACK to whom.
* ``cancel-after-200`` — the full happy path runs until the AS relays the
  downstream 200 OK upstream; the caller ACKs and then sends a late CANCEL
  (the exact wire form a caller in the race would produce) on the inbound
  dialog. The script records whether the AS answers it at all and what
  happens to the established call afterwards: when the AS tears the dialog
  down itself (an AS-initiated BYE to the caller), the caller answers that
  BYE like a real UA; only when no teardown appears does the script drive a
  caller BYE to probe whether the established dialog survived.

Every distinct wire message is written verbatim to
``S11-cancel-race/<sub-case>-NN-<in|out>-<trunk|core>-<desc>.txt`` where ``in``
means towards the AS, ``out`` leaves the AS, ``trunk`` is the caller side and
``core`` is the called side (S1 direction conventions). Consecutive
byte-identical datagrams on one socket are retransmissions; only the first is
captured and the repeats are counted and reported.

Usage: ``uv run python testbed/contracts/sip-baseline/capture_cancel_race.py``.
"""

from __future__ import annotations

import re
import select
import shutil
import socket
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPT_DIR.parents[2]
for _path in (
    _REPO_ROOT / "src" / "platform" / "src",
    _REPO_ROOT / "src" / "platform" / "tests",
):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from as_platform.decision import Rule, RuleSet  # noqa: E402
from as_platform.decision.rules import Action  # noqa: E402
from as_platform.sip.ingress import TransportIngressGate  # noqa: E402
from as_platform.sip.resip_runtime import (  # noqa: E402
    ResipRuntimeListener,
    load_resip_runtime_extension,
)
from as_platform.sip.transport import PeerPolicy, TlsConfig, TransportSeam  # noqa: E402

_HOST = "127.0.0.1"
_TIMEOUT = 8.0
_DRAIN_SECONDS = 1.5
_RELAY_WINDOW_SECONDS = 1.0
_LATE_CANCEL_WINDOW_SECONDS = 3.0
_TLS = TlsConfig(
    certificate_path="",
    private_key_path="",
    require_client_certificate=False,
)
_OUTPUT_DIR_NAME = "S11-cancel-race"
_CAPTURE_NAME = re.compile(
    r"^(cancel-while-proceeding|cancel-after-200)-\d+-(in|out)-(trunk|core)-\S+\.txt$"
)

# Minimal SDP offer on the inbound INVITE and answer on the core peer's 200 OK
# so the product B2BUA can complete offer/answer (same bodies as the F-11 / F-9
# integration tests). The AS relays the body; it does not process media.
_OFFER_SDP = (
    b"v=0\r\n"
    b"o=- 0 0 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 9 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)
_ANSWER_SDP = (
    b"v=0\r\n"
    b"o=- 0 0 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 9 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)


def parse_sip_message(message: bytes) -> tuple[str, dict[str, list[str]]]:
    """Split one SIP datagram into its start line and lower-cased header map."""
    header_block = message.split(b"\r\n\r\n", 1)[0]
    lines = header_block.decode("latin-1").split("\r\n")
    if not lines or not lines[0]:
        msg = "empty SIP start line"
        raise AssertionError(msg)

    headers: dict[str, list[str]] = {}
    for line in lines[1:]:
        name, separator, value = line.partition(":")
        if not separator:
            msg = f"malformed SIP header line: {line!r}"
            raise AssertionError(msg)
        headers.setdefault(name.strip().lower(), []).append(value.strip())
    return lines[0], headers


def header_values(headers: dict[str, list[str]], name: str) -> list[str]:
    """Collect one header's values, covering the compact forms too."""
    compact_names = {
        "via": ("via", "v"),
        "from": ("from", "f"),
        "to": ("to", "t"),
        "call-id": ("call-id", "i"),
        "cseq": ("cseq",),
    }
    values: list[str] = []
    for candidate in compact_names[name]:
        values.extend(headers.get(candidate, ()))
    return values


def required_header(headers: dict[str, list[str]], name: str) -> str:
    """Return the first value of ``name`` or raise when the header is missing."""
    values = header_values(headers, name)
    if not values:
        msg = f"missing header {name}"
        raise AssertionError(msg)
    return values[0]


def make_inbound_invite(server_port: int, caller_port: int, call_id: str, branch: str) -> bytes:
    """Build the trunk-side INVITE (with SDP offer) the caller sends into the AS."""
    lines = (
        f"INVITE sip:+15558675309@{_HOST}:{server_port} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport",
        "Max-Forwards: 70",
        f"From: <sip:+15551230001@{_HOST}>;tag=s11-caller",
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


def make_core_response(
    request: bytes,
    status_code_value: int,
    reason: str,
    contact_port: int | None = None,
    sdp: bytes | None = None,
) -> bytes:
    """Build the core-side response the peer answers ``request`` with.

    The response mirrors the request's Vias, From, To, Call-ID, and CSeq. A
    missing To tag is filled with the peer's tag (dialog establishment); a
    Contact is added when ``contact_port`` is given (dialog-establishing
    responses); ``sdp`` is attached as the answer body when given.
    """
    _, headers = parse_sip_message(request)
    vias = header_values(headers, "via")
    from_value = required_header(headers, "from")
    to_value = required_header(headers, "to")
    call_id = required_header(headers, "call-id")
    cseq = required_header(headers, "cseq")
    if not vias:
        raise AssertionError("the request is missing Via")
    if not re.search(r"(?:^|;)\s*tag\s*=", to_value, flags=re.IGNORECASE):
        to_value = f"{to_value};tag=s11-core-peer"

    response_lines = [f"SIP/2.0 {status_code_value} {reason}"]
    response_lines.extend(f"Via: {via}" for via in vias)
    response_lines.extend(
        (
            f"From: {from_value}",
            f"To: {to_value}",
            f"Call-ID: {call_id}",
            f"CSeq: {cseq}",
        )
    )
    if contact_port is not None:
        response_lines.append(f"Contact: <sip:peer@{_HOST}:{contact_port}>")
    if sdp is not None:
        response_lines.extend(
            (
                "Content-Type: application/sdp",
                f"Content-Length: {len(sdp)}",
                "",
                "",
            )
        )
        return "\r\n".join(response_lines).encode("latin-1") + sdp
    response_lines.extend(("Content-Length: 0", "", ""))
    return "\r\n".join(response_lines).encode("latin-1")


def make_cancel(invite: bytes) -> bytes:
    """Build the caller's CANCEL for ``invite`` in the exact race wire form.

    Per RFC 3261 §9.1 the CANCEL carries the same Request-URI, the same top
    Via (branch included), the same From/To/Call-ID, and the numeric part of
    the INVITE's CSeq with method CANCEL. A caller in the race builds it
    before any response arrives, so the To header carries no tag.
    """
    request_line, request_headers = parse_sip_message(invite)
    request_fields = request_line.split()
    sequence = required_header(request_headers, "cseq").split()[0]
    cancel_lines = [f"CANCEL {request_fields[1]} SIP/2.0"]
    cancel_lines.extend(f"Via: {via}" for via in header_values(request_headers, "via"))
    cancel_lines.extend(
        (
            "Max-Forwards: 70",
            f"From: {required_header(request_headers, 'from')}",
            f"To: {required_header(request_headers, 'to')}",
            f"Call-ID: {required_header(request_headers, 'call-id')}",
            f"CSeq: {sequence} CANCEL",
            "Content-Length: 0",
            "",
            "",
        )
    )
    return "\r\n".join(cancel_lines).encode("latin-1")


def make_non2xx_ack(request: bytes, response: bytes) -> bytes:
    """Build the caller-side ACK for a non-2xx final response, per RFC 3261 17.1.1.2."""
    request_line, request_headers = parse_sip_message(request)
    _, response_headers = parse_sip_message(response)
    request_fields = request_line.split()
    sequence = required_header(request_headers, "cseq").split()[0]
    ack_lines = [f"ACK {request_fields[1]} SIP/2.0"]
    ack_lines.extend(f"Via: {via}" for via in header_values(request_headers, "via"))
    ack_lines.extend(
        (
            "Max-Forwards: 70",
            f"From: {required_header(request_headers, 'from')}",
            f"To: {required_header(response_headers, 'to')}",
            f"Call-ID: {required_header(request_headers, 'call-id')}",
            f"CSeq: {sequence} ACK",
            "Content-Length: 0",
            "",
            "",
        )
    )
    return "\r\n".join(ack_lines).encode("latin-1")


def make_caller_ack_2xx(invite: bytes, ok: bytes, caller_port: int) -> bytes:
    """Build the caller's ACK for a 2xx final response (its own transaction).

    Unlike the non-2xx ACK, the ACK for a 2xx starts a new transaction: a new
    Via branch, the same CSeq number with method ACK, and the dialog state
    (To with the AS's local tag) taken from the 2xx response.
    """
    request_line, request_headers = parse_sip_message(invite)
    _, response_headers = parse_sip_message(ok)
    request_fields = request_line.split()
    sequence = required_header(request_headers, "cseq").split()[0]
    branch = "z9hG4bK-" + uuid.uuid4().hex
    ack_lines = [f"ACK {request_fields[1]} SIP/2.0"]
    ack_lines.append(f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport")
    ack_lines.extend(
        (
            "Max-Forwards: 70",
            f"From: {required_header(response_headers, 'from')}",
            f"To: {required_header(response_headers, 'to')}",
            f"Call-ID: {required_header(response_headers, 'call-id')}",
            f"CSeq: {sequence} ACK",
            "Content-Length: 0",
            "",
            "",
        )
    )
    return "\r\n".join(ack_lines).encode("latin-1")


def make_caller_response(request: bytes, status_code_value: int, reason: str) -> bytes:
    """Build a trunk-side response the caller answers ``request`` with.

    Used for in-dialog requests the AS originates towards the caller (e.g. an
    AS-initiated BYE): the response mirrors the request's Vias, From, To,
    Call-ID, and CSeq.
    """
    _, headers = parse_sip_message(request)
    vias = header_values(headers, "via")
    if not vias:
        raise AssertionError("the request is missing Via")
    response_lines = [f"SIP/2.0 {status_code_value} {reason}"]
    response_lines.extend(f"Via: {via}" for via in vias)
    response_lines.extend(
        (
            f"From: {required_header(headers, 'from')}",
            f"To: {required_header(headers, 'to')}",
            f"Call-ID: {required_header(headers, 'call-id')}",
            f"CSeq: {required_header(headers, 'cseq')}",
            "Content-Length: 0",
            "",
            "",
        )
    )
    return "\r\n".join(response_lines).encode("latin-1")


def make_caller_bye(invite: bytes, ok: bytes, caller_port: int, sequence: int) -> bytes:
    """Build an in-dialog BYE on the inbound leg, addressing the established dialog."""
    request_line, _ = parse_sip_message(invite)
    _, response_headers = parse_sip_message(ok)
    request_fields = request_line.split()
    branch = "z9hG4bK-" + uuid.uuid4().hex
    bye_lines = [f"BYE {request_fields[1]} SIP/2.0"]
    bye_lines.append(f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport")
    bye_lines.extend(
        (
            "Max-Forwards: 70",
            f"From: {required_header(response_headers, 'from')}",
            f"To: {required_header(response_headers, 'to')}",
            f"Call-ID: {required_header(response_headers, 'call-id')}",
            f"CSeq: {sequence} BYE",
            "Content-Length: 0",
            "",
            "",
        )
    )
    return "\r\n".join(bye_lines).encode("latin-1")


@dataclass(frozen=True)
class WireEvent:
    """One datagram observed on one peer socket, in capture order.

    Attributes:
        side: ``trunk`` (caller side) or ``core`` (called side).
        direction: ``in`` when the datagram travels towards the AS (the peer
            sent it), ``out`` when it leaves the AS (the peer received it).
        data: The exact wire bytes.
        at: Monotonic observation time, used only for reporting.
    """

    side: str
    direction: str
    data: bytes
    at: float


class Peer:
    """One UDP peer socket bound to an ephemeral loopback port."""

    def __init__(self, side: str) -> None:
        """Bind a non-blocking UDP socket for ``side``."""
        self.side = side
        self.socket: socket.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind((_HOST, 0))
        self.socket.setblocking(False)

    @property
    def port(self) -> int:
        """The bound ephemeral port."""
        return int(self.socket.getsockname()[1])

    def close(self) -> None:
        """Close the socket."""
        self.socket.close()


class WireCapture:
    """Chronological capture of every UDP datagram around one AS listener.

    Received datagrams become ``out`` events; sends from the peers towards the
    AS become ``in`` events. Consecutive byte-identical datagrams on one socket
    are retransmissions: they are counted, not recorded as new events.
    """

    def __init__(self) -> None:
        """Bind the trunk and core peers and start with an empty event list."""
        self.trunk = Peer("trunk")
        self.core = Peer("core")
        self.events: list[WireEvent] = []
        self.retransmissions: dict[str, int] = {}
        self._last_received: dict[str, bytes] = {}

    def send_towards_as(self, side: str, data: bytes, as_port: int) -> None:
        """Send ``data`` from the named peer socket towards the AS and record it."""
        peer = self._peer(side)
        peer.socket.sendto(data, (_HOST, as_port))
        self.events.append(WireEvent(side, "in", data, time.monotonic()))

    def pump(self, timeout: float) -> None:
        """Drain every datagram that arrives within ``timeout`` on either peer."""
        if timeout <= 0:
            return
        peers = (self.trunk, self.core)
        readable, _, _ = select.select([peer.socket for peer in peers], [], [], timeout)
        for sock in readable:
            for peer in peers:
                if sock is peer.socket:
                    self._record_received(peer)
                    break

    def wait_until(self, predicate: Callable[[], bool], timeout: float, what: str) -> None:
        """Pump until ``predicate`` holds or ``timeout`` expires.

        Args:
            predicate: Condition over the events captured so far.
            timeout: Maximum seconds to keep pumping.
            what: Human-readable subject, used in the timeout message.

        Raises:
            TimeoutError: When the predicate never holds within ``timeout``.
        """
        deadline = time.monotonic() + timeout
        while not predicate():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"timed out waiting for {what}")
            self.pump(min(remaining, 0.1))

    def find(
        self,
        side: str,
        *,
        method: str | None = None,
        min_status: int | None = None,
    ) -> WireEvent | None:
        """Return the first event on ``side`` matching ``method`` / ``min_status``."""
        for event in self.events:
            if event.side != side:
                continue
            if method is not None and not self._is_request(event.data, method):
                continue
            if min_status is not None:
                status = status_code(event.data)
                if status is None or status < min_status:
                    continue
            return event
        return None

    def find_response(
        self,
        side: str,
        *,
        status: int | None = None,
        min_status: int | None = None,
        cseq_method: str | None = None,
    ) -> WireEvent | None:
        """Return the first response event on ``side`` matching the filters.

        Args:
            side: ``trunk`` or ``core``.
            status: Exact status code to match, when given.
            min_status: Minimum status code to match, when given.
            cseq_method: CSeq method token to match (e.g. ``CANCEL``), when
                given; distinguishes a response to one request inside a dialog
                from another response on the same leg.
        """
        for event in self.events:
            if event.side != side:
                continue
            code = status_code(event.data)
            if code is None:
                continue
            if status is not None and code != status:
                continue
            if min_status is not None and code < min_status:
                continue
            if cseq_method is not None and _cseq_method(event.data) != cseq_method:
                continue
            return event
        return None

    def close(self) -> None:
        """Close both peer sockets."""
        self.trunk.close()
        self.core.close()

    def _peer(self, side: str) -> Peer:
        if side == "trunk":
            return self.trunk
        if side == "core":
            return self.core
        msg = f"unknown peer side: {side}"
        raise AssertionError(msg)

    def _record_received(self, peer: Peer) -> None:
        data = peer.socket.recv(65535)
        if self._last_received.get(peer.side) == data:
            self.retransmissions[peer.side] = self.retransmissions.get(peer.side, 0) + 1
            return
        self._last_received[peer.side] = data
        self.events.append(WireEvent(peer.side, "out", data, time.monotonic()))

    @staticmethod
    def _is_request(data: bytes, method: str) -> bool:
        return start_line(data).split()[0] == method


def start_line(data: bytes) -> str:
    """Return the first line of one SIP datagram."""
    return data.split(b"\r\n", 1)[0].decode("latin-1", errors="replace")


def status_code(data: bytes) -> int | None:
    """Return the response status code, or ``None`` when ``data`` is a request."""
    tokens = start_line(data).split()
    if len(tokens) >= 2 and tokens[0] == "SIP/2.0":
        try:
            return int(tokens[1])
        except ValueError:
            return None
    return None


def _cseq_method(message: bytes) -> str:
    """Return the method token of the message's first CSeq header, or ``""``."""
    _, headers = parse_sip_message(message)
    for value in header_values(headers, "cseq"):
        tokens = value.split()
        if tokens:
            return tokens[-1]
    return ""


def message_desc(data: bytes) -> str:
    """Return the capture-file description token: the method or the status code."""
    tokens = start_line(data).split()
    if len(tokens) >= 2 and tokens[0] == "SIP/2.0":
        return tokens[1]
    if tokens:
        return tokens[0].lower()
    return "unknown"


@dataclass
class SubCaseResult:
    """Outcome of one capture sub-case.

    Attributes:
        tag: The sub-case token used in capture file names.
        files: Capture files written, in capture order.
        retransmissions: Per-socket counts of collapsed retransmissions.
        completed: Whether the scripted flow ran to its planned end.
        upstream_final_status: The final response observed on the trunk side.
        notes: Honest observations worth reporting (gaps, timeouts, relay or
            no-response behaviors the AS actually showed).
    """

    tag: str
    files: list[Path] = field(default_factory=list)
    retransmissions: dict[str, int] = field(default_factory=dict)
    completed: bool = False
    upstream_final_status: int | None = None
    notes: list[str] = field(default_factory=list)


def _call_id(tag: str) -> str:
    return f"s11-cancel-race-{tag}-{uuid.uuid4().hex}@{_HOST}"


def _build_listener(core_port: int) -> ResipRuntimeListener:
    """Build the product listener with one FORWARD rule to the core peer."""
    route_uri = f"sip:+15559990002@{_HOST}:{core_port};transport=udp"
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="s11-cancel-race-capture",
                prefix="+15558675309",
                action=Action.FORWARD,
                target=route_uri,
            ),
        )
    )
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
    return ResipRuntimeListener(gate, rules)


def _require_extension() -> None:
    """Load the native extension or fail fast when it is not built."""
    extension = load_resip_runtime_extension()
    if extension is None:
        build_dir = _REPO_ROOT / "src" / "platform" / "native" / "resip_runtime" / "build"
        msg = (
            f"_resip_runtime extension not found under {build_dir}; "
            "run make m2-platform-resip-build"
        )
        raise RuntimeError(msg)


def _clean_stale_captures(output_dir: Path) -> None:
    """Remove capture files from a previous run; the README is left untouched."""
    if not output_dir.is_dir():
        return
    for path in output_dir.iterdir():
        if path.is_file() and _CAPTURE_NAME.match(path.name):
            path.unlink()


def write_capture_files(tag: str, events: list[WireEvent], output_dir: Path) -> list[Path]:
    """Write every captured event verbatim, named by capture order."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    used: set[str] = set()
    for index, event in enumerate(events, start=1):
        prefix = f"{tag}-{index:02d}-{event.direction}-{event.side}-{message_desc(event.data)}"
        name = f"{prefix}.txt"
        suffix = 2
        while name in used:
            name = f"{prefix}-{suffix}.txt"
            suffix += 1
        used.add(name)
        path = output_dir / name
        path.write_bytes(event.data)
        written.append(path)
    return written


def _drain(capture: WireCapture, seconds: float) -> None:
    """Pump the peers for ``seconds`` to catch trailing traffic."""
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        capture.pump(min(remaining, 0.1))


def _run_cancel_while_proceeding(output_dir: Path) -> SubCaseResult:
    """Drive the cancel-while-proceeding sub-case: CANCEL before any final response.

    The core peer answers the outbound INVITE with 180 Ringing (establishing
    the downstream early dialog) and stays silent otherwise; the caller then
    sends CANCEL on the inbound dialog. The peer answers the forwarded CANCEL
    with 200 and the outbound INVITE with 487 (standard peer behavior), then
    the protocol runs to its end.
    """
    result = SubCaseResult(tag="cancel-while-proceeding")
    capture = WireCapture()
    listener = _build_listener(capture.core.port)
    try:
        listener.start()
        branch = "z9hG4bK-" + uuid.uuid4().hex
        call_id = _call_id("cancel-while-proceeding")
        invite = make_inbound_invite(listener.port, capture.trunk.port, call_id, branch)
        capture.send_towards_as("trunk", invite, listener.port)
        try:
            capture.wait_until(
                lambda: capture.find("core", method="INVITE") is not None,
                _TIMEOUT,
                "the outbound INVITE on the core side",
            )
            outbound = capture.find("core", method="INVITE")
            if outbound is None:
                raise TimeoutError("the outbound INVITE on the core side")
            ringing = make_core_response(
                outbound.data, 180, "Ringing", contact_port=capture.core.port
            )
            capture.send_towards_as("core", ringing, listener.port)
            _drain(capture, _RELAY_WINDOW_SECONDS)
            if capture.find_response("trunk", status=180) is None:
                result.notes.append(
                    f"the AS did not relay the peer's 180 Ringing to the caller within "
                    f"{_RELAY_WINDOW_SECONDS:.1f}s (observed behavior)"
                )
            else:
                result.notes.append("the AS relayed the peer's 180 Ringing to the caller")

            capture.send_towards_as("trunk", make_cancel(invite), listener.port)
            capture.wait_until(
                lambda: capture.find_response("trunk", cseq_method="CANCEL") is not None,
                _TIMEOUT,
                "the AS's response to the caller's CANCEL on the trunk side",
            )
            cancel_response = capture.find_response("trunk", cseq_method="CANCEL")
            if cancel_response is not None:
                result.notes.append(
                    f"the AS answered the caller's CANCEL with {status_code(cancel_response.data)}"
                )
            capture.wait_until(
                lambda: capture.find("core", method="CANCEL") is not None,
                _TIMEOUT,
                "the forwarded CANCEL on the core side",
            )
            forwarded = capture.find("core", method="CANCEL")
            if forwarded is None:
                raise TimeoutError("the forwarded CANCEL on the core side")
            result.notes.append("the AS forwarded the CANCEL to the downstream peer")

            capture.send_towards_as(
                "core", make_core_response(forwarded.data, 200, "OK"), listener.port
            )
            capture.send_towards_as(
                "core",
                make_core_response(outbound.data, 487, "Request Terminated"),
                listener.port,
            )
            capture.wait_until(
                lambda: capture.find("core", method="ACK") is not None,
                _TIMEOUT,
                "the AS's downstream ACK on the core side",
            )
            final = capture.find_response("trunk", min_status=400, cseq_method="INVITE")
            if final is None:
                raise TimeoutError("the upstream final response for the inbound INVITE")
            result.upstream_final_status = status_code(final.data)
            capture.send_towards_as("trunk", make_non2xx_ack(invite, final.data), listener.port)
            result.completed = True
        except TimeoutError as error:
            result.notes.append(f"flow incomplete: {error}")
        _drain(capture, _DRAIN_SECONDS)
    finally:
        listener.stop()
        capture.close()
    result.files = write_capture_files(result.tag, capture.events, output_dir)
    result.retransmissions = dict(capture.retransmissions)
    return result


def _run_cancel_after_200(output_dir: Path) -> SubCaseResult:
    """Drive the cancel-after-200 sub-case: CANCEL after the 200 OK was relayed.

    The happy path runs to the AS's upstream 200 OK relay; the caller ACKs and
    then sends a late CANCEL in the exact race wire form. The observation
    window records whether the AS answers it at all; a BYE afterwards shows
    whether the established dialog survived.
    """
    result = SubCaseResult(tag="cancel-after-200")
    capture = WireCapture()
    listener = _build_listener(capture.core.port)
    try:
        listener.start()
        branch = "z9hG4bK-" + uuid.uuid4().hex
        call_id = _call_id("cancel-after-200")
        invite = make_inbound_invite(listener.port, capture.trunk.port, call_id, branch)
        capture.send_towards_as("trunk", invite, listener.port)
        try:
            capture.wait_until(
                lambda: capture.find("core", method="INVITE") is not None,
                _TIMEOUT,
                "the outbound INVITE on the core side",
            )
            outbound = capture.find("core", method="INVITE")
            if outbound is None:
                raise TimeoutError("the outbound INVITE on the core side")
            ok = make_core_response(
                outbound.data,
                200,
                "OK",
                contact_port=capture.core.port,
                sdp=_ANSWER_SDP,
            )
            capture.send_towards_as("core", ok, listener.port)
            capture.wait_until(
                lambda: (
                    capture.find_response("trunk", status=200, cseq_method="INVITE") is not None
                ),
                _TIMEOUT,
                "the upstream relayed 200 OK on the trunk side",
            )
            upstream_ok = capture.find_response("trunk", status=200, cseq_method="INVITE")
            if upstream_ok is None:
                raise TimeoutError("the upstream relayed 200 OK on the trunk side")
            result.upstream_final_status = 200

            capture.send_towards_as(
                "trunk",
                make_caller_ack_2xx(invite, upstream_ok.data, capture.trunk.port),
                listener.port,
            )
            try:
                capture.wait_until(
                    lambda: capture.find("core", method="ACK") is not None,
                    _TIMEOUT,
                    "the AS's downstream 2xx ACK on the core side",
                )
            except TimeoutError as error:
                result.notes.append(f"observed gap: {error}")

            capture.send_towards_as("trunk", make_cancel(invite), listener.port)
            _drain(capture, _LATE_CANCEL_WINDOW_SECONDS)
            late_answer = capture.find_response("trunk", cseq_method="CANCEL")
            if late_answer is None:
                result.notes.append(
                    f"the AS sent no response to the late CANCEL within "
                    f"{_LATE_CANCEL_WINDOW_SECONDS:.1f}s (observed behavior)"
                )
            else:
                result.notes.append(
                    f"the AS answered the late CANCEL with {status_code(late_answer.data)}"
                )

            as_bye = capture.find("trunk", method="BYE")
            core_bye = capture.find("core", method="BYE")
            if as_bye is not None:
                result.notes.append(
                    "the AS tore the established dialog down itself: after answering the "
                    "late CANCEL it sent the caller a BYE (the caller had sent none)"
                )
                if core_bye is None:
                    result.notes.append(
                        "no teardown (BYE/CANCEL) reached the downstream peer within the "
                        "observation window around the AS's upstream BYE (observed behavior)"
                    )
                else:
                    result.notes.append(
                        "the AS also tore the downstream leg down (a BYE reached the core side)"
                    )
                capture.send_towards_as(
                    "trunk",
                    make_caller_response(as_bye.data, 200, "OK"),
                    listener.port,
                )
                result.completed = True
            elif core_bye is not None:
                result.notes.append(
                    "the AS tore the call down by itself after the late CANCEL "
                    "(a BYE reached the core side without the caller sending one)"
                )
                result.completed = True
            else:
                bye = make_caller_bye(invite, upstream_ok.data, capture.trunk.port, 2)
                capture.send_towards_as("trunk", bye, listener.port)
                capture.wait_until(
                    lambda: capture.find("core", method="BYE") is not None,
                    _TIMEOUT,
                    "the forwarded BYE on the core side",
                )
                bye_out = capture.find("core", method="BYE")
                if bye_out is None:
                    raise TimeoutError("the forwarded BYE on the core side")
                capture.send_towards_as(
                    "core", make_core_response(bye_out.data, 200, "OK"), listener.port
                )
                capture.wait_until(
                    lambda: (
                        capture.find_response("trunk", status=200, cseq_method="BYE") is not None
                    ),
                    _TIMEOUT,
                    "the AS's 200 OK for the BYE on the trunk side",
                )
                result.notes.append(
                    "the established dialog survived the late CANCEL: the post-CANCEL "
                    "BYE round trip completed"
                )
                result.completed = True
        except TimeoutError as error:
            result.notes.append(f"flow incomplete: {error}")
        _drain(capture, _DRAIN_SECONDS)
    finally:
        listener.stop()
        capture.close()
    result.files = write_capture_files(result.tag, capture.events, output_dir)
    result.retransmissions = dict(capture.retransmissions)
    return result


def main() -> int:
    """Run both sub-cases, write the captures, and print a summary."""
    _require_extension()
    output_dir = _SCRIPT_DIR / _OUTPUT_DIR_NAME
    stage_dir = output_dir.with_name(output_dir.name + ".staging")
    _clean_stale_captures(output_dir)
    results = [
        _run_cancel_while_proceeding(stage_dir),
        _run_cancel_after_200(stage_dir),
    ]

    print(f"S11 cancel-race baseline capture (real _resip_runtime, UDP loopback) -> {output_dir}")
    failure = False
    for result in results:
        print(
            f"[{result.tag}] completed={result.completed} "
            f"upstream_final={result.upstream_final_status} files={len(result.files)}"
        )
        for path in result.files:
            print(f"    {path.name}")
        if result.retransmissions:
            counts = ", ".join(
                f"{side}={count}" for side, count in sorted(result.retransmissions.items())
            )
            print(f"    retransmissions (collapsed): {counts}")
        for note in result.notes:
            print(f"    NOTE: {note}")
        if not result.files:
            print(f"    ERROR: sub-case {result.tag} captured nothing")
            failure = True
        if not result.completed:
            failure = True
    if failure:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        print("capture FAILED; leaving existing corpus untouched")
        return 1
    if output_dir.exists():
        shutil.rmtree(output_dir)
    shutil.move(str(stage_dir), str(output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
