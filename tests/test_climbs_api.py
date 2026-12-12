"""Saving climbs from /analyze and listing them with GET /climbs."""
from fastapi.testclient import TestClient

import backend.main
from backend.main import app

client = TestClient(app)

FAKE_CLIP = {"fps": 30.0, "width": 1080, "height": 1920, "poses": [
    {"index": 0, "t_ms": 0, "landmarks": None},
]}
VIDEO = ("climb.mp4", b"fake video", "video/mp4")


def analyze(monkeypatch, data=None, params=None):
    """Upload with a fake pose extractor and return the finished job."""
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)
    response = client.post("/analyze", files={"video": VIDEO}, data=data, params=params)
    assert response.status_code == 202
    return client.get(f"/jobs/{response.json()['job_id']}").json()


def test_no_climbs_at_first():
    response = client.get("/climbs")

    assert response.status_code == 200
    assert response.json() == []


def test_a_finished_analysis_is_saved_with_its_grade(monkeypatch):
    job = analyze(monkeypatch, data={"grade": "v4"})

    [climb] = client.get("/climbs").json()
    assert job["result"]["climb_id"] == climb["id"]
    assert climb["grade"] == "V4"  # in standard form
    assert climb["filename"] == "climb.mp4"
    assert climb["result"]["frames"] == 1
    assert "feedback" in climb["result"]


def test_the_grade_is_optional(monkeypatch):
    analyze(monkeypatch)

    [climb] = client.get("/climbs").json()
    assert climb["grade"] is None


def test_landmarks_asked_for_are_returned_but_not_saved(monkeypatch):
    job = analyze(monkeypatch, params={"include_poses": True})

    assert "poses" in job["result"]
    [climb] = client.get("/climbs").json()
    assert "poses" not in climb["result"]


def test_a_bad_grade_is_refused_before_any_work(monkeypatch):
    def must_not_run(path, **options):
        raise AssertionError("the video shouldn't be analyzed")

    monkeypatch.setattr(backend.main, "extract_poses", must_not_run)
    response = client.post("/analyze", files={"video": VIDEO}, data={"grade": "6a+"})

    assert response.status_code == 422
    assert "V0 to V17" in response.json()["detail"]
    assert client.get("/climbs").json() == []


def test_a_failed_analysis_is_not_saved(monkeypatch):
    def broken(path, **options):
        raise backend.main.VideoError("This video couldn't be read.")

    monkeypatch.setattr(backend.main, "extract_poses", broken)
    response = client.post("/analyze", files={"video": VIDEO})

    assert client.get(f"/jobs/{response.json()['job_id']}").json()["status"] == "failed"
    assert client.get("/climbs").json() == []


def test_tips_still_arrive_when_saving_fails(monkeypatch, tmp_path):
    # A file where the data folder should be, so the folder can't be made.
    (tmp_path / "blocked").write_text("")
    monkeypatch.setattr(backend.main, "CLIMBS_DB", tmp_path / "blocked" / "climbs.db")

    job = analyze(monkeypatch)

    assert job["status"] == "done"
    assert "feedback" in job["result"]
    assert job["result"]["climb_id"] is None


def test_grades_compares_saved_climbs(monkeypatch):
    analyze(monkeypatch, data={"grade": "V3"})
    analyze(monkeypatch, data={"grade": "V3"})
    analyze(monkeypatch)  # no grade: not compared

    response = client.get("/grades")

    assert response.status_code == 200
    [row] = response.json()
    assert row["grade"] == "V3"
    assert row["climbs"] == 2
    assert set(row) == {"grade", "climbs", "duration_s", "average_speed", "path_efficiency",
                        "time_paused_s", "straight_arm_share"}
