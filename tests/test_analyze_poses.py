"""POST /analyze-poses: landmarks from the phone instead of a video."""
import json

from fastapi.testclient import TestClient

import backend.main
from backend.main import app

client = TestClient(app)

STANDING = [{"x": 0.5, "y": 0.2 + 0.02 * i, "z": 0.0, "visibility": 1.0, "presence": 1.0}
            for i in range(33)]  # 33 points down the middle of the frame


def upload(frames=30, **changes):
    """A valid upload: one second of a climber standing still at 30 fps."""
    poses = [{"index": i, "t_ms": round(i * 1000 / 30), "landmarks": STANDING}
             for i in range(frames)]
    return {"fps": 30.0, "width": 1080, "height": 1920, "poses": poses, **changes}


def test_returns_summary_and_tips_at_once():
    # No fakes: the real summary and feedback code runs on the landmarks.
    response = client.post("/analyze-poses", json=upload())

    assert response.status_code == 200  # the result itself, not a job to poll
    body = response.json()
    assert body["frames"] == 30
    assert body["frames_with_pose"] == 30
    assert body["metrics"]["duration_s"] == 1.0
    assert isinstance(body["feedback"], list)
    assert "route" not in body  # no holds sent


def test_passes_the_clip_on_in_extract_poses_format(monkeypatch):
    seen = {}

    def fake_summarize_clip(clip, holds):
        seen["clip"], seen["holds"] = clip, holds
        return {"metrics": {}}

    monkeypatch.setattr(backend.main, "summarize_clip", fake_summarize_clip)
    data = upload(frames=2)
    data["poses"][1]["landmarks"] = None  # no climber found in this frame

    response = client.post("/analyze-poses", json=data)

    assert response.status_code == 200
    assert seen["clip"] == {"fps": 30.0, "width": 1080, "height": 1920, "poses": data["poses"]}
    assert seen["holds"] is None
    assert response.json()["frames_with_pose"] == 1


def test_uses_hold_labels():
    labels = {"photo": "climb-first-frame.png", "image_size": [1080, 1920],
              "holds": [{"type": "jug", "box_xyxy": [500, 300, 600, 400]}]}

    response = client.post("/analyze-poses", json=upload(holds=labels))

    assert response.status_code == 200
    assert "route" in response.json()


def test_rejects_labels_for_another_frame_size():
    labels = {"photo": "wall.png", "image_size": [1920, 1080], "holds": []}

    response = client.post("/analyze-poses", json=upload(holds=labels))

    assert response.status_code == 422
    assert "1080x1920" in response.json()["detail"]


def test_rejects_a_pose_without_33_landmarks():
    data = upload(frames=2)
    data["poses"][0]["landmarks"] = STANDING[:5]

    response = client.post("/analyze-poses", json=data)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["poses", 0, "landmarks"]


def test_rejects_nan():
    # Python's json writes NaN even though it isn't valid JSON; it must not get in.
    body = json.dumps(upload(frames=2)).replace('"x": 0.5', '"x": NaN', 1)

    response = client.post("/analyze-poses", content=body,
                           headers={"Content-Type": "application/json"})

    assert response.status_code == 422


def test_rejects_zero_fps():
    assert client.post("/analyze-poses", json=upload(fps=0)).status_code == 422


def test_rejects_no_frames():
    assert client.post("/analyze-poses", json=upload(frames=0)).status_code == 422


def test_rejects_too_many_frames():
    data = upload(frames=0)
    data["poses"] = [{"index": i, "t_ms": i, "landmarks": None}
                     for i in range(backend.main.MAX_POSE_FRAMES + 1)]

    assert client.post("/analyze-poses", json=data).status_code == 422


def test_rejects_bodies_over_the_size_limit(monkeypatch):
    monkeypatch.setattr(backend.main, "MAX_POSES_BYTES", 1000)

    response = client.post("/analyze-poses", json=upload())

    assert response.status_code == 413
    assert "too large" in response.json()["detail"]


def test_rejects_invalid_json():
    response = client.post("/analyze-poses", content=b"{not json",
                           headers={"Content-Type": "application/json"})

    assert response.status_code == 422


def test_refuses_labels_with_too_many_holds(monkeypatch):
    # Every hold is compared with every frame, so a huge list would tie up the server.
    hold = {"type": "jug", "box_xyxy": [1, 1, 2, 2]}
    labels = {"image_size": [1080, 1920], "holds": [hold] * (backend.main.MAX_HOLDS + 1)}

    response = client.post("/analyze-poses", json=upload(holds=labels))

    assert response.status_code == 422
    assert "Too many holds" in response.json()["detail"]


def test_accepts_labels_at_the_hold_limit():
    hold = {"type": "jug", "box_xyxy": [1, 1, 2, 2]}
    labels = {"image_size": [1080, 1920], "holds": [hold] * backend.main.MAX_HOLDS}

    assert client.post("/analyze-poses", json=upload(holds=labels)).status_code == 200
