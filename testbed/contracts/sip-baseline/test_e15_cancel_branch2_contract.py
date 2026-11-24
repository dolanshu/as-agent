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

"""E15 CANCEL branch-2 (silent core) baseline contract.

E15 closing batch (review finding D9, closed 2026-11-02): declarative contract
cases replaying the ``E15-cancel-branch2`` corpus, as REQ-F-8 criterion 5 and
the ADR-0029 negative consequence require (new wire shapes mean new contract
cases; captures alone do not satisfy the criterion). The replay paradigm
follows the S11 sibling ``test_s11_cancel_race_contract.py``.

Corpus source (no README in the directory; stated here per the D9 disposition):
the ``branch2-silent-core`` sub-case captured by
``testbed/contracts/sip-baseline/capture_e15_cancel_branch2.py`` against the
product's native ``_resip_runtime`` (reSIProcate 1.14.0) over UDP loopback —
one trunk-side (caller) peer, one core-side (called) peer, one FORWARD rule.
Regenerate with::

    env -u LD_LIBRARY_PATH uv run python \
        testbed/contracts/sip-baseline/capture_e15_cancel_branch2.py

The drive (see the capture script's ``_drive_branch2_silent_core``): the core
peer stays completely silent after the outbound INVITE (zero downstream
responses — the branch ② precondition), the caller sends CANCEL in the exact
race wire form, the AS answers the CANCEL 200 and forwards the CANCEL
downstream (the raw transport-boundary send that the Calling-state stack
refuses), then the caller's ACK and the injected late downstream 487 complete
the teardown. Every assertion below states what the captured messages actually
show; nothing is assumed from the RFCs.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_SCENARIO = "E15-cancel-branch2"
_SUBCASE = "branch2-silent-core"
_WIRE_NAME = re.compile(rf"^{_SUBCASE}-\d+-(in|out)-(trunk|core)-\S+\.txt$")
_EXPECTED_WIRE_CAPTURES = 11


def _scenario_dir() -> Path:
    """Locate ``testbed/contracts/sip-baseline/E15-cancel-branch2``; skip if absent."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "testbed" / "contracts" / "sip-baseline" / _SCENARIO
        if candidate.is_dir():
            return candidate
    pytest.skip(f"could not locate testbed/contracts/sip-baseline/{_SCENARIO}")


def _capture_files(pattern: str) -> list[Path]:
    """Return every capture file matching ``pattern``, sorted by name."""
    return sorted(_scenario_dir().glob(pattern))


def _capture(pattern: str) -> str:
    """Return the first capture file matching ``pattern``; skip honestly if absent."""
    matches = _capture_files(pattern)
    if not matches:
        pytest.skip(f"E15 branch-2 baseline capture missing for pattern: {pattern}")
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


def test_the_branch2_corpus_is_complete() -> None:
    """S11-style safeguard: the committed branch-2 capture corpus must be intact.

    A failed re-capture can leave the directory partial and let every replay
    silently ``pytest.skip`` instead of failing; this test hard-fails (never
    skips) when the expected files are missing. Expected: 11 wire captures
    (``branch2-silent-core-01`` .. ``-11``) plus the console and event files
    the capture script writes next to them.
    """
    scenario = _scenario_dir()
    wire = [path for path in scenario.glob(f"{_SUBCASE}-*.txt") if _WIRE_NAME.match(path.name)]
    assert len(wire) == _EXPECTED_WIRE_CAPTURES, (
        f"expected {_EXPECTED_WIRE_CAPTURES} wire captures, found {len(wire)}; "
        f"the baseline corpus is incomplete (a wiped/partial re-capture?)"
    )
    for suffix in ("native-stdout.txt", "native-stderr.txt", "native-events.txt"):
        assert (scenario / f"{_SUBCASE}-{suffix}").is_file(), f"missing {suffix} capture"


def test_the_cancel_is_forwarded_to_the_silent_core_peer() -> None:
    """The forwarded CANCEL exists and stays on the outbound leg with the INVITE's branch.

    Evidence: ``branch2-silent-core-*-out-core-cancel.txt`` — CSeq CANCEL on the
    outbound leg's Call-ID, and the Via branch of the outbound INVITE (the
    Calling-state raw send is built from the wire-captured INVITE, so the
    branch matches — ADR-0030; this is the REQ-F-11 branch ② flip the E15
    probe showed missing pre-fix).
    """
    outbound = _capture(f"{_SUBCASE}-*-out-core-invite.txt")
    forwarded = _capture(f"{_SUBCASE}-*-out-core-cancel.txt")

    assert _start_line(forwarded).startswith("CANCEL ")
    assert _cseq_method(forwarded) == "CANCEL"
    assert _first_header(forwarded, "Call-ID") == _first_header(outbound, "Call-ID"), (
        "the forwarded CANCEL must stay on the outbound leg"
    )
    assert _via_branch(_first_header(forwarded, "Via")) == _via_branch(
        _first_header(outbound, "Via")
    ), "the forwarded CANCEL must reuse the outbound INVITE's Via branch"


def test_exactly_one_487_is_mapped_upstream() -> None:
    """Exactly one upstream 487: the downstream 487 maps once, never twice.

    Evidence: the trunk side shows exactly one 487-for-INVITE (CSeq INVITE,
    inbound Call-ID, returned on the caller's Via branch) although the
    downstream leg produced its own late 487 (``*-in-core-487.txt``, captured
    inbound on the core side) — the exactly-once late-487 mapping of the
    capture script's ``_count_trunk_487`` invariant; no second upstream 487
    exists anywhere in the corpus.
    """
    inbound = _capture(f"{_SUBCASE}-*-in-trunk-invite.txt")
    downstream_487 = _capture(f"{_SUBCASE}-*-in-core-487.txt")
    upstream_487s = _capture_files(f"{_SUBCASE}-*-out-trunk-487*.txt")

    assert _status_code(downstream_487) == 487, "the downstream late 487 must be captured"
    assert len(upstream_487s) == 1, f"exactly one upstream 487 expected, got {len(upstream_487s)}"
    final = upstream_487s[0].read_text(encoding="utf-8")
    assert _status_code(final) == 487
    assert _cseq_method(final) == "INVITE"
    assert _first_header(final, "Call-ID") == _first_header(inbound, "Call-ID")
    assert _via_branch(_first_header(final, "Via")) == _via_branch(_first_header(inbound, "Via")), (
        "the 487 must return on the caller's Via branch"
    )


def test_each_leg_shows_exactly_one_non2xx_ack() -> None:
    """Both legs converge with exactly one non-2xx ACK each — and the AS ACKs no trunk 487.

    Evidence: exactly one ``branch2-silent-core-*-out-core-ack*.txt`` (the AS
    ACKs the downstream 487 itself, reusing the outbound INVITE's Via branch
    per RFC 3261 17.1.1.2) and exactly one ``branch2-silent-core-*-in-trunk-ack.txt``
    (the caller ACKs the upstream 487); no ``*-out-trunk-ack*.txt`` exists —
    the AS never ACKs its own upstream 487 (the S11 no-duplicate-ACK
    criterion, preserved on the branch ② shape).
    """
    outbound = _capture(f"{_SUBCASE}-*-out-core-invite.txt")
    inbound = _capture(f"{_SUBCASE}-*-in-trunk-invite.txt")

    core_acks = _capture_files(f"{_SUBCASE}-*-out-core-ack*.txt")
    assert len(core_acks) == 1, f"the core side must show exactly one ACK, got {len(core_acks)}"
    core_ack = core_acks[0].read_text(encoding="utf-8")
    assert _start_line(core_ack).startswith("ACK ")
    assert _cseq_method(core_ack) == "ACK"
    assert _first_header(core_ack, "Call-ID") == _first_header(outbound, "Call-ID")
    assert _via_branch(_first_header(core_ack, "Via")) == _via_branch(
        _first_header(outbound, "Via")
    )

    caller_acks = _capture_files(f"{_SUBCASE}-*-in-trunk-ack.txt")
    assert len(caller_acks) == 1, (
        f"the trunk side must show exactly one ACK, got {len(caller_acks)}"
    )
    caller_ack = caller_acks[0].read_text(encoding="utf-8")
    assert _start_line(caller_ack).startswith("ACK ")
    assert _first_header(caller_ack, "Call-ID") == _first_header(inbound, "Call-ID")

    assert not _capture_files(f"{_SUBCASE}-*-out-trunk-ack*.txt"), (
        "the AS must not send an ACK on the trunk side"
    )
