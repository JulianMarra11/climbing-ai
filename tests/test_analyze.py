from pathlib import Path

from fastapi.testclient import TestClient

import backend.main
from backend.main import app
from climbing.pose import VideoError

client = TestClient(app)

FAKE_POSES = [
    {"index": 0, "t_ms": 0, "landmarks": None},
    {"index": 1, "t_ms": 33, "landmarks": [
        {"x": 0.5, "y": 0.5, "z": 0.0, "visibility": 1.0, "presence": 1.0}]},
]
FAKE_CLIP = {"fps": 30.0, "width": 1080, "height": 1920, "poses": FAKE_POSES}


def test_analyze_returns_poses(monkeypatch):
    seen = {}

    def fake_extract_poses(path):
        # Record what the endpoint handed us while the temp file still exists.
        seen["suffix"] = path.suffix
        seen["bytes"] = path.read_bytes()
        seen["path"] = path
        return FAKE_CLIP

    # Swap the real (slow, MediaPipe-based) extractor for the fake one,
    # only for this test. pytest puts the original back afterwards.
    monkeypatch.setattr(backend.main, "extract_poses", fake_extract_poses)

    response = client.post("/analyze", params={"include_poses": True},
                           files={"video": ("climb.mp4", b"fake video", "video/mp4")})

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "climb.mp4"
    assert body["frames"] == 2
    assert body["frames_with_pose"] == 1
    assert body["poses"] == FAKE_POSES
    assert seen["bytes"] == b"fake video"  # the upload reached the extractor intact
    assert seen["suffix"] == ".mp4"        # extension kept so OpenCV knows the format
    assert not Path(seen["path"]).exists()  # temp file cleaned up


def test_analyze_leaves_out_poses_by_default(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path: FAKE_CLIP)

    response = client.post("/analyze", files={"video": ("climb.mp4", b"fake video", "video/mp4")})

    # Just the summary: small enough for the /docs page to show.
    assert "poses" not in response.json()


def test_analyze_returns_metrics_for_the_clip(monkeypatch):
    seen = {}

    def fake_summarize(clip):
        seen["clip"] = clip
        return {"path_efficiency": 0.5}

    monkeypatch.setattr(backend.main, "extract_poses", lambda path: FAKE_CLIP)
    monkeypatch.setattr(backend.main, "summarize", fake_summarize)

    response = client.post("/analyze", files={"video": ("climb.mp4", b"fake video", "video/mp4")})

    assert seen["clip"] is FAKE_CLIP  # the whole clip, so fps and frame size come along
    assert response.json()["metrics"] == {"path_efficiency": 0.5}


def test_analyze_deletes_temp_file_when_extraction_fails(monkeypatch):
    seen = {}

    def broken_extract_poses(path):
        seen["path"] = path
        raise ValueError("Could not read this clip.")

    monkeypatch.setattr(backend.main, "extract_poses", broken_extract_poses)
    failing_client = TestClient(app, raise_server_exceptions=False)

    failing_client.post("/analyze", files={"video": ("climb.mp4", b"fake video", "video/mp4")})

    assert not Path(seen["path"]).exists()


def test_analyze_requires_a_video():
    response = client.post("/analyze")

    assert response.status_code == 422


def fail_if_called(path):
    raise AssertionError("the extractor should not run for a rejected upload")


def test_analyze_rejects_non_video_files(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)

    response = client.post("/analyze", files={"video": ("notes.txt", b"hello", "text/plain")})

    assert response.status_code == 415
    assert response.json() == {"detail": "Upload a video file (.mp4, .mov or .m4v)."}


def test_analyze_accepts_uppercase_extension(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", lambda path: FAKE_CLIP)

    response = client.post("/analyze", files={"video": ("IMG_0042.MOV", b"fake video", "video/quicktime")})

    assert response.status_code == 200


def test_analyze_rejects_videos_over_the_size_limit(monkeypatch):
    monkeypatch.setattr(backend.main, "extract_poses", fail_if_called)
    monkeypatch.setattr(backend.main, "MAX_UPLOAD_BYTES", 5)  # tiny limit so the test stays fast
    monkeypatch.setattr(backend.main, "CHUNK_BYTES", 2)

    response = client.post("/analyze", files={"video": ("climb.mp4", b"more than five bytes", "video/mp4")})

    assert response.status_code == 413


def test_analyze_reports_unreadable_videos(monkeypatch):
    def unreadable(path):
        raise VideoError("Could not read this clip. Try exporting it as an MP4.")

    monkeypatch.setattr(backend.main, "extract_poses", unreadable)

    response = client.post("/analyze", files={"video": ("climb.mp4", b"not really a video", "video/mp4")})

    assert response.status_code == 422
    assert response.json() == {"detail": "Could not read this clip. Try exporting it as an MP4."}
