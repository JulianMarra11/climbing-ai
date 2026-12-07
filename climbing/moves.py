"""Turn each limb's hold contacts into one ordered list of moves."""
import math


def hold_centre(hold, width, height):
    """Centre of a hold's box, in pixels."""
    return ((hold.left + hold.right) / 2 * width, (hold.top + hold.bottom) / 2 * height)


def move_sequence(contacts, holds, width, height, climber_height):
    """Every contact from limb_contacts as one list of moves, in the order they started.

    Each move is {"limb", "hold", "start", "end", "from_hold", "reach"}. from_hold
    is the hold that limb was on before (None for its first contact). reach is the
    distance between the two holds' centres as a fraction of climber_height (pixels),
    so it doesn't depend on how far away the camera was: 0.5 means half your height.
    It's None when there is no previous hold or the height is unknown.
    """
    moves = []
    for limb, limb_contacts in contacts.items():
        previous = None
        for hold, start, end in limb_contacts:
            reach = None
            if previous is not None and climber_height > 0:  # NaN > 0 is False
                distance = math.dist(hold_centre(holds[previous], width, height),
                                     hold_centre(holds[hold], width, height))
                reach = distance / climber_height
            moves.append({"limb": limb, "hold": hold, "start": start, "end": end,
                          "from_hold": previous, "reach": reach})
            previous = hold
    # Ties (two limbs landing on the same frame) keep LIMBS order: hands before feet.
    moves.sort(key=lambda move: move["start"])
    return moves


def hand_route_length(moves, holds, width, height):
    """Pixels from hold to hold along the holds the hands used, in the order they
    were grabbed: roughly the shortest path the body had to follow, so a
    zigzag route isn't mistaken for wasted movement. moves is from move_sequence
    (sorted by start); a hold grabbed twice in a row (re-gripping, or matching
    with the other hand) adds nothing."""
    visited = []
    for move in moves:
        if move["limb"].endswith("_hand") and (not visited or visited[-1] != move["hold"]):
            visited.append(move["hold"])
    return sum(math.dist(hold_centre(holds[a], width, height), hold_centre(holds[b], width, height))
               for a, b in zip(visited, visited[1:]))
