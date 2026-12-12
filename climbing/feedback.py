"""Turn a climb's numbers into coaching tips.

Each rule is a function that takes the /analyze summary ({"metrics": ..., and
"route": ... when holds were labelled}) and returns a list of Tip, empty when it
has nothing to say. Rules only read that JSON-ready summary, so they can be
tested with a small hand-written dict and never need a video or numpy.

Add a rule by decorating it with @rule; give_feedback runs every registered rule.
Most rules spot something to fix; the ones at the end spot something done well
(kind "good"), so a climber also hears what to keep doing.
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
    # A short version for small screens, read in a second while the climb
    # replays: a title of at most 20 characters and a hint of at most 40.
    title: str = ""
    hint: str = ""
    kind: str = "fix"  # "fix" for something to work on, "good" for something done well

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


# Rules. Each threshold is a starting guess, to tune on real climbs.

LONG_PAUSE_S = 3.0  # seconds; shorter stops are just setting up the next move


@rule
def long_pause(summary):
    """A stop long enough that the climber is resting or stuck, not just moving."""
    tips = []
    for pause in summary.get("metrics", {}).get("pauses", []):
        seconds = round(pause["end_s"] - pause["start_s"], 2)
        if seconds >= LONG_PAUSE_S:
            tips.append(Tip(
                "long_pause",
                f"You stopped for {seconds:g} s. If you were resting, hang on straight arms "
                "from a good hold and shake out; if you were working out the next move, "
                "try reading the sequence from the ground before you start.",
                pause["start_s"],
                {"pause_s": seconds, "threshold_s": LONG_PAUSE_S},
                title=f"Paused {seconds:g} s",
                hint="Shake out on straight arms"))
    return tips


MIN_STRAIGHT_ARM_SHARE = 0.3  # of the climb; less means mostly hanging on bent arms


@rule
def bent_arms(summary):
    """Arms bent for most of the climb: holding on with the biceps instead of the skeleton.
    One whole-climb tip naming whichever arms are below the threshold."""
    shares = summary.get("metrics", {}).get("straight_arm_share", {})
    # None means the elbow was never seen, so there's nothing to judge.
    low = [side for side in ("left", "right")
           if shares.get(side) is not None and shares[side] < MIN_STRAIGHT_ARM_SHARE]
    if not low:
        return []
    arms = "both arms" if len(low) == 2 else f"your {low[0]} arm"
    return [Tip(
        "bent_arms",
        f"You climbed with {arms} bent most of the time. Between moves, hang from straight "
        "arms and push with your legs: bent arms tire your biceps much faster.",
        None,
        {"straight_arm_share": {side: shares[side] for side in low},
         "threshold": MIN_STRAIGHT_ARM_SHARE},
        title="Bent arms",
        hint="Hang straight, push with your legs")]


MIN_PATH_EFFICIENCY = 0.5  # straight-line distance / distance travelled by the centre of mass


@rule
def wasted_movement(summary):
    """The centre of mass travelled much further than the route needed.

    With labelled holds it compares with the hold-to-hold path the hands took
    (route.path_efficiency), so a zigzag route isn't held against the climber;
    otherwise with the straight line from start to finish (metrics.path_efficiency)."""
    efficiency = summary.get("route", {}).get("path_efficiency")
    compared_to, distance = "holds", "path between your holds"
    if efficiency is None:
        efficiency = summary.get("metrics", {}).get("path_efficiency")
        compared_to, distance = "straight_line", "straight-line distance of the climb"
    # 0 means the clip ended where it started (say, climbed up and down-climbed):
    # there's no straight line to compare with, and 1 / 0 would crash.
    if efficiency is None or efficiency <= 0 or efficiency >= MIN_PATH_EFFICIENCY:
        return []
    return [Tip(
        "wasted_movement",
        f"Your hips travelled about {1 / efficiency:.1f} times the {distance}. Plan each "
        "move before you make it and move your body once, instead of shuffling and "
        "readjusting on the wall.",
        None,
        {"path_efficiency": efficiency, "compared_to": compared_to,
         "threshold": MIN_PATH_EFFICIENCY},
        title="Extra movement",
        hint="Plan the move, then move once")]


@rule
def barn_door(summary):
    """The centre of mass hung to one side of every hold in use (route.off_balance),
    so the body swings open like a door. One tip per stretch; needs labelled holds."""
    tips = []
    for stretch in summary.get("route", {}).get("off_balance", []):
        side, other = stretch["side"], "left" if stretch["side"] == "right" else "right"
        seconds = round(stretch["end_s"] - stretch["start_s"], 2)
        tips.append(Tip(
            "barn_door",
            f"Your hips hung {side} of your holds for {seconds:g} s, so your body wants to "
            f"swing open like a door. Get your hips back over your holds: flag your free "
            f"leg out to the {other}, or drop the knee of the leg you're standing on.",
            stretch["start_s"],
            {"side": side, "duration_s": seconds, "max_offset": stretch["max_offset"]},
            title="Barn door",
            hint=f"Flag your {other} leg to stay square"))
    return tips


BIG_REACH = 0.6  # of climber height, hold to hold for one hand


@rule
def big_reach(summary):
    """A hand move between holds far apart for the climber's size: usually a sign
    the feet stayed low. One tip per move, at the moment the hand arrived."""
    tips = []
    for move in summary.get("route", {}).get("moves", []):
        if not move["limb"].endswith("_hand"):
            continue  # big foot moves are a different story (high steps), not this rule
        reach = move["reach"]
        if reach is None:
            continue
        # Judge the whole percent the message shows, so 0.601 (shown as "60%")
        # doesn't fire on a 60% threshold and look like a mistake.
        percent = round(reach * 100)
        if percent <= round(BIG_REACH * 100):
            continue
        hand = move["limb"].replace("_", " ")
        tips.append(Tip(
            "big_reach",
            f"Your {hand} reached {percent}% of your height to get to this hold. "
            "Step your feet up first so the hold comes to you, instead of stretching for it.",
            move["start_s"],
            {"limb": move["limb"], "from_hold": move["from_hold"], "hold": move["hold"],
             "reach": reach, "threshold": BIG_REACH},
            title=f"Big reach ({percent}%)",
            hint="Step your feet up first"))
    return tips


# Good tips: something done well. Each is the mirror of a fix rule above, with a
# stricter threshold so a climb never gets both the tip and its opposite.

GOOD_STRAIGHT_ARM_SHARE = 0.6  # of the climb, for every arm that was seen


@rule
def straight_arms(summary):
    """Both arms straight most of the climb: hanging on the skeleton, not the biceps."""
    shares = summary.get("metrics", {}).get("straight_arm_share", {})
    seen = [shares[side] for side in ("left", "right") if shares.get(side) is not None]
    if not seen or min(seen) < GOOD_STRAIGHT_ARM_SHARE:
        return []
    return [Tip(
        "straight_arms",
        "You kept your arms straight most of the climb, hanging on your skeleton instead of "
        "your biceps. That's what saves your grip for the top.",
        None,
        {"straight_arm_share": shares, "threshold": GOOD_STRAIGHT_ARM_SHARE},
        title="Straight arms",
        hint="Hanging on your skeleton saves grip",
        kind="good")]


SMOOTH_MIN_DURATION_S = 10.0  # shorter clips are too short to call smooth


@rule
def smooth_climbing(summary):
    """A climb of some length with no long stop (the opposite of long_pause)."""
    metrics = summary.get("metrics", {})
    duration = metrics.get("duration_s")
    if duration is None or duration < SMOOTH_MIN_DURATION_S:
        return []
    longest = max((pause["end_s"] - pause["start_s"] for pause in metrics.get("pauses", [])),
                  default=0)
    if longest >= LONG_PAUSE_S:
        return []
    return [Tip(
        "smooth_climbing",
        f"You never stopped for {LONG_PAUSE_S:g} s or more: you kept moving from hold to "
        "hold, which saves energy on longer routes.",
        None,
        {"longest_pause_s": round(longest, 2), "threshold_s": LONG_PAUSE_S},
        title="Smooth climbing",
        hint="You kept moving, no long stops",
        kind="good")]


GOOD_PATH_EFFICIENCY = 0.8


@rule
def efficient_line(summary):
    """The hips took a direct path (the opposite of wasted_movement)."""
    efficiency = summary.get("route", {}).get("path_efficiency")
    if efficiency is None:
        efficiency = summary.get("metrics", {}).get("path_efficiency")
    if efficiency is None or efficiency < GOOD_PATH_EFFICIENCY:
        return []
    return [Tip(
        "efficient_line",
        "Your hips took a direct line up the route, with little shuffling or readjusting.",
        None,
        {"path_efficiency": efficiency, "threshold": GOOD_PATH_EFFICIENCY},
        title="Efficient line",
        hint="Your hips took a direct path",
        kind="good")]


GOOD_OFF_BALANCE_SHARE = 0.1  # of the climb; needs labelled holds


@rule
def balanced(summary):
    """Hips over the holds nearly all climb, with no barn door (needs labelled holds)."""
    route = summary.get("route", {})
    share = route.get("off_balance_share")
    if share is None or share > GOOD_OFF_BALANCE_SHARE or route.get("off_balance"):
        return []
    return [Tip(
        "balanced",
        "Your hips stayed over the holds you were using almost the whole climb, so you "
        "never had to fight to stay on the wall.",
        None,
        {"off_balance_share": share, "threshold": GOOD_OFF_BALANCE_SHARE},
        title="Balanced",
        hint="Hips stayed over your holds",
        kind="good")]


FEET_FIRST_REACH = 0.45  # of climber height: an easy reach
FEET_FIRST_GAP_S = 1.5   # the foot move ended at most this long before the hand set off
FEET_FIRST_MAX_TIPS = 3  # praise a few moments, not every move


@rule
def feet_first(summary):
    """A hand move that came easily because a foot stepped up just before it: the
    habit big_reach asks for. One tip per moment, at most a few per climb."""
    moves = summary.get("route", {}).get("moves", [])
    foot_ends = [move["end_s"] for move in moves if move["limb"].endswith("_foot")]
    tips = []
    for move in moves:
        if not move["limb"].endswith("_hand") or move["reach"] is None:
            continue
        if move["reach"] > FEET_FIRST_REACH:
            continue
        if not any(0 <= move["start_s"] - end <= FEET_FIRST_GAP_S for end in foot_ends):
            continue
        tips.append(Tip(
            "feet_first",
            "You stepped your feet up before this move, so the hold was an easy reach "
            "instead of a stretch.",
            move["start_s"],
            {"limb": move["limb"], "hold": move["hold"], "reach": move["reach"],
             "threshold": FEET_FIRST_REACH},
            title="Feet first",
            hint="You stepped up, then reached",
            kind="good"))
        if len(tips) == FEET_FIRST_MAX_TIPS:
            break
    return tips


# Compared with the climber's own earlier climbs at the same grade. The server adds
# "compared_with" to the summary ({"grade", "climbs", and each number's average at
# that grade}) when the climb was given a grade; without it these rules say nothing.

GRADE_MIN_CLIMBS = 3       # earlier climbs at the grade before "usual" means anything
GRADE_DIFFERENCE = 0.2     # at least 20% worse or better than usual to mention it


def _against_usual(summary, name, this):
    """(usual average, earlier climbs, grade, change) when this climb's number is at
    least GRADE_DIFFERENCE away from the usual at its grade, else None. change is
    this / usual - 1: negative is worse, positive better (higher is better for both
    numbers compared)."""
    usual = summary.get("compared_with") or {}
    average = usual.get(name)
    if this is None or average is None or average <= 0 or usual.get("climbs", 0) < GRADE_MIN_CLIMBS:
        return None
    # Rounded so exactly 20% counts: 0.4 / 0.5 - 1 is -0.19999999999999996 in floats.
    change = round(this / average - 1, 3)
    if abs(change) < GRADE_DIFFERENCE:
        return None
    return average, usual["climbs"], usual["grade"], change


@rule
def line_vs_usual(summary):
    """The hips' line (metrics.path_efficiency) clearly more or less direct than on the
    climber's usual climbs at this grade."""
    this = summary.get("metrics", {}).get("path_efficiency")
    found = _against_usual(summary, "path_efficiency", this)
    if found is None:
        return []
    usual, climbs, grade, change = found
    evidence = {"path_efficiency": this, "usual": usual, "grade": grade, "climbs": climbs,
                "threshold": GRADE_DIFFERENCE}
    if change < 0:
        return [Tip(
            "line_vs_usual",
            f"Your hips took a less direct line than on your usual {grade}: {-change:.0%} less "
            f"direct than your average over {climbs} climbs. Read the sequence before you "
            "start, so each move goes straight to the next hold.",
            None, evidence,
            title="Less direct line",
            hint=f"Than your usual {grade}; plan each move")]
    return [Tip(
        "line_vs_usual",
        f"Your hips took a more direct line than on your usual {grade}: {change:.0%} more "
        f"direct than your average over {climbs} climbs. Whatever you did differently, "
        "do it again.",
        None, evidence,
        title="More direct line",
        hint=f"Than your usual {grade}: keep it up",
        kind="good")]


@rule
def arms_vs_usual(summary):
    """Clearly more or less of the climb on straight arms than on the climber's usual
    climbs at this grade. Both seen arms averaged, as the grade comparison does."""
    shares = summary.get("metrics", {}).get("straight_arm_share", {})
    seen = [shares[side] for side in ("left", "right") if shares.get(side) is not None]
    this = sum(seen) / len(seen) if seen else None
    found = _against_usual(summary, "straight_arm_share", this)
    if found is None:
        return []
    usual, climbs, grade, change = found
    evidence = {"straight_arm_share": round(this, 3), "usual": usual, "grade": grade,
                "climbs": climbs, "threshold": GRADE_DIFFERENCE}
    if change < 0:
        return [Tip(
            "arms_vs_usual",
            f"You spent less of the climb on straight arms than on your usual {grade} "
            f"({this:.0%} against {usual:.0%} over {climbs} climbs). Between moves, hang "
            "from straight arms and push with your legs.",
            None, evidence,
            title="More bent arms",
            hint=f"Than your usual {grade}; hang straight")]
    return [Tip(
        "arms_vs_usual",
        f"You spent more of the climb on straight arms than on your usual {grade} "
        f"({this:.0%} against {usual:.0%} over {climbs} climbs). That saves your grip "
        "for the top.",
        None, evidence,
        title="Straighter arms",
        hint=f"Than your usual {grade}: saves grip",
        kind="good")]
