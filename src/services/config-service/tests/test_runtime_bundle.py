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

"""Unit tests for ManagedRule → ConfigBundle compilation. ADR-0025."""

from __future__ import annotations

import pytest

from as_config_service.managed_rule import ManagedRule, MatchField, MatchMode, TargetService
from as_config_service.managed_rule_store import StoredManagedRule
from as_config_service.runtime_bundle import (
    BundleCompileError,
    RuleCompileError,
    compile_active_bundle,
    compile_bundle,
    compile_managed_rule,
)
from as_platform.api.contract import RuleDTO

pytestmark = pytest.mark.unit


def _rule(**overrides: object) -> ManagedRule:
    fields: dict[str, object] = {
        "rule_id": "rule-1",
        "name": "Test rule",
        "match_field": MatchField.CALLED,
        "match_mode": MatchMode.PREFIX,
        "match_value": "+86755",
        "target_service": TargetService.TRANSLATION,
        "enabled": True,
        "target_detail": "return-uas",
    }
    fields.update(overrides)
    return ManagedRule(**fields)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("target_service", "target_detail", "expected_action", "expected_target"),
    [
        (TargetService.TRANSLATION, "return-uas", "translate", "return-uas"),
        (TargetService.BLOCK, None, "block", None),
        (TargetService.ROUTING, "return-uas", "forward", "return-uas"),
        (TargetService.DEFAULT, None, "forward", None),
        (TargetService.ANTI_FRAUD, None, "forward", None),
    ],
)
def test_called_prefix_target_services_compile_to_expected_rule_dto(
    target_service: TargetService,
    target_detail: str | None,
    expected_action: str,
    expected_target: str | None,
) -> None:
    """Happy path: called + prefix + each target service maps to RuleDTO."""
    rule = _rule(target_service=target_service, target_detail=target_detail)

    assert compile_managed_rule(rule) == RuleDTO(
        rule_id="rule-1",
        prefix="+86755",
        action=expected_action,
        target=expected_target,
    )


def test_disabled_rule_is_omitted_from_bundle() -> None:
    """Disabled rules do not appear in the compiled bundle."""
    bundle = compile_bundle(
        "v-test",
        [
            _rule(rule_id="enabled", enabled=True),
            _rule(rule_id="disabled", enabled=False),
        ],
    )

    assert bundle.version == "v-test"
    assert bundle.rules == (RuleDTO("enabled", "+86755", "translate", "return-uas"),)


def test_calling_field_rule_compiles_with_its_match_field() -> None:
    """Calling-party match is representable since RuleDTO v0.2.0. REQ-F-12."""
    dto = compile_managed_rule(_rule(match_field=MatchField.CALLING))

    assert dto == RuleDTO(
        rule_id="rule-1",
        prefix="+86755",
        action="translate",
        target="return-uas",
        match_field="calling",
    )


def test_regex_rule_compiles_with_an_as_is_pattern() -> None:
    """Regex mode carries the pattern verbatim; the prefix stays empty."""
    dto = compile_managed_rule(_rule(match_mode=MatchMode.REGEX, match_value=r"\+8613.*"))

    assert dto == RuleDTO(
        rule_id="rule-1",
        prefix="",
        action="translate",
        target="return-uas",
        match_mode="regex",
        pattern=r"\+8613.*",
    )


def test_invalid_regex_fails_the_rule_compile_naming_the_rule() -> None:
    """An un-compilable pattern is a typed compile error carrying the rule_id."""
    with pytest.raises(RuleCompileError, match="rule-1") as exc_info:
        compile_managed_rule(_rule(match_mode=MatchMode.REGEX, match_value="+8613["))

    assert exc_info.value.rule_id == "rule-1"


@pytest.mark.parametrize(
    ("match_field", "match_mode"),
    [
        (MatchField.CALLED, MatchMode.PREFIX),
        (MatchField.CALLED, MatchMode.REGEX),
        (MatchField.CALLING, MatchMode.PREFIX),
        (MatchField.CALLING, MatchMode.REGEX),
    ],
)
def test_all_four_match_dimensions_compile(match_field: MatchField, match_mode: MatchMode) -> None:
    """Every match field × mode combination compiles into a bundle (REQ-F-12)."""
    value = r"\+8613\d+" if match_mode is MatchMode.REGEX else "+8613"
    rule_id = f"rule-{match_field.value}-{match_mode.value}"

    bundle = compile_bundle(
        "v1",
        [
            _rule(
                rule_id=rule_id,
                match_field=match_field,
                match_mode=match_mode,
                match_value=value,
                target_service=TargetService.ROUTING,
                target_detail="return-uas",
            )
        ],
    )

    assert [dto.rule_id for dto in bundle.rules] == [rule_id]
    dto = bundle.rules[0]
    assert dto.match_field == match_field.value
    assert dto.match_mode == match_mode.value
    if match_mode is MatchMode.REGEX:
        assert dto.pattern == r"\+8613\d+"
        assert dto.prefix == ""
    else:
        assert dto.pattern is None
        assert dto.prefix == "+8613"


def test_match_value_is_normalized_on_prefix() -> None:
    """Prefix uses kernel number normalization on match_value."""
    rule = _rule(match_value=" 86-755-1234 ")

    assert compile_managed_rule(rule).prefix == "+867551234"


def test_bundle_orders_rules_by_rule_id() -> None:
    """Compiled rules are stably sorted by rule_id (ADR-0025)."""
    bundle = compile_bundle(
        "v1",
        [
            _rule(rule_id="rule-z"),
            _rule(rule_id="rule-a", match_value="+86138"),
            _rule(rule_id="rule-m", match_value="+86168", target_service=TargetService.BLOCK),
        ],
    )

    assert [dto.rule_id for dto in bundle.rules] == ["rule-a", "rule-m", "rule-z"]


def test_multiple_rules_produce_full_bundle() -> None:
    """Several enabled rules compile into one bundle."""
    bundle = compile_bundle(
        "2026.10.03.1",
        [
            _rule(
                rule_id="translate-755",
                target_service=TargetService.TRANSLATION,
                target_detail="return-uas",
            ),
            _rule(
                rule_id="block-168",
                match_value="+86168",
                target_service=TargetService.BLOCK,
                target_detail=None,
            ),
        ],
    )

    assert bundle.version == "2026.10.03.1"
    assert bundle.rules == (
        RuleDTO("block-168", "+86168", "block"),
        RuleDTO("translate-755", "+86755", "translate", "return-uas"),
    )


def test_empty_enabled_set_yields_empty_rules_when_version_supplied() -> None:
    """An all-disabled or empty input yields rules=() with an explicit version."""
    assert compile_bundle("v-empty", []).rules == ()
    assert compile_bundle("v-empty", [_rule(enabled=False)]).rules == ()


def test_bundle_compile_collects_all_rule_errors() -> None:
    """One failing enabled rule fails the whole bundle with per-rule errors."""
    with pytest.raises(BundleCompileError) as exc_info:
        compile_bundle(
            "v1",
            [
                _rule(rule_id="ok"),
                _rule(rule_id="bad-regex-1", match_mode=MatchMode.REGEX, match_value="+8613["),
                _rule(rule_id="bad-regex-2", match_mode=MatchMode.REGEX, match_value="*8613"),
            ],
        )

    rule_ids = {error.rule_id for error in exc_info.value.errors}
    assert rule_ids == {"bad-regex-1", "bad-regex-2"}


def test_bundle_compile_yields_no_partial_bundle_on_an_invalid_regex() -> None:
    """A bundle with one invalid regex raises; nothing partially compiles out."""
    with pytest.raises(BundleCompileError):
        compile_bundle(
            "v1",
            [
                _rule(rule_id="ok"),
                _rule(rule_id="bad-regex", match_mode=MatchMode.REGEX, match_value="+8613["),
            ],
        )


def test_translation_without_target_detail_rejects() -> None:
    """Translation requires routing detail on the wire."""
    with pytest.raises(RuleCompileError, match="target_detail"):
        compile_managed_rule(_rule(target_detail=None))


def test_compile_active_bundle_skips_tombstones_and_disabled_rules() -> None:
    """Active bundle uses latest non-tombstone enabled rules only."""
    records = (
        StoredManagedRule("enabled", 1, _rule(rule_id="enabled"), "c1", "actor", 1.0),
        StoredManagedRule(
            "disabled", 1, _rule(rule_id="disabled", enabled=False), "c2", "actor", 1.0
        ),
        StoredManagedRule("gone", 1, None, "c3", "actor", 1.0),
    )

    class _Store:
        def list_latest(self) -> tuple[StoredManagedRule, ...]:
            return records

    bundle = compile_active_bundle("42", _Store())

    assert bundle.version == "42"
    assert bundle.rules == (RuleDTO("enabled", "+86755", "translate", "return-uas"),)


def test_compile_active_bundle_propagates_compile_errors() -> None:
    """One bad enabled rule fails the active bundle compile."""
    records = (
        StoredManagedRule(
            "bad-regex",
            1,
            _rule(rule_id="bad-regex", match_mode=MatchMode.REGEX, match_value="+8613["),
            "c1",
            "actor",
            1.0,
        ),
    )

    class _Store:
        def list_latest(self) -> tuple[StoredManagedRule, ...]:
            return records

    with pytest.raises(BundleCompileError):
        compile_active_bundle("1", _Store())
