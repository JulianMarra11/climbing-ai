import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import FastAPI, UploadFile

from climbing.pose import extract_poses

app = FastAPI(title="Climbing AI")


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/analyze")
def analyze(video: UploadFile):
    """Upload a climbing video and get the climber's pose for every frame."""
    # OpenCV can only read videos from disk, so save the upload to a temporary
    # file first. Keep the extension so OpenCV knows the format.
    suffix = Path(video.filename or "").suffix
    with NamedTemporaryFile(suffix=suffix, delete=False) as temp:
        shutil.copyfileobj(video.file, temp)
        path = Path(temp.name)
    try:
        poses = extract_poses(path)
    finally:
        path.unlink(missing_ok=True)
    return {
        "filename": video.filename,
        "frames": len(poses),
        "frames_with_pose": sum(pose["landmarks"] is not None for pose in poses),
        "poses": poses,
    }
