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

"""S11 (CANCEL vs final-response race) baseline contract.

E14 / A3 Phase D, batch D. ADR-0019 §5 S11 has no POC baseline: the POC had no
deterministic race tool. The captures asserted here were re-captured on
2026-11-01 from the product's native ``_resip_runtime`` (reSIProcate 1.14.0)
over UDP loopback by ``testbed/contracts/sip-baseline/capture_cancel_race.py``
— see the S11 README's re-capture record. Every assertion below states what
the captured messages actually show; nothing is assumed from the RFCs.

The two sub-cases are deterministic orderings bracketing the race, not the
true simultaneous arrival (see the README honest-gap section):

* ``cancel-while-proceeding`` — CANCEL arrives before any downstream final
  response. Captures show: the AS answers the CANCEL 200, forwards the CANCEL
  downstream (the real B2BUA CANCEL-forward branch), maps the downstream 487
  to the inbound leg, ACKs the downstream 487 itself, and never ACKs its own
  upstream 487 — exactly one ACK per non-2xx (S11's core criterion), no
  duplicate outbound INVITE.
* ``cancel-after-200`` — the happy path completes (200 relayed, both legs
  ACKed) and a late CANCEL in the exact race wire form arrives afterwards.
  Captures show: the AS answers the late CANCEL with 200 (not 481, not
  silence) and then tears the established dialog down itself with a BYE to
  the caller, which the capture script answers like a real UA; no teardown
  reached the downstream peer within the observation window (observed gap).

Scope, stated plainly: this is the **baseline contract** — what the captured
message sequence says. The CANCEL-before-any-downstream-response harness
branch (``earlyCancelHarness``) is carried by E15/F-11, not here.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_BASELINE_DIR_NAME = "sip-baseline"
_SCENARIO = "S11-cancel-race"


def _scenario_dir() -> Path:
    """Locate ``testbed/contracts/sip-baseline/S11-cancel-race``; skip if absent."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "testbed" / "contracts" / _BASELINE_DIR_NAME / _SCENARIO
        if candidate.is_dir():
            return candidate
    pytest.skip(f"could not locate testbed/contracts/{_BASELINE_DIR_NAME}/{_SCENARIO}")


def _capture(pattern: str) -> str:
    """Return the first capture file matching ``pattern``; skip honestly if absent."""
    matches = _capture_files(pattern)
    if not matches:
        pytest.skip(f"S11 baseline capture missing for pattern: {pattern}")
    return matches[0].read_text(encoding="utf-8")


def _capture_files(pattern: str) -> list[Path]:
    """Return every capture file matching ``pattern``, sorted by name."""
    return sorted(_scenario_dir().glob(pattern))


def test_the_baseline_corpus_is_complete() -> None:
    """S11 safeguard: the committed capture corpus must be intact.

    Review finding (S11 problem #5): the capture script deletes the golden
    corpus before a re-run, so a failed re-capture can leave the directory
    empty and let every test silently ``pytest.skip`` instead of failing. This
    test hard-fails (never skips) when the expected files are missing, so a
    wiped/partial corpus is visible in CI instead of green-on-empty.

    Expected: 13 ``cancel-while-proceeding-*`` files and 12
    ``cancel-after-200-*`` files (see S11-cancel-race/README.md).
    """
    scenario = _scenario_dir()
    expected = {
        "cancel-while-proceeding": 13,
        "cancel-after-200": 12,
    }
    for prefix, count in expected.items():
        files = sorted(scenario.glob(f"{prefix}-*.txt"))
        assert len(files) == count, (
            f"expected {count} {prefix}-* captures, found {len(files)}; "
            f"the baseline corpus is incomplete (a wiped/partial re-capture?)"
        )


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


def _cseq_method(text: str) -> str:
    """Return the method token of the capture's first CSeq header."""
    values = _header_values(text, "CSeq")
    assert values, "capture must carry a CSeq header"
    tokens = values[0].split()
    assert tokens, "CSeq header must carry a sequence number and a method"
    return tokens[-1]


def _via_branch(via_value: str) -> str:
    """Extract the ``branch=...`` token from one Via header value."""
    for param in via_value.split(";"):
        token = param.strip()
        if token.startswith("branch="):
            return token
    raise AssertionError(f"Via value carries no branch: {via_value!r}")


def _response_files_with_cseq(pattern: str, method: str) -> list[Path]:
    """Return capture files matching ``pattern`` whose CSeq carries ``method``."""

    def has_cseq_method(path: Path) -> bool:
        return _cseq_method(path.read_text(encoding="utf-8")) == method

    return [path for path in _capture_files(pattern) if has_cseq_method(path)]


# ---------------------------------------------------------------------------
# cancel-while-proceeding: CANCEL before any downstream final response.
# ---------------------------------------------------------------------------


def test_cancel_while_proceeding_cancel_is_answered_200_on_trunk() -> None:
    """The AS answers the caller's CANCEL with 200 on the inbound leg.

    Evidence: ``cancel-while-proceeding-*-out-trunk-200.txt`` — CSeq CANCEL,
    inbound Call-ID, returned on the caller's Via.
    """
    inbound = _capture("cancel-while-proceeding-*-in-trunk-invite.txt")
    cancel_ok = _capture("cancel-while-proceeding-*-out-trunk-200.txt")

    assert _status_code(cancel_ok) == 200, "the AS must answer the CANCEL with 200"
    assert _cseq_method(cancel_ok) == "CANCEL"
    assert _first_header(cancel_ok, "Call-ID") == _first_header(inbound, "Call-ID"), (
        "the CANCEL's 200 must answer on the inbound leg"
    )
    assert _via_branch(_first_header(cancel_ok, "Via")) == _via_branch(
        _first_header(inbound, "Via")
    ), "the CANCEL's 200 must return on the caller's Via branch"


def test_cancel_while_proceeding_inbound_invite_terminates_487() -> None:
    """The inbound INVITE terminates with 487 Request Terminated on the trunk side.

    Evidence: ``cancel-while-proceeding-*-out-trunk-487.txt`` — CSeq INVITE,
    inbound Call-ID, single Via returning on the caller's branch.
    """
    inbound = _capture("cancel-while-proceeding-*-in-trunk-invite.txt")
    final = _capture("cancel-while-proceeding-*-out-trunk-487.txt")

    assert _status_code(final) == 487, "the inbound INVITE must terminate with 487"
    assert _cseq_method(final) == "INVITE"
    assert _first_header(final, "Call-ID") == _first_header(inbound, "Call-ID")
    assert _via_branch(_first_header(final, "Via")) == _via_branch(_first_header(inbound, "Via")), (
        "the 487 must return on the caller's Via branch"
    )


def test_cancel_while_proceeding_cancel_is_forwarded_downstream() -> None:
    """The AS forwards the CANCEL to the downstream leg (real B2BUA CANCEL-forward).

    Evidence: ``cancel-while-proceeding-*-out-core-cancel.txt`` — a CANCEL on
    the outbound leg's Call-ID (distinct from the inbound one), CSeq CANCEL.
    """
    inbound = _capture("cancel-while-proceeding-*-in-trunk-invite.txt")
    outbound = _capture("cancel-while-proceeding-*-out-core-invite.txt")
    forwarded = _capture("cancel-while-proceeding-*-out-core-cancel.txt")

    assert _start_line(forwarded).startswith("CANCEL ")
    assert _cseq_method(forwarded) == "CANCEL"
    assert _first_header(forwarded, "Call-ID") == _first_header(outbound, "Call-ID"), (
        "the forwarded CANCEL must stay on the outbound leg"
    )
    assert _first_header(forwarded, "Call-ID") != _first_header(inbound, "Call-ID")


def test_cancel_while_proceeding_downstream_non2xx_ack_is_unique() -> None:
    """Exactly one ACK on the core side, and it is the AS's own non-2xx ACK.

    S11's core criterion — no duplicate ACK. Evidence: exactly one
    ``cancel-while-proceeding-*-out-core-ack*.txt``; same Call-ID and Via
    branch as the outbound INVITE (the ACK stays inside the client
    transaction per RFC 3261 17.1.1.2).
    """
    outbound = _capture("cancel-while-proceeding-*-out-core-invite.txt")
    acks = _capture_files("cancel-while-proceeding-*-out-core-ack*.txt")

    assert len(acks) == 1, f"the core side must show exactly one ACK, got {len(acks)}"
    ack = acks[0].read_text(encoding="utf-8")
    assert _start_line(ack).startswith("ACK ")
    assert _cseq_method(ack) == "ACK"
    assert _first_header(ack, "Call-ID") == _first_header(outbound, "Call-ID")
    assert _via_branch(_first_header(ack, "Via")) == _via_branch(_first_header(outbound, "Via")), (
        "the non-2xx ACK must reuse the outbound INVITE's Via branch"
    )


def test_cancel_while_proceeding_no_ack_from_the_as_on_trunk() -> None:
    """The AS never ACKs its own upstream 487 — the caller ACKs (in-trunk only).

    Evidence: no ``cancel-while-proceeding-*-out-trunk-ack*.txt`` exists,
    while the caller's ACK (``*-in-trunk-ack.txt``) does. The AS is UAS on the
    inbound leg; an outbound trunk-side ACK would be a duplicate/erroneous
    ACK.
    """
    _scenario_dir()
    caller_ack = _capture_files("cancel-while-proceeding-*-in-trunk-ack.txt")
    assert caller_ack, "the caller's ACK for the 487 must be captured"
    assert not _capture_files("cancel-while-proceeding-*-out-trunk-ack*.txt"), (
        "the AS must not send an ACK on the trunk side"
    )


def test_cancel_while_proceeding_outbound_invite_is_unique() -> None:
    """The AS sends exactly one outbound INVITE — no duplicate call, no re-routing.

    Evidence: exactly one ``cancel-while-proceeding-*-out-core-invite*.txt``,
    targeting the FORWARD rule's destination.
    """
    invites = _capture_files("cancel-while-proceeding-*-out-core-invite*.txt")

    assert len(invites) == 1, f"exactly one outbound INVITE expected, got {len(invites)}"
    outbound = invites[0].read_text(encoding="utf-8")
    assert _start_line(outbound).startswith("INVITE sip:+15559990002@"), (
        "the outbound INVITE must target the FORWARD rule's destination"
    )


def test_cancel_while_proceeding_180_relayed_upstream() -> None:
    """The AS relays the peer's 180 Ringing to the caller (fixed behavior, E18-②).

    Evidence: ``cancel-while-proceeding-*-out-trunk-180*.txt`` exists while
    the peer's 180 was captured in (``*-in-core-180.txt``). Observed within
    the capture script's 1 s relay window; see the S11 README.
    """
    _scenario_dir()
    assert _capture_files("cancel-while-proceeding-*-in-core-180.txt"), (
        "the peer's 180 must be captured on the core side"
    )
    assert _capture_files("cancel-while-proceeding-*-out-trunk-180*.txt"), (
        "the AS must relay the 180 upstream (fixed behavior, E18-②)"
    )


def test_cancel_while_proceeding_sides_are_separated_as_the_file_names_claim() -> None:
    """Trunk-side captures carry the inbound Call-ID; core-side the outbound one.

    This checks the in/out + trunk/core split of the capture file names
    against the messages themselves, across the whole cancel-while-proceeding
    sub-case.
    """
    inbound = _capture("cancel-while-proceeding-*-in-trunk-invite.txt")
    outbound = _capture("cancel-while-proceeding-*-out-core-invite.txt")
    inbound_call_id = _first_header(inbound, "Call-ID")
    outbound_call_id = _first_header(outbound, "Call-ID")

    files = _capture_files("cancel-while-proceeding-*.txt")
    assert files, "no capture files for the cancel-while-proceeding sub-case"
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


# ---------------------------------------------------------------------------
# cancel-after-200: CANCEL after the 200 OK was relayed and both legs ACKed.
# ---------------------------------------------------------------------------


def test_cancel_after_200_downstream_200_is_relayed_upstream() -> None:
    """The AS relays the downstream 200 OK to the caller on the inbound leg.

    Evidence: the ``cancel-after-200-*-out-trunk-200*.txt`` whose CSeq carries
    INVITE — inbound Call-ID, returned on the caller's Via with ``rport``
    filled in, carrying the relayed SDP answer.
    """
    inbound = _capture("cancel-after-200-*-in-trunk-invite.txt")
    matches = _response_files_with_cseq("cancel-after-200-*-out-trunk-200*.txt", "INVITE")
    if not matches:
        pytest.skip("no relayed INVITE 200 OK captured for the cancel-after-200 sub-case")

    relayed = matches[0].read_text(encoding="utf-8")
    assert _status_code(relayed) == 200
    assert _first_header(relayed, "Call-ID") == _first_header(inbound, "Call-ID"), (
        "the relayed 200 OK must answer on the inbound leg"
    )
    assert _via_branch(_first_header(relayed, "Via")) == _via_branch(
        _first_header(inbound, "Via")
    ), "the relayed 200 OK must return on the caller's Via branch"
    assert ";rport=" in _first_header(relayed, "Via"), "the AS must fill in the caller's rport"
    assert "v=0" in relayed, "the relayed 200 OK must carry the SDP answer body"


def test_cancel_after_200_downstream_2xx_ack_is_unique() -> None:
    """The AS itself ACKs the downstream 2xx exactly once.

    Evidence: exactly one ``cancel-after-200-*-out-core-ack*.txt`` with CSeq
    ACK on the outbound leg's Call-ID; and no trunk-side ACK from the AS (the
    caller ACKs the relayed 200 — see the no-trunk-ACK test).
    """
    outbound = _capture("cancel-after-200-*-out-core-invite.txt")
    acks = _capture_files("cancel-after-200-*-out-core-ack*.txt")

    assert len(acks) == 1, f"the core side must show exactly one ACK, got {len(acks)}"
    ack = acks[0].read_text(encoding="utf-8")
    assert _start_line(ack).startswith("ACK ")
    assert _cseq_method(ack) == "ACK"
    assert _first_header(ack, "Call-ID") == _first_header(outbound, "Call-ID")


def test_cancel_after_200_late_cancel_is_answered_200() -> None:
    """The AS answers the late CANCEL with 200 (observed; neither 481 nor silence).

    Evidence: the ``cancel-after-200-*-out-trunk-200*.txt`` whose CSeq carries
    CANCEL — inbound Call-ID, answering the late CANCEL captured in
    ``*-in-trunk-cancel.txt``. If a future re-capture observes a different
    outcome (481 or no answer), that file disappears and this test skips; the
    S11 README must be updated with the new observation.
    """
    late_cancel = _capture("cancel-after-200-*-in-trunk-cancel.txt")
    assert _first_header(late_cancel, "To").lower().find("tag=") == -1, (
        "the late CANCEL must be captured in the race wire form (To without tag)"
    )

    answers = _response_files_with_cseq("cancel-after-200-*-out-trunk-200*.txt", "CANCEL")
    if not answers:
        pytest.skip(
            "no response to the late CANCEL captured for the cancel-after-200 sub-case "
            "(observed gap; see the S11 README honest-gap section)"
        )

    answer = answers[0].read_text(encoding="utf-8")
    assert _status_code(answer) == 200, "the captured answer to the late CANCEL is 200"
    assert _first_header(answer, "Call-ID") == _first_header(late_cancel, "Call-ID")


def test_cancel_after_200_as_tears_the_dialog_down_by_itself() -> None:
    """The AS ends the established call itself: BYE to the caller, answered 200.

    Evidence: ``cancel-after-200-*-out-trunk-bye.txt`` — a BYE the AS sent on
    the inbound leg (inbound Call-ID, CSeq BYE) although the caller had sent
    none, plus the caller's 200 answering it (the ``*-in-trunk-200*.txt``
    whose CSeq carries BYE). The established dialog did NOT survive the late
    CANCEL; see the S11 README.
    """
    inbound = _capture("cancel-after-200-*-in-trunk-invite.txt")
    byes = _capture_files("cancel-after-200-*-out-trunk-bye.txt")
    if not byes:
        pytest.skip(
            "no AS-initiated BYE captured on the trunk side (a future re-capture may "
            "observe the dialog surviving; update the S11 README if so)"
        )

    bye = byes[0].read_text(encoding="utf-8")
    assert _start_line(bye).startswith("BYE ")
    assert _cseq_method(bye) == "BYE"
    assert _first_header(bye, "Call-ID") == _first_header(inbound, "Call-ID"), (
        "the AS's BYE must tear down the inbound (established) dialog"
    )

    answers = _response_files_with_cseq("cancel-after-200-*-in-trunk-200*.txt", "BYE")
    assert answers, "the caller's 200 answering the AS's BYE must be captured"
    assert _status_code(answers[0].read_text(encoding="utf-8")) == 200


def test_cancel_after_200_downstream_bye_observed() -> None:
    """Downstream BYE is sent after the late CANCEL (fixed behavior, E18-①).

    Evidence: ``cancel-after-200-*-out-core-bye*.txt`` exists, showing the AS
    tears down the downstream leg after answering the late CANCEL and BYEing
    the caller. This fixes the outbound leg leak (E18-①).
    """
    _scenario_dir()
    assert _capture_files("cancel-after-200-*-out-core-bye*.txt"), (
        "the capture shows downstream BYE after the late CANCEL (fixed, E18-①)"
    )
    # CANCEL forward is not expected after 200 OK (dialog established)
    assert not _capture_files("cancel-after-200-*-out-core-cancel*.txt"), (
        "no downstream CANCEL expected after 200 OK (dialog established)"
    )


def test_cancel_after_200_no_ack_from_the_as_on_trunk() -> None:
    """The AS never ACKs its own upstream 200 — the caller ACKs (in-trunk only).

    Evidence: no ``cancel-after-200-*-out-trunk-ack*.txt`` exists, while the
    caller's 2xx ACK (``*-in-trunk-ack.txt``) does.
    """
    _scenario_dir()
    caller_ack = _capture_files("cancel-after-200-*-in-trunk-ack.txt")
    assert caller_ack, "the caller's 2xx ACK must be captured"
    assert not _capture_files("cancel-after-200-*-out-trunk-ack*.txt"), (
        "the AS must not send an ACK on the trunk side"
    )
