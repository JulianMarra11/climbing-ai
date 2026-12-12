"""Saving climbs from /analyze and listing them with GET /climbs."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

import backend.main
from backend.main import app

client = TestClient(app)

FAKE_CLIP = {"fps": 30.0, "width": 1080, "height": 1920, "poses": [
    {"index": 0, "t_ms": 0, "landmarks": None},
]}
VIDEO = ("climb.mp4", b"fake video", "video/mp4")


@pytest.fixture(autouse=True)
def signed_in():
    """client is signed in to a fresh account in every test (the database is new each time)."""
    client.cookies.clear()
    assert client.post("/signup", json={"username": "julian", "password": "correct horse"}).status_code == 201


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


def test_tips_still_arrive_when_saving_fails(monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(backend.main, "save_climb", broken)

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


def test_a_graded_climb_is_compared_with_earlier_climbs_at_its_grade(monkeypatch):
    # Three earlier V4s with a direct line, then one that wanders.
    lines = iter([0.8, 0.8, 0.8, 0.4])
    monkeypatch.setattr(backend.main, "summarize_clip",
                        lambda clip, holds: {"metrics": {"path_efficiency": next(lines)}})
    for _ in range(3):
        analyze(monkeypatch, data={"grade": "V4"})

    job = analyze(monkeypatch, data={"grade": "V4"})

    usual = job["result"]["compared_with"]
    assert (usual["grade"], usual["climbs"], usual["path_efficiency"]) == ("V4", 3, 0.8)  # not counting itself
    assert "line_vs_usual" in [tip["rule"] for tip in job["result"]["feedback"]]


def test_climbs_at_other_grades_or_without_one_are_not_compared(monkeypatch):
    analyze(monkeypatch, data={"grade": "V2"})

    assert "compared_with" not in analyze(monkeypatch, data={"grade": "V5"})["result"]
    assert "compared_with" not in analyze(monkeypatch)["result"]


def test_signed_out_uploads_get_tips_but_are_not_saved(monkeypatch):
    client.cookies.clear()  # signed out

    job = analyze(monkeypatch, data={"grade": "V4"})

    assert job["status"] == "done"
    assert "feedback" in job["result"]
    assert job["result"]["climb_id"] is None
    assert "compared_with" not in job["result"]
    client.post("/signin", json={"username": "julian", "password": "correct horse"})
    assert client.get("/climbs").json() == []  # not even under the account that exists


def test_your_history_needs_you_to_be_signed_in():
    client.cookies.clear()

    for path in ["/climbs", "/grades"]:
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json()["detail"] == "Sign in to see your climbs."


def test_each_climber_sees_and_is_compared_with_only_their_own_climbs(monkeypatch):
    for _ in range(3):
        analyze(monkeypatch, data={"grade": "V4"})
    other = TestClient(app)
    other.post("/signup", json={"username": "someone", "password": "another one"})

    assert other.get("/climbs").json() == []
    assert other.get("/grades").json() == []
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)
    job_id = other.post("/analyze", files={"video": VIDEO}, data={"grade": "V4"}).json()["job_id"]
    assert "compared_with" not in other.get(f"/jobs/{job_id}").json()["result"]  # not julian's V4s
    assert len(client.get("/climbs").json()) == 3


def test_a_history_file_from_before_accounts_still_opens(tmp_path, monkeypatch):
    # The climbs table as the first version made it: no user_id column.
    path = tmp_path / "old.db"
    with create_engine(f"sqlite:///{path}").begin() as db:
        db.execute(text("CREATE TABLE climbs (id INTEGER PRIMARY KEY, analyzed_at TEXT NOT NULL, "
                        "grade TEXT, filename TEXT, result TEXT NOT NULL)"))
        db.execute(text("INSERT INTO climbs (analyzed_at, grade, result) "
                        "VALUES ('2026-12-01T00:00:00+00:00', 'V3', '{}')"))
    monkeypatch.setattr(backend.main, "DATABASE_URL", f"sqlite:///{path}")
    client.cookies.clear()
    client.post("/signup", json={"username": "julian", "password": "correct horse"})

    assert client.get("/climbs").json() == []  # the old climb has no owner, so it's hidden
    analyze(monkeypatch, data={"grade": "V5"})
    assert [climb["grade"] for climb in client.get("/climbs").json()] == ["V5"]
