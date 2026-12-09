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
    # The short version for the phone's tip card, read in a second while the climb
    # replays: a title of at most 20 characters and a hint of at most 40.
    title: str = ""
    hint: str = ""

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
