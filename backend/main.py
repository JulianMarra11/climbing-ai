import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse

from climbing.feedback import give_feedback
from climbing.holds import parse_holds
from climbing.pose import VideoError, extract_poses
from climbing.summary import summarize_clip

app = FastAPI(title="Climbing AI")

VIDEO_TYPES = {".mp4", ".mov", ".m4v"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
CHUNK_BYTES = 1024 * 1024  # copy the upload 1 MB at a time
MAX_LABELS_BYTES = 1024 * 1024  # a labels file with hundreds of holds is still only a few KB
UPLOAD_PAGE = Path(__file__).parent / "static" / "index.html"


@app.get("/", include_in_schema=False)
def upload_page():
    """The upload page: a plain HTML form that sends the video to /analyze."""
    return FileResponse(UPLOAD_PAGE)


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/analyze")
def analyze(video: UploadFile, holds: UploadFile | None = None, include_poses: bool = False):
    """Upload a climbing video and get coaching metrics for the climb.

    Optionally upload the .holds.json that hold_labeler.py saved for a frame of
    this video (see climbing.frames) to also get the moves and balance on the route.
    Set include_poses to also get every frame's landmarks (a few MB for a
    one-minute clip, which the /docs page struggles to display)."""
    suffix = Path(video.filename or "").suffix.lower()
    if suffix not in VIDEO_TYPES:
        raise HTTPException(415, "Upload a video file (.mp4, .mov or .m4v).")
    # Read the labels before the slow pose detection, so a broken file fails fast.
    labels = _read_labels(holds) if holds is not None else None

    # OpenCV can only read videos from disk, so save the upload to a temporary
    # file first. Keep the extension so OpenCV knows the format.
    with NamedTemporaryFile(suffix=suffix, delete=False) as temp:
        path = Path(temp.name)
    try:
        _save_upload(video, path)
        try:
            clip = extract_poses(path)
        except VideoError as error:
            raise HTTPException(422, str(error))
    finally:
        path.unlink(missing_ok=True)
    poses = clip["poses"]
    result = {
        "filename": video.filename,
        "frames": len(poses),
        "frames_with_pose": sum(pose["landmarks"] is not None for pose in poses),
    }
    route_holds = None
    if labels is not None:
        try:
            route_holds = parse_holds(labels, (clip["width"], clip["height"]))
        except ValueError as error:
            raise HTTPException(422, str(error))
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
