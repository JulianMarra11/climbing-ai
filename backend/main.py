import base64
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import BackgroundTasks, Cookie, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, FiniteFloat, ValidationError

from backend import accounts
from backend.db import kind_of
from backend.climbs import compare_grades, list_climbs, parse_grade, save_climb
from climbing.feedback import give_feedback
from climbing.holds import parse_holds
from climbing.pose import VideoError, extract_poses
from climbing.summary import summarize_clip

app = FastAPI(title="Climbing AI")
logger = logging.getLogger(__name__)

VIDEO_TYPES = {".mp4", ".mov", ".m4v"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
CHUNK_BYTES = 1024 * 1024  # copy the upload 1 MB at a time
MAX_LABELS_BYTES = 1024 * 1024  # a labels file with hundreds of holds is still only a few KB
UPLOAD_PAGE = Path(__file__).parent / "static" / "index.html"
HISTORY_PAGE = Path(__file__).parent / "static" / "history.html"
SIGNIN_PAGE = Path(__file__).parent / "static" / "signin.html"
MAX_JOBS = 100  # finished results kept in memory; the oldest are forgotten first
# Pose detection is most of the work, so analyze 15 frames a second instead of
# every frame (30 or 60 on phones): about twice as fast, and on a real clip it
# gave the same four tips, with reaches within 1%. 10 fps missed a big reach.
ANALYSIS_FPS = 15
MAX_POSE_FRAMES = 9000  # 10 minutes at 15 frames a second
MAX_POSES_BYTES = 25 * 1024 * 1024  # 9000 frames of landmarks is about 20 MB of JSON
# Anyone can call this server, so cap how much work they can cause. The free plan has
# one small CPU and 512 MB of memory: a few videos analyzed at once would use it all up.
MAX_RUNNING_JOBS = 2
MAX_HOLDS = 500  # a whole bouldering wall has a few hundred; every hold is checked every frame
# The database for saved climbs (see backend/db.py): DATABASE_URL on the live site,
# otherwise a SQLite file in data/, which git ignores. Never log it: it can hold a password.
DATABASE_URL = os.environ.get("DATABASE_URL") or \
    f"sqlite:///{Path(__file__).resolve().parent.parent / 'data' / 'climbs.db'}"

# Sign-in: the cookie holding the session token, and a cap on wrong passwords.
SESSION_COOKIE = "session"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "testserver"}  # plain http, so no Secure cookie
MAX_FAILED_SIGNINS = 5
FAILED_SIGNIN_WINDOW_S = 15 * 60
MAX_TRACKED_USERNAMES = 10_000  # so made-up usernames can't fill the server's memory
# username -> times of recent wrong passwords. In memory, so a restart clears it.
_failed_signins = {}
_signins_lock = threading.Lock()

# job_id -> {"status": "running"} | {"status": "done", "result": ...} | {"status": "failed", "error": ...}
# Kept in memory: simple, but a restart forgets every job. The lock is there because
# background jobs run in other threads while requests read the dict.
JOBS = {}
_jobs_lock = threading.Lock()


class JobError(Exception):
    """A problem with the upload itself, whose message is safe to show the uploader."""


# The /analyze-poses upload: the same format extract_poses returns, so a client that
# ran the pose model itself can send its results instead of the video. Pydantic
# checks every field and FastAPI answers 422 with what's wrong. FiniteFloat refuses
# NaN and infinity, which Python's json module would otherwise let through.
class Credentials(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1000)  # the real limit is checked in accounts


class LandmarkIn(BaseModel):
    x: FiniteFloat
    y: FiniteFloat
    z: FiniteFloat
    visibility: FiniteFloat
    presence: FiniteFloat


class PoseIn(BaseModel):
    index: int = Field(ge=0)  # frame number in the video
    t_ms: int = Field(ge=0)
    # MediaPipe's 33 body points, or None for a frame where no climber was found.
    landmarks: list[LandmarkIn] | None = Field(min_length=33, max_length=33)


class PosesUpload(BaseModel):
    fps: FiniteFloat = Field(gt=0, le=240)  # frames a second in poses, not in the video
    width: int = Field(gt=0, le=10_000)  # the video's size in pixels
    height: int = Field(gt=0, le=10_000)
    poses: list[PoseIn] = Field(min_length=1, max_length=MAX_POSE_FRAMES)
    holds: dict | None = None  # optional: the .holds.json from hold_labeler.py


def _inline_hashes(html, tag):
    """CSP sources ('sha256-...') for each inline <script> or <style> block in a page."""
    return " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(block.encode()).digest()).decode() + "'"
        for block in re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.DOTALL))


def _page_csp(page):
    """A page may only run its own inline script and style (matched by hash, so an
    injected <script> wouldn't run) and only talk to this server."""
    html = page.read_text(encoding="utf-8")
    return (f"default-src 'none'; script-src {_inline_hashes(html, 'script')}; "
            f"style-src {_inline_hashes(html, 'style')}; connect-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


UPLOAD_PAGE_CSP = _page_csp(UPLOAD_PAGE)
PAGE_CSPS = {"/": UPLOAD_PAGE_CSP, "/history": _page_csp(HISTORY_PAGE), "/signin": _page_csp(SIGNIN_PAGE)}
# JSON answers never need to load anything.
API_CSP = "default-src 'none'; frame-ancestors 'none'"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",  # don't guess a different file type than we said
    "X-Frame-Options": "DENY",  # no other site may show these pages in a frame
    "Referrer-Policy": "no-referrer",
    # Browsers only ever use HTTPS for this site for a year (they ignore it over plain HTTP).
    "Strict-Transport-Security": "max-age=31536000",
}
# The /docs pages load Swagger UI from a CDN with inline scripts, so a strict policy
# would break them; they still get the other headers.
DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc"}


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Browser protections on every response, errors included."""
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.url.path in PAGE_CSPS:
        response.headers["Content-Security-Policy"] = PAGE_CSPS[request.url.path]
    elif request.url.path not in DOCS_PATHS:
        response.headers["Content-Security-Policy"] = API_CSP
    return response


@app.get("/", include_in_schema=False)
def upload_page():
    """The upload page: a plain HTML form that sends the video to /analyze."""
    return FileResponse(UPLOAD_PAGE)


@app.get("/history", include_in_schema=False)
def history_page():
    """Saved climbs, newest first: a page that reads GET /climbs."""
    return FileResponse(HISTORY_PAGE)


@app.get("/signin", include_in_schema=False)
def signin_page():
    """Sign in or create an account: a page that sends to POST /signin or /signup."""
    return FileResponse(SIGNIN_PAGE)


@app.get("/healthz")
def health():
    """The server is up, and which database it saves to: "sqlite" (wiped on Render's free
    plan) or "postgresql" (DATABASE_URL is set). Never the address, which holds a password."""
    return {"status": "ok", "database": kind_of(DATABASE_URL)}


@app.post("/analyze", status_code=202)
def analyze(video: UploadFile, background_tasks: BackgroundTasks,
            holds: UploadFile | None = None, grade: str | None = Form(None),
            include_poses: bool = False, session: str | None = Cookie(None)):
    """Upload a climbing video to analyze in the background. Returns a job_id at
    once: poll GET /jobs/{job_id} until its status is "done" (with the result)
    or "failed" (with an error).

    Optionally upload the .holds.json that hold_labeler.py saved for a frame of
    this video (see climbing.frames) to also get the moves and balance on the route.
    Set include_poses to also get the landmarks of every analyzed frame (a few MB for a
    one-minute clip, which the /docs page struggles to display).

    Signed in, the finished analysis is saved to your history (GET /climbs), with the
    climb's grade (V0 to V17) if you give one. Signed out, you get the same tips but
    nothing is saved."""
    suffix = Path(video.filename or "").suffix.lower()
    if suffix not in VIDEO_TYPES:
        raise HTTPException(415, "Upload a video file (.mp4, .mov or .m4v).")
    try:
        grade = parse_grade(grade)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    # Read the labels before the slow pose detection, so a broken file fails fast.
    labels = _read_labels(holds) if holds is not None else None

    # Claim a place for the job before saving the video, so uploads that arrive
    # while the server is full are turned away before they fill up the disk too.
    job_id = uuid.uuid4().hex
    with _jobs_lock:
        if sum(job["status"] == "running" for job in JOBS.values()) >= MAX_RUNNING_JOBS:
            raise HTTPException(503, "The server is busy analyzing other climbs. Try again in a few minutes.",
                                headers={"Retry-After": "120"})
        JOBS[job_id] = {"status": "running"}

    # OpenCV can only read videos from disk, so save the upload to a temporary
    # file first. Keep the extension so OpenCV knows the format. This has to happen
    # now: the uploaded file is closed as soon as the response is sent.
    with NamedTemporaryFile(suffix=suffix, delete=False) as temp:
        path = Path(temp.name)
    try:
        _save_upload(video, path)
    except BaseException:
        path.unlink(missing_ok=True)
        with _jobs_lock:
            JOBS.pop(job_id, None)  # give its place back
        raise
    # Runs after the response is sent, so the uploader isn't kept waiting.
    # Who's signed in is worked out now: the background job has no request to ask.
    user = _current_user(session)
    background_tasks.add_task(_run_job, job_id, path, video.filename, labels, include_poses, grade,
                              user and user["id"])
    return {"job_id": job_id, "status": "running"}


@app.post("/analyze-poses")
async def analyze_poses(request: Request):
    """Summary and tips for landmarks that were found elsewhere, so the video
    never has to be uploaded. Send JSON in the format extract_poses returns,
    {"fps", "width", "height", "poses"}, plus an optional "holds" with the
    labels for this clip. With no pose detection to run, this answers at once
    with the same result /analyze gives (without "filename"), not a job_id."""
    # Read the body ourselves so an oversized upload is cut off at the limit,
    # instead of being read into memory whole before anything checks its size.
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_POSES_BYTES:
            limit_mb = MAX_POSES_BYTES // (1024 * 1024)
            raise HTTPException(413, f"Pose data too large (max {limit_mb} MB).")
    try:
        upload = PosesUpload.model_validate_json(body)
    except ValidationError as error:
        # Leave out the offending input (it could be megabytes) and the Python
        # exception objects behind some errors, which can't be turned into JSON.
        errors = error.errors(include_url=False, include_context=False, include_input=False)
        raise RequestValidationError(errors) from error
    clip = upload.model_dump(exclude={"holds"})
    try:
        # The analysis is plain CPU work: run it in a worker thread so this async
        # function doesn't hold up every other request while it runs.
        return await run_in_threadpool(_summarize, clip, upload.holds)
    except JobError as error:
        raise HTTPException(422, str(error)) from error


@app.get("/climbs")
def climbs(session: str | None = Cookie(None)):
    """Your saved climbs, newest first, each with its grade, when it was analyzed (UTC)
    and its result. Needs you to be signed in."""
    return list_climbs(DATABASE_URL, _require_user(session)["id"])


@app.get("/grades")
def grades(session: str | None = Cookie(None)):
    """Your saved climbs compared by grade, easiest first: how many climbs and the average
    duration, speed, path efficiency, time paused and straight-arm share at each.
    Needs you to be signed in."""
    return compare_grades(list_climbs(DATABASE_URL, _require_user(session)["id"]))


def _current_user(session):
    """{"id", "username"} of whoever the session cookie signs in, or None. If the
    database can't be reached, nobody: an upload still gets its tips."""
    try:
        return accounts.user_for_session(DATABASE_URL, session)
    except Exception:
        logger.exception("Couldn't look up the session")
        return None


def _require_user(session):
    user = _current_user(session)
    if user is None:
        raise HTTPException(401, "Sign in to see your climbs.")
    return user


@app.post("/signup", status_code=201)
def signup(credentials: Credentials, request: Request, response: Response):
    """Make an account and sign in to it. Usernames are 3 to 30 letters, digits, _ or -
    (not case-sensitive); passwords 8 to 128 characters."""
    try:
        user_id = accounts.create_user(DATABASE_URL, credentials.username, credentials.password)
    except accounts.UsernameTaken as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    _sign_in(request, response, user_id)
    return {"username": accounts.parse_username(credentials.username)}


@app.post("/signin")
def signin(credentials: Credentials, request: Request, response: Response):
    """Sign in. After 5 wrong passwords for a username in 15 minutes, that username
    has to wait before trying again."""
    key = credentials.username.strip().lower()
    with _signins_lock:
        recent = [t for t in _failed_signins.get(key, []) if time.monotonic() - t < FAILED_SIGNIN_WINDOW_S]
        if recent:
            _failed_signins[key] = recent
        else:
            _failed_signins.pop(key, None)
    if len(recent) >= MAX_FAILED_SIGNINS:
        raise HTTPException(429, "Too many wrong passwords. Try again in 15 minutes.",
                            headers={"Retry-After": str(FAILED_SIGNIN_WINDOW_S)})
    user_id = accounts.authenticate(DATABASE_URL, credentials.username, credentials.password)
    if user_id is None:
        with _signins_lock:
            if len(_failed_signins) >= MAX_TRACKED_USERNAMES:
                for name in [name for name, times in _failed_signins.items()
                             if time.monotonic() - times[-1] >= FAILED_SIGNIN_WINDOW_S]:
                    del _failed_signins[name]
                if len(_failed_signins) >= MAX_TRACKED_USERNAMES:
                    _failed_signins.clear()  # under attack: forget rather than run out of memory
            _failed_signins.setdefault(key, []).append(time.monotonic())
        # The same answer for a wrong username and a wrong password, so this can't be
        # used to find out which usernames exist.
        raise HTTPException(401, "Wrong username or password.")
    with _signins_lock:
        _failed_signins.pop(key, None)
    _sign_in(request, response, user_id)
    return {"username": key}


@app.post("/signout")
def signout(response: Response, session: str | None = Cookie(None)):
    """Sign out: the session stops working and the cookie is removed."""
    accounts.end_session(DATABASE_URL, session)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"signed_in": False}


@app.get("/me")
def me(session: str | None = Cookie(None)):
    """Who's signed in: {"username"}, or 401 if nobody is."""
    user = accounts.user_for_session(DATABASE_URL, session)
    if user is None:
        raise HTTPException(401, "Not signed in.")
    return {"username": user["username"]}


def _sign_in(request, response, user_id):
    """Start a session and hand the browser its cookie. HttpOnly: page scripts can't
    read it. SameSite=Lax: other sites can't make the browser send it with a form
    post. Secure: only sent over HTTPS, except on your own computer."""
    response.set_cookie(
        SESSION_COOKIE, accounts.start_session(DATABASE_URL, user_id),
        max_age=accounts.SESSION_DAYS * 24 * 3600, path="/", httponly=True, samesite="lax",
        secure=request.url.hostname not in LOCAL_HOSTS)


@app.get("/jobs/{job_id}")
def job_status(job_id: str):
    """A job from /analyze: "running", then "done" with "result" or "failed" with "error"."""
    with _jobs_lock:
        job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "No such job. Results are forgotten when the server restarts.")
    return {"job_id": job_id, **job}


def _set_job(job_id, job):
    with _jobs_lock:
        JOBS[job_id] = job
        while len(JOBS) > MAX_JOBS:
            del JOBS[next(iter(JOBS))]  # dicts keep insertion order, so this is the oldest


def _run_job(job_id, path, filename, labels, include_poses, grade=None, user_id=None):
    """The slow part, in the background. Always ends the job as done or failed,
    and always deletes the uploaded video. Saved only for a signed-in user_id."""
    try:
        result = _analyze_file(path, filename, labels, include_poses, _usual_at(grade, user_id))
        climb_id = _save(result, grade, filename, user_id) if user_id is not None else None
        job = {"status": "done", "result": {**result, "climb_id": climb_id}}
    except JobError as error:
        job = {"status": "failed", "error": str(error)}
    except Exception:
        # A bug on our side: log the details for us, show the uploader something general.
        logger.exception("Job %s failed", job_id)
        job = {"status": "failed", "error": "Something went wrong while analyzing this clip."}
    finally:
        path.unlink(missing_ok=True)
    _set_job(job_id, job)


def _save(result, grade, filename, user_id):
    """Save a finished analysis as user_id's and return its climb id, or None if saving
    failed: the climber still gets their tips even when the history can't be written."""
    try:
        return save_climb(DATABASE_URL, result, user_id, grade=grade, filename=filename)
    except Exception:
        logger.exception("Couldn't save the climb")
        return None


def _usual_at(grade, user_id):
    """The averages of user_id's earlier saved climbs at this grade (a GET /grades row),
    for the tips that compare a climb with the climber's usual. None signed out, without
    a grade, with no earlier climbs at it, or if the history can't be read."""
    if grade is None or user_id is None:
        return None
    try:
        rows = compare_grades(list_climbs(DATABASE_URL, user_id))
    except Exception:
        logger.exception("Couldn't read the saved climbs")
        return None
    return next((row for row in rows if row["grade"] == grade), None)


def _analyze_file(path, filename, labels, include_poses, usual=None):
    """Pose detection, summary and tips for one saved upload: the /analyze result."""
    try:
        # The same 10-minute limit as /analyze-poses.
        clip = extract_poses(path, target_fps=ANALYSIS_FPS, max_frames=MAX_POSE_FRAMES)
    except VideoError as error:
        raise JobError(str(error)) from error
    result = {"filename": filename, **_summarize(clip, labels, usual)}
    if include_poses:
        result["poses"] = clip["poses"]
    return result


def _summarize(clip, labels, usual=None):
    """Summary and tips for a clip in extract_poses format, with optional hold
    labels: the part /analyze and /analyze-poses share. usual is the averages of the
    climber's earlier climbs at this climb's grade, for the tips that compare."""
    poses = clip["poses"]
    result = {
        "frames": len(poses),
        "frames_with_pose": sum(pose["landmarks"] is not None for pose in poses),
    }
    route_holds = None
    if labels is not None:
        listed = labels.get("holds") if isinstance(labels, dict) else None
        if isinstance(listed, list) and len(listed) > MAX_HOLDS:
            raise JobError(f"Too many holds in the labels file (max {MAX_HOLDS}). "
                           "Label just the holds of this route.")
        try:
            route_holds = parse_holds(labels, (clip["width"], clip["height"]))
        except ValueError as error:  # labels from another video, or not a labels file
            raise JobError(str(error)) from error
    result.update(summarize_clip(clip, route_holds))
    if usual is not None:
        result["compared_with"] = usual
    result["feedback"] = give_feedback(result)
    return result


def _save_upload(video, path):
    """Copy the upload to disk, stopping as soon as it passes the size limit."""
    size = 0
    with path.open("wb") as out:
        while chunk := video.file.read(CHUNK_BYTES):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                limit_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
                raise HTTPException(413, f"Video too large (max {limit_mb} MB).")
            out.write(chunk)


def _read_labels(upload):
    """The decoded JSON of an uploaded labels file."""
    data = upload.file.read(MAX_LABELS_BYTES + 1)  # one byte over tells us it's too big
    if len(data) > MAX_LABELS_BYTES:
        limit_mb = MAX_LABELS_BYTES // (1024 * 1024)
        raise HTTPException(413, f"Hold labels file too large (max {limit_mb} MB).")
    try:
        return json.loads(data)
    except ValueError:  # bad JSON, or bytes that aren't text
        raise HTTPException(422, "The hold labels file isn't valid JSON.")
