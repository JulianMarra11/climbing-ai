import climbing.feedback
from climbing.feedback import (
    Tip, arms_vs_usual, balanced, barn_door, bent_arms, big_reach, efficient_line, feet_first,
    give_feedback, line_vs_usual, long_pause, rule, smooth_climbing, straight_arms,
    wasted_movement)


def says(*tips):
    """A fake rule that always returns these tips."""
    return lambda summary: list(tips)


def test_give_feedback_with_no_rules():
    assert give_feedback({"metrics": {}}, rules=[]) == []


def test_give_feedback_returns_tips_as_dicts():
    tip = Tip("pause", "Keep moving.", 1.5, {"seconds": 3})

    assert give_feedback({}, rules=[says(tip)]) == [
        {"rule": "pause", "message": "Keep moving.", "time_s": 1.5, "evidence": {"seconds": 3},
         "title": "", "hint": "", "kind": "fix"}]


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
    assert give_feedback({}) == [{"rule": "always", "message": "hi", "time_s": None, "evidence": {},
                                  "title": "", "hint": "", "kind": "fix"}]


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


# bent_arms

def arm_shares(left, right):
    return {"metrics": {"straight_arm_share": {"left": left, "right": right}}}


def test_bent_arms_triggers_for_one_arm():
    tips = bent_arms(arm_shares(0.1, 0.6))

    assert len(tips) == 1
    assert tips[0].rule == "bent_arms"
    assert tips[0].time_s is None  # about the whole climb
    assert "your left arm" in tips[0].message
    assert tips[0].evidence == {"straight_arm_share": {"left": 0.1}, "threshold": 0.3}


def test_bent_arms_triggers_once_for_both_arms():
    tips = bent_arms(arm_shares(0.1, 0.2))

    assert len(tips) == 1
    assert "both arms" in tips[0].message


def test_bent_arms_quiet_with_straight_arms():
    assert bent_arms(arm_shares(0.5, 0.3)) == []  # exactly the threshold is fine


def test_bent_arms_ignores_unseen_arm():
    assert bent_arms(arm_shares(None, 0.6)) == []


def test_bent_arms_without_metrics():
    assert bent_arms({}) == []


# wasted_movement

def efficiency(value):
    return {"metrics": {"path_efficiency": value}}


def test_wasted_movement_triggers():
    tips = wasted_movement(efficiency(0.25))

    assert len(tips) == 1
    assert tips[0].rule == "wasted_movement"
    assert tips[0].time_s is None
    assert "4.0 times the straight-line distance" in tips[0].message  # 1 / 0.25
    assert tips[0].evidence == {"path_efficiency": 0.25, "compared_to": "straight_line",
                                "threshold": 0.5}


def test_wasted_movement_quiet_for_direct_climb():
    assert wasted_movement(efficiency(0.8)) == []
    assert wasted_movement(efficiency(0.5)) == []  # exactly the threshold is fine


def test_wasted_movement_unknown_efficiency():
    assert wasted_movement(efficiency(None)) == []
    assert wasted_movement({}) == []


def test_wasted_movement_prefers_the_route():
    # A zigzag route: poor against a straight line, fine against the holds.
    summary = {"metrics": {"path_efficiency": 0.3}, "route": {"path_efficiency": 0.76}}

    assert wasted_movement(summary) == []


def test_wasted_movement_against_the_route_triggers():
    summary = {"metrics": {"path_efficiency": 0.2}, "route": {"path_efficiency": 0.4}}

    tips = wasted_movement(summary)

    assert "2.5 times the path between your holds" in tips[0].message
    assert tips[0].evidence["compared_to"] == "holds"


def test_wasted_movement_falls_back_without_a_route_path():
    # Holds labelled, but the hands never went from one to another.
    summary = {"metrics": {"path_efficiency": 0.25}, "route": {"path_efficiency": None}}

    assert wasted_movement(summary)[0].evidence["compared_to"] == "straight_line"


def test_wasted_movement_ignores_round_trip():
    assert wasted_movement(efficiency(0.0)) == []  # no ZeroDivisionError


# barn_door

def off_balance(*stretches):
    return {"route": {"off_balance": [
        {"start_s": start, "end_s": end, "side": side, "max_offset": offset}
        for start, end, side, offset in stretches]}}


def test_barn_door_triggers():
    tips = barn_door(off_balance((12.0, 13.4, "right", 0.114)))

    assert len(tips) == 1
    assert tips[0].rule == "barn_door"
    assert tips[0].time_s == 12.0
    assert "hung right of your holds for 1.4 s" in tips[0].message
    assert "flag your free leg out to the left" in tips[0].message
    assert tips[0].evidence == {"side": "right", "duration_s": 1.4, "max_offset": 0.114}


def test_barn_door_one_tip_per_stretch():
    tips = barn_door(off_balance((1.0, 2.0, "left", 0.1), (5.0, 6.0, "right", 0.2)))

    assert [(tip.time_s, tip.evidence["side"]) for tip in tips] == [(1.0, "left"), (5.0, "right")]


def test_barn_door_quiet_when_balanced():
    assert barn_door(off_balance()) == []


def test_barn_door_quiet_without_holds():
    # No labels uploaded, so there's no route at all.
    assert barn_door({"metrics": {}}) == []


# big_reach

def moves(*items):
    return {"route": {"moves": [
        {"limb": limb, "hold": 1, "from_hold": 0, "start_s": start, "end_s": start + 1,
         "reach": reach} for limb, start, reach in items]}}


def test_big_reach_triggers():
    tips = big_reach(moves(("right_hand", 4.0, 0.75)))

    assert len(tips) == 1
    assert tips[0].rule == "big_reach"
    assert tips[0].time_s == 4.0
    assert "right hand reached 75% of your height" in tips[0].message
    assert tips[0].evidence == {"limb": "right_hand", "from_hold": 0, "hold": 1,
                                "reach": 0.75, "threshold": 0.6}


def test_big_reach_quiet_for_normal_reach():
    assert big_reach(moves(("left_hand", 1.0, 0.4), ("left_hand", 2.0, 0.6))) == []


def test_big_reach_judges_the_percent_it_shows():
    # 0.601 is over 0.6, but would read "60%" in a tip about going over 60%.
    assert big_reach(moves(("left_hand", 1.0, 0.601))) == []


def test_big_reach_just_over_shows_the_right_percent():
    tips = big_reach(moves(("left_hand", 1.0, 0.606)))

    assert "61% of your height" in tips[0].message
    assert tips[0].evidence["reach"] == 0.606  # the exact number stays in the evidence


def test_big_reach_ignores_feet():
    assert big_reach(moves(("left_foot", 1.0, 0.9))) == []


def test_big_reach_ignores_first_contact():
    assert big_reach(moves(("left_hand", 0.0, None))) == []  # no previous hold


def test_big_reach_without_holds():
    assert big_reach({"metrics": {}}) == []


# Every rule

# Two climbs that, between them, set off every rule: one to fix, one done well.
BAD_CLIMB = {
    "metrics": {"duration_s": 20.0, "pauses": [{"start_s": 1.0, "end_s": 104.25}],
                "straight_arm_share": {"left": 0.1, "right": 0.1}, "path_efficiency": 0.25},
    "route": {"path_efficiency": 0.01, "off_balance_share": 0.4,
              "off_balance": [{"start_s": 2.0, "end_s": 3.5, "side": "right", "max_offset": 0.2}],
              "moves": [{"limb": "right_hand", "hold": 1, "from_hold": 0, "start_s": 4.0,
                         "end_s": 5.0, "reach": 0.99}]},
    "compared_with": {"grade": "V4", "climbs": 3, "path_efficiency": 0.5, "straight_arm_share": 0.5},
}
GOOD_CLIMB = {
    "metrics": {"duration_s": 20.0, "pauses": [{"start_s": 1.0, "end_s": 2.0}],
                "straight_arm_share": {"left": 0.7, "right": 0.8}, "path_efficiency": 0.9},
    "route": {"path_efficiency": 0.9, "off_balance_share": 0.05, "off_balance": [],
              "moves": [{"limb": "left_foot", "hold": 2, "from_hold": 0, "start_s": 3.0,
                         "end_s": 3.5, "reach": 0.3},
                        {"limb": "right_hand", "hold": 3, "from_hold": 1, "start_s": 4.0,
                         "end_s": 4.6, "reach": 0.4}]},
    "compared_with": {"grade": "V4", "climbs": 3, "path_efficiency": 0.5, "straight_arm_share": 0.5},
}


def test_every_rule_has_a_short_title_and_hint():
    tips = give_feedback(BAD_CLIMB) + give_feedback(GOOD_CLIMB)

    assert {tip["rule"] for tip in tips} == {rule.__name__ for rule in climbing.feedback.RULES}
    for tip in tips:
        assert 0 < len(tip["title"]) <= 20, tip["title"]
        assert 0 < len(tip["hint"]) <= 40, tip["hint"]


def test_a_climb_gets_only_fixes_or_only_praise_for_the_same_thing():
    assert {tip["kind"] for tip in give_feedback(BAD_CLIMB)} == {"fix"}
    assert {tip["kind"] for tip in give_feedback(GOOD_CLIMB)} == {"good"}


def test_short_text_names_the_numbers_and_side():
    assert long_pause(pauses((1.0, 5.2)))[0].title == "Paused 4.2 s"
    assert big_reach(moves(("right_hand", 4.0, 0.75)))[0].title == "Big reach (75%)"
    assert barn_door(off_balance((1.0, 2.0, "right", 0.1)))[0].hint == "Flag your left leg to stay square"


# Good tips

def test_straight_arms_needs_every_seen_arm_straight_enough():
    assert straight_arms({"metrics": {"straight_arm_share": {"left": 0.7, "right": 0.6}}})[0].kind == "good"
    assert straight_arms({"metrics": {"straight_arm_share": {"left": 0.7, "right": 0.5}}}) == []
    # An arm never seen doesn't count against the climber...
    assert straight_arms({"metrics": {"straight_arm_share": {"left": 0.7, "right": None}}})
    # ...but with no arm seen at all there's nothing to praise.
    assert straight_arms({"metrics": {"straight_arm_share": {"left": None, "right": None}}}) == []


def test_smooth_climbing():
    def climb(duration, *spans):
        return {"metrics": {"duration_s": duration, **pauses(*spans)["metrics"]}}

    assert smooth_climbing(climb(20.0, (1.0, 2.5)))[0].title == "Smooth climbing"
    assert smooth_climbing(climb(20.0, (1.0, 4.0))) == []  # a 3 s stop is a long pause
    assert smooth_climbing(climb(6.0)) == []                # too short to call smooth


def test_efficient_line_prefers_the_route():
    assert efficient_line({"metrics": {"path_efficiency": 0.9}})[0].evidence["path_efficiency"] == 0.9
    assert efficient_line({"metrics": {"path_efficiency": 0.9}, "route": {"path_efficiency": 0.6}}) == []
    assert efficient_line({"metrics": {"path_efficiency": None}}) == []


def test_balanced_needs_holds_and_no_barn_door():
    assert balanced({"route": {"off_balance_share": 0.05, "off_balance": []}})[0].hint == "Hips stayed over your holds"
    assert balanced({"route": {"off_balance_share": 0.05,
                               "off_balance": [{"start_s": 1, "end_s": 2, "side": "left", "max_offset": 0.1}]}}) == []
    assert balanced({"route": {"off_balance_share": 0.3, "off_balance": []}}) == []
    assert balanced({"metrics": {}}) == []  # no labelled holds


def test_feet_first_after_a_step_up():
    climb = moves(("left_foot", 2.0, 0.2), ("right_hand", 3.5, 0.4))  # foot lands at 3.0

    tips = feet_first(climb)

    assert [(tip.time_s, tip.kind) for tip in tips] == [(3.5, "good")]


def test_feet_first_needs_a_recent_step_and_an_easy_reach():
    assert feet_first(moves(("left_foot", 0.0, 0.2), ("right_hand", 5.0, 0.4))) == []  # step too long ago
    assert feet_first(moves(("left_foot", 2.0, 0.2), ("right_hand", 3.5, 0.6))) == []  # still a stretch
    assert feet_first(moves(("right_hand", 3.5, 0.4))) == []                           # no step at all


def test_feet_first_praises_only_a_few_moments():
    steps = [("left_foot", t, 0.2) for t in range(0, 20, 2)]
    reaches = [("right_hand", t + 1.5, 0.3) for t in range(0, 20, 2)]

    assert len(feet_first(moves(*steps, *reaches))) == 3


# Compared with the climber's usual at the grade

def against_usual(climbs=3, line=0.5, arms=0.5, **metrics):
    """A summary with these metrics, compared with earlier climbs averaging line and arms."""
    return {"metrics": metrics,
            "compared_with": {"grade": "V4", "climbs": climbs, "path_efficiency": line,
                              "straight_arm_share": arms}}


def test_a_clearly_less_direct_line_than_usual_is_a_fix():
    [tip] = line_vs_usual(against_usual(path_efficiency=0.3))

    assert tip.kind == "fix"
    assert "usual V4" in tip.message
    assert "40% less direct" in tip.message  # 0.3 against 0.5
    assert "over 3 climbs" in tip.message
    assert tip.title == "Less direct line"
    assert tip.evidence["usual"] == 0.5


def test_a_clearly_more_direct_line_than_usual_is_praised():
    [tip] = line_vs_usual(against_usual(path_efficiency=0.7))

    assert tip.kind == "good"
    assert "40% more direct" in tip.message


def test_less_than_20_percent_either_way_says_nothing():
    assert line_vs_usual(against_usual(path_efficiency=0.41)) == []  # 18% less
    assert line_vs_usual(against_usual(path_efficiency=0.59)) == []  # 18% more
    assert line_vs_usual(against_usual(path_efficiency=0.4))         # exactly 20%: said


def test_fewer_than_3_earlier_climbs_say_nothing():
    assert line_vs_usual(against_usual(climbs=2, path_efficiency=0.1)) == []
    assert arms_vs_usual(against_usual(climbs=2, straight_arm_share={"left": 0.1, "right": 0.1})) == []


def test_nothing_to_compare_says_nothing():
    assert line_vs_usual({"metrics": {"path_efficiency": 0.1}}) == []        # no grade given
    assert line_vs_usual(against_usual(line=None, path_efficiency=0.1)) == []  # never measured before
    assert line_vs_usual(against_usual(line=0, path_efficiency=0.1)) == []     # can't divide by 0
    assert line_vs_usual(against_usual(path_efficiency=None)) == []            # not measured now


def test_straight_arms_compares_the_average_of_the_seen_arms():
    [tip] = arms_vs_usual(against_usual(straight_arm_share={"left": 0.3, "right": 0.5}))
    assert tip.kind == "fix"  # 40% on average, 20% below the usual 50%
    assert "40% against 50%" in tip.message

    [tip] = arms_vs_usual(against_usual(straight_arm_share={"left": None, "right": 0.7}))
    assert tip.kind == "good"  # an unseen arm doesn't count
    assert tip.title == "Straighter arms"

    assert arms_vs_usual(against_usual(straight_arm_share={"left": None, "right": None})) == []
