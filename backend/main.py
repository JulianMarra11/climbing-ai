from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import FastAPI, HTTPException, UploadFile

from climbing.pose import VideoError, extract_poses
from climbing.summary import summarize

app = FastAPI(title="Climbing AI")

VIDEO_TYPES = {".mp4", ".mov", ".m4v"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
CHUNK_BYTES = 1024 * 1024  # copy the upload 1 MB at a time


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/analyze")
def analyze(video: UploadFile, include_poses: bool = False):
    """Upload a climbing video and get coaching metrics for the climb.

    Set include_poses to also get every frame's landmarks (a few MB for a
    one-minute clip, which the /docs page struggles to display)."""
    suffix = Path(video.filename or "").suffix.lower()
    if suffix not in VIDEO_TYPES:
        raise HTTPException(415, "Upload a video file (.mp4, .mov or .m4v).")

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
        "metrics": summarize(clip),
    }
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
