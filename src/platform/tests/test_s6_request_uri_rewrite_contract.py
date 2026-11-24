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

"""S6 (Request-URI rewrite by routing rule R-MOB-CM-40) baseline contract.

E14 / A3 Phase D. The scenario is `S6-request-uri-rewrite`, whose README
states its message source is **the same capture as S1** ("与 S1 同一 capture"),
so this case asserts against the S1 baseline instead of waiting for a
re-capture.

Scope, stated plainly: this is the **baseline contract** — what the captured
Request-URI lines say about rule R-MOB-CM-40 (``strip_prefix: "+86"`` +
``prepend: "0"`` + ``to_format: national``, per the S6 README). It is not a
real-stack replay of the rule engine — the capture only shows two user-part
shapes (E.164 in, national out); it does not prove which configuration rule
performed the rewrite, and this layer asserts no such attribution.

Ports: the ``127.0.0.1:45363`` / ``127.0.0.1:47288`` numbers appearing in the
docstrings below are **ephemeral ports of this one capture**, not part of the
contract. They are asserted only in relative terms (the two legs differ), so a
re-capture does not require touching the assertions here — only the docstring
citations would drift.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_BASELINE_DIR_NAME = "sip-baseline"
_SOURCE_SCENARIO = "S1-basic-call"

_INGRESS_INVITE = "01-in-invite-trunk.txt"
_EGRESS_INVITE = "03-out-invite-core.txt"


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
        pytest.fail(f"baseline message missing: {path}")
    return path.read_text(encoding="utf-8")


def _split_request_uri(text: str) -> tuple[str, str]:
    """Split the request line's Request-URI into its ``(user, host:port)`` parts.

    The baseline captures use plain ``sip:user@host:port`` Request-URIs;
    anything else fails loudly instead of asserting against a mis-parsed value.
    """
    request_line = text.splitlines()[0]
    parts = request_line.split()
    assert len(parts) >= 2 and parts[1].lower().startswith("sip:"), (
        f"unexpected request line: {request_line!r}"
    )
    user, separator, host_port = parts[1][4:].partition("@")
    assert separator, f"Request-URI without a user@host split: {parts[1]!r}"
    return user, host_port


def test_ingress_request_uri_is_e164_aimed_at_the_trunk_side() -> None:
    """S6 assertion 1: the ingress Request-URI is E.164, aimed at the trunk side.

    Evidence: ``S1-basic-call/01-in-invite-trunk.txt:1`` →
    ``INVITE sip:+8613800138000@127.0.0.1:45363 SIP/2.0``.
    """
    user, host_port = _split_request_uri(_message(_INGRESS_INVITE))

    assert user == "+8613800138000", f"the ingress user part must be E.164, got: {user}"
    # The port is an ephemeral artefact of this capture, so it is NOT pinned to
    # a literal value here; only the host:port being present is checked. That
    # the two legs differ is asserted by test_the_two_legs_target_different_endpoints.
    assert host_port, (
        f"the ingress INVITE must name a host:port target on the trunk side, got: {host_port!r}"
    )


def test_egress_request_uri_is_national_aimed_at_the_core_side() -> None:
    """S6 assertion 2: the egress Request-URI is national form, aimed at the core side.

    Evidence: ``S1-basic-call/03-out-invite-core.txt:1`` →
    ``INVITE sip:013800138000@127.0.0.1:47288 SIP/2.0``.
    """
    user, host_port = _split_request_uri(_message(_EGRESS_INVITE))

    assert user == "013800138000", f"the egress user part must be national form, got: {user}"
    # Same as the ingress leg: the port is ephemeral and is not pinned to a
    # literal value; only its presence is checked here.
    assert host_port, (
        f"the egress INVITE must name a host:port target on the core side, got: {host_port!r}"
    )


def test_the_rewrite_keeps_the_same_subscriber() -> None:
    """S6 assertion 3: the E.164 and national forms name the same subscriber.

    Rule R-MOB-CM-40 (per the S6 README) translates ``+8613800138000`` by
    stripping the ``+86`` prefix and prepending ``0``; so normalizing each
    captured form — strip the E.164 country code, strip the national trunk
    prefix — must land on the same subscriber number.

    Evidence: ``01-in-invite-trunk.txt:1`` → ``+8613800138000`` and
    ``03-out-invite-core.txt:1`` → ``013800138000``.
    """
    ingress_user, _ = _split_request_uri(_message(_INGRESS_INVITE))
    egress_user, _ = _split_request_uri(_message(_EGRESS_INVITE))

    assert ingress_user.startswith("+86"), (
        f"the ingress user part must be E.164 form, got: {ingress_user}"
    )
    assert egress_user.startswith("0") and not egress_user.startswith("+86"), (
        f"the egress user part must be national form, got: {egress_user}"
    )
    assert ingress_user[3:] == egress_user[1:], (
        f"both forms must normalize to the same subscriber: {ingress_user} vs {egress_user}"
    )


def test_the_two_legs_target_different_endpoints() -> None:
    """S6 assertion 4: the rewrite retargets the host:port, not only the user part.

    Evidence: ``01-in-invite-trunk.txt:1`` names ``127.0.0.1:45363`` (trunk
    side) while ``03-out-invite-core.txt:1`` names ``127.0.0.1:47288`` (core
    side) — the same pair of endpoints the S8 case asserts routing across.
    Those port numbers are ephemeral artefacts of this capture, so the only
    thing pinned here is that the two legs differ.
    """
    _, ingress_target = _split_request_uri(_message(_INGRESS_INVITE))
    _, egress_target = _split_request_uri(_message(_EGRESS_INVITE))

    assert ingress_target != egress_target, (
        "the rewrite must retarget to a different host:port: "
        f"ingress={ingress_target!r}, egress={egress_target!r}"
    )
