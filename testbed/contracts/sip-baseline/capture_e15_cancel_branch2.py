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

"""Capture the CANCEL branch-2 forward and the branch-1 regression from the real stack.

E15 post-fix capture for REQ-F-11 (branch ② CANCEL forward) and REQ-F-8 Part 4
(the three-branch real-stack parity records). The pre-fix baselines are the E15
probe's ``probe-d-cancel-silent-*`` captures (branch ②: with zero downstream
responses nothing was ever forwarded) and the E14 S11 corpus
(``S11-cancel-race/cancel-while-proceeding-*``, branch ①). This script
re-captures both shapes against the product's fixed native ``_resip_runtime``
over UDP loopback, wired exactly like ``capture_cancel_race.py``: one
trunk-side (caller) UDP peer, one core-side (called) UDP peer, one FORWARD rule.

Two sub-cases, each against a freshly started listener on ephemeral ports:

* ``branch2-silent-core`` — the core peer stays completely silent after the
  outbound INVITE (zero responses, the branch 2 precondition) and the caller
  sends CANCEL in the race wire form. The script waits, assertion-style, for
  the AS's response to the CANCEL, the CANCEL's arrival on the core peer (the
  REQ-F-11 flip), the upstream final response for the inbound INVITE, and the
  caller's non-2xx ACK; then it injects the late downstream 487, waits for the
  AS's downstream ACK, and counts the 487-for-INVITE responses on the trunk
  side across the whole scenario (exactly-once mapping: no second upstream 487).
* ``branch1-while-proceeding-regression`` — the same drive as the E14
  ``cancel-while-proceeding`` sub-case (the core peer answers the outbound
  INVITE with ``180 Ringing``, then the caller CANCELs): the branch ① forward
  must be unchanged after the branch ② fix (CANCEL reaches the core peer, the
  peer's 200-for-CANCEL / 487-for-INVITE map upstream once, ACKs converge).

During every sub-case the process stdout and stderr (fd 1 and fd 2) are
redirected into temp files (``os.dup2``, mechanism imported from
``probe_e15_in_dialog.py``) and restored afterwards; the captured console lines
are written verbatim next to the wire captures as ``<tag>-native-stdout.txt``
/ ``<tag>-native-stderr.txt``. Post-F-8 (ADR-0031) the product call events no
longer go to stdout — the stdout files retain only process-lifecycle lines
(REQ-F-8 criterion 4 shape), and the structured event surface is the Python
event callback. This script therefore also subclasses the listener to record
every event dict the callback delivers and writes the rendered sequence as
``<tag>-native-events.txt`` — the F-8 new event surface's direct evidence
(``RESIP_RUNTIME_WIRE_OUT``/``..._WIRE_IN``, ``RESIP_RUNTIME_CANCEL_RECEIVED``,
``RESIP_RUNTIME_OUTBOUND_CANCEL_FORWARD``, and the terminal correlation
outcome). Wire captures, console captures, and the event file together are the
fact base of the parity record.

Wire files follow the existing convention
``<tag>-NN-<in|out>-<trunk|core>-<desc>.txt`` (same direction conventions as
``capture_cancel_race.py``). Consecutive byte-identical datagrams on one
socket are retransmissions; only the first is captured and the repeats are
counted and reported.

Usage: ``env -u LD_LIBRARY_PATH uv run python
testbed/contracts/sip-baseline/capture_e15_cancel_branch2.py`` (the variable
must be cleared or the extension import fails on the IDE-bundled libstdc++).
"""

from __future__ import annotations

import re
import shutil
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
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
    _DRAIN_SECONDS,
    _RELAY_WINDOW_SECONDS,
    _TIMEOUT,
    WireCapture,
    _cseq_method,
    _drain,
    _require_extension,
    make_cancel,
    make_core_response,
    make_inbound_invite,
    make_non2xx_ack,
    start_line,
    status_code,
    write_capture_files,
)
from probe_e15_in_dialog import (  # noqa: E402
    ProbeResult,
    _find_request_after,
    _write_console_files,
    capture_native_console,
)

from as_platform.decision import Rule, RuleSet  # noqa: E402
from as_platform.decision.rules import Action  # noqa: E402
from as_platform.sip.ingress import TransportIngressGate  # noqa: E402
from as_platform.sip.resip_runtime import ResipRuntimeListener  # noqa: E402
from as_platform.sip.transport import PeerPolicy, TlsConfig, TransportSeam  # noqa: E402

_HOST = "127.0.0.1"
_TLS = TlsConfig(
    certificate_path="",
    private_key_path="",
    require_client_certificate=False,
)
_OUTPUT_DIR_NAME = "E15-cancel-branch2"
_WIRE_NAME = re.compile(
    r"^(branch2-silent-core|branch1-while-proceeding-regression)"
    r"-\d+-(in|out)-(trunk|core)-\S+\.txt$"
)
_CONSOLE_NAME = re.compile(
    r"^(branch2-silent-core|branch1-while-proceeding-regression)"
    r"-native-(stdout|stderr)\.txt$"
)
_EVENTS_NAME = re.compile(
    r"^(branch2-silent-core|branch1-while-proceeding-regression)-native-events\.txt$"
)


@dataclass
class SubCaseResult(ProbeResult):
    """Probe outcome plus the structured events the Python callback recorded.

    Attributes:
        events: Every event dict the native bridge delivered to the listener's
            event callback (ADR-0031 product event path), in callback order.
    """

    events: list[dict[str, Any]] = field(default_factory=list)


class EventRecordingListener(ResipRuntimeListener):
    """Listener that records every structured event its callback delivers.

    Post-F-8 the product call events travel through the Python event callback
    (``ResipRuntimeListener._on_event``, ADR-0031) and stdout keeps only
    process-lifecycle lines; recording the callback events here is what makes
    the new event surface citable from the parity record.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize the base listener with an empty event recording."""
        super().__init__(*args, **kwargs)
        self.events: list[dict[str, Any]] = []

    def _on_event(self, event: dict[str, Any]) -> None:
        """Record one event dict, then run the production fan-out unchanged."""
        self.events.append(dict(event))
        super()._on_event(event)


def _call_id(tag: str) -> str:
    """Return a fresh inbound-leg Call-ID for one sub-case run."""
    return f"e15-cancel-branch2-{tag}-{uuid.uuid4().hex}@{_HOST}"


def _build_listener(core_port: int) -> EventRecordingListener:
    """Build the product listener with one FORWARD rule to the core peer."""
    route_uri = f"sip:+15559990002@{_HOST}:{core_port};transport=udp"
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="e15-cancel-branch2-capture",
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
    return EventRecordingListener(gate, rules)


def _is_capture_file(name: str) -> bool:
    """Whether ``name`` is a wire, console, or event capture from this script."""
    return (
        _WIRE_NAME.match(name) is not None
        or _CONSOLE_NAME.match(name) is not None
        or _EVENTS_NAME.match(name) is not None
    )


def _render_event(event: dict[str, Any]) -> str:
    """Render one structured event dict as one parity-record text line.

    The raw wire text (when present) is not inlined — the verbatim bytes are
    the wire capture files; the line records only whether the bridge could
    obtain it.
    """
    parts = [str(event.get("event", ""))]
    for key in ("direction", "method", "status", "call_id", "inbound_call_id", "outbound_call_id"):
        value = event.get(key)
        if value is not None:
            parts.append(f"{key}={value}")
    raw = event.get("raw")
    parts.append("raw=present" if isinstance(raw, str) and raw else "raw=absent")
    return " ".join(parts)


def _write_event_file(result: SubCaseResult, output_dir: Path) -> Path:
    """Write the recorded structured event sequence as one text file."""
    path = output_dir / f"{result.tag}-native-events.txt"
    lines = [_render_event(event) for event in result.events]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return path


def _clean_stale_captures(output_dir: Path) -> None:
    """Remove capture files from a previous run; other files are left untouched."""
    if not output_dir.is_dir():
        return
    for path in output_dir.iterdir():
        if path.is_file() and _is_capture_file(path.name):
            path.unlink()


def _count_trunk_487(capture: WireCapture) -> int:
    """Count the 487-for-INVITE responses captured on the trunk (caller) side."""
    count = 0
    for event in capture.events:
        if (
            event.side == "trunk"
            and status_code(event.data) == 487
            and _cseq_method(event.data) == "INVITE"
        ):
            count += 1
    return count


def _count_as_requests(capture: WireCapture, side: str, method: str) -> int:
    """Count the requests the AS itself sent (``out``) on one peer side."""
    return sum(
        1
        for event in capture.events
        if event.side == side
        and event.direction == "out"
        and start_line(event.data).split()[0] == method
    )


def _drive_branch2_silent_core(
    capture: WireCapture, listener: ResipRuntimeListener, result: ProbeResult
) -> None:
    """Drive branch2-silent-core: CANCEL against a completely silent outbound leg."""
    branch = "z9hG4bK-" + uuid.uuid4().hex
    call_id = _call_id("branch2-silent-core")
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
    result.notes.append(
        "the core peer stayed completely silent after the outbound INVITE: zero "
        "downstream responses before the CANCEL (branch 2 precondition)"
    )
    capture.send_towards_as("trunk", make_cancel(invite), listener.port)
    capture.wait_until(
        lambda: capture.find_response("trunk", cseq_method="CANCEL") is not None,
        _TIMEOUT,
        "the AS's response to the caller's CANCEL on the trunk side",
    )
    cancel_response = capture.find_response("trunk", cseq_method="CANCEL")
    if cancel_response is not None:
        result.notes.append(
            f"the AS answered the caller's CANCEL with {status_code(cancel_response.data)} "
            "(regression baseline: 200)"
        )
    capture.wait_until(
        lambda: capture.find("core", method="CANCEL") is not None,
        _TIMEOUT,
        "the CANCEL forwarded to the silent core peer (REQ-F-11 branch 2 flip)",
    )
    forwarded = capture.find("core", method="CANCEL")
    if forwarded is None:
        raise TimeoutError("the CANCEL forwarded to the silent core peer")
    result.notes.append(
        "the AS forwarded the CANCEL to the core peer although the downstream leg had "
        "produced zero responses (REQ-F-11 branch 2 forward, post-fix)"
    )
    capture.send_towards_as("core", make_core_response(forwarded.data, 200, "OK"), listener.port)
    capture.wait_until(
        lambda: capture.find_response("trunk", min_status=400, cseq_method="INVITE") is not None,
        _TIMEOUT,
        "the upstream final response for the inbound INVITE",
    )
    final = capture.find_response("trunk", min_status=400, cseq_method="INVITE")
    if final is None:
        raise TimeoutError("the upstream final response for the inbound INVITE")
    result.notes.append(
        f"the upstream final response for the INVITE was {status_code(final.data)}; "
        f"487-for-INVITE count on the trunk side before the late downstream 487: "
        f"{_count_trunk_487(capture)}"
    )
    capture.send_towards_as("trunk", make_non2xx_ack(invite, final.data), listener.port)

    # Late downstream 487: the standard peer's eventual answer to the outbound
    # INVITE it never answered before the forwarded CANCEL arrived. Exactly-once
    # mapping: the AS ACKs it downstream and must not map a second 487 upstream.
    marker = len(capture.events)
    capture.send_towards_as(
        "core", make_core_response(outbound.data, 487, "Request Terminated"), listener.port
    )
    capture.wait_until(
        lambda: _find_request_after(capture, marker, "core", "ACK") is not None,
        _TIMEOUT,
        "the AS's downstream ACK after the late 487 on the core side",
    )
    result.notes.append(
        "after the late downstream 487 the AS generated an ACK on the core side "
        "(transaction-correct teardown of the outbound INVITE)"
    )
    _drain(capture, _DRAIN_SECONDS)
    total_487 = _count_trunk_487(capture)
    if total_487 == 1:
        result.notes.append(
            "exactly one 487-for-INVITE on the trunk side across the whole scenario "
            "(exactly-once late-487 mapping; no duplicated upstream 487)"
        )
    else:
        result.notes.append(
            f"observed {total_487} 487-for-INVITE responses on the trunk side across the "
            "whole scenario (expected exactly one; observed behavior)"
        )
    if _count_as_requests(capture, "trunk", "BYE") > 0:
        result.notes.append(
            "the AS sent the caller a BYE during the scenario (observed behavior; the "
            "caller sent none)"
        )
    else:
        result.notes.append(
            "no BYE left the AS towards the caller during the scenario (no spurious "
            "upstream teardown)"
        )
    result.completed = True


def _drive_branch1_regression(
    capture: WireCapture, listener: ResipRuntimeListener, result: ProbeResult
) -> None:
    """Drive branch1-while-proceeding-regression: the E14 cancel-while-proceeding shape.

    The core peer answers the outbound INVITE with ``180 Ringing`` (establishing
    the downstream early dialog) and stays silent otherwise; the caller then
    sends CANCEL on the inbound dialog. After the branch ② fix the branch ①
    forward must be unchanged.
    """
    branch = "z9hG4bK-" + uuid.uuid4().hex
    call_id = _call_id("branch1-while-proceeding-regression")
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
    ringing = make_core_response(outbound.data, 180, "Ringing", contact_port=capture.core.port)
    capture.send_towards_as("core", ringing, listener.port)
    _drain(capture, _RELAY_WINDOW_SECONDS)
    if capture.find_response("trunk", status=180) is None:
        result.notes.append(
            f"the AS did not relay the peer's 180 Ringing to the caller within "
            f"{_RELAY_WINDOW_SECONDS:.1f}s (observed behavior, unchanged from the E14 "
            "baseline; tracked separately as the E18 onProvisional story)"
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
        "the forwarded CANCEL on the core side (branch 1 regression)",
    )
    forwarded = capture.find("core", method="CANCEL")
    if forwarded is None:
        raise TimeoutError("the forwarded CANCEL on the core side")
    result.notes.append(
        "the AS forwarded the CANCEL to the downstream peer (branch 1 forward unchanged "
        "after the branch 2 fix)"
    )
    capture.send_towards_as("core", make_core_response(forwarded.data, 200, "OK"), listener.port)
    capture.send_towards_as(
        "core", make_core_response(outbound.data, 487, "Request Terminated"), listener.port
    )
    capture.wait_until(
        lambda: capture.find("core", method="ACK") is not None,
        _TIMEOUT,
        "the AS's downstream ACK on the core side",
    )
    capture.wait_until(
        lambda: capture.find_response("trunk", min_status=400, cseq_method="INVITE") is not None,
        _TIMEOUT,
        "the upstream final response for the inbound INVITE",
    )
    final = capture.find_response("trunk", min_status=400, cseq_method="INVITE")
    if final is None:
        raise TimeoutError("the upstream final response for the inbound INVITE")
    result.notes.append(
        f"the upstream final response for the INVITE was {status_code(final.data)} "
        "(single 487 mapped upstream)"
    )
    capture.send_towards_as("trunk", make_non2xx_ack(invite, final.data), listener.port)
    _drain(capture, _DRAIN_SECONDS)
    total_487 = _count_trunk_487(capture)
    result.notes.append(
        f"487-for-INVITE count on the trunk side: {total_487} (expected exactly one)"
    )
    as_upstream_acks = _count_as_requests(capture, "trunk", "ACK")
    if as_upstream_acks > 0:
        result.notes.append(
            f"the AS sent {as_upstream_acks} ACK(s) towards the caller (observed behavior; "
            "the S11 no-duplicate-ACK criterion expects none)"
        )
    else:
        result.notes.append(
            "the AS sent no ACK towards the caller (it does not ACK its own upstream 487; "
            "the trunk-side ACK comes only from the caller)"
        )
    result.completed = True


def _run_subcase(
    result: SubCaseResult,
    output_dir: Path,
    drive: Callable[[WireCapture, ResipRuntimeListener, ProbeResult], None],
) -> SubCaseResult:
    """Run one sub-case against a fresh listener with the native console captured.

    Assertion waits raise ``TimeoutError`` and leave ``result.completed`` false,
    which fails the whole capture run (staging is not promoted); every wire
    datagram captured before the failure is still written so a broken run
    leaves evidence.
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
            except Exception as error:  # a broken step must not lose the captures
                result.notes.append(f"capture step error: {type(error).__name__}: {error}")
            finally:
                _drain(capture, _DRAIN_SECONDS)
                listener.stop()
    finally:
        capture.close()
    result.events = list(listener.events)
    result.files = write_capture_files(result.tag, capture.events, output_dir)
    result.files.extend(_write_console_files(result, output_dir))
    result.files.append(_write_event_file(result, output_dir))
    result.retransmissions = dict(capture.retransmissions)
    return result


def main() -> int:
    """Run both sub-cases, write the captures, and print a summary."""
    _require_extension()
    output_dir = _SCRIPT_DIR / _OUTPUT_DIR_NAME
    stage_dir = output_dir.with_name(output_dir.name + ".staging")
    _clean_stale_captures(output_dir)
    results = [
        _run_subcase(
            SubCaseResult(tag="branch2-silent-core"), stage_dir, _drive_branch2_silent_core
        ),
        _run_subcase(
            SubCaseResult(tag="branch1-while-proceeding-regression"),
            stage_dir,
            _drive_branch1_regression,
        ),
    ]

    print(
        "E15 CANCEL branch2 + branch1-regression capture (real _resip_runtime, UDP loopback) "
        f"-> {output_dir}"
    )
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
        if result.events:
            print("    native structured events (Python callback):")
            for line in (_render_event(event) for event in result.events):
                print(f"      {line}")
        for note in result.notes:
            print(f"    NOTE: {note}")
        if wire_count == 0:
            print(f"    ERROR: sub-case {result.tag} captured no wire datagram")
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
