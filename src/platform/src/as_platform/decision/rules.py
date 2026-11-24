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

"""Rule sets: number normalization and four-dimension rule matching.

A rule examines **one** number field — the called one (REQ-F-6) or, since the
REQ-F-12 extension (ADR-0025 v0.2.0), the calling one — with **one** comparison
mode: a prefix ``startswith`` or a fully anchored regex ``fullmatch``. The
candidates of both fields go into one pool, and the winner is chosen by
``(action_rank, specificity)`` descending, ties broken by ``rule_id`` ascending:

* ``BLOCK`` (2) outranks ``TRANSLATE`` (1) outranks ``FORWARD`` (0), so a block
  always wins over a translate even when the translate match is more specific.
  That ordering is required by REQ-F-7 and stated in docs/acceptance/test-plan.md
  §1.2 ("block rules > translation rules > default route"): refusing a call is the safe answer
  whenever a block rule is in play.
* Within one action, the more specific match wins: a prefix scores the length
  of its normalized form, a regex scores 0 — so a prefix always outranks a
  regex of the same action, and an operator who needs a regex to win uses the
  action rank (a block regex is a range-wide refuse).
* An exact tie is settled by the lowest ``rule_id``, pinned here rather than
  left to sort stability.

Everything here is pure: no socket, no clock, no global state. See ADR-0002 and
AGENT.md §5.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

# Characters carriers and consoles put into numbers for readability. They carry
# no routing meaning, so they are dropped before matching.
_SEPARATORS: frozenset[str] = frozenset(" \t\r\n-()./")


class Action(Enum):
    """What a matched rule asks the kernel to do with the call."""

    FORWARD = "forward"
    TRANSLATE = "translate"
    BLOCK = "block"


# Blocking is the safest outcome, so it ranks highest. See REQ-F-7.
_ACTION_RANK: dict[Action, int] = {
    Action.BLOCK: 2,
    Action.TRANSLATE: 1,
    Action.FORWARD: 0,
}


def normalize_number(raw: str) -> str:
    """Normalize a phone number to its E.164-like comparison form.

    Whitespace and separator characters are removed and a missing leading ``+``
    is added, so ``867551234567`` and ``+86-755-1234-567`` compare equal.

    Args:
        raw: The number as it arrived, possibly carrying separators.

    Returns:
        The number with separators removed and a leading ``+``. An empty input
        yields an empty string.
    """
    body = "".join(character for character in raw.strip() if character not in _SEPARATORS)
    if not body:
        return ""

    digits = "".join(character for character in body if character.isdigit())
    return f"+{digits}"


@dataclass(frozen=True)
class Rule:
    """One routing rule.

    Attributes:
        rule_id: Stable identifier, reported back in ``Decision.matched_rule_id``.
        prefix: The number prefix this rule matches in prefix mode, in normalized
            form. Unused for comparison in regex mode.
        action: What to do when this rule wins.
        target: Where to send the call; ``None`` means "no rewriting target".
        match_field: Which number this rule examines: ``"called"`` (the default,
            the only field v0.1.0 could express) or ``"calling"``.
        match_mode: How the rule compares: ``"prefix"`` (the default,
            ``startswith`` on ``prefix``) or ``"regex"``.
        pattern: The regular expression for regex mode, applied to the subject
            with ``re.fullmatch``. Used as-is — ``normalize_number`` would strip
            regex metacharacters — and ``None`` in prefix mode.
    """

    rule_id: str
    prefix: str
    action: Action
    target: str | None = None
    match_field: str = "called"
    match_mode: str = "prefix"
    pattern: str | None = None


@dataclass(frozen=True)
class RuleSet:
    """An immutable collection of rules loaded from one configuration version."""

    rules: tuple[Rule, ...]

    def match(self, calling: str, called: str) -> Rule | None:
        """Select the rule that governs one call.

        Args:
            calling: The calling number, already normalized by the caller; this
                function does not normalize its subjects again.
            called: The called number, already normalized by the caller.

        Returns:
            The winning rule, or ``None`` when no rule matches.
        """
        subjects = {"called": called, "calling": calling}

        candidates: list[tuple[int, int, str, Rule]] = []
        for rule in self.rules:
            subject = subjects[rule.match_field]
            if rule.match_mode == "regex":
                # See ADR-0025 v0.2.0 — the pattern is used as-is, the subject
                # is the already-normalized number; a regex scores specificity
                # 0, so a prefix of the same action always outranks it.
                if rule.pattern is not None and re.fullmatch(rule.pattern, subject) is not None:
                    candidates.append((_ACTION_RANK[rule.action], 0, rule.rule_id, rule))
            elif rule.match_mode == "prefix":
                prefix = normalize_number(rule.prefix)
                if subject.startswith(prefix):
                    candidates.append((_ACTION_RANK[rule.action], len(prefix), rule.rule_id, rule))
            else:
                msg = f"unsupported rule match_mode: {rule.match_mode!r}"
                raise ValueError(msg)
        if not candidates:
            return None

        # Highest action rank first (REQ-F-7), then the most specific match
        # (longest prefix; a regex scores 0), then the lowest rule_id — the
        # tie-break is explicit, not an artifact of ordering. An empty prefix
        # matches every number and therefore acts as a default route.
        winner = min(candidates, key=lambda candidate: (-candidate[0], -candidate[1], candidate[2]))
        return winner[3]
