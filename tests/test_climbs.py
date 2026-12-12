from datetime import datetime, timezone

import pytest

from backend.accounts import create_user
from backend.climbs import compare_grades, list_climbs, parse_grade, save_climb

RESULT = {
    "filename": "climb.mov",
    "frames": 30,
    "frames_with_pose": 28,
    "metrics": {"path_efficiency": 0.6},
    "feedback": [{"rule": "long_pause", "message": "Shake out sooner."}],
}


@pytest.fixture
def user(database_url):
    """An account to save climbs as."""
    return create_user(database_url, "julian", "correct horse")


def at(day):
    return datetime(2026, 12, day, 18, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("text, grade", [
    ("V5", "V5"),
    ("v5", "V5"),
    (" V0 ", "V0"),
    ("V17", "V17"),
    ("V05", "V5"),
    (None, None),   # no grade given
    ("", None),
    ("  ", None),
])
def test_grades_are_read_in_standard_form(text, grade):
    assert parse_grade(text) == grade


@pytest.mark.parametrize("text", ["V18", "5", "6a+", "V-1", "V5+", "VB"])
def test_anything_off_the_v_scale_is_refused(text):
    with pytest.raises(ValueError, match="V0 to V17"):
        parse_grade(text)


def test_a_new_file_has_no_climbs(database_url, user):
    assert list_climbs(database_url, user) == []


def test_a_saved_climb_comes_back(database_url, user):
    db = database_url

    climb_id = save_climb(db, RESULT, user, grade="V4", filename="climb.mov", analyzed_at=at(10))

    assert list_climbs(db, user) == [{
        "id": climb_id,
        "analyzed_at": "2026-12-10T18:00:00+00:00",
        "grade": "V4",
        "filename": "climb.mov",
        "result": RESULT,
    }]


def test_climbs_are_listed_newest_first(database_url, user):
    db = database_url
    save_climb(db, RESULT, user, grade="V3", analyzed_at=at(9))
    save_climb(db, RESULT, user, grade="V5", analyzed_at=at(11))
    save_climb(db, RESULT, user, grade="V4", analyzed_at=at(10))

    assert [climb["grade"] for climb in list_climbs(db, user)] == ["V5", "V4", "V3"]


def test_the_grade_can_be_left_out(database_url, user):
    db = database_url
    save_climb(db, RESULT, user)

    [climb] = list_climbs(db, user)
    assert climb["grade"] is None
    assert climb["analyzed_at"].endswith("+00:00")  # saved now, in UTC


def test_landmarks_are_not_saved(database_url, user):
    db = database_url
    save_climb(db, {**RESULT, "poses": [{"index": 0, "t_ms": 0, "landmarks": None}]}, user)

    [climb] = list_climbs(db, user)
    assert "poses" not in climb["result"]
    assert climb["result"] == RESULT


def test_climbs_survive_reopening_the_file(database_url, user):
    db = database_url
    save_climb(db, RESULT, user, grade="V2")

    # Each call opens the file afresh, as a restarted server would.
    assert len(list_climbs(db, user)) == 1
    save_climb(db, RESULT, user, grade="V3")
    assert len(list_climbs(db, user)) == 2


def test_each_account_sees_only_its_own_climbs(database_url, user):
    other = create_user(database_url, "someone", "another one")
    save_climb(database_url, RESULT, user, grade="V4")
    save_climb(database_url, RESULT, other, grade="V9")

    assert [climb["grade"] for climb in list_climbs(database_url, user)] == ["V4"]
    assert [climb["grade"] for climb in list_climbs(database_url, other)] == ["V9"]
    assert list_climbs(database_url, None) == []  # signed out: nothing


def test_climbs_from_before_accounts_are_hidden(database_url, user):
    save_climb(database_url, RESULT, None, grade="V2")  # no owner, like the old ones

    assert list_climbs(database_url, user) == []
    assert list_climbs(database_url, None) == []


def climb(grade, **metrics):
    """A saved climb as list_climbs returns it, with just the given metrics."""
    return {"id": 1, "analyzed_at": "2026-12-10T18:00:00+00:00", "grade": grade,
            "filename": None, "result": {"metrics": metrics, "feedback": []}}


def test_no_climbs_means_no_grades():
    assert compare_grades([]) == []


def test_numbers_are_averaged_per_grade_easiest_first():
    rows = compare_grades([
        climb("V10", duration_s=90, time_paused_s=30),
        climb("V4", duration_s=30, time_paused_s=4),
        climb("V4", duration_s=50, time_paused_s=8),
    ])

    assert [(row["grade"], row["climbs"]) for row in rows] == [("V4", 2), ("V10", 1)]  # V10 after V4, not before
    assert rows[0]["duration_s"] == 40
    assert rows[0]["time_paused_s"] == 6
    assert rows[1]["duration_s"] == 90


def test_climbs_without_a_grade_are_left_out():
    rows = compare_grades([climb(None, duration_s=10), climb("V2", duration_s=20)])

    assert [row["grade"] for row in rows] == ["V2"]
    assert rows[0]["duration_s"] == 20


def test_unknown_numbers_are_skipped_not_counted_as_zero():
    rows = compare_grades([climb("V3", path_efficiency=None), climb("V3", path_efficiency=0.5)])

    assert rows[0]["path_efficiency"] == 0.5
    assert rows[0]["average_speed"] is None  # never known for V3


def test_straight_arms_is_the_average_of_both_arms():
    rows = compare_grades([
        climb("V5", straight_arm_share={"left": 0.4, "right": 0.2}),
        climb("V5", straight_arm_share={"left": None, "right": 0.6}),  # one arm unseen
    ])

    assert rows[0]["straight_arm_share"] == 0.45  # (0.3 + 0.6) / 2


def test_averages_are_rounded():
    rows = compare_grades([climb("V1", average_speed=1), climb("V1", average_speed=1),
                           climb("V1", average_speed=2)])

    assert rows[0]["average_speed"] == 1.333
