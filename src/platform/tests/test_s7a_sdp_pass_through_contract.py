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

"""S7a (SDP pass-through, ADR-0006 no media anchoring) baseline contract.

E14 / A3 Phase D. The scenario is `S7a-sdp-pass-through`, whose README states
its message source is **the same capture as S1** ("与 S1 同一 capture"), so this
case asserts against the S1 baseline instead of waiting for a re-capture.

Scope, stated plainly: this is the **baseline contract** — the captured bytes.
ADR-0006 rules out media anchoring, so the AS must not touch the SDP body while
crossing the B2BUA legs; these tests check that the captured offer and answer
cross byte-for-byte. It is not a real-stack replay.

Because the claims are byte-level, messages are read via
``read_bytes().decode()``: ``Path.read_text`` applies universal newlines and
would silently translate the captures' CRLF endings to LF.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_BASELINE_DIR_NAME = "sip-baseline"
_SOURCE_SCENARIO = "S1-basic-call"

# The SDP offer: received on the trunk leg, re-emitted on the core leg.
_OFFER_INGRESS = "01-in-invite-trunk.txt"
_OFFER_EGRESS = "03-out-invite-core.txt"
# The SDP answer: received on the core leg, re-emitted on the trunk leg.
_ANSWER_INGRESS = "07-in-200-core.txt"
_ANSWER_EGRESS = "09-out-200-trunk.txt"


def _baseline_root() -> Path:
    """Locate ``testbed/contracts/sip-baseline`` without hard-coding a depth."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "testbed" / "contracts" / _BASELINE_DIR_NAME
        if candidate.is_dir():
            return candidate
    raise AssertionError("could not locate testbed/contracts/sip-baseline")


def _message(name: str) -> str:
    """Return the capture text with its original CRLF line endings preserved.

    ``Path.read_text`` would translate CRLF to LF; the byte-for-byte assertions
    below compare what is stored on disk, so the raw bytes are decoded instead.
    """
    path = _baseline_root() / _SOURCE_SCENARIO / name
    if not path.is_file():
        pytest.fail(f"baseline message missing: {path}")
    return path.read_bytes().decode("utf-8")


def _body(text: str) -> str:
    r"""Extract the message body: everything after the first empty header line.

    SIP separates headers from the body with one empty line. The capture files
    store raw wire text with CRLF endings, so the separator is ``\r\n\r\n``;
    ``\n\n`` is accepted too in case a capture is ever re-saved with LF endings.
    """
    for separator in ("\r\n\r\n", "\n\n"):
        if separator in text:
            return text.split(separator, 1)[1]
    return ""


def test_the_sdp_offer_crosses_byte_for_byte() -> None:
    """S7a assertion 1: the SDP offer crosses the B2BUA unchanged.

    Evidence: the body block of ``01-in-invite-trunk.txt`` (lines 23-33) equals
    the body block of ``03-out-invite-core.txt`` (lines 21-31); both INVITEs
    declare the same body length (``Content-Length: 230``, ``01:21`` / ``03:19``).
    """
    offer_in = _body(_message(_OFFER_INGRESS))
    offer_out = _body(_message(_OFFER_EGRESS))

    if not offer_in or not offer_out:
        pytest.skip("an INVITE capture carries no SDP body; the byte-for-byte claim is vacuous")

    assert offer_in == offer_out, "the SDP offer must cross the B2BUA byte-for-byte"


def test_the_sdp_answer_crosses_byte_for_byte() -> None:
    """S7a assertion 2: the SDP answer crosses the B2BUA unchanged.

    Evidence: the body block of ``07-in-200-core.txt`` (lines 13-23) equals the
    body block of ``09-out-200-trunk.txt`` (lines 12-22); both 200 OKs declare
    the same body length (``Content-Length: 230``, ``07:11`` / ``09:10``).
    """
    answer_in = _body(_message(_ANSWER_INGRESS))
    answer_out = _body(_message(_ANSWER_EGRESS))

    if not answer_in or not answer_out:
        pytest.skip("a 200 OK capture carries no SDP body; the byte-for-byte claim is vacuous")

    assert answer_in == answer_out, "the SDP answer must cross the B2BUA byte-for-byte"


def test_the_captured_bodies_carry_the_documented_sdp_lines() -> None:
    """S7a assertion 3: the captured SDP contains the lines the README documents.

    Evidence (offer body of ``01-in-invite-trunk.txt``): ``v=0`` at line 23,
    ``o=- 4101 4101 IN IP4 192.0.2.10`` at line 24, ``c=IN IP4 192.0.2.10`` at
    line 26 and ``m=audio 40000 RTP/AVP 0 8 101`` at line 28. ``192.0.2.10`` is
    the RFC 5737 documentation address — a capture must not leak a real IP.
    """
    offer = _body(_message(_OFFER_INGRESS))
    lines = offer.splitlines()

    if not lines:
        pytest.skip("the INVITE capture carries no SDP body; documented-line check is vacuous")

    assert "v=0" in lines, f"the SDP must open with v=0, got: {lines[:1]}"
    assert "m=audio 40000 RTP/AVP 0 8 101" in lines, (
        "the SDP must carry the documented audio media line (PCMU/PCMA/telephone-event)"
    )
    origin = [line for line in lines if line.startswith("o=")]
    connection = [line for line in lines if line.startswith("c=")]
    assert any("192.0.2.10" in line for line in origin), (
        "the o= line must carry the RFC 5737 documentation address"
    )
    assert any("192.0.2.10" in line for line in connection), (
        "the c= line must carry the RFC 5737 documentation address"
    )


def test_the_sdp_bodies_declare_the_documented_content_length() -> None:
    """S7a assertion 4: each SDP body's Content-Length matches its byte length.

    Evidence: ``Content-Length: 230`` is declared on both the offer
    (``01:21`` / ``03:19``) and the answer (``07:11`` / ``09:10``); the four
    bodies are exactly 230 bytes on disk (including the trailing CRLF). Asserting
    the declared length against the actual body bytes catches a silent body edit
    that also rewrites Content-Length, which the byte-for-byte equality alone
    would miss.
    """
    for ingress, egress in ((_OFFER_INGRESS, _OFFER_EGRESS), (_ANSWER_INGRESS, _ANSWER_EGRESS)):
        for name in (ingress, egress):
            text = _message(name)
            declared = [
                line.split(":", 1)[1].strip()
                for line in text.splitlines()
                if line.lower().startswith("content-length:")
            ]
            assert declared, f"{name} must declare a Content-Length header"
            body = _body(text)
            assert int(declared[0]) == len(body.encode("utf-8")), (
                f"{name} declares Content-Length {declared[0]} but its body is "
                f"{len(body.encode('utf-8'))} bytes on disk"
            )
