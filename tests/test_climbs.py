from datetime import datetime, timezone

import pytest

from backend.climbs import list_climbs, parse_grade, save_climb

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
