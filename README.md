# Climbing AI

Climbing AI uses MediaPipe to track one climber in a recorded video and saves an MP4 replay with a pose overlay, a trail showing hip movement, and coaching tips at the moment they apply.

![A replay with the pose drawn on and a coaching tip about a big reach](docs/demo.gif)

**Try it live: https://climbing-ai.onrender.com** (upload a video of a climb filmed from a still camera). It runs on Render's free plan: the first visit after a quiet spell takes about a minute to wake the server, and a 40-second clip takes about 4 minutes to analyze. Uploaded videos are deleted once analyzed. Sign in to keep a history of your climbs.

## Setup

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Then download the pose model (see [Pose model](#pose-model)).

## Analyze a climb

From the project root, run this with the path to your video:

```bash
.venv/bin/python analyze_climb.py "path/to/climb.mov"
```

It saves a replay next to the video with the pose drawn on, and the coaching tips shown at the moment they apply (tips about the whole climb appear at the end). The tips are also printed in the terminal. Add `--holds climb-first-frame.png.holds.json` (see [Backend](#backend) for how to make it) to also get the barn door and big reach tips.

## Use the pose data in Python

`extract_poses` returns the clip's `fps`, its `width` and `height` in pixels, and `poses`: one entry per frame, ready to turn into JSON. `landmarks` is `None` when no climber was found; otherwise it holds MediaPipe's 33 body points, with `x` and `y` as fractions of the frame size.

```python
from climbing.pose import extract_poses

clip = extract_poses("path/to/climb.mov")
clip["fps"], clip["width"], clip["height"]  # (30.0, 1080, 1920)
clip["poses"][0]  # {"index": 0, "t_ms": 0, "landmarks": [{"x": 0.51, "y": 0.42, "z": -0.1, "visibility": 0.99, "presence": 0.99}, ...]}
```

## Project layout

- `climbing/pose.py`: runs pose detection and returns landmarks per frame. No drawing.
- `climbing/overlay.py`: draws the skeleton and hip trail onto a frame.
- `climbing/replay.py`: combines the two to save the replay video.
- `analyze_climb.py`: command-line entry point.
- `hold_labeler.py`: tool for labelling holds on a wall photo.
- `backend/`: FastAPI server. `tests/`: pytest tests.

## Pose model

- Model: Google MediaPipe Pose Landmarker Lite, float16, asset version 1.
- Source: [Download the Google MediaPipe pose model](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)
- Location: Save the download as `pose_landmarker_lite.task` in the project root, beside `analyze_climb.py`.

## Backend

A local FastAPI backend. Open http://127.0.0.1:8000 while the server runs for an upload page, or http://127.0.0.1:8000/docs to try the API.

Videos are analyzed in the background, so a long clip never times out the upload. `POST /analyze` takes the video and answers at once with a `job_id`; then ask `GET /jobs/{job_id}` until its `status` is `done` (the summary and tips are in `result`) or `failed` (the reason is in `error`). To be quick it analyzes 15 frames a second rather than every frame, which on a real clip gave the same tips about twice as fast. Add `?include_poses=true` to the upload for the landmarks of each analyzed frame (`index` is its frame number in the video). Jobs are kept in memory, so a server restart forgets them.

To also get the moves and balance on a route, label the holds on the clip's first frame and upload the labels as `holds` alongside the video (the camera must stay still, e.g. on a tripod). Also draw one box of type `ground` over the mat: everything is then measured only from when your feet leave the ground to your top-out, so walking in, standing at the start and dropping off don't count.

```bash
.venv/bin/python -m climbing.frames "path/to/climb.mov"   # saves climb-first-frame.png
.venv/bin/python hold_labeler.py                          # open that PNG, saves climb-first-frame.png.holds.json
curl -F video=@climb.mov -F holds=@climb-first-frame.png.holds.json http://127.0.0.1:8000/analyze   # gives a job_id
curl http://127.0.0.1:8000/jobs/JOB_ID                                     # repeat until done
```

The result then has a `route` with every hand and foot `move` (which hold, when, and `reach` as a fraction of the climber's height), `path_efficiency` (the hold-to-hold path your hands took divided by how far your hips travelled, so a zigzag route isn't counted as wasted movement), `off_balance_share`, the share of the climb the centre of mass spent beside the holds being used, and `off_balance`, each stretch of at least 0.5 s when it did (with the side and the worst offset).

### Saved climbs

When you're signed in (see [Accounts](#accounts)), every finished `/analyze` job is saved to your history in a database: by default `data/climbs.db`, a SQLite file, or the Postgres database that `DATABASE_URL` names (for example `postgresql://user:password@host/dbname`). Add the climb's grade on the V scale to the upload to save it too, and `GET /climbs` lists every saved climb, newest first, with its grade, when it was analyzed (UTC) and its result (without the landmarks). The finished job's `result` has the `climb_id` it was saved as.

```bash
curl -c cookies.txt -H 'Content-Type: application/json' -d '{"username": "you", "password": "your password"}' http://127.0.0.1:8000/signin
curl -b cookies.txt -F video=@climb.mov -F grade=V4 http://127.0.0.1:8000/analyze
curl -b cookies.txt http://127.0.0.1:8000/climbs
```

`GET /grades` compares them: for each grade with saved climbs, easiest first, how many there are and the average duration, speed, path efficiency, time paused and straight-arm share (both arms averaged). Climbs without a grade are left out, and a number that couldn't be measured on a climb is skipped rather than counted as zero.

A graded climb is also compared with your earlier climbs at the same grade: once there are at least 3, it gets a tip when its path efficiency or straight-arm share is at least 20% worse than your usual there (something to fix) or 20% better (something you did well). The averages it was compared with are in the result's `compared_with`.

On the live site, accounts and climbs are kept in a hosted Postgres database (set as `DATABASE_URL` on Render), so they last through redeploys. Signed out, you still get the tips but nothing is saved. `/climbs` and `/grades` show only your own climbs and need you to be signed in; climbs saved before accounts existed belong to nobody and stay hidden.

### Accounts

`POST /signup` and `POST /signin` take JSON `{"username", "password"}` and sign you in with a cookie; `POST /signout` signs out and `GET /me` says who's signed in. Usernames are 3 to 30 letters, digits, `_` or `-` (not case-sensitive); passwords 8 to 128 characters. Passwords are stored only as argon2 hashes and session tokens only as SHA-256 hashes. After 5 wrong passwords for a username in 15 minutes, signing in to it waits 15 minutes.

If you already have the landmarks (for example from running MediaPipe yourself), skip the video: `POST /analyze-poses` takes JSON in the format `extract_poses` returns, `{"fps", "width", "height", "poses"}`, plus an optional `holds` with the labels file's contents. It answers straight away with the same result as a finished `/analyze` job (no `filename`), because the slow part already happened elsewhere. Every pose needs all 33 landmarks or `null`; up to 9000 frames (10 minutes at 15 fps) and 25 MB.

```bash
.venv/bin/uvicorn backend.main:app --reload
```

## Tests

Tests cover the backend, the pose data format and the overlay drawing, using fake landmarks so no video is needed. They also run on GitHub Actions for every push.

```bash
.venv/bin/python -m pytest
```

They use a throwaway SQLite file. To run the database tests on Postgres too (CI does), point `TEST_DATABASE_URL` at an empty database: the tests delete everything in it.

## Tested environment

The script has been launched from the VS Code terminal on a MacBook Air running macOS, using a local Python virtual environment (`.venv`). End-to-end video processing and the exact package versions have yet to be confirmed.

To report the environment used for a successful replay, run these from the project root:

```bash
.venv/bin/python --version
.venv/bin/python -m pip show mediapipe opencv-contrib-python
```

## Roadmap

Planned work is tracked as [roadmap issues](https://github.com/JulianMarra11/climbing-ai/issues?q=label%3Aroadmap).

## Deployment

The server runs on [Render](https://render.com) from the `Dockerfile`, set up by the `render.yaml` Blueprint; every push to `main` redeploys it. The image downloads the pose model while building and checks its SHA-256.
