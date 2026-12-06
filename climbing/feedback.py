"""Turn a climb's numbers into coaching tips.

Each rule is a function that takes the /analyze summary ({"metrics": ..., and
"route": ... when holds were labelled}) and returns a list of Tip, empty when it
has nothing to say. Rules only read that JSON-ready summary, so they can be
tested with a small hand-written dict and never need a video or numpy.

Add a rule by decorating it with @rule; give_feedback runs every registered rule.
"""
from dataclasses import asdict, dataclass, field

RULES = []


def rule(function):
    """Register a rule. Used as @rule above the def; returns the function unchanged."""
    RULES.append(function)
    return function


@dataclass
class Tip:
    rule: str             # which rule said it, e.g. "barn_door"
    message: str          # the advice, written for the climber
    time_s: float | None  # when in the clip it happened; None for whole-climb tips
    evidence: dict = field(default_factory=dict)  # the numbers behind the tip

    def to_dict(self):
        return asdict(self)


def give_feedback(summary, rules=None):
    """Run every rule on summary and return all their tips as dicts, in clip order.
    Whole-climb tips (time_s None) go last. rules defaults to every @rule."""
    tips = []
    for check in RULES if rules is None else rules:
        tips.extend(check(summary))
    tips.sort(key=lambda tip: (tip.time_s is None, tip.time_s or 0))
    return [tip.to_dict() for tip in tips]
