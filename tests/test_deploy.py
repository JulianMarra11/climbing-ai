"""The Docker image can't be built in the tests, so check the Dockerfile
puts things where the code expects them."""
from pathlib import Path

from climbing import pose

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = (ROOT / "Dockerfile").read_text()


def test_model_is_saved_where_pose_looks_for_it():
    # pose.MODEL is <project root>/pose_landmarker_lite.task, and WORKDIR is the root.
    assert "WORKDIR /app" in DOCKERFILE
    assert f"open('{pose.MODEL.name}', 'wb')" in DOCKERFILE


def test_model_download_is_checked():
    assert "MODEL_SHA256=" in DOCKERFILE
    assert "hashlib.sha256" in DOCKERFILE


def test_code_the_server_imports_is_copied():
    assert "COPY climbing climbing" in DOCKERFILE
    assert "COPY backend backend" in DOCKERFILE


def test_server_listens_on_the_port_render_gives():
    assert "backend.main:app --host 0.0.0.0 --port ${PORT" in DOCKERFILE


def test_render_checks_the_health_endpoint():
    assert "healthCheckPath: /healthz" in (ROOT / "render.yaml").read_text()


def test_system_libraries_mediapipe_and_opencv_load_are_installed():
    # Without libegl1 every job failed on Render with "libEGL.so.1: cannot open shared object file".
    for package in ("libgl1", "libglib2.0-0", "libegl1", "libgles2"):
        assert package in DOCKERFILE


def test_the_server_can_write_saved_climbs():
    # It runs as the "app" user, which can't write /app itself; climbs go in data/.
    assert "mkdir data && chown app data" in DOCKERFILE
    assert DOCKERFILE.index("chown app data") < DOCKERFILE.index("USER app")
