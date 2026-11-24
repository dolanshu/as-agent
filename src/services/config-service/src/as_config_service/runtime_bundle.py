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

"""Compile management-plane ManagedRule rows into internal API ConfigBundle.

Pure functions only — no clock, socket, or store. See ADR-0025; since v0.2.0
all four match dimensions (calling/called × prefix/regex) compile, and a regex
pattern is re.compile-validated here so an invalid one fails the whole bundle
before any distribution.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from as_config_service.managed_rule import ManagedRule, MatchMode, TargetService
from as_platform.api.contract import ConfigBundle, RuleDTO
from as_platform.decision.rules import normalize_number


@dataclass(frozen=True)
class RuleCompileError(Exception):
    """One managed rule cannot be compiled into a RuleDTO."""

    rule_id: str
    reason: str

    def __str__(self) -> str:
        """Human-readable compile failure for logs and tests."""
        return f"rule {self.rule_id!r}: {self.reason}"


@dataclass(frozen=True)
class BundleCompileError(Exception):
    """Bundle assembly failed because one or more enabled rules did not compile."""

    errors: tuple[RuleCompileError, ...]

    def __str__(self) -> str:
        """Summarize every rule-level failure in one message."""
        joined = "; ".join(str(error) for error in self.errors)
        return f"bundle compile failed: {joined}"


class EmptyActiveBundleError(Exception):
    """Activation refused: no enabled compilable rules would reach the fleet."""

    def __str__(self) -> str:
        """Human-readable refusal reason for logs and tests."""
        return "active managed-rule set compiles to an empty fleet bundle"


class _ManagedRuleListingStore(Protocol):
    def list_latest(self) -> tuple[object, ...]: ...


def compile_managed_rule(rule: ManagedRule) -> RuleDTO:
    """Map one managed rule to a RuleDTO in the v0.2.0 four-dimension shape."""
    action, target = _action_and_target(rule)

    if rule.match_mode is MatchMode.REGEX:
        # See ADR-0025 v0.2.0 — an un-compilable pattern must fail the compile
        # here, never reach the fleet as a rule that cannot match. The pattern
        # travels as-is; the prefix field carries no comparison value.
        try:
            re.compile(rule.match_value)
        except re.error as error:
            raise RuleCompileError(rule.rule_id, f"invalid regular expression: {error}") from error
        return RuleDTO(
            rule_id=rule.rule_id,
            prefix="",
            action=action,
            target=target,
            match_field=rule.match_field.value,
            match_mode="regex",
            pattern=rule.match_value,
        )

    return RuleDTO(
        rule_id=rule.rule_id,
        prefix=normalize_number(rule.match_value),
        action=action,
        target=target,
        match_field=rule.match_field.value,
        match_mode="prefix",
    )


def compile_active_bundle(
    version: str, managed_rule_store: _ManagedRuleListingStore
) -> ConfigBundle:
    """Compile the current enabled, non-tombstone managed rules into one bundle.

    ``version`` is the distribution plan label (stringified monotonic integer) or
    another non-blank fleet label chosen by the activation caller; it is stored on
    ``ConfigBundle.version`` for traceability alongside ``change_id`` on the
    version row (ADR-0025).
    """
    active: list[ManagedRule] = []
    for stored in managed_rule_store.list_latest():
        rule = getattr(stored, "rule", None)
        if rule is None or not rule.enabled:
            continue
        active.append(rule)
    return compile_bundle(version, active)


def compile_bundle(version: str, rules: Iterable[ManagedRule]) -> ConfigBundle:
    """Compile enabled managed rules into a versioned configuration bundle."""
    if not isinstance(version, str) or not version.strip():
        raise ValueError("version must be a non-blank string")

    compiled: list[RuleDTO] = []
    errors: list[RuleCompileError] = []

    for rule in rules:
        if not rule.enabled:
            continue
        try:
            compiled.append(compile_managed_rule(rule))
        except RuleCompileError as error:
            errors.append(error)

    if errors:
        raise BundleCompileError(tuple(errors))

    compiled.sort(key=lambda dto: dto.rule_id)
    return ConfigBundle(version=version.strip(), rules=tuple(compiled))


def _action_and_target(rule: ManagedRule) -> tuple[str, str | None]:
    """Map TargetService to kernel action strings. See ADR-0025."""
    match rule.target_service:
        case TargetService.TRANSLATION:
            if rule.target_detail is None or not rule.target_detail:
                raise RuleCompileError(
                    rule.rule_id,
                    "translation rules require a non-empty target_detail",
                )
            return "translate", rule.target_detail
        case TargetService.ROUTING | TargetService.DEFAULT | TargetService.ANTI_FRAUD:
            return "forward", rule.target_detail
        case TargetService.BLOCK:
            return "block", None
        case _:
            raise RuleCompileError(
                rule.rule_id,
                f"unsupported target_service {rule.target_service!r}",
            )
