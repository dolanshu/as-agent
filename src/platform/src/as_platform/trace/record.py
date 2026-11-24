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

"""Call-trace value object: one captured SIP message on one leg of a call.

A record is a plain frozen value: the caller injects ``at``, so this module
reads no clock (AGENT.md §5). Construction validates what the store's ``NOT
NULL`` columns and the query contract assume; an invalid record raises
``ValueError`` here rather than corrupting a trace row downstream. See
lld.md §6.1, ADR-0028.
"""

from __future__ import annotations

from dataclasses import dataclass

_DIRECTIONS = frozenset({"in", "out"})


@dataclass(frozen=True)
class CallTraceRecord:
    """One SIP message captured for the trace of one call leg.

    Attributes:
        call_id: The SIP Call-ID of the leg the message belongs to.
        direction: ``in`` for a message received on the leg, ``out`` for one sent.
        method: The SIP method, or the method of the CSeq for a response.
        at: When the message was observed, injected by the caller (no clock here).
        payload: The raw message text available at the capture boundary.
    """

    call_id: str
    direction: str
    method: str
    at: float
    payload: str

    def __post_init__(self) -> None:
        """Reject records the store or the query contract could not represent.

        Raises:
            ValueError: If ``call_id`` is empty or ``direction`` is not ``in``/``out``.
        """
        if not self.call_id:
            raise ValueError("call_id must not be empty")
        if self.direction not in _DIRECTIONS:
            raise ValueError(f"direction must be 'in' or 'out', got {self.direction!r}")
