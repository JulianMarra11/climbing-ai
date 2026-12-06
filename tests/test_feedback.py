import climbing.feedback
from climbing.feedback import Tip, give_feedback, rule


def says(*tips):
    """A fake rule that always returns these tips."""
    return lambda summary: list(tips)


def test_give_feedback_with_no_rules():
    assert give_feedback({"metrics": {}}, rules=[]) == []


def test_give_feedback_returns_tips_as_dicts():
    tip = Tip("pause", "Keep moving.", 1.5, {"seconds": 3})

    assert give_feedback({}, rules=[says(tip)]) == [
        {"rule": "pause", "message": "Keep moving.", "time_s": 1.5, "evidence": {"seconds": 3}}]


def test_give_feedback_orders_tips_by_time_whole_climb_last():
    late = Tip("a", "late", 9.0)
    whole = Tip("b", "whole climb", None)
    early = Tip("c", "early", 0.0)  # 0 is a real time, not "no time"

    tips = give_feedback({}, rules=[says(late, whole), says(early)])

    assert [tip["message"] for tip in tips] == ["early", "late", "whole climb"]


def test_rules_receive_the_summary():
    seen = []

    def spy(summary):
        seen.append(summary)
        return []

    summary = {"metrics": {"path_efficiency": 0.5}}
    give_feedback(summary, rules=[spy])

    assert seen == [summary]


def test_rule_decorator_registers_and_keeps_function(monkeypatch):
    monkeypatch.setattr(climbing.feedback, "RULES", [])  # an empty list just for this test

    @rule
    def always(summary):
        return [Tip("always", "hi", None)]

    assert climbing.feedback.RULES == [always]
    assert always({}) == [Tip("always", "hi", None)]  # still callable as normal
    assert give_feedback({}) == [{"rule": "always", "message": "hi", "time_s": None, "evidence": {}}]
