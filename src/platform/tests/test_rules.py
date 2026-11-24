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

"""Unit tests for number normalization and rule selection.

Acceptance: docs/acceptance/test-plan.md §1.2 (REQ-F-6 longest prefix, REQ-F-7
block outranks translate), §5.1 (the decide() matrix), and the REQ-F-12
extension's four match dimensions (calling/called × prefix/regex; ADR-0025
v0.2.0).
"""

from __future__ import annotations

import pytest

from as_platform.decision.rules import Action, Rule, RuleSet, normalize_number

pytestmark = pytest.mark.unit

# A calling number outside every fixture rule, so a test that cares about the
# called dimension can pass a calling subject that never competes.
_NO_CALLING_HIT = "+869990000000"


def _rule_set() -> RuleSet:
    """The four-rule fixture of test-plan §5.1."""
    return RuleSet(
        rules=(
            Rule(rule_id="rule-755", prefix="+86755", action=Action.TRANSLATE, target="return-uas"),
            Rule(
                rule_id="rule-75512",
                prefix="+8675512",
                action=Action.TRANSLATE,
                target="return-uas",
            ),
            Rule(rule_id="rule-138", prefix="+86138", action=Action.FORWARD),
            Rule(rule_id="rule-168", prefix="+86168", action=Action.BLOCK),
        )
    )


def _four_dim_rule_set() -> RuleSet:
    """One enabled rule in each of the four match dimensions (REQ-F-12)."""
    return RuleSet(
        rules=(
            Rule(
                rule_id="called-prefix",
                prefix="+86755",
                action=Action.TRANSLATE,
                target="return-uas",
            ),
            Rule(
                rule_id="called-regex",
                prefix="",
                action=Action.FORWARD,
                match_mode="regex",
                pattern=r"\+86138\d{7}",
            ),
            Rule(
                rule_id="calling-prefix",
                prefix="+8621",
                action=Action.FORWARD,
                match_field="calling",
            ),
            Rule(
                rule_id="calling-regex",
                prefix="",
                action=Action.BLOCK,
                match_field="calling",
                match_mode="regex",
                pattern=r"\+882\d{9}",
            ),
        )
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+867551234567", "+867551234567"),
        ("867551234567", "+867551234567"),
        (" +86 755 1234 567 ", "+867551234567"),
        ("+86-755-1234-567", "+867551234567"),
        ("(86)7551234567", "+867551234567"),
    ],
)
def test_normalize_number(raw: str, expected: str) -> None:
    """Whitespace and separators are dropped; a missing '+' is added."""
    assert normalize_number(raw) == expected


def test_normalize_number_is_idempotent() -> None:
    """Normalizing an already normalized number changes nothing."""
    once = normalize_number("867551234567")
    assert normalize_number(once) == once


def test_longest_prefix_wins() -> None:
    """Both '+86755' and '+8675512' match; the longer prefix is selected."""
    matched = _rule_set().match(_NO_CALLING_HIT, "+8675512345678")
    assert matched is not None
    assert matched.rule_id == "rule-75512"


def test_number_without_plus_matches_the_same_rule() -> None:
    """A bare number is matched through its '+' prefixed normalized form."""
    rules = _rule_set()
    assert rules.match(_NO_CALLING_HIT, normalize_number("867551234567")) == rules.match(
        _NO_CALLING_HIT, "+867551234567"
    )


def test_block_outranks_translate() -> None:
    """A number matching both a block and a translate rule selects block. REQ-F-7."""
    rules = RuleSet(
        rules=(
            Rule(rule_id="rule-16", prefix="+8616", action=Action.TRANSLATE, target="return-uas"),
            Rule(rule_id="rule-168", prefix="+86168", action=Action.BLOCK),
        )
    )
    matched = rules.match(_NO_CALLING_HIT, "+861681000000")
    assert matched is not None
    assert matched.rule_id == "rule-168"


def test_block_outranks_a_longer_translate_prefix() -> None:
    """The action rank dominates prefix length: a shorter block still wins."""
    rules = RuleSet(
        rules=(
            Rule(rule_id="rule-16", prefix="+8616", action=Action.BLOCK),
            Rule(
                rule_id="rule-1681",
                prefix="+861681",
                action=Action.TRANSLATE,
                target="return-uas",
            ),
        )
    )
    matched = rules.match(_NO_CALLING_HIT, "+861681000000")
    assert matched is not None
    assert matched.rule_id == "rule-16"


def test_forward_rule_matches() -> None:
    """A forward rule is selected when no block or translate rule competes."""
    matched = _rule_set().match(_NO_CALLING_HIT, "+8613800000000")
    assert matched is not None
    assert matched.rule_id == "rule-138"
    assert matched.action is Action.FORWARD


def test_no_match_returns_none() -> None:
    """A number outside every prefix yields no rule. REQ-F-6."""
    assert _rule_set().match(_NO_CALLING_HIT, "+869990000000") is None


def test_rules_without_new_fields_default_to_called_prefix() -> None:
    """A rule built the v0.1.0 way matches the called number by prefix (off state)."""
    rule = Rule(rule_id="legacy", prefix="+86755", action=Action.TRANSLATE)

    assert (rule.match_field, rule.match_mode, rule.pattern) == ("called", "prefix", None)
    matched = RuleSet(rules=(rule,)).match(_NO_CALLING_HIT, "+867551234567")
    assert matched is not None
    assert matched.rule_id == "legacy"


def test_called_prefix_rule_matches_the_called_number() -> None:
    """A called-field prefix rule matches the called subject only."""
    matched = _four_dim_rule_set().match(_NO_CALLING_HIT, "+867551234567")

    assert matched is not None
    assert matched.rule_id == "called-prefix"


def test_called_regex_rule_is_fully_anchored() -> None:
    """A regex rule needs a full match; a longer number is not a partial hit."""
    rules = _four_dim_rule_set()

    hit = rules.match(_NO_CALLING_HIT, "+861380000000")
    miss = rules.match(_NO_CALLING_HIT, "+8613800000000")

    assert hit is not None
    assert hit.rule_id == "called-regex"
    assert miss is None


def test_calling_prefix_rule_matches_the_calling_number() -> None:
    """A calling-field prefix rule matches the calling subject only."""
    matched = _four_dim_rule_set().match("+862161800001", "+869990000000")

    assert matched is not None
    assert matched.rule_id == "calling-prefix"


def test_calling_regex_rule_is_fully_anchored() -> None:
    """A calling regex rule fullmatches the calling subject."""
    rules = _four_dim_rule_set()

    hit = rules.match("+882123456789", "+869990000000")
    miss = rules.match("+8821234567890", "+869990000000")

    assert hit is not None
    assert hit.rule_id == "calling-regex"
    assert miss is None


def test_the_pattern_is_used_as_is_not_normalized() -> None:
    """Regex patterns keep their metacharacters; only the subject is normalized."""
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="regex-kept",
                prefix="",
                action=Action.FORWARD,
                match_mode="regex",
                pattern=r"\+86138\d{7}",
            ),
        )
    )

    hit = rules.match(_NO_CALLING_HIT, "+861380000000")

    assert hit is not None
    assert hit.rule_id == "regex-kept"


def test_a_prefix_beats_a_regex_within_one_action() -> None:
    """Same action: the prefix rule (specificity > 0) outranks the regex (0)."""
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="called-regex",
                prefix="",
                action=Action.FORWARD,
                match_mode="regex",
                pattern=r"\+86138\d{7}",
            ),
            Rule(rule_id="called-prefix", prefix="+86138", action=Action.FORWARD),
        )
    )

    matched = rules.match(_NO_CALLING_HIT, "+861380000000")

    assert matched is not None
    assert matched.rule_id == "called-prefix"


def test_block_regex_outranks_a_longer_translate_prefix() -> None:
    """Across actions the rank still dominates: BLOCK > TRANSLATE. REQ-F-7."""
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="called-regex",
                prefix="",
                action=Action.TRANSLATE,
                target="return-uas",
            ),
            Rule(
                rule_id="calling-regex",
                prefix="",
                action=Action.BLOCK,
                match_field="calling",
                match_mode="regex",
                pattern=r"\+882\d{9}",
            ),
        )
    )

    matched = rules.match("+882123456789", "+861380000000")

    assert matched is not None
    assert matched.rule_id == "calling-regex"


def test_an_exact_tie_is_broken_by_rule_id_ascending() -> None:
    """Equal rank and specificity: the lowest rule_id wins, whatever the order."""
    rules = RuleSet(
        rules=(
            Rule(rule_id="rule-b", prefix="+861", action=Action.FORWARD),
            Rule(rule_id="rule-a", prefix="+861", action=Action.FORWARD),
        )
    )

    matched = rules.match(_NO_CALLING_HIT, "+8615550000")

    assert matched is not None
    assert matched.rule_id == "rule-a"


def test_an_exact_tie_between_regex_rules_is_broken_by_rule_id_ascending() -> None:
    """Two identical regex rules settle by rule_id, not by rule order."""
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="rule-zulu",
                prefix="",
                action=Action.BLOCK,
                match_mode="regex",
                pattern=r"\+86168\d+",
            ),
            Rule(
                rule_id="rule-alpha",
                prefix="",
                action=Action.BLOCK,
                match_mode="regex",
                pattern=r"\+86168\d+",
            ),
        )
    )

    matched = rules.match(_NO_CALLING_HIT, "+861681000000")

    assert matched is not None
    assert matched.rule_id == "rule-alpha"


def test_an_unknown_match_field_fails_loud() -> None:
    """A rule naming no known number field is a defect, not a silent miss."""
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="broken",
                prefix="+861",
                action=Action.FORWARD,
                match_field="trunk",
            ),
        )
    )

    with pytest.raises(KeyError):
        rules.match(_NO_CALLING_HIT, "+8615550000")


def test_an_unknown_match_mode_fails_loud() -> None:
    """A rule with an unsupported comparison mode is a defect, not a silent miss."""
    rules = RuleSet(
        rules=(
            Rule(
                rule_id="broken",
                prefix="+861",
                action=Action.FORWARD,
                match_mode="suffix",
            ),
        )
    )

    with pytest.raises(ValueError, match="match_mode"):
        rules.match(_NO_CALLING_HIT, "+8615550000")
