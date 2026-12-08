import json
import logging
import threading
import uuid
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import BackgroundTasks, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse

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
MAX_JOBS = 100  # finished results kept in memory; the oldest are forgotten first
# Pose detection is most of the work, so analyze 15 frames a second instead of
# every frame (30 or 60 on phones): about twice as fast, and on a real clip it
# gave the same four tips, with reaches within 1%. 10 fps missed a big reach.
ANALYSIS_FPS = 15

# job_id -> {"status": "running"} | {"status": "done", "result": ...} | {"status": "failed", "error": ...}
# Kept in memory: simple, but a restart forgets every job. The lock is there because
# background jobs run in other threads while requests read the dict.
JOBS = {}
_jobs_lock = threading.Lock()


class JobError(Exception):
    """A problem with the upload itself, whose message is safe to show the uploader."""


@app.get("/", include_in_schema=False)
def upload_page():
    """The upload page: a plain HTML form that sends the video to /analyze."""
    return FileResponse(UPLOAD_PAGE)


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/analyze", status_code=202)
def analyze(video: UploadFile, background_tasks: BackgroundTasks,
            holds: UploadFile | None = None, include_poses: bool = False):
    """Upload a climbing video to analyze in the background. Returns a job_id at
    once: poll GET /jobs/{job_id} until its status is "done" (with the result)
    or "failed" (with an error).

    Optionally upload the .holds.json that hold_labeler.py saved for a frame of
    this video (see climbing.frames) to also get the moves and balance on the route.
    Set include_poses to also get the landmarks of every analyzed frame (a few MB for a
    one-minute clip, which the /docs page struggles to display)."""
    suffix = Path(video.filename or "").suffix.lower()
    if suffix not in VIDEO_TYPES:
        raise HTTPException(415, "Upload a video file (.mp4, .mov or .m4v).")
    # Read the labels before the slow pose detection, so a broken file fails fast.
    labels = _read_labels(holds) if holds is not None else None

    # OpenCV can only read videos from disk, so save the upload to a temporary
    # file first. Keep the extension so OpenCV knows the format. This has to happen
    # now: the uploaded file is closed as soon as the response is sent.
    with NamedTemporaryFile(suffix=suffix, delete=False) as temp:
        path = Path(temp.name)
    try:
        _save_upload(video, path)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    job_id = uuid.uuid4().hex
    _set_job(job_id, {"status": "running"})
    # Runs after the response is sent, so the uploader isn't kept waiting.
    background_tasks.add_task(_run_job, job_id, path, video.filename, labels, include_poses)
    return {"job_id": job_id, "status": "running"}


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


def _run_job(job_id, path, filename, labels, include_poses):
    """The slow part, in the background. Always ends the job as done or failed,
    and always deletes the uploaded video."""
    try:
        job = {"status": "done", "result": _analyze_file(path, filename, labels, include_poses)}
    except JobError as error:
        job = {"status": "failed", "error": str(error)}
    except Exception:
        # A bug on our side: log the details for us, show the uploader something general.
        logger.exception("Job %s failed", job_id)
        job = {"status": "failed", "error": "Something went wrong while analyzing this clip."}
    finally:
        path.unlink(missing_ok=True)
    _set_job(job_id, job)


def _analyze_file(path, filename, labels, include_poses):
    """Pose detection, summary and tips for one saved upload: the /analyze result."""
    try:
        clip = extract_poses(path, target_fps=ANALYSIS_FPS)
    except VideoError as error:
        raise JobError(str(error)) from error
    poses = clip["poses"]
    result = {
        "filename": filename,
        "frames": len(poses),
        "frames_with_pose": sum(pose["landmarks"] is not None for pose in poses),
    }
    route_holds = None
    if labels is not None:
        try:
            route_holds = parse_holds(labels, (clip["width"], clip["height"]))
        except ValueError as error:  # labels from another video, or not a labels file
            raise JobError(str(error)) from error
    result.update(summarize_clip(clip, route_holds))
    result["feedback"] = give_feedback(result)
    if include_poses:
        result["poses"] = poses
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
