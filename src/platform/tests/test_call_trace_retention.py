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

"""Unit tests for the pure retention math (lld.md §6.1; ADR-0028 decision 3).

The one expression under test:

    purge_at = COALESCE(call_end_at, last_activity_at + abandoned_after_seconds)
               + retention_seconds

A late-written or back-filled message must never shorten a trace's life: the
counting basis for an ended call is the call end time, never the write time.
"""

from __future__ import annotations

import pytest

from as_platform.trace.retention import RetentionConfig, is_expired, purge_at

pytestmark = pytest.mark.unit

_DAY = 86_400
_RETENTION_SECONDS = 10 * _DAY
_ABANDONED_SECONDS = _DAY

# One canonical config: 10 days retention, one abandoned-after day.
_CONFIG = RetentionConfig(
    retention_days=10,
    cleanup_interval_seconds=3_600,
    abandoned_after_seconds=_ABANDONED_SECONDS,
)

_T0 = 1_700_000_000.0


class TestPurgeAt:
    def test_ended_call_counts_from_call_end_not_last_write(self) -> None:
        """A late write (last_activity_at after call_end_at) must not extend the purge."""
        call_end_at = _T0
        last_activity_at = _T0 + 5 * _DAY  # a back-filled record written days "later"

        purge = purge_at(call_end_at, last_activity_at, _CONFIG)

        assert purge == call_end_at + _RETENTION_SECONDS

    def test_never_ended_call_is_abandoned_after_last_activity(self) -> None:
        purge = purge_at(None, _T0, _CONFIG)

        assert purge == _T0 + _ABANDONED_SECONDS + _RETENTION_SECONDS

    def test_retention_days_scale_the_window(self) -> None:
        config = RetentionConfig(
            retention_days=1,
            cleanup_interval_seconds=3_600,
            abandoned_after_seconds=_ABANDONED_SECONDS,
        )

        assert purge_at(_T0, _T0, config) == _T0 + _DAY


class TestIsExpired:
    def test_not_expired_before_purge_at(self) -> None:
        call_end_at = _T0

        assert not is_expired(call_end_at, _T0, call_end_at + _RETENTION_SECONDS - 1.0, _CONFIG)

    def test_boundary_equality_exactly_at_purge_at_is_expired(self) -> None:
        call_end_at = _T0

        assert is_expired(call_end_at, _T0, call_end_at + _RETENTION_SECONDS, _CONFIG)

    def test_ended_call_ignores_late_activity_at_the_boundary(self) -> None:
        """Even at the exact purge instant, a later last_activity_at must not save the row."""
        call_end_at = _T0
        last_activity_at = _T0 + 5 * _DAY

        assert is_expired(call_end_at, last_activity_at, call_end_at + _RETENTION_SECONDS, _CONFIG)

    def test_never_ended_call_expires_on_abandoned_basis(self) -> None:
        not_yet = _T0 + _ABANDONED_SECONDS + _RETENTION_SECONDS - 1.0
        exactly = _T0 + _ABANDONED_SECONDS + _RETENTION_SECONDS

        assert not is_expired(None, _T0, not_yet, _CONFIG)
        assert is_expired(None, _T0, exactly, _CONFIG)


class TestRetentionConfigBounds:
    @pytest.mark.parametrize(
        "field", ["retention_days", "cleanup_interval_seconds", "abandoned_after_seconds"]
    )
    def test_below_the_lower_bound_is_rejected(self, field: str) -> None:
        values = {
            "retention_days": 0,
            "cleanup_interval_seconds": 59,
            "abandoned_after_seconds": 3_599,
        }

        with pytest.raises(ValueError, match=field):
            RetentionConfig(**{**_defaults(), field: values[field]})

    @pytest.mark.parametrize(
        "field", ["retention_days", "cleanup_interval_seconds", "abandoned_after_seconds"]
    )
    def test_above_the_upper_bound_is_rejected(self, field: str) -> None:
        values = {
            "retention_days": 366,
            "cleanup_interval_seconds": 86_401,
            "abandoned_after_seconds": 2_592_001,
        }

        with pytest.raises(ValueError, match=field):
            RetentionConfig(**{**_defaults(), field: values[field]})

    def test_every_lower_bound_edge_is_accepted(self) -> None:
        config = RetentionConfig(
            retention_days=1,
            cleanup_interval_seconds=60,
            abandoned_after_seconds=3_600,
        )

        assert config.retention_days == 1
        assert config.cleanup_interval_seconds == 60
        assert config.abandoned_after_seconds == 3_600

    def test_every_upper_bound_edge_is_accepted(self) -> None:
        config = RetentionConfig(
            retention_days=365,
            cleanup_interval_seconds=86_400,
            abandoned_after_seconds=2_592_000,
        )

        assert config.retention_days == 365
        assert config.cleanup_interval_seconds == 86_400
        assert config.abandoned_after_seconds == 2_592_000

    def test_defaults_match_the_adjudicated_values(self) -> None:
        """Defaults are the ADR-0028 numbers: 10 days, hourly cleanup, one abandoned day."""
        config = RetentionConfig()

        assert config.retention_days == 10
        assert config.cleanup_interval_seconds == 3_600
        assert config.abandoned_after_seconds == 86_400


def _defaults() -> dict[str, int]:
    return {
        "retention_days": 10,
        "cleanup_interval_seconds": 3_600,
        "abandoned_after_seconds": _ABANDONED_SECONDS,
    }
