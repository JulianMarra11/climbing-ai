import climbing.feedback
from climbing.feedback import Tip, give_feedback, long_pause, rule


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


# long_pause

def pauses(*spans):
    return {"metrics": {"pauses": [{"start_s": start, "end_s": end} for start, end in spans]}}


def test_long_pause_triggers():
    tips = long_pause(pauses((1.0, 5.2)))

    assert len(tips) == 1
    assert tips[0].rule == "long_pause"
    assert tips[0].time_s == 1.0
    assert tips[0].evidence == {"pause_s": 4.2, "threshold_s": 3.0}
    assert "4.2 s" in tips[0].message


def test_long_pause_ignores_short_pause():
    assert long_pause(pauses((1.0, 2.5))) == []


def test_long_pause_counts_exactly_the_threshold():
    assert len(long_pause(pauses((0.0, 3.0)))) == 1


def test_long_pause_one_tip_per_long_pause():
    tips = long_pause(pauses((0.0, 1.0), (2.0, 6.0), (8.0, 12.5)))

    assert [tip.time_s for tip in tips] == [2.0, 8.0]


def test_long_pause_without_metrics():
    assert long_pause({}) == []
