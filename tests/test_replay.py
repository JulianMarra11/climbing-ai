import cv2
import numpy as np

import climbing.replay
from climbing.replay import analyze


def write_video(path, frames=5, size=(320, 240), fps=10):
    width, height = size
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    for _ in range(frames):
        writer.write(np.full((height, width, 3), 200, np.uint8))
    writer.release()


def test_replay_draws_tips_at_their_time(tmp_path, monkeypatch):
    video = tmp_path / "climb.avi"
    write_video(video)
    clip = {"fps": 10.0, "width": 320, "height": 240,
            "poses": [{"index": i, "t_ms": i * 100, "landmarks": None} for i in range(5)]}
    seen = {}

    def fake_feedback(summary):
        seen["summary"] = summary
        return [{"rule": "long_pause", "message": "Keep moving.", "time_s": 0.3, "evidence": {}}]

    # No MediaPipe: the first pass returns the fake clip, and feedback is fixed.
    monkeypatch.setattr(climbing.replay, "extract_poses", lambda path: clip)
    monkeypatch.setattr(climbing.replay, "give_feedback", fake_feedback)

    output = analyze(video)

    assert "metrics" in seen["summary"] and "route" not in seen["summary"]  # no holds given
    cap = cv2.VideoCapture(str(output))
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    assert len(frames) == 5
    # The tip starts at 0.3 s, which is frame 3 at 10 fps: a dark band appears at the top.
    top_brightness = [frame[:15].mean() for frame in frames]
    assert all(b > 150 for b in top_brightness[:3])
    assert all(b < 150 for b in top_brightness[3:])


def test_replay_with_holds_adds_route(tmp_path, monkeypatch):
    video = tmp_path / "climb.avi"
    write_video(video)
    labels = tmp_path / "climb-first-frame.png.holds.json"
    labels.write_text('{"photo": "climb-first-frame.png", "image_size": [320, 240], '
                      '"holds": [{"type": "jug", "box_xyxy": [10, 10, 50, 50]}]}')
    clip = {"fps": 10.0, "width": 320, "height": 240,
            "poses": [{"index": i, "t_ms": i * 100, "landmarks": None} for i in range(5)]}
    seen = {}

    def fake_feedback(summary):
        seen["summary"] = summary
        return []

    monkeypatch.setattr(climbing.replay, "extract_poses", lambda path: clip)
    monkeypatch.setattr(climbing.replay, "give_feedback", fake_feedback)

    analyze(video, labels)

    assert seen["summary"]["route"]["moves"] == []  # no climber, so no moves, but a route
