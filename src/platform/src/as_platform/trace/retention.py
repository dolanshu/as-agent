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

"""Pure retention math for call traces: when a trace becomes deletable.

One expression governs purge (REQ-NF-17 criterion 3; ADR-0028 decision 3):

    purge_at = COALESCE(call_end_at, last_activity_at + abandoned_after_seconds)
               + retention_seconds

An ended call counts from its **call end time**, never from the write time, so
back-filled or late-written records are not purged prematurely. A call that
never ends is classified abandoned after ``abandoned_after_seconds`` and then
counts from its last activity. The defaults (10 days retention, hourly cleanup,
one day abandoned-after) are the ADR-0028 numbers; the bounds are pinned by
lld.md §6.1.

Purity: every function here takes time as an argument and reads no clock, no
globals and no store, so the math is testable without PostgreSQL (AGENT.md §5).
"""

from __future__ import annotations

from dataclasses import dataclass

_SECONDS_PER_DAY = 86_400

# Bounds pinned by lld.md §6.1 (ADR-0028: retention default 10 days).
_MIN_RETENTION_DAYS = 1
_MAX_RETENTION_DAYS = 365
_MIN_CLEANUP_INTERVAL_SECONDS = 60
_MAX_CLEANUP_INTERVAL_SECONDS = 86_400
_MIN_ABANDONED_AFTER_SECONDS = 3_600
_MAX_ABANDONED_AFTER_SECONDS = 2_592_000


@dataclass(frozen=True)
class RetentionConfig:
    """The retention knobs of one deployment.

    Attributes:
        retention_days: How long a finished trace is kept, [1, 365].
        cleanup_interval_seconds: How often the cleanup thread runs, [60, 86400].
        abandoned_after_seconds: When a never-ended call counts as abandoned, [3600, 2592000].

    Raises:
        ValueError: If any field is outside its bounds; a bad value must fail
            startup instead of silently changing the deletion rule.
    """

    retention_days: int = 10
    cleanup_interval_seconds: int = 3_600
    abandoned_after_seconds: int = 86_400

    def __post_init__(self) -> None:
        """Reject a configuration outside the lld §6.1 bounds.

        Raises:
            ValueError: Naming the first field that is out of bounds.
        """
        if not _MIN_RETENTION_DAYS <= self.retention_days <= _MAX_RETENTION_DAYS:
            raise ValueError(
                f"retention_days must be in [{_MIN_RETENTION_DAYS}, {_MAX_RETENTION_DAYS}], "
                f"got {self.retention_days}"
            )
        if (
            not _MIN_CLEANUP_INTERVAL_SECONDS
            <= self.cleanup_interval_seconds
            <= _MAX_CLEANUP_INTERVAL_SECONDS
        ):
            raise ValueError(
                f"cleanup_interval_seconds must be in "
                f"[{_MIN_CLEANUP_INTERVAL_SECONDS}, {_MAX_CLEANUP_INTERVAL_SECONDS}], "
                f"got {self.cleanup_interval_seconds}"
            )
        if (
            not _MIN_ABANDONED_AFTER_SECONDS
            <= self.abandoned_after_seconds
            <= _MAX_ABANDONED_AFTER_SECONDS
        ):
            raise ValueError(
                f"abandoned_after_seconds must be in "
                f"[{_MIN_ABANDONED_AFTER_SECONDS}, {_MAX_ABANDONED_AFTER_SECONDS}], "
                f"got {self.abandoned_after_seconds}"
            )


def retention_seconds(config: RetentionConfig) -> int:
    """Render ``retention_days`` as seconds, the unit the purge expression uses.

    Args:
        config: The retention configuration.

    Returns:
        The retention window in seconds.
    """
    return config.retention_days * _SECONDS_PER_DAY


def purge_at(
    call_end_at: float | None,
    last_activity_at: float,
    config: RetentionConfig,
) -> float:
    """Compute the instant at which a trace becomes deletable.

    Args:
        call_end_at: When the call ended, or ``None`` when it never ended.
        last_activity_at: When the call was last observed active.
        config: The retention configuration.

    Returns:
        The purge deadline: the counting basis plus the retention window.
    """
    if call_end_at is not None:
        basis = call_end_at
    else:
        basis = last_activity_at + config.abandoned_after_seconds
    return basis + retention_seconds(config)


def is_expired(
    call_end_at: float | None,
    last_activity_at: float,
    now: float,
    config: RetentionConfig,
) -> bool:
    """Return whether a trace is deletable at ``now``.

    Boundary equality is expired: a trace is deletable exactly at its
    ``purge_at`` instant, and the store's ``DELETE`` uses the same comparison.

    Args:
        call_end_at: When the call ended, or ``None`` when it never ended.
        last_activity_at: When the call was last observed active.
        now: The current time, injected by the caller.
        config: The retention configuration.

    Returns:
        ``True`` when ``now`` is at or past the trace's purge deadline.
    """
    return now >= purge_at(call_end_at, last_activity_at, config)
