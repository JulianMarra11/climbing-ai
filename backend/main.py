import base64
import hashlib
import json
import logging
import os
import re
import threading
import uuid
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, FiniteFloat, ValidationError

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
# Where analyzed climbs are saved (see backend/climbs.py). data/ is git-ignored. On
# Render's free plan the disk is wiped on every redeploy and sleep, so the live
# site's history doesn't last; on your own computer it does.
CLIMBS_DB = Path(os.environ.get("CLIMBS_DB", Path(__file__).resolve().parent.parent / "data" / "climbs.db"))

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
PAGE_CSPS = {"/": UPLOAD_PAGE_CSP, "/history": _page_csp(HISTORY_PAGE)}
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


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/analyze", status_code=202)
def analyze(video: UploadFile, background_tasks: BackgroundTasks,
            holds: UploadFile | None = None, grade: str | None = Form(None),
            include_poses: bool = False):
    """Upload a climbing video to analyze in the background. Returns a job_id at
    once: poll GET /jobs/{job_id} until its status is "done" (with the result)
    or "failed" (with an error).

    Optionally upload the .holds.json that hold_labeler.py saved for a frame of
    this video (see climbing.frames) to also get the moves and balance on the route.
    Set include_poses to also get the landmarks of every analyzed frame (a few MB for a
    one-minute clip, which the /docs page struggles to display).

    Give the climb's grade (V0 to V17) to save it with the result: every finished
    analysis is saved, and GET /climbs lists them."""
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
    background_tasks.add_task(_run_job, job_id, path, video.filename, labels, include_poses, grade)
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
def climbs():
    """Every climb analyzed through /analyze, newest first, each with its grade, when it
    was analyzed (UTC) and its result. Without accounts yet, this is everyone's climbs."""
    return list_climbs(CLIMBS_DB)


@app.get("/grades")
def grades():
    """Saved climbs compared by grade, easiest first: how many climbs and the average
    duration, speed, path efficiency, time paused and straight-arm share at each."""
    return compare_grades(list_climbs(CLIMBS_DB))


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


def _run_job(job_id, path, filename, labels, include_poses, grade=None):
    """The slow part, in the background. Always ends the job as done or failed,
    and always deletes the uploaded video."""
    try:
        result = _analyze_file(path, filename, labels, include_poses, _usual_at(grade))
        job = {"status": "done", "result": {**result, "climb_id": _save(result, grade, filename)}}
    except JobError as error:
        job = {"status": "failed", "error": str(error)}
    except Exception:
        # A bug on our side: log the details for us, show the uploader something general.
        logger.exception("Job %s failed", job_id)
        job = {"status": "failed", "error": "Something went wrong while analyzing this clip."}
    finally:
        path.unlink(missing_ok=True)
    _set_job(job_id, job)


def _save(result, grade, filename):
    """Save a finished analysis and return its climb id, or None if saving failed:
    the climber still gets their tips even when the history can't be written."""
    try:
        CLIMBS_DB.parent.mkdir(parents=True, exist_ok=True)
        return save_climb(CLIMBS_DB, result, grade=grade, filename=filename)
    except Exception:
        logger.exception("Couldn't save the climb to %s", CLIMBS_DB)
        return None


def _usual_at(grade):
    """The averages of the earlier saved climbs at this grade (a GET /grades row), for
    the tips that compare a climb with the climber's usual. None without a grade, with
    no earlier climbs at it, or if the history can't be read."""
    if grade is None:
        return None
    try:
        rows = compare_grades(list_climbs(CLIMBS_DB))
    except Exception:
        logger.exception("Couldn't read the climbs in %s", CLIMBS_DB)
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
