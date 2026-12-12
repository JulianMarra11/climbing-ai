from fastapi.testclient import TestClient

import backend.main
from backend.main import app

def test_health():
    response = TestClient(app).get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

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

def test_sign_in_page_has_both_tabs():
    response = TestClient(app).get("/signin")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert ">Sign in</button>" in page and ">Create account</button>" in page
    assert '"/signup" : "/signin"' in page          # each tab posts to its own address
    assert 'autocomplete="current-password"' in page  # password managers fill it in
    assert '"new-password"' in page                   # and offer a new one on Create account
    assert 'location.href = "/"' in page              # back to the upload page afterwards


def test_pages_link_to_signing_in_and_out():
    client = TestClient(app)
    for path in ["/", "/history"]:
        page = client.get(path).text
        assert 'href="/signin" id="account-link"' in page, path
        assert '<button type="button" id="sign-out" hidden>Sign out</button>' in page, path
        assert 'fetch("/me")' in page, path
        assert 'fetch("/signout", { method: "POST" })' in page, path


def test_upload_page_says_signed_out_climbs_are_not_saved():
    page = TestClient(app).get("/").text

    assert "to save this climb to your history." in page
    assert ".signed-in #save-note { display: none; }" in page  # hidden once signed in


def test_health_names_the_database_but_never_its_address(monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(backend.main, "DATABASE_URL", "sqlite:///data/climbs.db")
    assert client.get("/healthz").json() == {"status": "ok", "database": "sqlite"}

    for url in ["postgresql://climber:s3cret-pw@db.example.com/climbs",
                "postgres://climber:s3cret-pw@db.example.com/climbs"]:  # the form some hosts hand out
        monkeypatch.setattr(backend.main, "DATABASE_URL", url)
        response = client.get("/healthz")
        assert response.json() == {"status": "ok", "database": "postgresql"}
        assert "s3cret-pw" not in response.text and "example.com" not in response.text
