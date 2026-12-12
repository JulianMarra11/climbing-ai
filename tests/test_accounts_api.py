"""Signing up, in and out over HTTP, and the session cookie."""
from fastapi.testclient import TestClient

import backend.main
from backend.main import app

JULIAN = {"username": "Julian", "password": "correct horse"}


def test_signing_up_signs_you_in():
    client = TestClient(app)

    response = client.post("/signup", json=JULIAN)

    assert response.status_code == 201
    assert response.json() == {"username": "julian"}
    assert client.get("/me").json() == {"username": "julian"}


def test_the_cookie_is_hidden_from_scripts_and_other_sites():
    cookie = TestClient(app).post("/signup", json=JULIAN).headers["set-cookie"]

    assert cookie.startswith("session=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Max-Age=2592000" in cookie  # 30 days
    assert "Secure" not in cookie  # the test server is plain http, like your own computer


def test_the_cookie_is_https_only_on_a_real_site():
    client = TestClient(app, base_url="https://climbing-ai.onrender.com")

    cookie = client.post("/signup", json=JULIAN).headers["set-cookie"]

    assert "Secure" in cookie


def test_nobody_is_signed_in_at_first():
    response = TestClient(app).get("/me")

    assert response.status_code == 401


def test_signing_in_and_out():
    TestClient(app).post("/signup", json=JULIAN)
    client = TestClient(app)  # a different browser, not signed in yet

    assert client.post("/signin", json={"username": "JULIAN", "password": "correct horse"}).status_code == 200
    assert client.get("/me").json() == {"username": "julian"}

    assert client.post("/signout").status_code == 200
    assert client.get("/me").status_code == 401


def test_a_signed_out_token_stops_working_even_if_kept():
    client = TestClient(app)
    client.post("/signup", json=JULIAN)
    token = client.cookies["session"]
    client.post("/signout")

    response = TestClient(app, cookies={"session": token}).get("/me")

    assert response.status_code == 401


def test_a_wrong_password_and_a_wrong_username_get_the_same_answer():
    TestClient(app).post("/signup", json=JULIAN)
    client = TestClient(app)

    wrong_password = client.post("/signin", json={"username": "julian", "password": "wrong horse"})
    wrong_username = client.post("/signin", json={"username": "nobody", "password": "correct horse"})

    assert wrong_password.status_code == wrong_username.status_code == 401
    assert wrong_password.json() == wrong_username.json() == {"detail": "Wrong username or password."}
    assert "set-cookie" not in wrong_password.headers


def test_a_taken_username_is_refused():
    TestClient(app).post("/signup", json=JULIAN)

    response = TestClient(app).post("/signup", json={"username": "julian", "password": "another one"})

    assert response.status_code == 409
    assert response.json()["detail"] == "That username is taken."


def test_bad_sign_up_details_are_explained():
    client = TestClient(app)

    assert "8 to 128" in client.post("/signup", json={"username": "julian", "password": "short"}).json()["detail"]
    assert "3 to 30" in client.post("/signup", json={"username": "a b", "password": "correct horse"}).json()["detail"]


def test_too_many_wrong_passwords_lock_the_username_for_a_while():
    TestClient(app).post("/signup", json=JULIAN)
    client = TestClient(app)
    for _ in range(5):
        assert client.post("/signin", json={**JULIAN, "password": "wrong horse"}).status_code == 401

    # Now even the right password waits, so guessing can't go on.
    locked = client.post("/signin", json=JULIAN)
    assert locked.status_code == 429
    assert locked.headers["retry-after"] == "900"


def test_a_right_password_clears_earlier_mistakes():
    TestClient(app).post("/signup", json=JULIAN)
    client = TestClient(app)
    for _ in range(4):
        client.post("/signin", json={**JULIAN, "password": "wrong horse"})
    assert client.post("/signin", json=JULIAN).status_code == 200

    for _ in range(4):  # four more are fine: the count started again
        client.post("/signin", json={**JULIAN, "password": "wrong horse"})
    assert client.post("/signin", json=JULIAN).status_code == 200


def test_made_up_usernames_cannot_fill_the_memory(monkeypatch):
    monkeypatch.setattr(backend.main, "MAX_TRACKED_USERNAMES", 3)
    client = TestClient(app)

    for name in ["aaa", "bbb", "ccc", "ddd", "eee"]:
        client.post("/signin", json={"username": name, "password": "whatever1"})

    assert len(backend.main._failed_signins) <= 3
