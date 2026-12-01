from pathlib import Path

from fastapi.testclient import TestClient

import backend.main
from backend.main import app

client = TestClient(app)

FAKE_POSES = [
    {"index": 0, "t_ms": 0, "landmarks": None},
    {"index": 1, "t_ms": 33, "landmarks": [
        {"x": 0.5, "y": 0.5, "z": 0.0, "visibility": 1.0, "presence": 1.0}]},
]


def test_analyze_returns_poses(monkeypatch):
    seen = {}

    def fake_extract_poses(path):
        # Record what the endpoint handed us while the temp file still exists.
        seen["suffix"] = path.suffix
        seen["bytes"] = path.read_bytes()
        seen["path"] = path
        return FAKE_POSES

    # Swap the real (slow, MediaPipe-based) extractor for the fake one,
    # only for this test. pytest puts the original back afterwards.
    monkeypatch.setattr(backend.main, "extract_poses", fake_extract_poses)

    response = client.post("/analyze", files={"video": ("climb.mp4", b"fake video", "video/mp4")})

    assert response.status_code == 200
    assert response.json() == {
        "filename": "climb.mp4",
        "frames": 2,
        "frames_with_pose": 1,
        "poses": FAKE_POSES,
    }
    assert seen["bytes"] == b"fake video"  # the upload reached the extractor intact
    assert seen["suffix"] == ".mp4"        # extension kept so OpenCV knows the format
    assert not Path(seen["path"]).exists()  # temp file cleaned up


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
