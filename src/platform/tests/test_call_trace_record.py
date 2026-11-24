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

"""Unit tests for the call-trace record value object (lld.md §6.1, ADR-0028)."""

from __future__ import annotations

import dataclasses

import pytest

from as_platform.trace.record import CallTraceRecord

pytestmark = pytest.mark.unit

_VALID = {
    "call_id": "trace-record@test",
    "direction": "in",
    "method": "INVITE",
    "at": 1_700_000_000.0,
    "payload": "INVITE sip:+8613800138000@ims.example SIP/2.0\r\n\r\n",
}


def test_construction_keeps_every_field() -> None:
    record = CallTraceRecord(**_VALID)

    assert record.call_id == "trace-record@test"
    assert record.direction == "in"
    assert record.method == "INVITE"
    assert record.at == 1_700_000_000.0
    assert record.payload.endswith("\r\n\r\n")


def test_empty_call_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="call_id"):
        CallTraceRecord(**{**_VALID, "call_id": ""})


def test_direction_must_be_in_or_out() -> None:
    for direction in ("inbound", "OUT", "send", ""):
        with pytest.raises(ValueError, match="direction"):
            CallTraceRecord(**{**_VALID, "direction": direction})


def test_direction_in_and_out_are_accepted() -> None:
    for direction in ("in", "out"):
        record = CallTraceRecord(**{**_VALID, "direction": direction})
        assert record.direction == direction


def test_record_is_frozen() -> None:
    record = CallTraceRecord(**_VALID)

    with pytest.raises(dataclasses.FrozenInstanceError):
        record.call_id = "mutated@test"  # type: ignore[misc]
