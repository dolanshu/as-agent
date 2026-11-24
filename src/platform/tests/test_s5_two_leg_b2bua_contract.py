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

"""S5 (two-leg B2BUA with distinct Call-IDs) baseline contract.

E14 / A3 Phase D. The scenario is `S5-b2bua-two-legs`, whose README states its
message source is **the same capture as S1** ("与 S1 同一 capture"), so this
case asserts against the S1 baseline instead of waiting for a re-capture.

Scope, stated plainly: this is the **baseline contract** — what the captured
message sequence says. It is not a real-stack replay; the real-stack replay of
C_in != C_out is carried by ``tests/e2e/test_s1_replay_contract.py`` (wave 2).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_BASELINE_DIR_NAME = "sip-baseline"
_SOURCE_SCENARIO = "S1-basic-call"

_INGRESS_INVITE = "01-in-invite-trunk.txt"
_EGRESS_INVITE = "03-out-invite-core.txt"

# Every message belonging to the trunk-facing leg, in call order. Each file was
# verified to carry that leg's Call-ID (see the per-leg test docstrings below).
_TRUNK_LEG_MESSAGES: tuple[str, ...] = (
    "01-in-invite-trunk.txt",
    "02-out-100-trunk.txt",
    "06-out-180-trunk.txt",
    "09-out-200-trunk.txt",
    "10-in-ack-trunk.txt",
    "13-out-bye-trunk.txt",
    "14-in-200-trunk.txt",
)

# Every message belonging to the core-facing leg, in call order.
_CORE_LEG_MESSAGES: tuple[str, ...] = (
    "03-out-invite-core.txt",
    "04-in-100-core.txt",
    "05-in-180-core.txt",
    "07-in-200-core.txt",
    "08-out-ack-core.txt",
    "11-in-bye-core.txt",
    "12-out-200-core.txt",
)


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


def _leg_call_ids(names: tuple[str, ...]) -> set[str]:
    """Collect every Call-ID carried by the given leg's messages."""
    return {call_id for name in names for call_id in _header_values(_message(name), "Call-ID")}


def test_the_two_legs_start_different_call_ids() -> None:
    """S5 assertion: the ingress and egress INVITEs start different Call-IDs.

    Evidence: ``01-in-invite-trunk.txt:6`` →
    ``Call-ID: 48f64baa94fdfcfdd79af4128905d375`` and ``03-out-invite-core.txt:6``
    → ``Call-ID: 48f64baa94fdfcfdd79af4128905d375-b2b_1``. The suffix convention
    ``<trunk_call_id>-b2b_<n>`` is documented in the S5 README as sippy's
    ``outbound_call_id()`` output; this test asserts both the inequality and
    that the egress Call-ID is the trunk Call-ID suffixed with ``-b2b_``.
    """
    ingress_ids = _header_values(_message(_INGRESS_INVITE), "Call-ID")
    egress_ids = _header_values(_message(_EGRESS_INVITE), "Call-ID")

    assert ingress_ids, "the ingress INVITE must carry a Call-ID"
    assert egress_ids, "the egress INVITE must carry a Call-ID"
    assert ingress_ids[0] != egress_ids[0], (
        f"the two legs must start different Call-IDs, both were: {ingress_ids[0]}"
    )
    assert egress_ids[0].startswith(ingress_ids[0] + "-b2b_"), (
        f"the egress Call-ID must be the trunk Call-ID with the '-b2b_' suffix, "
        f"got: {egress_ids[0]}"
    )


def test_the_trunk_facing_leg_keeps_one_call_id() -> None:
    """S5 assertion: every trunk-facing message carries the same Call-ID.

    Evidence: ``Call-ID: 48f64baa94fdfcfdd79af4128905d375`` at
    ``01-in-invite-trunk.txt:6``, ``02-out-100-trunk.txt:5``,
    ``06-out-180-trunk.txt:5``, ``09-out-200-trunk.txt:5``,
    ``10-in-ack-trunk.txt:6``, ``13-out-bye-trunk.txt:6`` and
    ``14-in-200-trunk.txt:5``.
    """
    call_ids = _leg_call_ids(_TRUNK_LEG_MESSAGES)

    assert call_ids, "the trunk-facing leg must carry Call-IDs"
    assert len(call_ids) == 1, f"one Call-ID expected on the leg, got: {sorted(call_ids)}"


def test_the_core_facing_leg_keeps_one_call_id() -> None:
    """S5 assertion: every core-facing message carries the same Call-ID.

    Evidence: ``Call-ID: 48f64baa94fdfcfdd79af4128905d375-b2b_1`` at
    ``03-out-invite-core.txt:6``, ``04-in-100-core.txt:5``,
    ``05-in-180-core.txt:5``, ``07-in-200-core.txt:5``,
    ``08-out-ack-core.txt:6``, ``11-in-bye-core.txt:6`` and
    ``12-out-200-core.txt:5``.
    """
    call_ids = _leg_call_ids(_CORE_LEG_MESSAGES)

    assert call_ids, "the core-facing leg must carry Call-IDs"
    assert len(call_ids) == 1, f"one Call-ID expected on the leg, got: {sorted(call_ids)}"


def test_egress_call_id_differs_from_ingress_call_id_overall() -> None:
    """S5 assertion: C_in != C_out across the whole call, not just the INVITEs.

    RFC 3261 §8.1.1.4 makes the Call-ID the identifier of one invitation: all
    requests and responses inside a dialog carry the same Call-ID. A B2BUA is
    not a proxy — it terminates one dialog per leg, so each leg must run its
    own Call-ID; reusing C_in on the egress leg would fuse two independent
    dialogs into one.

    Evidence: the trunk-facing leg's single Call-ID and the core-facing leg's
    single Call-ID (verified per file in the two per-leg tests above) are
    disjoint sets.
    """
    trunk_ids = _leg_call_ids(_TRUNK_LEG_MESSAGES)
    core_ids = _leg_call_ids(_CORE_LEG_MESSAGES)

    assert trunk_ids, "the trunk-facing leg must carry Call-IDs"
    assert core_ids, "the core-facing leg must carry Call-IDs"
    assert trunk_ids.isdisjoint(core_ids), (
        f"C_in and C_out must differ; got trunk={sorted(trunk_ids)}, core={sorted(core_ids)}"
    )
