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

"""ADR-0020 on/off two-state behaviour tests for the scale-down guard (T-1).

ADR-0020 requires a switch to have behaviour tests in **both** states. The
guard's two states are carried by the deployment-level switch
``DownscaleGuardConfig.enabled`` (Helm ``downscaleGuard.enabled`` → env
``AS_DOWNSCALE_GUARD_ENABLED`` → :func:`pod_removable_under_guard`):

* **on** — an instance that still carries calls is protected and must not be
  selected for removal.
* **off** — active-call protection is not applied; the only thing still blocked
  is an instance that is already draining, because re-issuing a drain that is
  under way is never allowed (ADR-0009).

This file is the T-1 half of M5D-2: it proves the switch has an observable
effect on behaviour. It deliberately does **not** encode a capacity number — O1
is measured in M6 and the guard's only input is "does this instance still carry
calls", which is a safety criterion, not a capacity one (AGENT.md §2,
plan.md §6). See ADR-0010 for the guard, ADR-0020 for the switch discipline.

Note on :func:`plan_scale_down`: it takes no ``enabled`` flag, so its
"no protection" state is produced by a threshold above every observed load,
which yields exactly the off-state semantics (only draining blocks). The
deployment switch itself is asserted through :func:`pod_removable_under_guard`.
"""

from __future__ import annotations

import pytest

from as_platform.ops.downscale_config import DownscaleGuardConfig, pod_removable_under_guard
from as_platform.ops.downscale_guard import InstanceLoad, may_remove, plan_scale_down

pytestmark = pytest.mark.unit

# A protection threshold above every load in this fleet: at plan level this is
# the "no protection" (off) state, because nothing can be above it.
_UNREACHABLE_THRESHOLD = 10**9

# One fleet, reused by every case so the two states are compared on the SAME
# input: two idle instances, two busy ones, one already draining.
_FLEET = (
    InstanceLoad("i-01", active_calls=0),
    InstanceLoad("i-02", active_calls=3),
    InstanceLoad("i-03", active_calls=1),
    InstanceLoad("i-04", active_calls=0, draining=True),
    InstanceLoad("i-05", active_calls=2),
)


def _removable(enabled: bool, threshold: int = 0) -> tuple[str, ...]:
    """Which instances the process would report as removable in one state."""
    config = DownscaleGuardConfig(enabled=enabled, protect_when_active_calls_above=threshold)
    return tuple(
        load.instance_id
        for load in _FLEET
        if pod_removable_under_guard(
            config,
            instance_id=load.instance_id,
            active_calls=load.active_calls,
            draining=load.draining,
        )
    )


def test_on_state_protects_instances_that_carry_calls() -> None:
    """Guard on: only an idle instance that is not already draining is removable."""
    assert _removable(enabled=True) == ("i-01",)


def test_off_state_ignores_active_calls_but_still_blocks_draining() -> None:
    """Guard off: calls in flight no longer protect; draining still does."""
    assert _removable(enabled=False) == ("i-01", "i-02", "i-03", "i-05")


def test_the_two_states_differ_on_the_same_fleet() -> None:
    """The switch has an observable effect: turning it off strictly widens the
    removable set. A switch whose two states behave identically is a shell."""
    on = set(_removable(enabled=True))
    off = set(_removable(enabled=False))

    assert on < off, "the off state must be strictly more permissive than the on state"
    assert off - on == {"i-02", "i-03", "i-05"}


def test_draining_is_blocked_in_both_states() -> None:
    """Re-issuing a drain is refused regardless of the switch position (ADR-0009)."""
    for enabled in (True, False):
        assert "i-04" not in _removable(enabled=enabled), f"enabled={enabled}"


def test_the_switch_state_does_not_change_the_threshold_semantics() -> None:
    """Guard on with a raised threshold protects only above that threshold; the
    switch and the threshold are independent inputs and must not be conflated."""
    config = DownscaleGuardConfig(enabled=True, protect_when_active_calls_above=2)

    assert (
        pod_removable_under_guard(config, instance_id="i-x", active_calls=2, draining=False) is True
    )
    assert (
        pod_removable_under_guard(config, instance_id="i-y", active_calls=3, draining=False)
        is False
    )

    # Guard off makes the threshold irrelevant, which is the point of the switch.
    off = DownscaleGuardConfig(enabled=False, protect_when_active_calls_above=2)
    assert pod_removable_under_guard(off, instance_id="i-y", active_calls=3, draining=False) is True


def test_plan_level_protected_state_never_selects_a_busy_instance() -> None:
    """Guard on: the plan offers only what is safe, and says so."""
    plan = plan_scale_down(_FLEET, desired_replicas=1)

    assert plan.allowed is False
    assert plan.candidates == ("i-01",)
    assert "4 instance(s) are not removable yet" in plan.reason
    assert "1 of 4" in plan.reason


def test_plan_level_no_protection_state_selects_busy_instances_lightest_first() -> None:
    """The off-state semantics at plan level: every non-draining instance is a
    candidate, still ordered lightest first and ties by instance id."""
    plan = plan_scale_down(_FLEET, desired_replicas=1, protect_above=_UNREACHABLE_THRESHOLD)

    assert plan.allowed is True
    assert plan.candidates == ("i-01", "i-03", "i-05", "i-02")
    assert "i-04" not in plan.candidates


def test_plan_level_off_state_supersedes_the_on_state_candidates() -> None:
    """Cross-check: what the off state selects at plan level is a superset of
    what the on state selects, on the same fleet and the same request."""
    on = plan_scale_down(_FLEET, desired_replicas=1)
    off = plan_scale_down(_FLEET, desired_replicas=1, protect_above=_UNREACHABLE_THRESHOLD)

    assert set(on.candidates) < set(off.candidates)


def test_may_remove_agrees_with_the_switch_for_every_instance_in_the_fleet() -> None:
    """The per-instance verdict function and the deployment switch must never
    disagree: the switch is the only thing that turns protection off."""
    for load in _FLEET:
        on_verdict = may_remove(load, protect_above=0)
        assert on_verdict == (load.active_calls == 0 and not load.draining)

        off_verdict = may_remove(load, protect_above=_UNREACHABLE_THRESHOLD)
        assert off_verdict == (not load.draining)
