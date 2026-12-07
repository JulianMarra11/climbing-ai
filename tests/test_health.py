from fastapi.testclient import TestClient
from backend.main import app

def test_health():
    response = TestClient(app).get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

def test_upload_page():
    response = TestClient(app).get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert 'name="video"' in page and 'name="holds"' in page  # the fields /analyze expects
    assert 'request("/analyze"' in page and "/jobs/" in page  # uploads, then follows the job
