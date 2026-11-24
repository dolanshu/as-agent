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

"""S9 (in-dialog request routing) baseline contract.

E14 / A3 Phase D. The scenario `S9-in-dialog-routing` has no capture directory
of its own; per the adjudicated S8 fold-back precedent its baseline evidence is
**the same capture as S1** — the in-dialog BYE exchange (files 11-14) that ends
the basic call. This case asserts against that capture instead of waiting for a
re-capture.

ADR-0019 §5 defines S9 as: after a dialog is established, a received BYE /
re-INVITE / UPDATE is still processed by the AS and answered per the Route set.
This capture exercises only the BYE half — re-INVITE / UPDATE belong to E15
(native-stack F-9, not yet implemented) and are not asserted here.

Scope, stated plainly: this is the **baseline contract** — what the captured
message sequence says. It is not a real-stack replay. And because neither
in-dialog BYE in this capture carries a Route header (last test below), the
"per the Route set" half of the S9 definition is NOT proven by this capture;
that gap is recorded in the S9 README's honest-gaps section.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_BASELINE_DIR_NAME = "sip-baseline"
_SOURCE_SCENARIO = "S1-basic-call"

_INGRESS_INVITE = "01-in-invite-trunk.txt"
_EGRESS_INVITE = "03-out-invite-core.txt"
_DOWNSTREAM_200 = "07-in-200-core.txt"
_TRUNK_200 = "09-out-200-trunk.txt"
_CORE_BYE = "11-in-bye-core.txt"
_CORE_BYE_200 = "12-out-200-core.txt"
_TRUNK_BYE = "13-out-bye-trunk.txt"
_TRUNK_BYE_200 = "14-in-200-trunk.txt"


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


def _header_values(text: str, header: str) -> list[str]:
    """Collect one header's values; matching is on the header name only."""
    prefix = f"{header.lower()}:"
    return [
        line.split(":", 1)[1].strip()
        for line in text.splitlines()
        if line.lower().startswith(prefix)
    ]


def _dialog_tag(text: str, header: str) -> str | None:
    """Extract a From/To header's ``tag`` parameter, if the header carries one."""
    tags = [
        part.split("=", 1)[1].strip()
        for value in _header_values(text, header)
        for part in value.split(";")[1:]
        if part.strip().lower().startswith("tag=")
    ]
    return tags[0] if tags else None


def test_core_leg_bye_belongs_to_the_core_leg_dialog() -> None:
    """S9 assertion 1: the core leg's BYE is in-dialog with the egress INVITE.

    On the core leg the AS is the UAC (it sent ``03``), so the dialog's local
    tag is the INVITE's From tag and the remote tag is the To tag the peer's
    200 OK added. A BYE arriving from that peer must swap the two roles (RFC
    3261 §12.2.1.1): remote tag in From, local tag in To.

    Evidence: Call-ID ``48f64baa94fdfcfdd79af4128905d375-b2b_1`` at
    ``03-out-invite-core.txt:6`` and ``11-in-bye-core.txt:6``; local tag
    ``28dd5ef2583235ef5d23e9e9276b4cbc`` at ``03-out-invite-core.txt:4``;
    remote tag ``443d391da474eeddd812c252851d3246`` at
    ``07-in-200-core.txt:4``; the BYE carries remote-in-From / local-in-To at
    ``11-in-bye-core.txt:4-5``.
    """
    invite = _message(_EGRESS_INVITE)
    bye = _message(_CORE_BYE)

    invite_call_ids = _header_values(invite, "Call-ID")
    bye_call_ids = _header_values(bye, "Call-ID")
    assert invite_call_ids, "the egress INVITE must carry a Call-ID"
    assert bye_call_ids, "the core leg's BYE must carry a Call-ID"
    assert bye_call_ids[0] == invite_call_ids[0], (
        f"the BYE must reuse the core leg's Call-ID {invite_call_ids[0]}, got: {bye_call_ids[0]}"
    )

    local_tag = _dialog_tag(invite, "From")
    remote_tag = _dialog_tag(_message(_DOWNSTREAM_200), "To")
    bye_from_tag = _dialog_tag(bye, "From")
    bye_to_tag = _dialog_tag(bye, "To")
    assert local_tag is not None, "the core leg INVITE must establish the local tag"
    assert remote_tag is not None, "the core leg 200 OK must establish the remote tag"
    assert bye_from_tag == remote_tag, (
        f"the inbound BYE must carry the remote tag in From, "
        f"expected {remote_tag}, got: {bye_from_tag}"
    )
    assert bye_to_tag == local_tag, (
        f"the inbound BYE must carry the local tag in To, expected {local_tag}, got: {bye_to_tag}"
    )


def test_trunk_leg_bye_belongs_to_the_trunk_leg_dialog() -> None:
    """S9 assertion 2: the AS originates the trunk leg's BYE inside its dialog.

    On the trunk leg the AS was the UAS of the INVITE (``01``) but is the UAC
    of the BYE (``13``): as an in-dialog request sent by the holder of the
    local tag, the BYE must carry the AS's own tag in From and the peer's tag
    in To (RFC 3261 §12.2.1.1). The local tag is the To tag the AS added in
    its 200 OK (``09``); the remote tag is the INVITE's From tag.

    Evidence: Call-ID ``48f64baa94fdfcfdd79af4128905d375`` at
    ``01-in-invite-trunk.txt:6`` and ``13-out-bye-trunk.txt:6``; remote tag
    ``b609018f3db67e29442268935be4c876`` at ``01-in-invite-trunk.txt:4``;
    local tag ``e9d7cbe8c2f52e366e0f8124a1c4ea3c`` at
    ``09-out-200-trunk.txt:4``; the BYE carries local-in-From / remote-in-To
    at ``13-out-bye-trunk.txt:4-5``.
    """
    invite = _message(_INGRESS_INVITE)
    bye = _message(_TRUNK_BYE)

    invite_call_ids = _header_values(invite, "Call-ID")
    bye_call_ids = _header_values(bye, "Call-ID")
    assert invite_call_ids, "the ingress INVITE must carry a Call-ID"
    assert bye_call_ids, "the trunk leg's BYE must carry a Call-ID"
    assert bye_call_ids[0] == invite_call_ids[0], (
        f"the BYE must reuse the trunk leg's Call-ID {invite_call_ids[0]}, got: {bye_call_ids[0]}"
    )

    remote_tag = _dialog_tag(invite, "From")
    local_tag = _dialog_tag(_message(_TRUNK_200), "To")
    bye_from_tag = _dialog_tag(bye, "From")
    bye_to_tag = _dialog_tag(bye, "To")
    assert remote_tag is not None, "the ingress INVITE must establish the remote tag"
    assert local_tag is not None, "the trunk leg 200 OK must establish the local tag"
    assert bye_from_tag == local_tag, (
        f"the outgoing BYE must carry the local tag in From, "
        f"expected {local_tag}, got: {bye_from_tag}"
    )
    assert bye_to_tag == remote_tag, (
        f"the outgoing BYE must carry the remote tag in To, "
        f"expected {remote_tag}, got: {bye_to_tag}"
    )


def test_both_byes_are_answered_with_200_ok_on_their_own_legs() -> None:
    """S9 assertion 3: each BYE gets a 200 OK echoing its Call-ID and CSeq.

    Evidence: core leg — the BYE's ``CSeq: 1069597384 BYE`` at
    ``11-in-bye-core.txt:7`` is echoed by ``12-out-200-core.txt:6``, with the
    same Call-ID at ``12-out-200-core.txt:5``; trunk leg — the BYE's
    ``CSeq: 1129720840 BYE`` at ``13-out-bye-trunk.txt:7`` is echoed by
    ``14-in-200-trunk.txt:6``, with the same Call-ID at
    ``14-in-200-trunk.txt:5``.
    """
    core_bye = _message(_CORE_BYE)
    trunk_bye = _message(_TRUNK_BYE)
    core_200 = _message(_CORE_BYE_200)
    trunk_200 = _message(_TRUNK_BYE_200)

    for bye, ok, label in ((core_bye, core_200, "core"), (trunk_bye, trunk_200, "trunk")):
        assert ok.splitlines()[0].startswith("SIP/2.0 200"), (
            f"the {label} leg's BYE must be answered with a 200 OK"
        )

        bye_call_ids = _header_values(bye, "Call-ID")
        ok_call_ids = _header_values(ok, "Call-ID")
        assert bye_call_ids and ok_call_ids, (
            f"the {label} leg's BYE and 200 OK must both carry a Call-ID"
        )
        assert ok_call_ids[0] == bye_call_ids[0], (
            f"the {label} leg's 200 OK must reuse the BYE's Call-ID"
        )

        bye_cseq = _header_values(bye, "CSeq")
        ok_cseq = _header_values(ok, "CSeq")
        assert bye_cseq and bye_cseq[0].endswith("BYE"), (
            f"the {label} leg's BYE must carry a BYE CSeq"
        )
        assert ok_cseq, f"the {label} leg's 200 OK must carry a CSeq"
        assert ok_cseq[0] == bye_cseq[0], (
            f"the {label} leg's 200 OK must echo the BYE's CSeq, "
            f"expected {bye_cseq[0]}, got: {ok_cseq[0] if ok_cseq else '<missing>'}"
        )


def test_neither_in_dialog_bye_carries_a_route_header() -> None:
    """S9 observed fact: neither in-dialog BYE carries a Route header.

    Asserted as the documented state of the baseline, not as a requirement:
    ``11-in-bye-core.txt`` and ``13-out-bye-trunk.txt`` contain zero
    ``Route:`` headers. Because the "answered per the Route set" half of the
    S9 definition (ADR-0019 §5) therefore has no Route data to observe in this
    capture, route-set handling of in-dialog requests is NOT proven here —
    the gap is recorded in the S9 README's honest-gaps section.
    """
    for name in (_CORE_BYE, _TRUNK_BYE):
        routes = _header_values(_message(name), "Route")
        assert routes == [], f"the baseline BYE {name} carries no Route header"
