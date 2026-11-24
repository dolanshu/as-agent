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

"""S8 (Route / Record-Route handling) baseline contract.

E14 / A3 Phase D. The scenario is `S8-route-record-route`, whose README states
its message source is **the same capture as S1** ("与 S1 同一 capture"), so this
case asserts against the S1 baseline instead of waiting for a re-capture.

Why this exists: the execution plan originally scheduled S8 as blocked pending an
M2 probe re-capture, on the premise that the baseline lacked Route /
Record-Route headers. That premise does not hold on disk — all four of S8's key
assertions already have data (see the file:line pointers in each test below), so
the premise was a stale description and S8 was folded back to the front of the
ordering (`handoff/2026-10-29-r2612-cont-execution-plan.md` §10).

Scope, stated plainly: this is the **baseline contract** — what the captured
message sequence says. It is not a real-stack replay and not an acceptance record
for REQ-F-5 (trunk-side Record-Route forwarding), which is carried by E16.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_BASELINE_DIR_NAME = "sip-baseline"
_SOURCE_SCENARIO = "S1-basic-call"

_INBOUND_INVITE = "01-in-invite-trunk.txt"
_OUTBOUND_INVITE = "03-out-invite-core.txt"
_DOWNSTREAM_200 = "07-in-200-core.txt"


def _baseline_root() -> Path:
    """Locate ``testbed/contracts/sip-baseline`` without hard-coding a depth."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "testbed" / "contracts" / _BASELINE_DIR_NAME
        if candidate.is_dir():
            return candidate
    raise AssertionError("could not locate testbed/contracts/sip-baseline")


def _message(name: str) -> str:
    path = _baseline_root() / _SOURCE_SCENARIO / name
    if not path.is_file():
        pytest.skip(f"baseline message missing: {path}")
    return path.read_text(encoding="utf-8")


def _header_values(text: str, header: str) -> list[str]:
    """Collect one header's values; matching is on the header name only.

    ``Route`` never matches ``Record-Route`` because the comparison is anchored
    at the start of the line.
    """
    prefix = f"{header.lower()}:"
    return [
        line.split(":", 1)[1].strip()
        for line in text.splitlines()
        if line.lower().startswith(prefix)
    ]


def _route_target(route_value: str) -> str:
    """Extract ``host:port`` from a Route value such as ``<sip:127.0.0.1:47288;lr>``."""
    uri = route_value.strip().strip("<>")
    if uri.lower().startswith("sip:"):
        uri = uri.split(":", 1)[1]
    return uri.split(";")[0]


def test_inbound_invite_carries_the_ssbc_route_header() -> None:
    """S8 assertion 1: the inbound INVITE carries the Route inserted by the S-SBC.

    Evidence: ``S1-basic-call/01-in-invite-trunk.txt:11`` →
    ``Route: <sip:127.0.0.1:47288;lr>``.
    """
    routes = _header_values(_message(_INBOUND_INVITE), "Route")

    assert routes, "the inbound INVITE must carry a Route header"
    assert any(";lr" in value for value in routes), "the Route target must be a loose router (;lr)"


def test_outbound_invite_is_sent_to_the_route_target() -> None:
    """S8 assertion 2: the AS sends the INVITE to the address the Route names.

    Evidence: ``01-in-invite-trunk.txt:11`` names ``127.0.0.1:47288`` and
    ``03-out-invite-core.txt:1`` requests ``INVITE sip:...@127.0.0.1:47288``.
    """
    inbound = _message(_INBOUND_INVITE)
    outbound = _message(_OUTBOUND_INVITE)

    routes = _header_values(inbound, "Route")
    assert routes, "the inbound INVITE must carry a Route header"

    target = _route_target(routes[0])
    request_line = outbound.splitlines()[0]

    assert target, "the Route value must name a host:port target"
    assert target in request_line, (
        f"the outbound INVITE must be sent to {target}, got: {request_line}"
    )


def test_route_is_consumed_on_the_outbound_leg() -> None:
    """S8 assertion 3: the AS consumes the Route; the outbound leg must not repeat it.

    Evidence: ``03-out-invite-core.txt`` contains zero ``Route:`` headers.
    """
    assert _header_values(_message(_OUTBOUND_INVITE), "Route") == []


def test_downstream_200_ok_carries_record_route() -> None:
    """S8 assertion 4: the downstream peer's 200 OK carries Record-Route.

    Evidence: ``07-in-200-core.txt:9`` → ``Record-Route: <sip:127.0.0.1:47288;lr>``
    (supplemented 2026-10-12, per the S8 README's 补采记录 — not an original POC
    capture, and this test does not claim otherwise).
    """
    text = _message(_DOWNSTREAM_200)

    assert text.splitlines()[0].startswith("SIP/2.0 200"), "the message must be a 200 OK"
    assert _header_values(text, "Record-Route"), "the 200 OK must carry a Record-Route header"


def test_the_as_needs_no_record_route_on_its_uac_leg() -> None:
    """S8 assertion 4: acting as UAC, the AS needs no Record-Route — Via is enough.

    The out-leg is the AS's own leg (B2BUA; one leg each), so reachability comes
    from its own ``Via`` address, not from a Record-Route the AS inserts.

    Evidence: ``03-out-invite-core.txt:2`` → ``Via: SIP/2.0/UDP
    127.0.0.1:45363;rport;branch=...``, and the file contains zero
    ``Record-Route:`` headers.
    """
    text = _message(_OUTBOUND_INVITE)

    vias = _header_values(text, "Via")
    assert vias, "the UAC leg must carry a Via naming the AS's own address"
    assert _header_values(text, "Record-Route") == [], (
        "the AS inserts no Record-Route on its own UAC leg; Via carries the return path"
    )
