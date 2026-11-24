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

"""Capture the S10 non-2xx wire baseline from the real ``_resip_runtime`` stack.

E14 / A3 Phase D, batch C. The POC never constructed the non-2xx branch
(``ReturnUas`` only drove 200 OK flows), so scenario S10 has no baseline. This
script re-captures it against the product's native reSIProcate runtime over UDP
loopback, wired exactly like ``test_m7_forward_two_leg_integration.py``: one
trunk-side (caller) UDP peer, one core-side (called) UDP peer, one FORWARD rule.

Three sub-cases, each against a freshly started listener on ephemeral ports:

* ``486`` — the core peer answers ``SIP/2.0 486 Busy Here``.
* ``480`` — the core peer answers ``SIP/2.0 480 Temporarily Unavailable``.
* ``408`` — the core peer receives the outbound INVITE and never answers; the
  script observes for a bounded window and records whatever the AS actually
  does. If the AS emits no final response upstream, that is an observed gap:
  it is reported and recorded in the README, never fabricated.

Every distinct wire message is written verbatim to
``S10-non-2xx-branch/<status>-NN-<in|out>-<trunk|core>-<desc>.txt`` where ``in``
means towards the AS, ``out`` leaves the AS, ``trunk`` is the caller side and
``core`` is the called side (S1 direction conventions). Consecutive
byte-identical datagrams on one socket are retransmissions; only the first is
captured and the repeats are counted and reported.

Usage: ``uv run python testbed/contracts/sip-baseline/capture_non2xx.py``.
"""

from __future__ import annotations

import re
import select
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
_TLS = TlsConfig(
    certificate_path="",
    private_key_path="",
    require_client_certificate=False,
)
_OUTPUT_DIR_NAME = "S10-non-2xx-branch"
_CAPTURE_NAME = re.compile(r"^(486|480|408)-\d+-(in|out)-(trunk|core)-\S+\.txt$")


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


def make_inbound_invite(server_port: int, caller_port: int, call_id: str) -> bytes:
    """Build the trunk-side INVITE the caller sends into the AS."""
    branch = "z9hG4bK-" + uuid.uuid4().hex
    lines = (
        f"INVITE sip:+15558675309@{_HOST}:{server_port} SIP/2.0",
        f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport",
        "Max-Forwards: 70",
        f"From: <sip:+15551230001@{_HOST}>;tag=s10-caller",
        f"To: <sip:+15558675309@{_HOST}>",
        f"Call-ID: {call_id}",
        "CSeq: 1 INVITE",
        f"Contact: <sip:+15551230001@{_HOST}:{caller_port}>",
        "Content-Length: 0",
        "",
        "",
    )
    return "\r\n".join(lines).encode("ascii")


def make_non2xx_response(request: bytes, status_code: int, reason: str) -> bytes:
    """Build the core-side non-2xx final response the peer answers ``request`` with."""
    _, headers = parse_sip_message(request)
    vias = header_values(headers, "via")
    from_value = required_header(headers, "from")
    to_value = required_header(headers, "to")
    call_id = required_header(headers, "call-id")
    cseq = required_header(headers, "cseq")
    if not vias:
        raise AssertionError("outbound INVITE is missing Via")
    if not re.search(r"(?:^|;)\s*tag\s*=", to_value, flags=re.IGNORECASE):
        to_value = f"{to_value};tag=s10-core-peer"

    response_lines = [f"SIP/2.0 {status_code} {reason}"]
    response_lines.extend(f"Via: {via}" for via in vias)
    response_lines.extend(
        (
            f"From: {from_value}",
            f"To: {to_value}",
            f"Call-ID: {call_id}",
            f"CSeq: {cseq}",
            "Content-Length: 0",
            "",
            "",
        )
    )
    return "\r\n".join(response_lines).encode("latin-1")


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
        tag: The status token used in capture file names (``486``/``480``/``408``).
        files: Capture files written, in capture order.
        retransmissions: Per-socket counts of collapsed retransmissions.
        completed: Whether the scripted flow ran to its planned end.
        upstream_final_status: The final response observed on the trunk side.
        notes: Honest observations worth reporting (gaps, timeouts).
    """

    tag: str
    files: list[Path] = field(default_factory=list)
    retransmissions: dict[str, int] = field(default_factory=dict)
    completed: bool = False
    upstream_final_status: int | None = None
    notes: list[str] = field(default_factory=list)


def _call_id(tag: str) -> str:
    return f"s10-non2xx-{tag}-{uuid.uuid4().hex}@{_HOST}"


def _build_listener(core_port: int) -> ResipRuntimeListener:
    """Build the product listener with one FORWARD rule to the core peer."""
    route_uri = f"sip:+15559990002@{_HOST}:{core_port};transport=udp"
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="s10-non2xx-capture",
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


def _run_response_sub_case(
    tag: str, status_code_value: int, reason: str, output_dir: Path
) -> SubCaseResult:
    """Drive one 486/480 sub-case: downstream non-2xx answered, flow completed."""
    result = SubCaseResult(tag=tag)
    capture = WireCapture()
    listener = _build_listener(capture.core.port)
    try:
        listener.start()
        invite = make_inbound_invite(listener.port, capture.trunk.port, _call_id(tag))
        capture.send_towards_as("trunk", invite, listener.port)
        try:
            capture.wait_until(
                lambda: capture.find("core", method="INVITE") is not None,
                _TIMEOUT,
                "the outbound INVITE on the core side",
            )
            outbound_invite = capture.find("core", method="INVITE")
            if outbound_invite is None:
                raise TimeoutError("the outbound INVITE on the core side")
            response = make_non2xx_response(outbound_invite.data, status_code_value, reason)
            capture.send_towards_as("core", response, listener.port)
            capture.wait_until(
                lambda: capture.find("core", method="ACK") is not None,
                _TIMEOUT,
                "the AS's downstream ACK on the core side",
            )
            capture.wait_until(
                lambda: capture.find("trunk", min_status=200) is not None,
                _TIMEOUT,
                "the upstream final response on the trunk side",
            )
            upstream_final = capture.find("trunk", min_status=200)
            if upstream_final is None:
                raise TimeoutError("the upstream final response on the trunk side")
            result.upstream_final_status = status_code(upstream_final.data)
            caller_ack = make_non2xx_ack(invite, upstream_final.data)
            capture.send_towards_as("trunk", caller_ack, listener.port)
            result.completed = True
        except TimeoutError as error:
            result.notes.append(f"flow incomplete: {error}")
        _drain(capture, _DRAIN_SECONDS)
    finally:
        listener.stop()
        capture.close()
    result.files = write_capture_files(tag, capture.events, output_dir)
    result.retransmissions = dict(capture.retransmissions)
    return result


def _run_timeout_sub_case(tag: str, wait_seconds: float, output_dir: Path) -> SubCaseResult:
    """Drive the 408 sub-case: the core peer never answers; observe what the AS does."""
    result = SubCaseResult(tag=tag)
    capture = WireCapture()
    listener = _build_listener(capture.core.port)
    try:
        listener.start()
        invite = make_inbound_invite(listener.port, capture.trunk.port, _call_id(tag))
        capture.send_towards_as("trunk", invite, listener.port)
        _drain(capture, wait_seconds)
        upstream_final = capture.find("trunk", min_status=200)
        if upstream_final is None:
            result.notes.append(
                f"no final response on the trunk side within {wait_seconds:.1f}s "
                "(observed gap: the outbound leg never produced a final response)"
            )
        else:
            result.upstream_final_status = status_code(upstream_final.data)
        result.completed = True
    finally:
        listener.stop()
        capture.close()
    result.files = write_capture_files(tag, capture.events, output_dir)
    result.retransmissions = dict(capture.retransmissions)
    return result


def main() -> int:
    """Run all three sub-cases, write the captures, and print a summary."""
    _require_extension()
    output_dir = _SCRIPT_DIR / _OUTPUT_DIR_NAME
    _clean_stale_captures(output_dir)
    results = [
        _run_response_sub_case("486", 486, "Busy Here", output_dir),
        _run_response_sub_case("480", 480, "Temporarily Unavailable", output_dir),
        _run_timeout_sub_case("408", _TIMEOUT, output_dir),
    ]

    print(f"S10 non-2xx baseline capture (real _resip_runtime, UDP loopback) -> {output_dir}")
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
        if result.tag in {"486", "480"} and not result.completed:
            failure = True
    if failure:
        print("capture FAILED")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
