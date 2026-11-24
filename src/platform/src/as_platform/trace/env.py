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

"""Load the call-trace configuration from the environment (fail-closed).

The call trace is a feature toggle adjudicated under ADR-0020 with all three
parts: it ships default-off, is enabled per deployment (single-tenant, so a
canary customer first), and its removal condition is the removal of the env
keys in the release that withdraws the capability.

Fail-closed rules (lld.md §6.1): anything but the explicit truthy literals
leaves the feature off; a malformed or out-of-bounds retention value raises
``ValueError`` so the process fails startup instead of silently keeping (or
dropping) traces under a different rule than the operator configured.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from as_platform.trace.retention import RetentionConfig

_ENABLED_ENV = "AS_CALL_TRACE_ENABLED"
_DSN_ENV = "AS_TRACE_PG_DSN"
_RETENTION_DAYS_ENV = "AS_TRACE_RETENTION_DAYS"
_CLEANUP_INTERVAL_ENV = "AS_TRACE_CLEANUP_INTERVAL_SECONDS"
_ABANDONED_AFTER_ENV = "AS_TRACE_ABANDONED_AFTER_SECONDS"

# The explicit truthy literals; everything else — including an unset variable —
# is off. See ADR-0020 (default-off toggles) and lld.md §6.1.
_TRUTHY = frozenset({"1", "true", "yes", "on"})

# Map a RetentionConfig field name onto the env var that feeds it, so a bounds
# failure names the knob the operator actually set.
_FIELD_TO_ENV = {
    "retention_days": _RETENTION_DAYS_ENV,
    "cleanup_interval_seconds": _CLEANUP_INTERVAL_ENV,
    "abandoned_after_seconds": _ABANDONED_AFTER_ENV,
}


@dataclass(frozen=True)
class TraceEnv:
    """The parsed call-trace configuration of one process.

    Attributes:
        enabled: Whether trace capture and retention run in this process.
        dsn: The PostgreSQL DSN override, or ``None`` to fall back to the
            runtime's ``CONFIG_DB_URL`` at the wiring layer.
        retention: The retention knobs; bounds were validated at load time.
    """

    enabled: bool
    dsn: str | None
    retention: RetentionConfig


def _int_env(env: Mapping[str, str], name: str) -> int | None:
    """Read one integer env var, or ``None`` when unset or blank.

    Args:
        env: The environment mapping to read.
        name: The variable name.

    Returns:
        The parsed integer, or ``None`` when the variable is absent/blank.

    Raises:
        ValueError: If the value is present but not an integer; the name is in
            the message so the operator sees which knob failed startup.
    """
    raw = env.get(name)
    if raw is None or not raw.strip():
        return None
    try:
        return int(raw.strip())
    except ValueError:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from None


def load_trace_config(env: Mapping[str, str]) -> TraceEnv:
    """Parse the call-trace configuration from ``env``.

    Args:
        env: The environment mapping (``os.environ`` in production).

    Returns:
        The parsed configuration; retention defaults apply to unset variables.

    Raises:
        ValueError: If any retention variable is malformed or out of bounds —
            enforced even when the toggle is off, so a bad value never slips
            through a config change unnoticed.
    """
    enabled_raw = (env.get(_ENABLED_ENV) or "").strip().lower()
    enabled = enabled_raw in _TRUTHY

    dsn_raw = (env.get(_DSN_ENV) or "").strip()

    # A present value always reaches RetentionConfig, including 0, so an
    # out-of-bounds knob fails startup instead of collapsing into the default.
    defaults = RetentionConfig()
    try:
        retention = RetentionConfig(
            retention_days=_with_default(
                _int_env(env, _RETENTION_DAYS_ENV), defaults.retention_days
            ),
            cleanup_interval_seconds=_with_default(
                _int_env(env, _CLEANUP_INTERVAL_ENV), defaults.cleanup_interval_seconds
            ),
            abandoned_after_seconds=_with_default(
                _int_env(env, _ABANDONED_AFTER_ENV), defaults.abandoned_after_seconds
            ),
        )
    except ValueError as exc:
        raise _with_env_name(exc) from exc
    return TraceEnv(enabled=enabled, dsn=dsn_raw or None, retention=retention)


def _with_env_name(exc: ValueError) -> ValueError:
    """Rebrand a bounds error with the env var name the operator set.

    Args:
        exc: The ``RetentionConfig`` validation error.

    Returns:
        An error whose message names the offending environment variable.
    """
    field, _, rest = str(exc).partition(" ")
    env_name = _FIELD_TO_ENV.get(field)
    if env_name is None:
        return exc
    return ValueError(f"{env_name} {rest}")


def _with_default(value: int | None, default: int) -> int:
    """Substitute the default for an unset variable, passing everything else through.

    Args:
        value: The parsed value, or ``None`` when the variable was unset/blank.
        default: The RetentionConfig default for that field.

    Returns:
        ``value`` when present (even ``0``), else ``default``.
    """
    return default if value is None else value
