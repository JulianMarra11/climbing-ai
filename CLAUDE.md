# Climbing AI

Tracks a climber in video (MediaPipe pose + OpenCV) and will give technique advice based on body position relative to holds. Roadmap: GitHub issues labelled `roadmap`, one per phase, each a checklist of commits.

## Commands

```bash
python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt   # setup
.venv/bin/python analyze_climb.py "path/to/climb.mov"   # pose overlay replay
.venv/bin/python -m climbing.frames "path/to/climb.mov" # first frame as PNG, to label
.venv/bin/python hold_labeler.py                        # label holds on a wall photo
.venv/bin/uvicorn backend.main:app --reload             # API server
.venv/bin/python -m pytest                              # tests (also run in GitHub Actions)
```

## Layout

- `climbing/`: the analysis (pose, metrics, holds, moves, balance, feedback rules, replay). `analyze_climb.py` is a thin CLI over it.
- `hold_labeler.py`: Tkinter tool that saves `<photo>.holds.json` (boxes in full-resolution, upright pixels, plus a hold type).
- `backend/`: FastAPI app (`main.py`), database (`db.py`: SQLite locally, Postgres via `DATABASE_URL`), saved climbs (`climbs.py`), accounts (`accounts.py`), pages (`static/`). `tests/`: pytest.

## Gotchas

- The pose model `pose_landmarker_lite.task` is downloaded by hand (link in README) and is git-ignored.
- Use `opencv-contrib-python` (MediaPipe needs it), never also `opencv-python`: both install `cv2` and clash.
- Never commit videos, images, labels or model weights; `.gitignore` covers them. The one exception is `docs/demo.gif`, the README demo, added on purpose.
- Pin new dependencies in `requirements.txt` with exact versions.

## How we work

- The owner is a first-year CS student who wants to ship code **and** learn. Explain the why, not just the what.
- Step by step: make one change, show the diff and explain it, then wait for the owner to confirm. Once confirmed, commit and push to `main` in one go.
- One idea per commit with a short imperative message, committed straight to `main`: no feature branches or PRs. CI still runs on every push. Put `Closes #N` in the commit that finishes a roadmap phase.
- Every feature comes with a test. Test pure functions with fake data; mock MediaPipe instead of needing videos.
- After finishing a roadmap item, tick its checkbox in the matching roadmap issue.

## Learning-heavy parts: guide, don't write

For these, do **not** write the implementation. Explain the concept, point to the right functions or resources, suggest the function signature and test cases, then review the owner's code and give hints:

- Body metrics (centre of mass, joint angles, pauses, path efficiency, base of support)
- Contact detection and move sequencing
- Feedback rules
- Hold-detector training (Phase 7)

Boilerplate (CI, Docker, config, upload handling, refactors) can be written directly, still with an explanation. If unsure which category something falls in, ask.
