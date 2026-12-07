"""Question routing: send worked problems to a slower, more careful generation config.

Baselines on ``eval-all-v0.5`` (progress log 2026-12-08) showed that thinking mode
(``gen-0.8-think``) helps worked problems (calculation, diagram, configuration, pseudocode)
but not recall questions (explain, list, compare), where it only costs about 10 times the time.
The router picks a route per question with deterministic, versioned regular-expression rules,
so routing needs no extra model call and is reproducible.

Rules are matched against the question as the student would ask it: the parent context plus
the question text, without earlier parts of a multi-part question (their wording, such as
"Determine ..." in part (b), must not route part (c)). The first matching rule wins; no match
means the default route.

The rules were fitted on the development split; check them on new questions (validation
split) before relying on them, and never tune them on the test split.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


class RoutingConfigError(ValueError):
    pass


@dataclass(frozen=True)
class RouteDecision:
    route: str
    rule: str | None  # name of the matching rule; None means the default route


@dataclass(frozen=True)
class _Rule:
    route: str
    name: str
    pattern: re.Pattern


class QuestionRouter:
    def __init__(self, default: str, rules: list[dict], routes: set[str]):
        if default not in routes:
            raise RoutingConfigError(f"default route {default!r} is not one of {sorted(routes)}")
        self.default = default
        self.rules: list[_Rule] = []
        for rule in rules:
            if rule["route"] not in routes:
                raise RoutingConfigError(f"rule {rule['name']!r}: unknown route {rule['route']!r}")
            try:
                pattern = re.compile(rule["pattern"], re.IGNORECASE)
            except re.error as exc:
                raise RoutingConfigError(f"rule {rule['name']!r}: bad pattern: {exc}") from exc
            self.rules.append(_Rule(rule["route"], rule["name"], pattern))

    @classmethod
    def from_config(cls, routing: dict) -> QuestionRouter:
        """``routing`` is the ``routing`` block of a route-x config."""
        return cls(routing["default"], routing.get("rules", []), set(routing["routes"]))

    def route(self, text: str) -> RouteDecision:
        for rule in self.rules:
            if rule.pattern.search(text):
                return RouteDecision(rule.route, rule.name)
        return RouteDecision(self.default, None)
