import json
from pathlib import Path

from fastapi.testclient import TestClient

import backend.main
from backend.main import app
from climbing.holds import Hold
from climbing.pose import VideoError

client = TestClient(app)

FAKE_POSES = [
    {"index": 0, "t_ms": 0, "landmarks": None},
    {"index": 1, "t_ms": 33, "landmarks": [
        {"x": 0.5, "y": 0.5, "z": 0.0, "visibility": 1.0, "presence": 1.0}]},
]
FAKE_CLIP = {"fps": 30.0, "width": 1080, "height": 1920, "poses": FAKE_POSES}
VIDEO = ("climb.mp4", b"fake video", "video/mp4")


def run_job(files, params=None):
    """Upload, then fetch the job. TestClient runs background tasks before post()
    returns, so the job has already finished by the time we ask."""
    response = client.post("/analyze", params=params, files=files)
    assert response.status_code == 202  # Accepted: the work happens later
    return client.get(f"/jobs/{response.json()['job_id']}").json()


def test_analyze_returns_poses(monkeypatch):
    seen = {}

    def fake_extract_poses(path, target_fps=None, max_frames=None):
        # Record what the endpoint handed us while the temp file still exists.
        seen["target_fps"] = target_fps
        seen["max_frames"] = max_frames
        seen["suffix"] = path.suffix
        seen["bytes"] = path.read_bytes()
        seen["path"] = path
        return FAKE_CLIP

    # Swap the real (slow, MediaPipe-based) extractor for the fake one,
    # only for this test. pytest puts the original back afterwards.
    monkeypatch.setattr(backend.main, "extract_poses", fake_extract_poses)

    job = run_job({"video": VIDEO}, params={"include_poses": True})

    assert job["status"] == "done"
    body = job["result"]
    assert body["filename"] == "climb.mp4"
    assert body["frames"] == 2
    assert body["frames_with_pose"] == 1
    assert body["poses"] == FAKE_POSES
    assert seen["bytes"] == b"fake video"  # the upload reached the extractor intact
    assert seen["suffix"] == ".mp4"        # extension kept so OpenCV knows the format
    assert not Path(seen["path"]).exists()  # temp file cleaned up
    assert seen["target_fps"] == backend.main.ANALYSIS_FPS  # skips frames for speed
    assert seen["max_frames"] == backend.main.MAX_POSE_FRAMES  # stops very long videos


def test_analyze_leaves_out_poses_by_default(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)

    job = run_job({"video": VIDEO})

    # Just the summary: small enough for the /docs page to show.
    assert "poses" not in job["result"]


def test_analyze_returns_metrics_for_the_clip(monkeypatch):
    seen = {}

    def fake_summarize_clip(clip, holds):
        seen["clip"] = clip
        seen["holds"] = holds
        return {"metrics": {"path_efficiency": 0.5}}

    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)
    monkeypatch.setattr(backend.main, "summarize_clip", fake_summarize_clip)

    job = run_job({"video": VIDEO})

    assert seen["clip"] is FAKE_CLIP  # the whole clip, so fps and frame size come along
    assert seen["holds"] is None      # no labels uploaded
    assert job["result"]["metrics"] == {"path_efficiency": 0.5}


def test_analyze_bug_fails_the_job_and_deletes_temp_file(monkeypatch):
    seen = {}

    def broken_extract_poses(path, **options):
        seen["path"] = path
        raise RuntimeError("a bug, with details the uploader shouldn't see")

    monkeypatch.setattr(backend.main, "extract_poses", broken_extract_poses)

    job = run_job({"video": VIDEO})

    assert job["status"] == "failed"
    assert job["error"] == "Something went wrong while analyzing this clip."
    assert not Path(seen["path"]).exists()


def test_analyze_requires_a_video():
    response = client.post("/analyze")

    assert response.status_code == 422


def fail_if_called(path, **options):
    raise AssertionError("the extractor should not run for a rejected upload")


def test_analyze_rejects_non_video_files(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)

    response = client.post("/analyze", files={"video": ("notes.txt", b"hello", "text/plain")})

    assert response.status_code == 415
    assert response.json() == {"detail": "Upload a video file (.mp4, .mov or .m4v)."}


def test_analyze_accepts_uppercase_extension(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)

    response = client.post("/analyze", files={"video": ("IMG_0042.MOV", b"fake video", "video/quicktime")})

    assert response.status_code == 202


def test_analyze_rejects_videos_over_the_size_limit(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)
    monkeypatch.setattr(backend.main, "MAX_UPLOAD_BYTES", 5)  # tiny limit so the test stays fast
    monkeypatch.setattr(backend.main, "CHUNK_BYTES", 2)

    response = client.post("/analyze", files={"video": ("climb.mp4", b"more than five bytes", "video/mp4")})

    assert response.status_code == 413


def test_analyze_reports_unreadable_videos(monkeypatch):
    def unreadable(path, **options):
        raise VideoError("Could not read this clip. Try exporting it as an MP4.")

    monkeypatch.setattr(backend.main, "extract_poses", unreadable)

    job = run_job({"video": VIDEO})

    assert job["status"] == "failed"
    assert job["error"] == "Could not read this clip. Try exporting it as an MP4."


LABELS = json.dumps({"photo": "climb-first-frame.png", "image_size": [1080, 1920],
                     "holds": [{"type": "jug", "box_xyxy": [100, 200, 300, 400]}]})


def test_analyze_without_holds_has_no_route(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)

    job = run_job({"video": VIDEO})

    assert "route" not in job["result"]


def test_analyze_with_holds_returns_route(monkeypatch):
    seen = {}

    def fake_summarize_clip(clip, holds):
        seen["holds"] = holds
        return {"metrics": {}, "route": {"moves": []}}

    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)
    monkeypatch.setattr(backend.main, "summarize_clip", fake_summarize_clip)

    job = run_job({"video": VIDEO, "holds": ("climb.holds.json", LABELS, "application/json")})

    assert job["result"]["route"] == {"moves": []}
    # Pixels became fractions of the 1080 x 1920 frame.
    assert seen["holds"] == [Hold("jug", 100 / 1080, 200 / 1920, 300 / 1080, 400 / 1920)]


def test_analyze_rejects_holds_that_arent_json(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)

    response = client.post("/analyze", files={
        "video": ("climb.mp4", b"fake video", "video/mp4"),
        "holds": ("climb.holds.json", b"{not json", "application/json")})

    assert response.status_code == 422
    assert response.json() == {"detail": "The hold labels file isn't valid JSON."}


def test_analyze_rejects_holds_for_another_frame_size(monkeypatch):
    portrait = dict(FAKE_CLIP, width=1920, height=1080)
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: portrait)

    job = run_job({"video": VIDEO, "holds": ("climb.holds.json", LABELS, "application/json")})

    assert job["status"] == "failed"
    assert "1080x1920" in job["error"]


def test_analyze_rejects_huge_holds_file(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)
    monkeypatch.setattr(backend.main, "MAX_LABELS_BYTES", 5)

    response = client.post("/analyze", files={
        "video": ("climb.mp4", b"fake video", "video/mp4"),
        "holds": ("climb.holds.json", LABELS, "application/json")})

    assert response.status_code == 413


def test_analyze_returns_feedback_on_the_summary(monkeypatch):
    seen = {}

    def fake_give_feedback(summary):
        seen["summary"] = dict(summary)  # a copy, before feedback is added to it
        return [{"rule": "pause", "message": "Keep moving.", "time_s": 1.0, "evidence": {}}]

    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)
    monkeypatch.setattr(backend.main, "summarize_clip",
                        lambda clip, holds: {"metrics": {"path_efficiency": 0.5}})
    monkeypatch.setattr(backend.main, "give_feedback", fake_give_feedback)

    job = run_job({"video": VIDEO}, params={"include_poses": True})

    assert job["result"]["feedback"][0]["message"] == "Keep moving."
    assert seen["summary"]["metrics"] == {"path_efficiency": 0.5}
    assert "poses" not in seen["summary"]  # rules work from the summary, not every frame


# Jobs

def test_analyze_answers_before_the_work_is_done(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)

    response = client.post("/analyze", files={"video": VIDEO})

    assert response.status_code == 202
    assert response.json()["status"] == "running"
    assert len(response.json()["job_id"]) == 32  # a random uuid4 in hex: unguessable


def test_unknown_job():
    assert client.get("/jobs/not-a-job").status_code == 404


def test_rejected_upload_starts_no_job(monkeypatch):
    monkeypatch.setattr(backend.main, "JOBS", {})

    client.post("/analyze", files={"video": ("notes.txt", b"hello", "text/plain")})

    assert backend.main.JOBS == {}


def test_oldest_jobs_are_forgotten(monkeypatch):
    monkeypatch.setattr(backend.main, "JOBS", {})
    monkeypatch.setattr(backend.main, "MAX_JOBS", 2)
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)

    ids = [client.post("/analyze", files={"video": VIDEO}).json()["job_id"] for _ in range(3)]

    assert client.get(f"/jobs/{ids[0]}").status_code == 404
    assert client.get(f"/jobs/{ids[2]}").json()["status"] == "done"


def test_analyze_turns_uploads_away_while_the_server_is_full(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)
    busy = {"a": {"status": "running"}, "b": {"status": "running"}, "c": {"status": "done", "result": {}}}
    monkeypatch.setattr(backend.main, "JOBS", busy)

    response = client.post("/analyze", files={"video": VIDEO})

    assert response.status_code == 503  # Service Unavailable: try again later
    assert response.headers["retry-after"] == "120"
    assert "busy" in response.json()["detail"]
    assert len(busy) == 3  # no job was added


def test_a_finished_job_frees_its_place(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)
    monkeypatch.setattr(backend.main, "JOBS", {"a": {"status": "running"}})

    assert run_job({"video": VIDEO})["status"] == "done"
    assert run_job({"video": VIDEO})["status"] == "done"  # the first job's place is free again


def test_a_rejected_upload_gives_its_place_back(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)
    monkeypatch.setattr(backend.main, "MAX_UPLOAD_BYTES", 5)
    monkeypatch.setattr(backend.main, "CHUNK_BYTES", 2)
    jobs = {}
    monkeypatch.setattr(backend.main, "JOBS", jobs)

    response = client.post("/analyze", files={"video": ("climb.mp4", b"more than five bytes", "video/mp4")})

    assert response.status_code == 413
    assert jobs == {}  # not left behind as "running", which would block later uploads


def test_analyze_refuses_labels_with_too_many_holds(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path, **options: FAKE_CLIP)
    hold = {"type": "jug", "box_xyxy": [1, 1, 2, 2]}
    labels = {"image_size": [1080, 1920], "holds": [hold] * (backend.main.MAX_HOLDS + 1)}

    job = run_job({"video": VIDEO, "holds": ("route.holds.json", json.dumps(labels), "application/json")})

    assert job["status"] == "failed"
    assert "Too many holds" in job["error"]
