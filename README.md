# Climbing AI

Climbing AI watches a video of someone climbing and coaches them. It tracks the climber's body with Google's MediaPipe, measures how they moved, and gives tips at the moment they apply: what to fix and what they did well. You can use it as a website, an API or a command-line tool.

![A replay with the pose drawn on and a coaching tip about a big reach](docs/demo.gif)

**Try it live: https://climbing-ai.onrender.com.** Upload a climb filmed from a still camera. It runs on Render's free plan, so the first visit after a quiet spell takes about a minute while the server wakes, and a 40-second clip takes about 2 to 4 minutes to analyze. Uploaded videos are deleted once analyzed.

## What it does

- **Pose tracking:** finds the climber's 33 body points in every analyzed frame, upright even when a phone saved the video sideways.
- **Body metrics:** duration, speed, pauses, how directly the hips moved (path efficiency), and how much of the climb was spent on straight arms.
- **Holds and moves** (optional): label the holds on the first frame, and it works out every hand and foot move, how far each reach was, and when the hips swung away from the holds (a barn door).
- **Coaching tips:** rules turn those numbers into advice, such as long pauses, bent arms, wasted movement, barn doors and big reaches, plus praise for smooth climbing, straight arms, an efficient line, good balance and stepping up before reaching.
- **Replay video:** the command-line tool saves an MP4 with the skeleton, a trail of the hips' path, and each tip shown at its moment.
- **Accounts and history** (website and API): sign in to save each climb with its V grade, see your climbs, compare your numbers across grades, and get tips comparing a climb with your usual at that grade.

## Setup

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Then download the pose model: [Google MediaPipe Pose Landmarker Lite](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task) (float16, asset version 1). Save it as `pose_landmarker_lite.task` in the project root, beside `analyze_climb.py`. It's not in git.

## Command line

```bash
.venv/bin/python analyze_climb.py "path/to/climb.mov"
```

This saves a replay next to the video with the pose drawn on and each tip shown at its moment. Tips about the whole climb appear at the end. The tips are also printed in the terminal. Add `--holds climb-first-frame.png.holds.json` (see [Holds](#holds)) to also get the move, reach and balance tips.

## Website and API

```bash
.venv/bin/uvicorn backend.main:app --reload
```

Then open http://127.0.0.1:8000. The site has three pages:

- **Upload** (`/`): pick a video, optionally a grade and a holds file, and get tips and numbers.
- **History** (`/history`): your saved climbs, newest first, with a table comparing your grades. Tap a climb to see its tips.
- **Sign in** (`/signin`): sign in or create an account.

The full API, with a page to try every endpoint, is at http://127.0.0.1:8000/docs.

### Analyzing

Videos are analyzed in the background, so a long clip never times out the upload. `POST /analyze` takes the `video` (and optional `holds` and `grade`) and answers at once with a `job_id`. Ask `GET /jobs/{job_id}` until its `status` is `done` (the summary and tips are in `result`) or `failed` (the reason is in `error`). Jobs are kept in memory, so a restart forgets them. To be quick, it analyzes 15 frames a second instead of every frame; on a real clip this gave the same tips about twice as fast. Add `?include_poses=true` for the landmarks of each analyzed frame.

If you already have the landmarks, `POST /analyze-poses` skips the video. It takes JSON in the format `extract_poses` returns, `{"fps", "width", "height", "poses"}`, plus an optional `holds`, and answers straight away. Every pose needs all 33 landmarks or `null`. It accepts up to 9000 frames (10 minutes at 15 fps) and 25 MB.

### Holds

To get moves and balance on a route, label the holds on the clip's first frame and upload the labels as `holds`. The camera must stay still, for example on a tripod. Also draw one box of type `ground` over the mat: everything is then measured only from when your feet leave the ground to your top-out.

```bash
.venv/bin/python -m climbing.frames "path/to/climb.mov"   # saves climb-first-frame.png
.venv/bin/python hold_labeler.py                          # open that PNG; saves climb-first-frame.png.holds.json
```

The result then has a `route` with:

- every hand and foot `move`: which hold, when, and `reach` as a fraction of the climber's height
- `path_efficiency`: the hold-to-hold path the hands took divided by how far the hips travelled
- `off_balance_share`: the share of the climb the centre of mass spent beside the holds being used
- `off_balance`: each stretch of 0.5 s or more when it did

### Accounts and saved climbs

- `POST /signup` and `POST /signin` take JSON `{"username", "password"}` and sign you in with a cookie.
- `POST /signout` signs you out, and `GET /me` says who's signed in.
- Usernames are 3 to 30 letters, digits, `_` or `-`, and aren't case-sensitive. Passwords are 8 to 128 characters.
- Passwords are stored only as argon2 hashes, and session tokens only as SHA-256 hashes.
- After 5 wrong passwords for a username in 15 minutes, signing in to it waits 15 minutes.

Signed in, every finished `/analyze` job is saved to your history with its grade. Signed out, you still get the tips, but nothing is saved.

- `GET /climbs` lists your climbs, newest first.
- `GET /grades` gives the average duration, speed, path efficiency, time paused and straight-arm share at each grade.
- Once you have 3 or more earlier climbs at a grade, a new climb at that grade gets a tip when its path efficiency or straight-arm share is at least 20% worse than your usual there, or 20% better. The averages it was compared with are in the result's `compared_with`.

```bash
curl -c cookies.txt -H 'Content-Type: application/json' -d '{"username": "you", "password": "your password"}' http://127.0.0.1:8000/signin
curl -b cookies.txt -F video=@climb.mov -F grade=V4 http://127.0.0.1:8000/analyze
curl -b cookies.txt http://127.0.0.1:8000/climbs
```

**Where it's stored:** by default in `data/climbs.db`, a SQLite file that git ignores. Set `DATABASE_URL` to a Postgres address (`postgresql://user:password@host/dbname`) to use that instead. `GET /healthz` says which one the server is using, but never the address.

**On the live site:** Render's free plan wipes the disk on every redeploy and whenever the server sleeps. So accounts and climbs last there only if `DATABASE_URL` on Render points at a hosted Postgres, such as a free [Neon](https://neon.tech) database. At the time of writing, `/healthz` on the live site says `sqlite`, so its accounts and history reset.

## Python

`extract_poses` returns the clip's `fps`, its `width` and `height` in pixels, and `poses`: one entry per frame, ready to turn into JSON. `landmarks` is `None` when no climber was found. Otherwise it holds MediaPipe's 33 body points, with `x` and `y` as fractions of the frame size.

```python
from climbing.pose import extract_poses

clip = extract_poses("path/to/climb.mov")
clip["fps"], clip["width"], clip["height"]  # (30.0, 1080, 1920)
clip["poses"][0]  # {"index": 0, "t_ms": 0, "landmarks": [{"x": 0.51, "y": 0.42, ...}, ...]}
```

## Project layout

- `climbing/`: the analysis, with no web code.
  - `pose.py`: runs pose detection.
  - `metrics.py` and `summary.py`: the body numbers.
  - `holds.py`, `contacts.py`, `moves.py` and `balance.py`: the route numbers.
  - `feedback.py`: the tip rules.
  - `overlay.py` and `replay.py`: the replay video.
  - `frames.py`: saves a first frame to label.
- `backend/`: the website and API.
  - `main.py`: the FastAPI app.
  - `db.py`: the database connection.
  - `climbs.py`: saved climbs and the grade comparison.
  - `accounts.py`: users and sessions.
  - `static/`: the three pages.
- `analyze_climb.py`: the command-line tool.
- `hold_labeler.py`: the tool for labelling holds on a photo.
- `tests/`: the pytest tests.

## Tests

```bash
.venv/bin/python -m pytest
```

The tests use fake landmarks and a throwaway SQLite file, so they need no videos and no pose model. GitHub Actions runs them on every push, against a real Postgres as well. To run them on Postgres yourself, point `TEST_DATABASE_URL` at an empty database; the tests delete everything in it.

## Tested environment

Checked end to end on macOS from a fresh copy of the repo, by following this README:

- **Command line:** the replay and tips worked for a real clip.
- **Website:** worked locally and on the live site.
- **Versions:** Python 3.14.7, `mediapipe` 1.2.3, and `opencv-contrib-python` 5.1.0.95.

## Deployment

The server runs on [Render](https://render.com) from the `Dockerfile`, set up by the `render.yaml` Blueprint, and every push to `main` redeploys it. The image downloads the pose model while it builds and checks its SHA-256. Set `DATABASE_URL` in the Render service's Environment tab to keep accounts and climbs between deploys.

## Status

The project is finished as a website, API and command-line tool. The phases are tracked as [roadmap issues](https://github.com/JulianMarra11/climbing-ai/issues?q=label%3Aroadmap).

- **Phases 0 to 6 and 8 are done:** pose tracking, metrics, holds and moves, coaching tips, going online, and saved climbs with grades and accounts.
- **Not built:**
  - **Phase 7:** automatic hold detection, so holds still have to be labelled by hand.
  - **Phase 9:** the iPhone app, which was dropped. Its code is in git history before commit e978c76.
