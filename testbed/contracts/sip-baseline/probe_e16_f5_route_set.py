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

"""Probe E16-F5: which wire source the UAC leg's route_set is built from.

E16 F-5 groundwork. REQ-F-5 point 4 (RFC 3261 §12.1.2) — after the downstream
peer answers with a ``200 OK`` carrying ``Record-Route``, the AS's UAC leg must
carry that downstream Record-Route as its route set, and the S8 baseline
(``S8-route-record-route/README.md``) had already established the wire form:
an S-SBC-style ``Route`` header on the inbound INVITE and a core-side
``Record-Route`` on the dialog-establishing ``200 OK``. The suspicion recorded
in the E16 plan is that the native bridge builds the UAC leg's ``route_set``
from the wrong message — ``runtime_module.cxx`` ``buildUacLegDict`` reads
``buildRouteSetList(outboundInvite)`` (the AS's own outbound INVITE, which
carries no Record-Route) instead of the downstream answer. This probe
establishes the **pre-fix baseline** against the real ``_resip_runtime`` stack:
it changes no product code and records what the stack actually reports.

The call is wired exactly like ``capture_cancel_race.py``: one trunk-side
(caller) UDP peer, one core-side (called) UDP peer, one FORWARD rule. The
inbound INVITE carries an S-SBC-style ``Route: <sip:127.0.0.1:<as-port>;lr>``
header (the S1 baseline line-11 form); the core peer answers the outbound
INVITE with ``200 OK`` + answer SDP **and**
``Record-Route: <sip:127.0.0.1:<core-port>;lr>`` (the REQ-F-5 point-4 form);
the caller ACKs, then the round trip closes with a normal BYE. At the
observation point the product ``ResipRuntimeListener.on_dialog_established``
callback delivers the established leg dict with the nested ``uac_leg`` dict;
the probe records that payload verbatim (JSON) — in particular
``uac_leg.route_set`` — to ``E16-f5-route-set/uac-leg-route-set-observed.txt``,
together with the Record-Route headers actually observed on the wire (the
core's ``200 OK`` and the AS's upstream relay). No conclusion is baked in:
whatever the field contains is the evidence.

Wire files follow the ``NN-<in|out>-<trunk|core>-<desc>.txt`` convention
(``in`` = towards the AS, ``out`` = leaves the AS; S1 direction conventions).
Consecutive byte-identical datagrams on one socket are retransmissions; only
the first is captured and the repeats are counted and reported.

Usage: ``uv run python testbed/contracts/sip-baseline/probe_e16_f5_route_set.py``.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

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
    _drain,
    _require_extension,
    make_caller_ack_2xx,
    make_caller_bye,
    make_core_response,
    make_inbound_invite,
    message_desc,
    parse_sip_message,
)

from as_platform.decision import Rule, RuleSet  # noqa: E402
from as_platform.decision.rules import Action  # noqa: E402
from as_platform.sip.ingress import TransportIngressGate  # noqa: E402
from as_platform.sip.resip_runtime import ResipRuntimeListener  # noqa: E402
from as_platform.sip.transport import PeerPolicy, TlsConfig, TransportSeam  # noqa: E402

_HOST = "127.0.0.1"
_TIMEOUT = 8.0
_DRAIN_SECONDS = 1.5
_TLS = TlsConfig(
    certificate_path="",
    private_key_path="",
    require_client_certificate=False,
)
_OUTPUT_DIR_NAME = "E16-f5-route-set"
_OBSERVED_NAME = "uac-leg-route-set-observed.txt"
_WIRE_NAME = re.compile(r"^\d+-(in|out)-(trunk|core)-\S+\.txt$")
_OBSERVED_RECORD_ROUTE = "<sip:127.0.0.1:{port};lr>"


def add_header_lines(message: bytes, header_lines: tuple[str, ...]) -> bytes:
    r"""Insert extra header lines before the blank line that closes the header block.

    The message must come from one of this module's or the capture template's
    builders, which always end with a ``\r\n\r\n`` separator. Header order is
    insignificant per RFC 3261, so appending after ``Content-Length`` is legal.
    """
    head, body = message.split(b"\r\n\r\n", 1)
    inserted = "".join(f"{line}\r\n" for line in header_lines).encode("latin-1")
    return head + b"\r\n" + inserted + b"\r\n" + body


def record_route_headers(message: bytes) -> list[str]:
    """Return the ``Record-Route`` header values carried by one SIP datagram."""
    _, headers = parse_sip_message(message)
    return list(headers.get("record-route", ()))


class DialogEstablishedObserver:
    """Collects the product ``on_dialog_established`` payload from the native worker.

    The native stack invokes the callback on its own worker thread while holding
    the GIL (``runtime_module.cxx``); the callback must never raise into the
    stack, so every failure is recorded and swallowed here.
    """

    def __init__(self) -> None:
        """Start with no payload, an unset event, and an empty error list."""
        self.event = threading.Event()
        self.payload: dict[str, Any] | None = None
        self.errors: list[str] = []

    def __call__(self, payload: dict[str, Any]) -> None:
        """Store ``payload`` verbatim and signal its arrival."""
        try:
            self.payload = payload
            self.event.set()
        except Exception as error:  # noqa: BLE001 - must never raise into the stack
            self.errors.append(f"{type(error).__name__}: {error}")


@dataclass
class ProbeResult:
    """Outcome of the E16-F5 baseline capture.

    Attributes:
        files: Files written (wire captures plus the observed JSON), in order.
        retransmissions: Per-socket counts of collapsed retransmissions.
        completed: Whether the scripted call ran to its planned BYE end.
        notes: Honest observations worth reporting (gaps, missing relays).
        observer: The dialog-established payload collector for the run.
    """

    files: list[Path] = field(default_factory=list)
    retransmissions: dict[str, int] = field(default_factory=dict)
    completed: bool = False
    notes: list[str] = field(default_factory=list)
    observer: DialogEstablishedObserver = field(default_factory=DialogEstablishedObserver)


def _call_id() -> str:
    return f"e16-f5-route-set-{uuid.uuid4().hex}@{_HOST}"


def _build_listener(core_port: int, observer: DialogEstablishedObserver) -> ResipRuntimeListener:
    """Build the product listener with one FORWARD rule to the core peer."""
    route_uri = f"sip:+15559990002@{_HOST}:{core_port};transport=udp"
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="e16-f5-route-set-probe",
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
    return ResipRuntimeListener(gate, rules, on_dialog_established=observer)


def _clean_stale_captures(output_dir: Path) -> None:
    """Remove probe outputs from a previous run; the README is left untouched."""
    if not output_dir.is_dir():
        return
    for path in output_dir.iterdir():
        if path.is_file() and (_WIRE_NAME.match(path.name) or path.name == _OBSERVED_NAME):
            path.unlink()


def write_wire_files(events: list[WireEvent], output_dir: Path) -> list[Path]:
    """Write every captured event verbatim, named ``NN-<dir>-<side>-<desc>.txt``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    used: set[str] = set()
    for index, event in enumerate(events, start=1):
        prefix = f"{index:02d}-{event.direction}-{event.side}-{message_desc(event.data)}"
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


def _core_200_event(capture: WireCapture) -> WireEvent | None:
    """Return the core peer's dialog-establishing 200 OK event, when present."""
    return capture.find_response("core", status=200, cseq_method="INVITE")


def _upstream_200_event(capture: WireCapture) -> WireEvent | None:
    """Return the AS's upstream relayed 200 OK event, when present."""
    return capture.find_response("trunk", status=200, cseq_method="INVITE")


def _write_observed_file(result: ProbeResult, capture: WireCapture, output_dir: Path) -> Path:
    """Record the observed leg-dict payload and wire Record-Route evidence.

    The JSON document keeps the callback payload verbatim (including the nested
    ``uac_leg`` dict and its ``route_set``) next to the Record-Route headers the
    probe observed on the wire, so the pre-fix baseline is self-describing.
    """
    payload = result.observer.payload
    uac_leg = payload.get("uac_leg") if isinstance(payload, dict) else None
    core_ok = _core_200_event(capture)
    upstream_ok = _upstream_200_event(capture)
    document = {
        "probe": "e16-f5-route-set",
        "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "dialog_established_callback_fired": payload is not None,
        "callback_errors": list(result.observer.errors),
        "uac_leg_route_set": uac_leg.get("route_set") if isinstance(uac_leg, dict) else None,
        "uas_leg_route_set": payload.get("route_set") if isinstance(payload, dict) else None,
        "core_200_ok_record_route_headers": (
            record_route_headers(core_ok.data) if core_ok is not None else None
        ),
        "upstream_200_ok_record_route_headers": (
            record_route_headers(upstream_ok.data) if upstream_ok is not None else None
        ),
        "callback_payload_verbatim": payload,
    }
    path = output_dir / _OBSERVED_NAME
    path.write_text(json.dumps(document, indent=2, sort_keys=True, default=repr) + "\n", "utf-8")
    return path


def _run_normal_call(output_dir: Path) -> ProbeResult:
    """Drive one normal call and capture the UAC-leg route_set observation.

    The trunk peer sends the inbound INVITE with an S-SBC-style ``Route``
    header (S1 baseline line-11 form); the core peer answers the outbound
    INVITE with ``200 OK`` + answer SDP + ``Record-Route`` (REQ-F-5 point-4
    form); the caller ACKs and then closes the call with a normal BYE. Every
    wire datagram is captured verbatim; the dialog-established payload is the
    observation point.
    """
    result = ProbeResult()
    capture = WireCapture()
    listener = _build_listener(capture.core.port, result.observer)
    try:
        listener.start()
        branch = "z9hG4bK-" + uuid.uuid4().hex
        invite = make_inbound_invite(listener.port, capture.trunk.port, _call_id(), branch)
        invite = add_header_lines(invite, (f"Route: <sip:{_HOST}:{listener.port};lr>",))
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

            record_route = f"Record-Route: {_OBSERVED_RECORD_ROUTE.format(port=capture.core.port)}"
            ok = add_header_lines(
                make_core_response(
                    outbound.data, 200, "OK", contact_port=capture.core.port, sdp=_ANSWER_SDP
                ),
                (record_route,),
            )
            capture.send_towards_as("core", ok, listener.port)
            capture.wait_until(
                lambda: _upstream_200_event(capture) is not None,
                _TIMEOUT,
                "the upstream relayed 200 OK on the trunk side",
            )
            upstream_ok = _upstream_200_event(capture)
            if upstream_ok is None:
                raise TimeoutError("the upstream relayed 200 OK on the trunk side")
            upstream_routes = record_route_headers(upstream_ok.data)
            result.notes.append(
                f"the core peer's 200 OK carried {record_route}; the AS's upstream "
                f"200 OK carried Record-Route headers {upstream_routes or '(none)'} "
                "(observed behavior)"
            )

            if not result.observer.event.wait(_TIMEOUT):
                result.notes.append(
                    f"the on_dialog_established callback did not fire within {_TIMEOUT:.0f}s "
                    "(observed behavior)"
                )
            elif result.observer.payload is not None:
                uac_leg = result.observer.payload.get("uac_leg")
                uac_routes = uac_leg.get("route_set") if isinstance(uac_leg, dict) else None
                result.notes.append(f"observed uac_leg route_set: {uac_routes!r}")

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

            capture.send_towards_as(
                "trunk",
                make_caller_bye(invite, upstream_ok.data, capture.trunk.port, 2),
                listener.port,
            )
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
                lambda: capture.find_response("trunk", status=200, cseq_method="BYE") is not None,
                _TIMEOUT,
                "the AS's 200 OK for the BYE on the trunk side",
            )
            result.completed = True
        except TimeoutError as error:
            result.notes.append(f"flow incomplete: {error}")
        _drain(capture, _DRAIN_SECONDS)
    finally:
        listener.stop()
        capture.close()
    result.files = write_wire_files(capture.events, output_dir)
    if result.observer.payload is not None:
        result.files.append(_write_observed_file(result, capture, output_dir))
    result.retransmissions = dict(capture.retransmissions)
    return result


def _run_and_report(stage_dir: Path) -> bool:
    """Run the call, print the summary, and report whether the run promoted.

    The run promotes only when the call completed, at least one wire datagram
    was captured, and the dialog-established payload with a nested ``uac_leg``
    dict was observed — the observation is the point of this probe.
    """
    result = _run_normal_call(stage_dir)
    print(f"E16-F5 route-set probe (real _resip_runtime, UDP loopback) -> {_OUTPUT_DIR_NAME}/")
    print(
        f"[normal-call] completed={result.completed} files={len(result.files)} "
        f"callback_fired={result.observer.payload is not None}"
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

    payload = result.observer.payload
    if not result.completed:
        print("    ERROR: the scripted call did not run to its planned BYE end")
    if not result.files:
        print("    ERROR: the probe captured nothing")
    if payload is None:
        print("    ERROR: no on_dialog_established payload was observed")
        return False
    if "uac_leg" not in payload:
        print("    ERROR: the callback payload carries no nested uac_leg dict")
        return False
    return result.completed and bool(result.files)


def _preserve_non_capture_files(output_dir: Path, stage_dir: Path) -> None:
    """Carry non-capture corpus files (e.g. README.md) across promotion.

    The staging-to-corpus promotion replaces the whole corpus directory; probe
    outputs (wire files, observed JSON) are regenerated but hand-written files
    like ``README.md`` must survive, matching ``_clean_stale_captures``.
    """
    if not output_dir.is_dir():
        return
    for path in output_dir.iterdir():
        if path.is_file() and not (_WIRE_NAME.match(path.name) or path.name == _OBSERVED_NAME):
            shutil.copy2(path, stage_dir / path.name)


def main() -> int:
    """Run the probe, write the captures, and print the summary."""
    _require_extension()
    output_dir = _SCRIPT_DIR / _OUTPUT_DIR_NAME
    stage_dir = output_dir.with_name(output_dir.name + ".staging")
    _clean_stale_captures(output_dir)
    try:
        promoted = _run_and_report(stage_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    if not promoted:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        print("probe FAILED; leaving existing corpus untouched")
        return 1
    if output_dir.exists():
        _preserve_non_capture_files(output_dir, stage_dir)
        shutil.rmtree(output_dir)
    shutil.move(str(stage_dir), str(output_dir))
    print(f"pre-fix baseline captured -> {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
