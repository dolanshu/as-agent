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

"""Unit tests for the call-trace env loading (lld.md §6.1: fail-closed).

``AS_CALL_TRACE_ENABLED`` is a toggle adjudicated under ADR-0020: default off,
and anything but the explicit truthy literals leaves it off. Malformed or
out-of-bounds retention values must fail startup, never silently degrade.
"""

from __future__ import annotations

import pytest

from as_platform.trace.env import load_trace_config

pytestmark = pytest.mark.unit

_ENABLED = "AS_CALL_TRACE_ENABLED"
_DSN = "AS_TRACE_PG_DSN"
_RETENTION_DAYS = "AS_TRACE_RETENTION_DAYS"
_CLEANUP_INTERVAL = "AS_TRACE_CLEANUP_INTERVAL_SECONDS"
_ABANDONED_AFTER = "AS_TRACE_ABANDONED_AFTER_SECONDS"


def _env(**overrides: str) -> dict[str, str]:
    env = {_ENABLED: "1"}
    env.update(overrides)
    return env


class TestEnabledFlag:
    @pytest.mark.parametrize("raw", ["1", "true", "yes", "on", "TRUE", "Yes", "ON", " 1 "])
    def test_truthy_literals_enable(self, raw: str) -> None:
        assert load_trace_config({_ENABLED: raw}).enabled is True

    @pytest.mark.parametrize("raw", ["0", "false", "no", "off", "", "enabled", "2"])
    def test_everything_else_fails_closed_to_disabled(self, raw: str) -> None:
        assert load_trace_config({_ENABLED: raw}).enabled is False

    def test_unset_key_is_disabled_with_defaults(self) -> None:
        config = load_trace_config({})

        assert config.enabled is False
        assert config.dsn is None
        assert config.retention.retention_days == 10
        assert config.retention.cleanup_interval_seconds == 3_600
        assert config.retention.abandoned_after_seconds == 86_400


class TestDsn:
    def test_dsn_override_is_carried(self) -> None:
        config = load_trace_config(_env(**{_DSN: "postgresql://trace@example:5432/db"}))

        assert config.dsn == "postgresql://trace@example:5432/db"

    def test_dsn_unset_is_none(self) -> None:
        assert load_trace_config(_env()).dsn is None

    def test_blank_dsn_is_none(self) -> None:
        assert load_trace_config(_env(**{_DSN: "   "})).dsn is None


class TestRetentionEnv:
    def test_valid_values_override_the_defaults(self) -> None:
        config = load_trace_config(
            _env(
                **{
                    _RETENTION_DAYS: "30",
                    _CLEANUP_INTERVAL: "600",
                    _ABANDONED_AFTER: "7200",
                }
            )
        )

        assert config.retention.retention_days == 30
        assert config.retention.cleanup_interval_seconds == 600
        assert config.retention.abandoned_after_seconds == 7_200

    def test_blank_value_is_unset_and_takes_the_default(self) -> None:
        """Blank means unset, matching the repo's env convention (_optional_int_env)."""
        config = load_trace_config(_env(**{_RETENTION_DAYS: "  "}))

        assert config.retention.retention_days == 10

    @pytest.mark.parametrize(
        ("name", "raw"),
        [
            (_RETENTION_DAYS, "ten"),
            (_RETENTION_DAYS, "3.5"),
            (_CLEANUP_INTERVAL, "soon"),
            (_ABANDONED_AFTER, "never"),
            (_ABANDONED_AFTER, "1e3"),
        ],
    )
    def test_malformed_value_fails_startup(self, name: str, raw: str) -> None:
        with pytest.raises(ValueError, match=name):
            load_trace_config(_env(**{name: raw}))

    @pytest.mark.parametrize(
        ("name", "raw"),
        [
            (_RETENTION_DAYS, "0"),
            (_RETENTION_DAYS, "366"),
            (_CLEANUP_INTERVAL, "59"),
            (_CLEANUP_INTERVAL, "86401"),
            (_ABANDONED_AFTER, "3599"),
            (_ABANDONED_AFTER, "2592001"),
        ],
    )
    def test_out_of_bounds_value_fails_startup(self, name: str, raw: str) -> None:
        with pytest.raises(ValueError, match=name):
            load_trace_config(_env(**{name: raw}))

    @pytest.mark.parametrize(
        ("name", "raw"),
        [
            (_RETENTION_DAYS, "1"),
            (_RETENTION_DAYS, "365"),
            (_CLEANUP_INTERVAL, "60"),
            (_CLEANUP_INTERVAL, "86400"),
            (_ABANDONED_AFTER, "3600"),
            (_ABANDONED_AFTER, "2592000"),
        ],
    )
    def test_bound_edges_are_accepted(self, name: str, raw: str) -> None:
        config = load_trace_config(_env(**{name: raw}))

        assert config.enabled is True

    def test_bounds_are_enforced_even_when_disabled(self) -> None:
        """Fail startup on bad config regardless of the toggle (fail-closed)."""
        with pytest.raises(ValueError, match=_RETENTION_DAYS):
            load_trace_config({_RETENTION_DAYS: "0"})
