"""Save a replay of a climbing video with the pose and coaching tips drawn on."""
import sys
from collections import deque
from tempfile import NamedTemporaryFile
from pathlib import Path

import cv2

from climbing.feedback import give_feedback
from climbing.holds import load_holds
from climbing.overlay import draw_pose, draw_tips, messages_at, tip_windows
from climbing.pose import Landmark, extract_poses
from climbing.summary import summarize_clip


def analyze(source, holds_path=None):
    """Write "<video>-pose-....mp4" next to source and return its path.

    Two passes: tips depend on the whole climb (a pause is only "long" once it's
    over), so first detect every pose and work out the feedback, then read the
    frames again to draw the poses and each tip at its time. holds_path is an
    optional .holds.json for this clip, which adds the barn door and reach tips,
    and, with a "ground" box over the mat, limits everything to the climb itself.
    """
    print("Finding the climber in every frame...", flush=True)
    clip = extract_poses(source)
    holds = None
    if holds_path is not None:
        holds = load_holds(holds_path, (clip["width"], clip["height"]))
    summary = summarize_clip(clip, holds)
    climb = summary.get("route", {}).get("climb")
    if climb:
        print(f"Climb found from {climb['start_s']} s to {climb['end_s']} s.")
    tips = give_feedback(summary)
    for tip in tips:
        when = "whole climb" if tip["time_s"] is None else f"{tip['time_s']:.1f} s"
        print(f"[{when}] {tip['message']}")

    fps, poses = clip["fps"], clip["poses"]
    windows = tip_windows(tips, len(poses) / fps)
    output = _draw_replay(source, fps, poses, windows)
    detected = sum(pose["landmarks"] is not None for pose in poses)
    print(f"Pose detected in {detected} of {len(poses)} frames. Video saved to:\n{output}")
    return output


def _draw_replay(source, fps, poses, windows):
    """Second pass: re-read the frames (no pose detection this time) and draw on them."""
    with NamedTemporaryFile(dir=source.parent, prefix=source.stem + "-pose-",
                            suffix=".mp4", delete=False) as f:
        output = Path(f.name)
    cap = cv2.VideoCapture(str(source))
    writer = None
    trail = deque(maxlen=max(2, round(fps)))
    try:
        # One pose per frame from the first pass; stop early if this read runs out first.
        for index, pose in enumerate(poses):
            ok, frame = cap.read()
            if not ok:
                break
            if writer is None:
                height, width = frame.shape[:2]
                writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"),
                                         fps, (width, height))
                if not writer.isOpened():
                    raise ValueError("Could not create the output MP4.")
            if pose["landmarks"]:
                draw_pose(frame, [Landmark(**mark) for mark in pose["landmarks"]], trail)
            else:
                trail.clear()
            draw_tips(frame, messages_at(windows, index / fps))
            writer.write(frame)
            if (index + 1) % 100 == 0:
                print(f"Drew {index + 1} frames...", flush=True)
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if sys.exc_info()[0] is not None:
            output.unlink(missing_ok=True)
    return output
