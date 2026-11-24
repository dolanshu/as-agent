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

"""Probe E15 in-dialog and CANCEL-branch-2 behavior of the real product stack.

Batch E15, groundwork for F-9 (in-dialog re-INVITE/UPDATE/PRACK), F-11
(CANCEL race branch 2), and F-8/F-1/F-3 (native event surface). AGENT.md §5 —
"SIP stack behavior is observed, not assumed" — has no baseline yet for what
the product B2BUA does with in-dialog requests once a call is established, nor
for the CANCEL arriving while the downstream leg has produced zero responses.
This script drives four scenarios against the product's native
``_resip_runtime`` over UDP loopback, wired exactly like
``capture_cancel_race.py`` (one trunk-side caller peer, one core-side called
peer, one FORWARD rule), and captures every datagram verbatim:

* ``probe-a-reinvite`` — after full call establishment the caller sends an
  in-dialog re-INVITE (new CSeq, new SDP offer); when a forwarded re-INVITE
  reaches the core peer it answers 200 + answer SDP. Records whether the AS
  forwards the re-INVITE, what it answers the caller (any 481/500/501
  included), and whether the round trip completes.
* ``probe-b-update`` — after establishment the caller sends an in-dialog
  UPDATE without a body (CSeq 2) and then one with an SDP offer (CSeq 3);
  a forwarded UPDATE is answered by the core peer with 200 (+ answer).
  Records the AS's treatment of UPDATE on the established dialog.
* ``probe-c-prack`` — the core peer answers the outbound INVITE with a
  reliable ``180 Ringing`` (``Require: 100rel``, ``RSeq: 1``). Records whether
  the AS relays the reliable provisional upstream (with or without RSeq) and
  whether it generates a PRACK of its own towards the core; when no relay
  happens and PRACK has no trigger, the call is established anyway and a
  synthetic in-dialog PRACK (fabricated ``RAck``) is sent afterwards to record
  the AS's response to it.
* ``probe-d-cancel-silent`` — the core peer stays completely silent after the
  outbound INVITE (zero responses, the F-11 branch 2 precondition) and the
  caller sends CANCEL in the race wire form. Records what the AS answers the
  CANCEL with, whether anything at all is forwarded downstream before any
  response ever arrived, the final response for the inbound INVITE, and the
  AS's behavior when the core peer's late 487 arrives afterwards.

During every scenario the process stdout **and** stderr (fd 1 and fd 2) are
redirected into temp files (``os.dup2``) and restored afterwards; the captured
console lines are written verbatim next to the wire captures as
``<tag>-native-stdout.txt`` / ``<tag>-native-stderr.txt``. This is the direct
evidence for the F-8 / F-1 status: native events reach the outside world only
as ``RESIP_RUNTIME_*`` console text (``runtime_module.cxx`` ``std::cout``).

Wire files follow the existing convention
``<tag>-NN-<in|out>-<trunk|core>-<desc>.txt`` (same direction conventions as
``capture_cancel_race.py``). Unlike the E14 capture, a scenario whose flow
stalls (the AS never answers an in-dialog request, for instance) is an
**expected observation outcome**, not a capture failure: the staging-to-corpus
promotion only requires that every scenario captured at least one wire
datagram; the flow-completeness flags are reported, not gating.

Usage: ``uv run python testbed/contracts/sip-baseline/probe_e15_in_dialog.py``.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import sys
import tempfile
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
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

from capture_cancel_race import (  # noqa: E402
    _ANSWER_SDP,
    WireCapture,
    WireEvent,
    _cseq_method,
    _drain,
    _require_extension,
    make_caller_ack_2xx,
    make_caller_response,
    make_cancel,
    make_core_response,
    make_inbound_invite,
    make_non2xx_ack,
    parse_sip_message,
    required_header,
    start_line,
    status_code,
    write_capture_files,
)

from as_platform.decision import Rule, RuleSet  # noqa: E402
from as_platform.decision.rules import Action  # noqa: E402
from as_platform.sip.ingress import TransportIngressGate  # noqa: E402
from as_platform.sip.resip_runtime import ResipRuntimeListener  # noqa: E402
from as_platform.sip.transport import PeerPolicy, TlsConfig, TransportSeam  # noqa: E402

_HOST = "127.0.0.1"
_TIMEOUT = 8.0
_DRAIN_SECONDS = 1.5
_PROBE_WINDOW_SECONDS = 3.0
_LATE_RESPONSE_WINDOW_SECONDS = 3.0
_TLS = TlsConfig(
    certificate_path="",
    private_key_path="",
    require_client_certificate=False,
)
_OUTPUT_DIR_NAME = "E15-in-dialog-probe"
_WIRE_NAME = re.compile(r"^probe-[abcd]-\S+-(in|out)-(trunk|core)-\S+\.txt$")
_CONSOLE_NAME = re.compile(r"^probe-[abcd]-\S+-native-(stdout|stderr)\.txt$")

# A second SDP offer for the in-dialog re-INVITE (new session version and media
# port), and the offer carried by the SDP UPDATE. The AS relays bodies; it does
# not process media.
_REINVITE_OFFER_SDP = (
    b"v=0\r\n"
    b"o=- 1 1 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 11000 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)
_UPDATE_OFFER_SDP = (
    b"v=0\r\n"
    b"o=- 2 1 IN IP4 127.0.0.1\r\n"
    b"s=-\r\n"
    b"c=IN IP4 127.0.0.1\r\n"
    b"t=0 0\r\n"
    b"m=audio 12000 RTP/AVP 0\r\n"
    b"a=rtpmap:0 PCMU/8000\r\n"
)


def _contact_uri(established_ok: bytes) -> str:
    """Extract the AS's Contact URI from the dialog-establishing 200 OK."""
    _, response_headers = parse_sip_message(established_ok)
    contacts = response_headers.get("contact", ())
    if not contacts:
        msg = "the dialog-establishing 200 OK carries no Contact header"
        raise AssertionError(msg)
    value = contacts[0]
    opening = value.find("<")
    closing = value.find(">")
    if opening != -1 and closing != -1 and closing > opening:
        return value[opening + 1 : closing]
    return value.split(";")[0].strip()


def make_in_dialog_request(
    method: str,
    established_ok: bytes,
    caller_port: int,
    sequence: int,
    *,
    sdp: bytes | None = None,
    extra_headers: tuple[str, ...] = (),
) -> bytes:
    """Build a caller-side in-dialog request from the dialog's 200 OK.

    The Request-URI is the remote target (the Contact of the
    dialog-establishing 200 OK the AS sent upstream); From/To/Call-ID mirror
    that response and a fresh Via branch starts a new transaction.
    ``extra_headers`` carries request-specific headers verbatim (e.g. the
    PRACK ``RAck``).
    """
    _, response_headers = parse_sip_message(established_ok)
    from_value = required_header(response_headers, "from")
    to_value = required_header(response_headers, "to")
    call_id = required_header(response_headers, "call-id")
    branch = "z9hG4bK-" + uuid.uuid4().hex
    lines = [f"{method} {_contact_uri(established_ok)} SIP/2.0"]
    lines.append(f"Via: SIP/2.0/UDP {_HOST}:{caller_port};branch={branch};rport")
    lines.extend(
        (
            "Max-Forwards: 70",
            f"From: {from_value}",
            f"To: {to_value}",
            f"Call-ID: {call_id}",
            f"CSeq: {sequence} {method}",
            f"Contact: <sip:+15551230001@{_HOST}:{caller_port}>",
        )
    )
    lines.extend(extra_headers)
    if sdp is not None:
        lines.extend(
            (
                "Content-Type: application/sdp",
                f"Content-Length: {len(sdp)}",
                "",
                "",
            )
        )
        return "\r\n".join(lines).encode("latin-1") + sdp
    lines.extend(("Content-Length: 0", "", ""))
    return "\r\n".join(lines).encode("latin-1")


def add_header_lines(message: bytes, header_lines: tuple[str, ...]) -> bytes:
    r"""Insert extra header lines before the blank line that closes the header block.

    The message must come from one of this module's or the capture template's
    builders, which always end with a ``\r\n\r\n`` separator. Header order is
    insignificant per RFC 3261, so appending after ``Content-Length`` is legal.
    """
    head, body = message.split(b"\r\n\r\n", 1)
    inserted = "".join(f"{line}\r\n" for line in header_lines).encode("latin-1")
    return head + b"\r\n" + inserted + b"\r\n" + body


def _find_request_after(
    capture: WireCapture, index: int, side: str, method: str
) -> WireEvent | None:
    """Return the first request event on ``side`` after ``index`` matching ``method``."""
    for event in capture.events[index:]:
        if event.side == side and start_line(event.data).split()[0] == method:
            return event
    return None


def _find_response_after(
    capture: WireCapture, index: int, side: str, *, cseq_method: str | None = None
) -> WireEvent | None:
    """Return the first response event on ``side`` after ``index``.

    When ``cseq_method`` is given, only responses whose CSeq names that method
    match (distinguishing, say, a response to a re-INVITE from one to the
    original INVITE on the same leg).
    """
    for event in capture.events[index:]:
        if event.side != side:
            continue
        if status_code(event.data) is None:
            continue
        if cseq_method is not None and _cseq_method(event.data) != cseq_method:
            continue
        return event
    return None


@dataclass
class ConsoleCapture:
    """Native console output collected during one scenario window.

    Attributes:
        stdout: Every line written to fd 1 while the window was open, in
            emission order (the native worker's ``RESIP_RUNTIME_*`` events are
            among them).
        stderr: Every line written to fd 2 while the window was open.
    """

    stdout: list[str] = field(default_factory=list)
    stderr: list[str] = field(default_factory=list)

    def stdout_events(self) -> list[str]:
        """The ``RESIP_RUNTIME_*`` lines the native worker wrote to stdout."""
        return [line for line in self.stdout if line.startswith("RESIP_RUNTIME_")]

    def stderr_events(self) -> list[str]:
        """The ``RESIP_RUNTIME_*`` lines the native worker wrote to stderr."""
        return [line for line in self.stderr if line.startswith("RESIP_RUNTIME_")]


@contextmanager
def capture_native_console(console: ConsoleCapture) -> Generator[None, None, None]:
    """Redirect the process stdout and stderr (fd 1 and fd 2) into temp files.

    The native worker writes its ``RESIP_RUNTIME_*`` console lines directly to
    fd 1 with ``std::endl`` flushes (``runtime_module.cxx``), so dup2-level
    redirection is the only way to collect them from the driving process. The
    collected lines are appended to ``console`` when the window closes.
    """
    sys.stdout.flush()
    sys.stderr.flush()
    with contextlib.ExitStack() as stack:
        out_file = stack.enter_context(tempfile.TemporaryFile())
        err_file = stack.enter_context(tempfile.TemporaryFile())
        saved_out, saved_err = os.dup(1), os.dup(2)
        try:
            os.dup2(out_file.fileno(), 1)
            os.dup2(err_file.fileno(), 2)
            yield
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(saved_out, 1)
            os.dup2(saved_err, 2)
            os.close(saved_out)
            os.close(saved_err)
            for target, handle in ((console.stdout, out_file), (console.stderr, err_file)):
                handle.seek(0)
                target.extend(handle.read().decode("utf-8", errors="replace").splitlines())


@dataclass
class ProbeResult:
    """Outcome of one probe scenario.

    Attributes:
        tag: The scenario token used in capture file names.
        files: Files written (wire captures plus the native console files), in
            write order.
        retransmissions: Per-socket counts of collapsed retransmissions.
        completed: Whether the scripted flow ran to its planned end (reported
            only; flow incompleteness is an observation, not a capture
            failure).
        notes: Honest observations worth reporting (gaps, timeouts, silence or
            unexpected responses the AS actually showed).
        console: The native console output captured during the scenario.
    """

    tag: str
    files: list[Path] = field(default_factory=list)
    retransmissions: dict[str, int] = field(default_factory=dict)
    completed: bool = False
    notes: list[str] = field(default_factory=list)
    console: ConsoleCapture = field(default_factory=ConsoleCapture)


def _call_id(tag: str) -> str:
    return f"e15-in-dialog-probe-{tag}-{uuid.uuid4().hex}@{_HOST}"


def _build_listener(core_port: int) -> ResipRuntimeListener:
    """Build the product listener with one FORWARD rule to the core peer."""
    route_uri = f"sip:+15559990002@{_HOST}:{core_port};transport=udp"
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="e15-in-dialog-probe",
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


def _is_capture_file(name: str) -> bool:
    """Whether ``name`` is a wire or console capture produced by this probe."""
    return _WIRE_NAME.match(name) is not None or _CONSOLE_NAME.match(name) is not None


def _clean_stale_captures(output_dir: Path) -> None:
    """Remove capture files from a previous run; other files are left untouched."""
    if not output_dir.is_dir():
        return
    for path in output_dir.iterdir():
        if path.is_file() and _is_capture_file(path.name):
            path.unlink()


def _write_console_files(result: ProbeResult, output_dir: Path) -> list[Path]:
    """Write the captured native console streams verbatim next to the wire files."""
    written: list[Path] = []
    for stream_name, lines in (
        ("stdout", result.console.stdout),
        ("stderr", result.console.stderr),
    ):
        path = output_dir / f"{result.tag}-native-{stream_name}.txt"
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        written.append(path)
    return written


def _establish_dialog(
    capture: WireCapture,
    listener: ResipRuntimeListener,
    call_id: str,
    result: ProbeResult,
) -> tuple[bytes, bytes]:
    """Run the base call: INVITE, outbound INVITE, 200+SDP, upstream 200, ACKs.

    The core peer answers the outbound INVITE with 200 + answer SDP (standard
    peer); the caller ACKs the upstream 200. Returns the inbound INVITE and
    the upstream relayed 200 OK. A missing downstream 2xx ACK is recorded as a
    note, not an error (ordering jitter was already observed in E14).
    """
    branch = "z9hG4bK-" + uuid.uuid4().hex
    invite = make_inbound_invite(listener.port, capture.trunk.port, call_id, branch)
    capture.send_towards_as("trunk", invite, listener.port)
    capture.wait_until(
        lambda: capture.find("core", method="INVITE") is not None,
        _TIMEOUT,
        "the outbound INVITE on the core side",
    )
    outbound = capture.find("core", method="INVITE")
    if outbound is None:
        raise TimeoutError("the outbound INVITE on the core side")
    ok = make_core_response(
        outbound.data, 200, "OK", contact_port=capture.core.port, sdp=_ANSWER_SDP
    )
    capture.send_towards_as("core", ok, listener.port)
    capture.wait_until(
        lambda: capture.find_response("trunk", status=200, cseq_method="INVITE") is not None,
        _TIMEOUT,
        "the upstream relayed 200 OK on the trunk side",
    )
    upstream_ok = capture.find_response("trunk", status=200, cseq_method="INVITE")
    if upstream_ok is None:
        raise TimeoutError("the upstream relayed 200 OK on the trunk side")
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
    return invite, upstream_ok.data


def _drive_reinvite(
    capture: WireCapture, listener: ResipRuntimeListener, result: ProbeResult
) -> None:
    """Drive probe-a: the caller's in-dialog re-INVITE on the established dialog."""
    invite, upstream_ok = _establish_dialog(capture, listener, _call_id("reinvite"), result)
    reinvite = make_in_dialog_request(
        "INVITE",
        upstream_ok,
        capture.trunk.port,
        2,
        sdp=_REINVITE_OFFER_SDP,
    )
    marker = len(capture.events)
    capture.send_towards_as("trunk", reinvite, listener.port)
    _drain(capture, _PROBE_WINDOW_SECONDS)
    forwarded = _find_request_after(capture, marker, "core", "INVITE")
    if forwarded is None:
        result.notes.append(
            f"the AS forwarded nothing to the core peer within "
            f"{_PROBE_WINDOW_SECONDS:.1f}s of the in-dialog re-INVITE (observed behavior)"
        )
    else:
        result.notes.append(
            f"the AS forwarded the in-dialog re-INVITE to the core peer "
            f"(Call-ID {required_header(parse_sip_message(forwarded.data)[1], 'call-id')})"
        )
        capture.send_towards_as(
            "core",
            make_core_response(
                forwarded.data, 200, "OK", contact_port=capture.core.port, sdp=_ANSWER_SDP
            ),
            listener.port,
        )
        _drain(capture, _PROBE_WINDOW_SECONDS)
        result.completed = True
    trunk_answer = _find_response_after(capture, marker, "trunk", cseq_method="INVITE")
    if trunk_answer is None:
        result.notes.append(
            "the AS sent the caller no response to the re-INVITE within the window "
            "(observed behavior)"
        )
    else:
        answer_status = status_code(trunk_answer.data)
        result.notes.append(f"the AS answered the re-INVITE on the trunk side with {answer_status}")
        if answer_status is not None and 200 <= answer_status < 300:
            capture.send_towards_as(
                "trunk",
                make_caller_ack_2xx(reinvite, trunk_answer.data, capture.trunk.port),
                listener.port,
            )
            result.completed = True


def _drive_update(
    capture: WireCapture, listener: ResipRuntimeListener, result: ProbeResult
) -> None:
    """Drive probe-b: bodyless and SDP-bearing in-dialog UPDATEs on the established dialog."""
    invite, upstream_ok = _establish_dialog(capture, listener, _call_id("update"), result)
    del invite  # the dialog state comes from the upstream 200 OK
    for sequence, sdp, label in ((2, None, "bodyless"), (3, _UPDATE_OFFER_SDP, "sdp-offer")):
        update = make_in_dialog_request(
            "UPDATE", upstream_ok, capture.trunk.port, sequence, sdp=sdp
        )
        marker = len(capture.events)
        capture.send_towards_as("trunk", update, listener.port)
        _drain(capture, _PROBE_WINDOW_SECONDS)
        forwarded = _find_request_after(capture, marker, "core", "UPDATE")
        if forwarded is None:
            result.notes.append(
                f"[{label} UPDATE] the AS forwarded nothing to the core peer within "
                f"{_PROBE_WINDOW_SECONDS:.1f}s (observed behavior)"
            )
        else:
            result.notes.append(f"[{label} UPDATE] the AS forwarded the UPDATE to the core peer")
            capture.send_towards_as(
                "core",
                make_core_response(
                    forwarded.data,
                    200,
                    "OK",
                    contact_port=capture.core.port,
                    sdp=_ANSWER_SDP if sdp is not None else None,
                ),
                listener.port,
            )
            _drain(capture, _PROBE_WINDOW_SECONDS)
            result.completed = True
        trunk_answer = _find_response_after(capture, marker, "trunk", cseq_method="UPDATE")
        if trunk_answer is None:
            result.notes.append(
                f"[{label} UPDATE] the AS sent the caller no response within the window "
                "(observed behavior)"
            )
        else:
            result.notes.append(
                f"[{label} UPDATE] the AS answered with {status_code(trunk_answer.data)}"
            )
            result.completed = True


def _drive_prack(capture: WireCapture, listener: ResipRuntimeListener, result: ProbeResult) -> None:
    """Drive probe-c: reliable 180 downstream, relay observation, synthetic in-dialog PRACK."""
    branch = "z9hG4bK-" + uuid.uuid4().hex
    invite = make_inbound_invite(listener.port, capture.trunk.port, _call_id("prack"), branch)
    capture.send_towards_as("trunk", invite, listener.port)
    capture.wait_until(
        lambda: capture.find("core", method="INVITE") is not None,
        _TIMEOUT,
        "the outbound INVITE on the core side",
    )
    outbound = capture.find("core", method="INVITE")
    if outbound is None:
        raise TimeoutError("the outbound INVITE on the core side")
    ringing = add_header_lines(
        make_core_response(outbound.data, 180, "Ringing", contact_port=capture.core.port),
        ("Require: 100rel", "RSeq: 1"),
    )
    marker = len(capture.events)
    capture.send_towards_as("core", ringing, listener.port)
    _drain(capture, _PROBE_WINDOW_SECONDS)
    relayed = _find_response_after(capture, marker, "trunk", cseq_method="INVITE")
    if relayed is None:
        result.notes.append(
            f"the AS did not relay the reliable 180 Ringing (Require: 100rel, RSeq: 1) "
            f"upstream within {_PROBE_WINDOW_SECONDS:.1f}s (observed behavior); "
            "PRACK has no trigger"
        )
    else:
        _, relayed_headers = parse_sip_message(relayed.data)
        rseq_values = relayed_headers.get("rseq", ())
        rseq_note = f"present ({rseq_values[0]})" if rseq_values else "absent"
        result.notes.append(
            f"the AS relayed a {status_code(relayed.data)} upstream; RSeq header {rseq_note}"
        )
    as_prack = _find_request_after(capture, marker, "core", "PRACK")
    if as_prack is None:
        result.notes.append("the AS generated no PRACK towards the core peer (observed behavior)")
    else:
        result.notes.append("the AS generated its own PRACK towards the core peer")
        capture.send_towards_as("core", make_core_response(as_prack.data, 200, "OK"), listener.port)
        _drain(capture, _PROBE_WINDOW_SECONDS)
    capture.send_towards_as(
        "core",
        make_core_response(
            outbound.data, 200, "OK", contact_port=capture.core.port, sdp=_ANSWER_SDP
        ),
        listener.port,
    )
    capture.wait_until(
        lambda: capture.find_response("trunk", status=200, cseq_method="INVITE") is not None,
        _TIMEOUT,
        "the upstream relayed 200 OK on the trunk side",
    )
    upstream_ok = capture.find_response("trunk", status=200, cseq_method="INVITE")
    if upstream_ok is None:
        raise TimeoutError("the upstream relayed 200 OK on the trunk side")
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
    result.completed = True

    # The AS never relayed a reliable provisional (so no RSeq was ever learned
    # by the caller); the RAck below is synthetic by design and the response —
    # or silence — is the observation.
    prack = make_in_dialog_request(
        "PRACK",
        upstream_ok.data,
        capture.trunk.port,
        2,
        extra_headers=("RAck: 1 1 INVITE",),
    )
    marker = len(capture.events)
    capture.send_towards_as("trunk", prack, listener.port)
    _drain(capture, _PROBE_WINDOW_SECONDS)
    forwarded_prack = _find_request_after(capture, marker, "core", "PRACK")
    if forwarded_prack is None:
        result.notes.append(
            f"the AS forwarded no PRACK to the core peer within "
            f"{_PROBE_WINDOW_SECONDS:.1f}s (observed behavior)"
        )
    else:
        result.notes.append("the AS forwarded the synthetic in-dialog PRACK to the core peer")
        capture.send_towards_as(
            "core", make_core_response(forwarded_prack.data, 200, "OK"), listener.port
        )
        _drain(capture, _PROBE_WINDOW_SECONDS)
    prack_answer = _find_response_after(capture, marker, "trunk", cseq_method="PRACK")
    if prack_answer is None:
        result.notes.append(
            "the AS sent the caller no response to the synthetic in-dialog PRACK within "
            "the window (observed behavior)"
        )
    else:
        result.notes.append(
            f"the AS answered the synthetic in-dialog PRACK with {status_code(prack_answer.data)}"
        )


def _drive_cancel_silent(
    capture: WireCapture, listener: ResipRuntimeListener, result: ProbeResult
) -> None:
    """Drive probe-d: CANCEL while the downstream leg has produced zero responses."""
    branch = "z9hG4bK-" + uuid.uuid4().hex
    invite = make_inbound_invite(
        listener.port, capture.trunk.port, _call_id("cancel-silent"), branch
    )
    capture.send_towards_as("trunk", invite, listener.port)
    capture.wait_until(
        lambda: capture.find("core", method="INVITE") is not None,
        _TIMEOUT,
        "the outbound INVITE on the core side",
    )
    outbound = capture.find("core", method="INVITE")
    if outbound is None:
        raise TimeoutError("the outbound INVITE on the core side")
    result.notes.append(
        "the core peer stayed completely silent: no response of any kind was sent "
        "downstream before the CANCEL"
    )
    capture.send_towards_as("trunk", make_cancel(invite), listener.port)
    _drain(capture, _PROBE_WINDOW_SECONDS)
    cancel_answer = capture.find_response("trunk", cseq_method="CANCEL")
    if cancel_answer is None:
        result.notes.append(
            f"the AS sent the caller no response to the CANCEL within "
            f"{_PROBE_WINDOW_SECONDS:.1f}s (observed behavior)"
        )
    else:
        result.notes.append(
            f"the AS answered the caller's CANCEL with {status_code(cancel_answer.data)}"
        )
    forwarded_cancel = capture.find("core", method="CANCEL")
    if forwarded_cancel is None:
        result.notes.append(
            "the AS forwarded nothing to the core peer: with zero downstream responses "
            "observed, no CANCEL (or other request) left the AS towards the core "
            "(observed behavior)"
        )
    else:
        result.notes.append(
            "the AS forwarded the CANCEL to the core peer despite zero downstream "
            "responses (branch 2 forwarded)"
        )
        capture.send_towards_as(
            "core", make_core_response(forwarded_cancel.data, 200, "OK"), listener.port
        )
        _drain(capture, _PROBE_WINDOW_SECONDS)
    invite_final = capture.find_response("trunk", min_status=400, cseq_method="INVITE")
    if invite_final is None:
        result.notes.append(
            "the AS sent the caller no final response for the INVITE within the window "
            "(observed behavior)"
        )
    else:
        result.notes.append(
            f"the AS answered the caller's INVITE with {status_code(invite_final.data)}"
        )
        capture.send_towards_as("trunk", make_non2xx_ack(invite, invite_final.data), listener.port)
        result.completed = True

    # Late downstream responses: a standard peer answers 487 for the outbound
    # INVITE. A 200 for a CANCEL has no matching forwarded request on the wire
    # (unless one was forwarded above and already answered) and is not sent.
    marker = len(capture.events)
    capture.send_towards_as(
        "core", make_core_response(outbound.data, 487, "Request Terminated"), listener.port
    )
    _drain(capture, _LATE_RESPONSE_WINDOW_SECONDS)
    late_core_ack = _find_request_after(capture, marker, "core", "ACK")
    if late_core_ack is None:
        result.notes.append(
            "after the late downstream 487 the AS sent no ACK on the core side within "
            "the window (observed behavior)"
        )
    else:
        result.notes.append(
            "after the late downstream 487 the AS generated an ACK on the core side"
        )
    late_trunk = _find_response_after(capture, marker, "trunk")
    if late_trunk is None:
        result.notes.append(
            "the late downstream 487 produced no new traffic towards the caller (observed behavior)"
        )
    else:
        result.notes.append(
            f"after the late downstream 487 the AS sent the caller: {start_line(late_trunk.data)}"
        )
    as_bye = capture.find("trunk", method="BYE")
    if as_bye is not None:
        result.notes.append(
            "the AS sent the caller a BYE during the scenario; the caller answered it "
            "200 (standard UA behavior)"
        )
        capture.send_towards_as(
            "trunk", make_caller_response(as_bye.data, 200, "OK"), listener.port
        )
        _drain(capture, _DRAIN_SECONDS)


def _run_scenario(
    result: ProbeResult,
    output_dir: Path,
    drive: Callable[[WireCapture, ResipRuntimeListener, ProbeResult], None],
) -> ProbeResult:
    """Run one probe scenario against a fresh listener and capture everything.

    Every failure inside a scenario is recorded as a note; the scenario always
    produces its capture files so an observation of broken behavior survives.
    """
    capture = WireCapture()
    listener = _build_listener(capture.core.port)
    try:
        with capture_native_console(result.console):
            try:
                listener.start()
                drive(capture, listener, result)
            except TimeoutError as error:
                result.notes.append(f"flow incomplete: {error}")
            except Exception as error:  # a broken probe step must not kill the run
                result.notes.append(f"probe step error: {type(error).__name__}: {error}")
            finally:
                _drain(capture, _DRAIN_SECONDS)
                listener.stop()
    finally:
        capture.close()
    result.files = write_capture_files(result.tag, capture.events, output_dir)
    result.files.extend(_write_console_files(result, output_dir))
    result.retransmissions = dict(capture.retransmissions)
    return result


def main() -> int:
    """Run all four scenarios, write the captures, and print a summary."""
    _require_extension()
    output_dir = _SCRIPT_DIR / _OUTPUT_DIR_NAME
    stage_dir = output_dir.with_name(output_dir.name + ".staging")
    _clean_stale_captures(output_dir)
    results = [
        _run_scenario(ProbeResult(tag="probe-a-reinvite"), stage_dir, _drive_reinvite),
        _run_scenario(ProbeResult(tag="probe-b-update"), stage_dir, _drive_update),
        _run_scenario(ProbeResult(tag="probe-c-prack"), stage_dir, _drive_prack),
        _run_scenario(ProbeResult(tag="probe-d-cancel-silent"), stage_dir, _drive_cancel_silent),
    ]

    print(f"E15 in-dialog probe (real _resip_runtime, UDP loopback) -> {output_dir}")
    failure = False
    for result in results:
        wire_count = sum(1 for path in result.files if _WIRE_NAME.match(path.name))
        print(
            f"[{result.tag}] completed={result.completed} "
            f"wire_files={wire_count} files={len(result.files)}"
        )
        for path in result.files:
            print(f"    {path.name}")
        if result.retransmissions:
            counts = ", ".join(
                f"{side}={count}" for side, count in sorted(result.retransmissions.items())
            )
            print(f"    retransmissions (collapsed): {counts}")
        stdout_events = result.console.stdout_events()
        if stdout_events:
            print("    native stdout events:")
            for line in stdout_events:
                print(f"      {line}")
        stderr_events = result.console.stderr_events()
        if stderr_events:
            print("    native stderr events:")
            for line in stderr_events:
                print(f"      {line}")
        for note in result.notes:
            print(f"    NOTE: {note}")
        if wire_count == 0:
            print(f"    ERROR: scenario {result.tag} captured no wire datagram")
            failure = True
    if failure:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        print("probe FAILED; leaving existing corpus untouched")
        return 1
    if output_dir.exists():
        shutil.rmtree(output_dir)
    shutil.move(str(stage_dir), str(output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
