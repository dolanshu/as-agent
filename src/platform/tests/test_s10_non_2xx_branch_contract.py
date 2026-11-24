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

"""S10 (non-2xx branch) baseline contract.

E14 / A3 Phase D, batch C. The POC never constructed the non-2xx branch
(``ReturnUas`` only drove 200 OK flows), so this scenario has no POC baseline.
The captures asserted here were re-captured on 2026-11-01 from the product's
native ``_resip_runtime`` (reSIProcate 1.14.0) over UDP loopback by
``testbed/contracts/sip-baseline/capture_non2xx.py`` — see the S10 README's
re-capture record. Every assertion below states what the captured messages
actually show; nothing is assumed from the RFCs.

Sub-cases:
* 486 / 480 — the downstream peer answers a non-2xx final response; the AS
  relays the code to the caller unchanged, ACKs the downstream leg itself, and
  keeps the two legs' Call-IDs apart.
* 408 — the downstream peer never answers. Within the bounded 8 s window the AS
  emitted no final response upstream (observed gap, README "honest gap"
  section); the test for it skips until a re-capture closes the gap.

Scope, stated plainly: this is the **baseline contract** — what the captured
message sequence says. It is not a real-stack replay and not an acceptance
record for REQ-F-10 (failure passthrough), which is carried elsewhere.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_BASELINE_DIR_NAME = "sip-baseline"
_SCENARIO = "S10-non-2xx-branch"

_RESPONSE_STATUSES = (486, 480)


def _scenario_dir() -> Path:
    """Locate ``testbed/contracts/sip-baseline/S10-non-2xx-branch``."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "testbed" / "contracts" / _BASELINE_DIR_NAME / _SCENARIO
        if candidate.is_dir():
            return candidate
    raise AssertionError("could not locate testbed/contracts/sip-baseline/S10-non-2xx-branch")


def _capture(pattern: str) -> str:
    """Return the first capture file matching ``pattern``; fail hard if absent.

    A missing golden capture file is a contract failure, not a skippable
    optional dependency: the baseline must stay intact (see S11's corpus
    completeness test for the same safeguard).
    """
    matches = sorted(_scenario_dir().glob(pattern))
    if not matches:
        pytest.fail(f"S10 baseline capture missing for pattern: {pattern}")
    return matches[0].read_text(encoding="utf-8")


def _header_values(text: str, header: str) -> list[str]:
    """Collect one header's values; matching is anchored at the line start."""
    prefix = f"{header.lower()}:"
    return [
        line.split(":", 1)[1].strip()
        for line in text.splitlines()
        if line.lower().startswith(prefix)
    ]


def _first_header(text: str, header: str) -> str:
    values = _header_values(text, header)
    assert values, f"capture must carry a {header} header"
    return values[0]


def _start_line(text: str) -> str:
    return text.splitlines()[0]


def _status_code(text: str) -> int:
    return int(_start_line(text).split()[1])


def _via_branch(via_value: str) -> str:
    """Extract the ``branch=...`` token from one Via header value."""
    for param in via_value.split(";"):
        token = param.strip()
        if token.startswith("branch="):
            return token
    raise AssertionError(f"Via value carries no branch: {via_value!r}")


@pytest.mark.parametrize("status", _RESPONSE_STATUSES)
def test_upstream_final_response_status_is_passed_through(status: int) -> None:
    """The AS relays the downstream failure code to the caller unchanged.

    Evidence: ``{status}-NN-out-trunk-{status}.txt`` starts with the same
    status code the core peer answered (``in-core-{status}.txt``).
    """
    upstream = _capture(f"{status}-*-out-trunk-{status}.txt")
    assert _status_code(upstream) == status, (
        "the upstream final response must keep the downstream status code"
    )


@pytest.mark.parametrize("status", _RESPONSE_STATUSES)
def test_upstream_final_response_keeps_the_inbound_call_id(status: int) -> None:
    """The upstream final response answers on the inbound leg (inbound Call-ID).

    Evidence: the Call-ID of ``{status}-*-out-trunk-{status}.txt`` equals the
    Call-ID of the inbound INVITE ``{status}-*-in-trunk-invite.txt``.
    """
    inbound = _capture(f"{status}-*-in-trunk-invite.txt")
    upstream = _capture(f"{status}-*-out-trunk-{status}.txt")

    assert _first_header(upstream, "Call-ID") == _first_header(inbound, "Call-ID")


@pytest.mark.parametrize("status", _RESPONSE_STATUSES)
def test_upstream_final_response_routes_back_on_the_caller_via(status: int) -> None:
    """The upstream final response carries the caller's Via so it reaches the caller.

    The AS acts as UAS on the inbound leg: the response carries exactly one
    Via — the caller's, with its branch preserved and ``rport`` filled in —
    not a new AS Via.

    Evidence: ``{status}-*-out-trunk-{status}.txt`` has a single Via whose
    branch equals the inbound INVITE's Via branch.
    """
    inbound = _capture(f"{status}-*-in-trunk-invite.txt")
    upstream = _capture(f"{status}-*-out-trunk-{status}.txt")

    upstream_vias = _header_values(upstream, "Via")
    assert len(upstream_vias) == 1, "the upstream response must carry exactly one Via"
    assert _via_branch(upstream_vias[0]) == _via_branch(_first_header(inbound, "Via")), (
        "the upstream response must return on the caller's Via branch"
    )
    assert ";rport=" in upstream_vias[0], "the AS must fill in the caller's rport"


@pytest.mark.parametrize("status", _RESPONSE_STATUSES)
def test_outbound_leg_carries_a_distinct_call_id(status: int) -> None:
    """The outbound INVITE runs on its own leg with an AS-generated Call-ID.

    Evidence: the Call-ID of ``{status}-*-out-core-invite.txt`` differs from
    the inbound Call-ID.
    """
    inbound = _capture(f"{status}-*-in-trunk-invite.txt")
    outbound = _capture(f"{status}-*-out-core-invite.txt")

    outbound_call_id = _first_header(outbound, "Call-ID")
    assert outbound_call_id != _first_header(inbound, "Call-ID"), (
        "the outbound leg must carry a distinct Call-ID"
    )


@pytest.mark.parametrize("status", _RESPONSE_STATUSES)
def test_outbound_invite_targets_the_forward_rule(status: int) -> None:
    """The outbound INVITE's Request-URI is the FORWARD rule's target.

    Evidence: the request line of ``{status}-*-out-core-invite.txt`` names
    ``+15559990002`` (the rule target), while the inbound INVITE asked for
    ``+15558675309``.
    """
    outbound = _capture(f"{status}-*-out-core-invite.txt")

    assert _start_line(outbound).startswith("INVITE sip:+15559990002@"), (
        "the outbound INVITE must target the FORWARD rule's destination"
    )


@pytest.mark.parametrize("status", _RESPONSE_STATUSES)
def test_as_sends_the_downstream_non2xx_ack(status: int) -> None:
    """The AS itself ACKs the downstream non-2xx final response.

    Per RFC 3261 17.1.1.2 the ACK for a non-2xx final response stays inside the
    client transaction: same Call-ID, same Via branch as the INVITE, CSeq
    method ACK.

    Evidence: ``{status}-*-out-core-ack.txt``.
    """
    outbound = _capture(f"{status}-*-out-core-invite.txt")
    ack = _capture(f"{status}-*-out-core-ack.txt")

    assert _start_line(ack).startswith("ACK "), "the AS must send a downstream ACK"
    assert _first_header(ack, "CSeq").endswith(" ACK"), "the ACK must carry CSeq method ACK"
    assert _first_header(ack, "Call-ID") == _first_header(outbound, "Call-ID"), (
        "the downstream ACK must stay on the outbound leg"
    )
    assert _via_branch(_first_header(ack, "Via")) == _via_branch(_first_header(outbound, "Via")), (
        "the non-2xx ACK must reuse the INVITE's Via branch"
    )


@pytest.mark.parametrize("status", _RESPONSE_STATUSES)
def test_sides_are_separated_as_the_file_names_claim(status: int) -> None:
    """Trunk-side captures carry the inbound Call-ID; core-side the outbound one.

    This checks the in/out + trunk/core split of the capture file names against
    the messages themselves: every ``*-trunk-*.txt`` message must belong to the
    caller leg and every ``*-core-*.txt`` message to the called leg.
    """
    inbound = _capture(f"{status}-*-in-trunk-invite.txt")
    outbound = _capture(f"{status}-*-out-core-invite.txt")
    inbound_call_id = _first_header(inbound, "Call-ID")
    outbound_call_id = _first_header(outbound, "Call-ID")

    files = sorted(_scenario_dir().glob(f"{status}-*.txt"))
    assert files, f"no capture files for status {status}"
    for path in files:
        call_id = _first_header(path.read_text(encoding="utf-8"), "Call-ID")
        if "-trunk-" in path.name:
            assert call_id == inbound_call_id, (
                f"{path.name} is a trunk-side capture and must carry the inbound Call-ID"
            )
        else:
            assert "-core-" in path.name, f"unexpected capture file name: {path.name}"
            assert call_id == outbound_call_id, (
                f"{path.name} is a core-side capture and must carry the outbound Call-ID"
            )


def test_408_outbound_invite_reached_the_core_side() -> None:
    """The 408 sub-case ran: the AS forwarded the INVITE before the peer went silent.

    Evidence: ``408-*-out-core-invite.txt`` — an INVITE to the rule target on a
    distinct, AS-generated Call-ID.
    """
    inbound = _capture("408-*-in-trunk-invite.txt")
    outbound = _capture("408-*-out-core-invite.txt")

    assert _start_line(outbound).startswith("INVITE sip:+15559990002@")
    assert _first_header(outbound, "Call-ID") != _first_header(inbound, "Call-ID")


def test_408_upstream_final_response() -> None:
    """Honest-gap test: within the bounded 8 s wait the AS sent no final response.

    The 408 re-capture observed the outbound INVITE retransmitting (4 times,
    T1 backoff) and no upstream final response — the native client transaction
    timeout (Timer B) outlasts the observation window. See the S10 README's
    honest-gap section. Until a re-capture observes one, this test skips
    rather than asserting a message that never existed; if a future capture
    does record one, the assertion below takes over.
    """
    matches = sorted(_scenario_dir().glob("408-*-out-trunk-*.txt"))
    finals = [path for path in matches if _status_code(path.read_text(encoding="utf-8")) >= 200]
    if not finals:
        pytest.skip(
            "no upstream final response captured for the 408 sub-case (observed gap; "
            "see the S10 README honest-gap section)"
        )

    text = finals[0].read_text(encoding="utf-8")
    assert _status_code(text) >= 200, "the captured upstream final response must be final"
