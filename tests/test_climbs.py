from datetime import datetime, timezone

import pytest

from backend.climbs import compare_grades, list_climbs, parse_grade, save_climb

RESULT = {
    "filename": "climb.mov",
    "frames": 30,
    "frames_with_pose": 28,
    "metrics": {"path_efficiency": 0.6},
    "feedback": [{"rule": "long_pause", "message": "Shake out sooner."}],
}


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


def test_a_new_file_has_no_climbs(tmp_path):
    assert list_climbs(tmp_path / "climbs.db") == []


def test_a_saved_climb_comes_back(tmp_path):
    db = tmp_path / "climbs.db"

    climb_id = save_climb(db, RESULT, grade="V4", filename="climb.mov", analyzed_at=at(10))

    assert list_climbs(db) == [{
        "id": climb_id,
        "analyzed_at": "2026-12-10T18:00:00+00:00",
        "grade": "V4",
        "filename": "climb.mov",
        "result": RESULT,
    }]


def test_climbs_are_listed_newest_first(tmp_path):
    db = tmp_path / "climbs.db"
    save_climb(db, RESULT, grade="V3", analyzed_at=at(9))
    save_climb(db, RESULT, grade="V5", analyzed_at=at(11))
    save_climb(db, RESULT, grade="V4", analyzed_at=at(10))

    assert [climb["grade"] for climb in list_climbs(db)] == ["V5", "V4", "V3"]


def test_the_grade_can_be_left_out(tmp_path):
    db = tmp_path / "climbs.db"
    save_climb(db, RESULT)

    [climb] = list_climbs(db)
    assert climb["grade"] is None
    assert climb["analyzed_at"].endswith("+00:00")  # saved now, in UTC


def test_landmarks_are_not_saved(tmp_path):
    db = tmp_path / "climbs.db"
    save_climb(db, {**RESULT, "poses": [{"index": 0, "t_ms": 0, "landmarks": None}]})

    [climb] = list_climbs(db)
    assert "poses" not in climb["result"]
    assert climb["result"] == RESULT


def test_climbs_survive_reopening_the_file(tmp_path):
    db = tmp_path / "climbs.db"
    save_climb(db, RESULT, grade="V2")

    # Each call opens the file afresh, as a restarted server would.
    assert len(list_climbs(db)) == 1
    save_climb(db, RESULT, grade="V3")
    assert len(list_climbs(db)) == 2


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
