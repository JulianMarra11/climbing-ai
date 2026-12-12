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

def test_upload_page_asks_for_an_optional_grade():
    page = TestClient(app).get("/").text

    assert '<select name="grade">' in page
    assert '<option value="">No grade</option>' in page  # sent as "", saved as no grade
    for number in range(18):
        assert f"<option>V{number}</option>" in page
    assert "<option>V18</option>" not in page
    assert 'href="/history"' in page

def test_history_page_lists_saved_climbs():
    response = TestClient(app).get("/history")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert 'getJSON("/climbs")' in page
    assert "clears it now and then" in page  # the note about the free hosting
    assert "innerHTML" not in page.split("<script>")[1].replace("never innerHTML", "")

def test_history_page_compares_grades():
    page = TestClient(app).get("/history").text

    assert 'getJSON("/grades")' in page
    assert "<th>Grade</th><th>Climbs</th><th>Time paused</th><th>Duration</th>" in page
    assert '<section id="by-grade" hidden>' in page  # shown only once a climb has a grade
